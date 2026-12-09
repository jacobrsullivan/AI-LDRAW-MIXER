import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import * as THREE from 'three';
import {
  recordDispatchedTabSyncSha,
  registerActiveTabAutoSync,
  clearActiveTabAutoSync,
  resetTabSyncTrackingForTests,
  resolveSubmissionSceneRevision,
} from '../api/sessionSyncHelper';
import { LDrawModel } from '../core-viewer/ldraw/LDrawDataModels';
import { PieceManager } from '../core-viewer/three/PieceManager';
import { SceneManager } from '../core-viewer/three/SceneManager';
import { reconcileScene } from '../core-viewer/three/reconcileScene';
import {
  captureJobSubmissionContext,
  useStudioStore,
} from '../state/useStudioStore';
import { INITIAL_STARTER_MPD } from '../state/verifiedDocumentSlice';

function createHeadlessSceneManager(partLoaderStub: any): SceneManager {
  const container = document.createElement('div');
  Object.defineProperty(container, 'clientWidth', { value: 1440, configurable: true });
  Object.defineProperty(container, 'clientHeight', { value: 900, configurable: true });

  const sm = Object.create(SceneManager.prototype) as any;
  sm.container = container;
  sm._scene = new THREE.Scene();
  sm._camera = new THREE.PerspectiveCamera(45, 1440 / 900, 0.1, 10000);
  sm._camera.position.set(100, 100, 100);
  sm._camera.lookAt(0, 0, 0);
  sm._renderer = {
    setSize: vi.fn(),
    render: vi.fn(),
    dispose: vi.fn(),
    domElement: document.createElement('canvas'),
  };
  sm.controls = {
    target: new THREE.Vector3(0, 0, 0),
    update: vi.fn(),
    dispose: vi.fn(),
  };
  sm.partLoader = partLoaderStub;
  sm.modelGroup = new THREE.Group();
  sm._scene.add(sm.modelGroup);
  sm.selectionGroup = new THREE.Group();
  sm.modelGroup.add(sm.selectionGroup);
  sm.pieceManager = new PieceManager(partLoaderStub, sm.modelGroup);
  sm.eventListeners = new Map();
  sm.reconcileEpoch = 0;
  sm.activeSceneRevision = '';
  return sm as SceneManager;
}

function buildAirplaneMpd(count: number, color = 15): string {
  const lines = ['0 FILE airplane_tabletop_87.ldr'];
  for (let i = 0; i < count; i++) {
    lines.push(`0 !MIXER_INST inst_${String(i).padStart(5, '0')}`);
    lines.push(`1 ${color} ${i * 20} -24 0 1 0 0 0 1 0 0 0 1 3006.dat`);
  }
  lines.push('0 NOFILE');
  return lines.join('\n') + '\n';
}

describe('Gate R2 — Post-Open Concurrent /sync Coordination & Cross-Document Mesh Reconciliation (27 Nov Backlog)', () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    resetTabSyncTrackingForTests();
    useStudioStore.getState().loadMPDScene(INITIAL_STARTER_MPD, { recordHistory: false });
    useStudioStore.setState({
      sceneId: 'studio-tab-r2-test',
      sceneRevision: 'rev-local-starter',
      lastKnownServerRevision: 'EXPECT_SCENE_ABSENT',
      userHasEditedOrOpenedScene: false,
      sessionSyncState: 'SYNCING',
      competingServerRevision: null,
      competingServerMpdText: null,
      staleResultNotice: null,
      lastTerminalJob: null,
    });
  });

  afterEach(() => {
    resetTabSyncTrackingForTests();
    vi.restoreAllMocks();
  });

  it('UAT-001 & UAT-009 (27 Nov): joins in-flight StudioApp auto-sync and reconciles same-content 409 without STALE_REVISION_CONFLICT', async () => {
    const airplaneMpd = buildAirplaneMpd(87, 15);
    useStudioStore.getState().openModelDocument(airplaneMpd, 'prior_airplane.mpd');
    const stampedAirplane = useStudioStore.getState().mpdText;

    // Subcase A: In-flight StudioApp auto-sync completes within waitMs -> zero duplicate POST /sync!
    let postSyncCount = 0;
    vi.spyOn(globalThis, 'fetch').mockImplementation(async (input) => {
      const url = typeof input === 'string' ? input : (input as Request).url;
      if (url.endsWith('/sync')) {
        postSyncCount += 1;
      }
      if (url.endsWith('/state')) {
        return new Response(
          JSON.stringify({
            exists: true,
            scene_revision: 'rev-c0ed1c15a5515a7208749764',
            stamped_mpd_text: stampedAirplane,
          }),
          { status: 200 }
        );
      }
      return new Response('{}', { status: 200 });
    });

    const inFlightPromise = new Promise<void>((resolve) => {
      setTimeout(() => {
        useStudioStore
          .getState()
          .syncServerSceneRevision('rev-c0ed1c15a5515a7208749764', 'rev-c0ed1c15a5515a7208749764');
        resolve();
      }, 35);
    });
    registerActiveTabAutoSync('studio-tab-r2-test', stampedAirplane, inFlightPromise);
    void inFlightPromise.finally(() => clearActiveTabAutoSync(inFlightPromise));

    const resJoined = await resolveSubmissionSceneRevision({ waitMs: 400, handshakeTimeoutMs: 500 });
    expect(resJoined.ok).toBe(true);
    if (resJoined.ok) {
      expect(resJoined.baseSceneRevision).toBe('rev-c0ed1c15a5515a7208749764');
    }
    expect(postSyncCount).toBe(0);
    expect(useStudioStore.getState().lastTerminalJob).toBeNull();

    // Subcase B: Exact 27 Nov Firefox race — auto-sync response still buffered past waitMs while server already
    // committed `rev-c0ed1c15a5515a7208749764` (`409` on `EXPECT_SCENE_ABSENT` with identical server bytes)!
    useStudioStore.setState({
      sceneRevision: 'rev-local-bf8e7c85',
      lastKnownServerRevision: 'EXPECT_SCENE_ABSENT',
      userHasEditedOrOpenedScene: true,
      sessionSyncState: 'SYNCING',
    });

    vi.spyOn(globalThis, 'fetch').mockImplementation(async (input) => {
      const url = typeof input === 'string' ? input : (input as Request).url;
      if (url.endsWith('/sync')) {
        return new Response(
          JSON.stringify({ detail: { current_scene_revision: 'rev-c0ed1c15a5515a7208749764' } }),
          { status: 409 }
        );
      }
      if (url.endsWith('/state')) {
        return new Response(
          JSON.stringify({
            exists: true,
            scene_revision: 'rev-c0ed1c15a5515a7208749764',
            stamped_mpd_text: stampedAirplane,
          }),
          { status: 200 }
        );
      }
      return new Response('{}', { status: 200 });
    });

    const res409Same = await resolveSubmissionSceneRevision({ waitMs: 10, handshakeTimeoutMs: 500 });
    expect(res409Same.ok).toBe(true);
    if (res409Same.ok) {
      expect(res409Same.baseSceneRevision).toBe('rev-c0ed1c15a5515a7208749764');
    }
    expect(useStudioStore.getState().sessionSyncState).toBe('SYNCED');
    expect(useStudioStore.getState().lastTerminalJob).toBeNull();
  });

  it('advances CAS when server holds own aborted starter write, yet blocks genuine external competing writer', async () => {
    // Record that THIS tab dispatched the starter scene before opening the airplane
    recordDispatchedTabSyncSha('studio-tab-r2-test', INITIAL_STARTER_MPD);
    const airplaneMpd = buildAirplaneMpd(87, 4);
    useStudioStore.getState().openModelDocument(airplaneMpd, 'airplane_tabletop_87.mpd');

    let currentServerMpd = INITIAL_STARTER_MPD;
    let currentServerRev = 'rev-starter-committed';

    vi.spyOn(globalThis, 'fetch').mockImplementation(async (input, init) => {
      const url = typeof input === 'string' ? input : (input as Request).url;
      if (url.endsWith('/sync')) {
        const body = JSON.parse(String(init?.body || '{}'));
        if (body.expected_base_revision !== currentServerRev) {
          return new Response(
            JSON.stringify({ detail: { current_scene_revision: currentServerRev } }),
            { status: 409 }
          );
        }
        currentServerMpd = body.mpd_text;
        currentServerRev = 'rev-airplane-committed';
        return new Response(JSON.stringify({ scene_revision: currentServerRev }), { status: 200 });
      }
      if (url.endsWith('/state')) {
        return new Response(
          JSON.stringify({
            exists: true,
            scene_revision: currentServerRev,
            stamped_mpd_text: currentServerMpd,
          }),
          { status: 200 }
        );
      }
      return new Response('{}', { status: 200 });
    });

    const resOwnSuperseded = await resolveSubmissionSceneRevision({ waitMs: 10, handshakeTimeoutMs: 500 });
    expect(resOwnSuperseded.ok).toBe(true);
    if (resOwnSuperseded.ok) {
      expect(resOwnSuperseded.baseSceneRevision).toBe('rev-airplane-committed');
    }

    // Now simulate a genuine external writer overwriting the server with foreign MPD bytes
    currentServerMpd = '0 FILE foreign_writer.ldr\n1 1 0 -24 0 1 0 0 0 1 0 0 0 1 3001.dat\n0 NOFILE\n';
    currentServerRev = 'rev-foreign-writer-99';
    useStudioStore.setState({
      sceneRevision: 'rev-local-edit-2',
      lastKnownServerRevision: 'rev-airplane-committed',
      userHasEditedOrOpenedScene: true,
    });

    const resForeign = await resolveSubmissionSceneRevision({ waitMs: 10, handshakeTimeoutMs: 500 });
    expect(resForeign.ok).toBe(false);
    if (!resForeign.ok) {
      expect(resForeign.conflict).toBe(true);
    }
    expect(useStudioStore.getState().lastTerminalJob?.terminalStatus).toBe('STALE_REVISION_CONFLICT');
  });

  it('reconcileScene replaces overlapping instance IDs when mold, color, or pose changes across documents (UAT-007 / UAT-003)', async () => {
    const loaderStub = {
      loadPartGeometry: vi.fn(async (partId: string) => {
        const grp = new THREE.Group();
        const mesh = new THREE.Mesh(new THREE.BoxGeometry(20, 24, 20));
        mesh.userData.loadedMold = partId.toLowerCase();
        grp.add(mesh);
        return { group: grp, materials: new Map() };
      }),
      createColoredPartInstance: vi.fn((gd: any, colorCode: number) => {
        const cloned = gd.group.clone(true);
        cloned.userData.appliedColor = colorCode;
        return cloned;
      }),
      clearCache: vi.fn(),
    };

    const sm = createHeadlessSceneManager(loaderStub);

    // Document 1: 6-brick chiral probe (`inst_00000`..`inst_00005`, red color 4 `3001.dat` at X=-80)
    const chiralModel: LDrawModel = {
      name: 'chiral_probe.mpd',
      pieces: Array.from({ length: 6 }, (_, i) => ({
        id: `inst_${String(i).padStart(5, '0')}`,
        partId: '3001.dat',
        colorCode: i < 2 ? 4 : 71,
        position: new THREE.Vector3(-80, -24 * (i + 1), 0),
        rotationMatrix: [1, 0, 0, 0, 1, 0, 0, 0, 1] as [
          number, number, number, number, number, number, number, number, number,
        ],
      })),
    };
    const st1 = await reconcileScene(sm, chiralModel, { sceneRevision: 'rev-chiral' });
    expect(st1.loadedPieces).toBe(6);

    // Document 2: 12-brick airplane (`inst_00000`..`inst_00011`, white color 15 `3006.dat` at X=+120)
    const airplaneModel: LDrawModel = {
      name: 'airplane.mpd',
      pieces: Array.from({ length: 12 }, (_, i) => ({
        id: `inst_${String(i).padStart(5, '0')}`,
        partId: '3006.dat',
        colorCode: 15,
        position: new THREE.Vector3(120, -24, i * 20),
        rotationMatrix: [1, 0, 0, 0, 1, 0, 0, 0, 1] as [
          number, number, number, number, number, number, number, number, number,
        ],
      })),
    };
    const st2 = await reconcileScene(sm, airplaneModel, { sceneRevision: 'rev-airplane' });
    expect(st2.loadedPieces).toBe(12);
    expect(st2.reusedDrawableInstances).toBe(0);
    expect(st2.newlyDrawableInstances).toBe(12);

    // Every single piece in SceneManager MUST now be `3006.dat` in color 15 at X=+120 (zero leftover red `3001.dat`!)
    for (let i = 0; i < 12; i++) {
      const pid = `inst_${String(i).padStart(5, '0')}`;
      const pObj = sm.getPieces().get(pid)!;
      expect(pObj.userData.partId).toBe('3006.dat');
      expect(pObj.userData.colorCode).toBe(15);
      expect(pObj.position.x).toBeCloseTo(120, 3);
      const childGrp = pObj.children[0];
      expect(childGrp.userData.appliedColor).toBe(15);
    }
  });

  it('in-place server revision promotion (rev-local-* -> rev-*) never discards an in-flight build result or drag move for the same MPD', () => {
    const airplaneMpd = buildAirplaneMpd(12, 15);
    useStudioStore.getState().openModelDocument(airplaneMpd, 'twin_turret_keep.mpd');
    const subCtx = captureJobSubmissionContext(useStudioStore.getState());
    expect(subCtx.submittedRevision.startsWith('rev-local-')).toBe(true);

    // Background StudioApp auto-sync promotes `sceneRevision` in-place from `rev-local-*` to `rev-server-same`
    // while `mpdText` and `documentEpoch` remain 100% unchanged
    const epochBefore = useStudioStore.getState().documentEpoch;
    useStudioStore.getState().syncServerSceneRevision('rev-server-same', 'rev-server-same');
    expect(useStudioStore.getState().sceneRevision).toBe('rev-server-same');
    expect(useStudioStore.getState().documentEpoch).toBe(epochBefore);
    expect(useStudioStore.getState().mpdText).toBe(subCtx.submittedMpdText);

    // Applying a certified build result captured before the in-place promotion MUST still succeed!
    const cottageMpd = '0 FILE gable_cottage.ldr\n1 15 0 -24 0 1 0 0 0 1 0 0 0 1 3001.dat\n0 NOFILE\n';
    const applied = useStudioStore.getState().applyCertifiedJobResult(
      {
        terminal_status: 'SUCCEEDED',
        mpd_text: cottageMpd,
        new_scene_revision: 'rev-cottage-built',
        constraint_context_sha256: 'a'.repeat(64),
        inventory_ledger: {
          mode: 'OPEN_CATALOG',
          supplied: {},
          usable_under_policy: {},
          reserved: {},
          used: { '3001:15': 1 },
          remaining: {},
        },
      },
      subCtx
    );
    expect(applied).toBe(true);
    expect(useStudioStore.getState().sceneRevision).toBe('rev-cottage-built');
  });
});
