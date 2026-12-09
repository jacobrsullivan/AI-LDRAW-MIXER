import { studioFetch } from './studioClient';
import { computeStampedMpdSha256, sha256HexSync } from '../state/documentEnvelope';
import {
  JobSubmissionContext,
  captureJobSubmissionContext,
  useStudioStore,
} from '../state/useStudioStore';

let activeStarterSyncAbortCtrl: AbortController | null = null;

interface ActiveTabAutoSyncEntry {
  sceneId: string;
  mpdText: string;
  promise: Promise<void>;
}

let activeTabAutoSync: ActiveTabAutoSyncEntry | null = null;
const unconfirmedTabSyncShasBySceneId = new Map<string, Set<string>>();

export function registerStarterSyncAbortController(ctrl: AbortController | null): void {
  activeStarterSyncAbortCtrl = ctrl;
}

export function abortActiveStarterSync(): void {
  if (activeStarterSyncAbortCtrl) {
    try {
      activeStarterSyncAbortCtrl.abort();
    } catch {}
    activeStarterSyncAbortCtrl = null;
  }
}

export function registerActiveTabAutoSync(
  sceneId: string,
  mpdText: string,
  promise: Promise<void>
): void {
  activeTabAutoSync = { sceneId, mpdText, promise };
}

export function clearActiveTabAutoSync(promise: Promise<void>): void {
  if (activeTabAutoSync && activeTabAutoSync.promise === promise) {
    activeTabAutoSync = null;
  }
}

export function recordDispatchedTabSyncSha(sceneId: string, mpdText: string): string {
  const sha = computeStampedMpdSha256(mpdText);
  let bucket = unconfirmedTabSyncShasBySceneId.get(sceneId);
  if (!bucket) {
    bucket = new Set<string>();
    unconfirmedTabSyncShasBySceneId.set(sceneId, bucket);
  }
  bucket.add(sha);
  return sha;
}

export function hasUnconfirmedTabSyncSha(sceneId: string, stampedSha: string): boolean {
  if (!stampedSha) return false;
  return Boolean(unconfirmedTabSyncShasBySceneId.get(sceneId)?.has(stampedSha));
}

export function confirmTabSyncSucceeded(sceneId: string): void {
  unconfirmedTabSyncShasBySceneId.delete(sceneId);
}

export function resetTabSyncTrackingForTests(): void {
  activeStarterSyncAbortCtrl = null;
  activeTabAutoSync = null;
  unconfirmedTabSyncShasBySceneId.clear();
}

export type ResolvedSubmissionRevision =
  | {
      ok: true;
      baseSceneRevision: string;
      submissionCtx: JobSubmissionContext;
    }
  | {
      ok: false;
      error: string;
      conflict?: boolean;
    };

function recordCompetingRevisionConflict(expectedRev: string, actualServerRev: string): ResolvedSubmissionRevision {
  const msg = `Competing scene revision detected on server (${actualServerRev} vs tab ${expectedRev}). Kept your local workspace untouched — reconcile or rebuild from current scene.`;
  const st = useStudioStore.getState();
  st.setSessionSyncState('CONFLICT');
  st.setStaleResultNotice(msg);
  st.setLastTerminalJob({
    jobId: 'session-conflict',
    terminalStatus: 'STALE_REVISION_CONFLICT',
    stoppingReason: msg,
    budgetExhaustionKind: null,
    requestedDims: null,
    achievedDims: null,
    detachedArtifactAvailable: false,
    datAlignmentStatus: 'UNCHECKED',
    physicalValidationStatus: 'UNKNOWN',
    landmarkNotes: [],
    quarantinedMoldsSkipped: [],
    providerSelectionDiagnostics: {},
    vlmEvaluated: false,
  });
  return { ok: false, error: msg, conflict: true };
}

async function reseedConfirmedAbsentSceneOnServer(
  handshakeTimeoutMs: number
): Promise<ResolvedSubmissionRevision> {
  const cur = useStudioStore.getState();
  recordDispatchedTabSyncSha(cur.sceneId, cur.mpdText);
  const ctrl = new AbortController();
  const timer = setTimeout(() => ctrl.abort(), handshakeTimeoutMs);
  try {
    const resp = await studioFetch(`/api/session/${encodeURIComponent(cur.sceneId)}/sync`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      signal: ctrl.signal,
      body: JSON.stringify({
        mpd_text: cur.mpdText,
        foundation_policy: cur.foundationPolicy,
        expected_base_revision: 'EXPECT_SCENE_ABSENT',
      }),
    });
    if (resp.status === 409) {
      return await reconcileConflictViaServerState(cur.sceneId, cur.lastKnownServerRevision, handshakeTimeoutMs);
    }
    if (!resp.ok) {
      const msg = "Couldn't reach Studio session — Retry build";
      useStudioStore.getState().setSessionSyncErrorMsg(msg);
      return { ok: false, error: msg };
    }
    const syncData = await resp.json();
    if (typeof syncData.scene_revision === 'string' && syncData.scene_revision) {
      const authRev =
        typeof syncData.authoritative_scene_revision === 'string' && syncData.authoritative_scene_revision
          ? syncData.authoritative_scene_revision
          : syncData.scene_revision;
      useStudioStore.getState().syncServerSceneRevision(syncData.scene_revision, authRev);
      confirmTabSyncSucceeded(cur.sceneId);
    }
    const postReseed = useStudioStore.getState();
    return {
      ok: true,
      baseSceneRevision: postReseed.lastKnownServerRevision,
      submissionCtx: captureJobSubmissionContext(postReseed),
    };
  } catch {
    const msg = "Couldn't reach Studio session — Retry build";
    useStudioStore.getState().setSessionSyncErrorMsg(msg);
    return { ok: false, error: msg };
  } finally {
    clearTimeout(timer);
  }
}

async function reconcileConflictViaServerState(
  sceneId: string,
  expectedRev: string,
  handshakeTimeoutMs: number
): Promise<ResolvedSubmissionRevision> {
  const ctrl = new AbortController();
  const timer = setTimeout(() => ctrl.abort(), handshakeTimeoutMs);
  try {
    const stateResp = await studioFetch(`/api/session/${encodeURIComponent(sceneId)}/state`, {
      signal: ctrl.signal,
    });
    if (!stateResp.ok) {
      const msg = "Couldn't reach Studio session — Retry build";
      useStudioStore.getState().setSessionSyncErrorMsg(msg);
      return { ok: false, error: msg };
    }
    const stJson = await stateResp.json();
    if (stJson.exists === false) {
      return await reseedConfirmedAbsentSceneOnServer(handshakeTimeoutMs);
    }

    const serverRev = typeof stJson.scene_revision === 'string' ? stJson.scene_revision : '';
    const serverStampedText = typeof stJson.stamped_mpd_text === 'string' ? stJson.stamped_mpd_text : '';
    const serverStampedSha = serverStampedText ? sha256HexSync(serverStampedText.trim()) : '';
    const now = useStudioStore.getState();
    const localStampedSha = computeStampedMpdSha256(now.mpdText);

    // 1. Same-tab concurrent auto-sync already committed this exact MPD (`UAT-001` & `UAT-009` 27 Nov follow-ups)
    if (serverRev && serverStampedSha && serverStampedSha === localStampedSha) {
      now.syncServerSceneRevision(serverRev, serverRev);
      confirmTabSyncSucceeded(sceneId);
      const syncedNow = useStudioStore.getState();
      return {
        ok: true,
        baseSceneRevision: serverRev,
        submissionCtx: captureJobSubmissionContext(syncedNow),
      };
    }

    // 2. Server holds an earlier unconfirmed/aborted write from THIS tab (e.g. starter scene or rapid prior Open)
    if (serverRev && serverStampedSha && hasUnconfirmedTabSyncSha(sceneId, serverStampedSha)) {
      now.syncServerSceneRevision(serverRev, serverRev);
      recordDispatchedTabSyncSha(sceneId, now.mpdText);
      const retryResp = await studioFetch(`/api/session/${encodeURIComponent(sceneId)}/sync`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        signal: ctrl.signal,
        body: JSON.stringify({
          mpd_text: now.mpdText,
          foundation_policy: now.foundationPolicy,
          expected_base_revision: serverRev,
        }),
      });
      if (retryResp.ok) {
        const retryData = await retryResp.json();
        const nextRev =
          typeof retryData.scene_revision === 'string' && retryData.scene_revision
            ? retryData.scene_revision
            : serverRev;
        const authRev =
          typeof retryData.authoritative_scene_revision === 'string' && retryData.authoritative_scene_revision
            ? retryData.authoritative_scene_revision
            : nextRev;
        useStudioStore.getState().syncServerSceneRevision(nextRev, authRev);
        confirmTabSyncSucceeded(sceneId);
        const postRetry = useStudioStore.getState();
        return {
          ok: true,
          baseSceneRevision: postRetry.lastKnownServerRevision,
          submissionCtx: captureJobSubmissionContext(postRetry),
        };
      }
      if (retryResp.status === 409) {
        // Check once if StudioApp's parallel retry simultaneously landed our exact current MPD
        const recheckResp = await studioFetch(`/api/session/${encodeURIComponent(sceneId)}/state`, {
          signal: ctrl.signal,
        });
        if (recheckResp.ok) {
          const recheckJson = await recheckResp.json();
          const recheckRev = typeof recheckJson.scene_revision === 'string' ? recheckJson.scene_revision : '';
          const recheckSha =
            typeof recheckJson.stamped_mpd_text === 'string'
              ? sha256HexSync(recheckJson.stamped_mpd_text.trim())
              : '';
          if (recheckRev && recheckSha === computeStampedMpdSha256(useStudioStore.getState().mpdText)) {
            useStudioStore.getState().syncServerSceneRevision(recheckRev, recheckRev);
            confirmTabSyncSucceeded(sceneId);
            const postRecheck = useStudioStore.getState();
            return {
              ok: true,
              baseSceneRevision: recheckRev,
              submissionCtx: captureJobSubmissionContext(postRecheck),
            };
          }
          return recordCompetingRevisionConflict(serverRev, recheckRev || 'competing-revision');
        }
      }
      const msg = "Couldn't reach Studio session — Retry build";
      useStudioStore.getState().setSessionSyncErrorMsg(msg);
      return { ok: false, error: msg };
    }

    // 3. Genuine competing external writer -> preserve BOTH local workspace and server revision!
    return recordCompetingRevisionConflict(expectedRev, serverRev || 'competing-revision');
  } catch {
    const msg = "Couldn't reach Studio session — Retry build";
    useStudioStore.getState().setSessionSyncErrorMsg(msg);
    return { ok: false, error: msg };
  } finally {
    clearTimeout(timer);
  }
}

async function verifyOrReseedAlreadySyncedTab(
  handshakeTimeoutMs: number
): Promise<ResolvedSubmissionRevision> {
  const cur = useStudioStore.getState();
  if (cur.lastKnownServerRevision === 'EXPECT_SCENE_ABSENT') {
    return {
      ok: true,
      baseSceneRevision: 'EXPECT_SCENE_ABSENT',
      submissionCtx: captureJobSubmissionContext(cur),
    };
  }
  const ctrl = new AbortController();
  const timer = setTimeout(() => ctrl.abort(), handshakeTimeoutMs);
  try {
    const stateResp = await studioFetch(`/api/session/${encodeURIComponent(cur.sceneId)}/state`, {
      signal: ctrl.signal,
    });
    if (!stateResp.ok) {
      const msg = "Couldn't reach Studio session — Retry build";
      useStudioStore.getState().setSessionSyncErrorMsg(msg);
      return { ok: false, error: msg };
    }
    const stJson = await stateResp.json();
    if (stJson.exists === true && stJson.scene_revision === cur.lastKnownServerRevision) {
      useStudioStore.getState().setSessionSyncState('SYNCED');
      const now = useStudioStore.getState();
      return {
        ok: true,
        baseSceneRevision: now.lastKnownServerRevision,
        submissionCtx: captureJobSubmissionContext(now),
      };
    }
    if (stJson.exists === false) {
      // Server restarted (in-memory SceneRevisionStore is empty): re-seed atomically via EXPECT_SCENE_ABSENT CAS!
      return await reseedConfirmedAbsentSceneOnServer(handshakeTimeoutMs);
    }
    if (
      stJson.exists === true &&
      typeof stJson.scene_revision === 'string' &&
      typeof stJson.stamped_mpd_text === 'string' &&
      sha256HexSync(stJson.stamped_mpd_text.trim()) === computeStampedMpdSha256(cur.mpdText)
    ) {
      useStudioStore.getState().syncServerSceneRevision(stJson.scene_revision, stJson.scene_revision);
      confirmTabSyncSucceeded(cur.sceneId);
      const now = useStudioStore.getState();
      return {
        ok: true,
        baseSceneRevision: now.lastKnownServerRevision,
        submissionCtx: captureJobSubmissionContext(now),
      };
    }
    // Genuine competing revision exists on server -> NEVER overwrite!
    return recordCompetingRevisionConflict(
      cur.lastKnownServerRevision,
      String(stJson.scene_revision ?? 'unknown')
    );
  } catch {
    const msg = "Couldn't reach Studio session — Retry build";
    useStudioStore.getState().setSessionSyncErrorMsg(msg);
    return { ok: false, error: msg };
  } finally {
    clearTimeout(timer);
  }
}

/**
 * Resolve an authoritative `base_scene_revision` before job submission (`Phase X2.2`, `Phase Y5.3`, & `27 Nov` sync coordination):
 *   1. Already-synchronized tab (`!sceneRevision.startsWith('rev-local-')`):
 *      - Probes `GET /api/session/{sceneId}/state` before submitting `/api/architect/jobs`.
 *      - If server restarted (`exists === false`), re-seeds the tab's scene via `EXPECT_SCENE_ABSENT` CAS
 *        and submits **exactly one** build job.
 *      - If a genuine competing revision exists (`exists === true && stamped_mpd_text !== local`),
 *        stops cleanly with `STALE_REVISION_CONFLICT` without overwriting.
 *   2. Untouched starter scene (`!userHasEditedOrOpenedScene`):
 *      - Waits up to `waitMs` (`1500 ms`), then aborts stalled starter sync & handshakes `/state`.
 *   3. User-edited or opened scene (`userHasEditedOrOpenedScene === true`):
 *      - Joins any in-flight `StudioApp` auto-sync for the same tab before issuing a duplicate `POST /sync`.
 *      - On `HTTP 409`, verifies server state: adopts the server revision when server bytes already match
 *        this tab's current MPD, advances CAS once when server bytes match an unconfirmed prior write from
 *        this tab, and stops with `STALE_REVISION_CONFLICT` on any genuine external writer.
 */
export async function resolveSubmissionSceneRevision(opts?: {
  waitMs?: number;
  handshakeTimeoutMs?: number;
}): Promise<ResolvedSubmissionRevision> {
  const waitMs = opts?.waitMs ?? 1500;
  const handshakeTimeoutMs = opts?.handshakeTimeoutMs ?? 2500;

  const initial = useStudioStore.getState();
  initial.setSessionSyncErrorMsg(null);
  initial.setStaleResultNotice(null);

  if (!initial.sceneRevision.startsWith('rev-local-')) {
    return await verifyOrReseedAlreadySyncedTab(handshakeTimeoutMs);
  }

  if (!initial.userHasEditedOrOpenedScene) {
    if (initial.starterSyncState === 'PENDING' && waitMs > 0) {
      const deadline = Date.now() + waitMs;
      while (Date.now() < deadline) {
        await new Promise((r) => setTimeout(r, 40));
        const polled = useStudioStore.getState();
        if (!polled.sceneRevision.startsWith('rev-local-')) {
          return {
            ok: true,
            baseSceneRevision: polled.lastKnownServerRevision,
            submissionCtx: captureJobSubmissionContext(polled),
          };
        }
        if (polled.userHasEditedOrOpenedScene || polled.starterSyncState === 'FAILED') {
          break;
        }
      }
    }

    const afterWait = useStudioStore.getState();
    if (!afterWait.sceneRevision.startsWith('rev-local-')) {
      return {
        ok: true,
        baseSceneRevision: afterWait.lastKnownServerRevision,
        submissionCtx: captureJobSubmissionContext(afterWait),
      };
    }

    if (!afterWait.userHasEditedOrOpenedScene) {
      abortActiveStarterSync();
      const hsCtrl = new AbortController();
      const timer = setTimeout(() => hsCtrl.abort(), handshakeTimeoutMs);
      try {
        const resp = await studioFetch(`/api/session/${encodeURIComponent(afterWait.sceneId)}/state`, {
          signal: hsCtrl.signal,
        });
        if (!resp.ok) {
          const msg = "Couldn't reach Studio session — Retry build";
          useStudioStore.getState().setStarterSyncState('FAILED');
          useStudioStore.getState().setSessionSyncErrorMsg(msg);
          return { ok: false, error: msg };
        }
        const stJson = await resp.json();
        const latest = useStudioStore.getState();
        if (latest.userHasEditedOrOpenedScene) {
          // User edited while handshake was in flight — fall through to user-edited branch below!
        } else if (stJson.exists && typeof stJson.scene_revision === 'string') {
          useStudioStore.getState().syncServerSceneRevision(stJson.scene_revision, stJson.scene_revision);
          const syncedNow = useStudioStore.getState();
          return {
            ok: true,
            baseSceneRevision: stJson.scene_revision,
            submissionCtx: captureJobSubmissionContext(syncedNow),
          };
        } else {
          useStudioStore.getState().setStarterSyncState('SYNCED');
          const confirmedAbsent = useStudioStore.getState();
          return {
            ok: true,
            baseSceneRevision: 'EXPECT_SCENE_ABSENT',
            submissionCtx: captureJobSubmissionContext(confirmedAbsent),
          };
        }
      } catch {
        const msg = "Couldn't reach Studio session — Retry build";
        useStudioStore.getState().setStarterSyncState('FAILED');
        useStudioStore.getState().setSessionSyncErrorMsg(msg);
        return { ok: false, error: msg };
      } finally {
        clearTimeout(timer);
      }
    }
  }

  // Genuine user edit / opened scene (`userHasEditedOrOpenedScene === true`):
  // Join any in-flight same-tab auto-sync first so Open -> Build does not race itself on `/sync`!
  const beforeSyncCheck = useStudioStore.getState();
  if (
    activeTabAutoSync &&
    activeTabAutoSync.sceneId === beforeSyncCheck.sceneId &&
    waitMs > 0
  ) {
    await Promise.race([
      activeTabAutoSync.promise,
      new Promise<void>((resolve) => setTimeout(resolve, Math.min(waitMs, handshakeTimeoutMs))),
    ]);
  }

  const editedState = useStudioStore.getState();
  if (!editedState.sceneRevision.startsWith('rev-local-')) {
    return await verifyOrReseedAlreadySyncedTab(handshakeTimeoutMs);
  }
  if (editedState.sessionSyncState === 'CONFLICT' && editedState.competingServerRevision) {
    return recordCompetingRevisionConflict(
      editedState.lastKnownServerRevision,
      editedState.competingServerRevision
    );
  }

  recordDispatchedTabSyncSha(editedState.sceneId, editedState.mpdText);
  const syncCtrl = new AbortController();
  const syncTimer = setTimeout(() => syncCtrl.abort(), handshakeTimeoutMs);
  try {
    const syncResp = await studioFetch(`/api/session/${encodeURIComponent(editedState.sceneId)}/sync`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      signal: syncCtrl.signal,
      body: JSON.stringify({
        mpd_text: editedState.mpdText,
        foundation_policy: editedState.foundationPolicy,
        expected_base_revision: editedState.lastKnownServerRevision,
      }),
    });
    if (syncResp.status === 409) {
      const errBody = await syncResp.json().catch(() => ({}));
      const curServerRev = String(errBody?.detail?.current_scene_revision ?? '');
      if (
        curServerRev === 'SCENE_NOT_FOUND' ||
        curServerRev === '__SCENE_ABSENT__' ||
        curServerRev === 'EXPECT_SCENE_ABSENT'
      ) {
        return await reseedConfirmedAbsentSceneOnServer(handshakeTimeoutMs);
      }
      return await reconcileConflictViaServerState(
        editedState.sceneId,
        editedState.lastKnownServerRevision,
        handshakeTimeoutMs
      );
    }
    if (!syncResp.ok) {
      const msg = "Couldn't reach Studio session — Retry build";
      useStudioStore.getState().setSessionSyncErrorMsg(msg);
      return { ok: false, error: msg };
    }
    const syncData = await syncResp.json();
    if (typeof syncData.scene_revision === 'string' && syncData.scene_revision) {
      const authRev =
        typeof syncData.authoritative_scene_revision === 'string' && syncData.authoritative_scene_revision
          ? syncData.authoritative_scene_revision
          : syncData.scene_revision;
      useStudioStore.getState().syncServerSceneRevision(syncData.scene_revision, authRev);
      confirmTabSyncSucceeded(editedState.sceneId);
    }
    const postSync = useStudioStore.getState();
    return {
      ok: true,
      baseSceneRevision: postSync.lastKnownServerRevision,
      submissionCtx: captureJobSubmissionContext(postSync),
    };
  } catch {
    const msg = "Couldn't reach Studio session — Retry build";
    useStudioStore.getState().setSessionSyncErrorMsg(msg);
    return { ok: false, error: msg };
  } finally {
    clearTimeout(syncTimer);
  }
}
