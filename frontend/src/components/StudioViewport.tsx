import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import * as THREE from 'three';
import { SceneManager } from '../core-viewer/three/SceneManager';
import {
  ConstructionFilmstripOptions,
  captureConstructionFilmstrip,
} from '../core-viewer/three/stepFilmstripCapture';
import { TransformControlsManager, TransformControlsEvents } from '../core-viewer/three/TransformControlsManager';
import {
  applyLDrawTransformToObject,
  getLDrawTransformFromObject,
} from '../core-viewer/three/LDrawTransforms';
import { reconcileScene } from '../core-viewer/three/reconcileScene';
import {
  ViewportEpochDiagnostics,
  ViewportEpochTracker,
  createInitialViewportDiagnostics,
} from '../core-viewer/three/viewportLoadTracker';
import {
  Mat3,
  Vec3Tuple,
  ldrawPoseToTopoZUp,
  mat3Mul,
  mpdDocumentToViewerModel,
} from '../ldraw-mpd/mpdParser';
import { updateBrickInMPDText } from '../ldraw-mpd/mpdSerializer';
import { getColorEntry, loadLDConfigFromServer } from '../ldraw-mpd/ldconfigColors';
import { StudioOverlayManager } from '../overlays/StudioOverlays';
import { studioFetch } from '../api/studioClient';
import {
  ViewportDisplayMode,
  isStudioSessionAuthorized,
  useStudioStore,
} from '../state/useStudioStore';

const ROT_X_90_LDRAW: Mat3 = [
  1, 0, 0,
  0, 0, -1,
  0, 1, 0,
];

const ROT_Y_90_LDRAW: Mat3 = [
  0, 0, 1,
  0, 1, 0,
  -1, 0, 0,
];

const ROT_Z_90_LDRAW: Mat3 = [
  0, -1, 0,
  1, 0, 0,
  0, 0, 1,
];

function snapLDrawVec(v: Vec3Tuple): Vec3Tuple {
  return [
    Math.round(v[0] / 20) * 20,
    Math.round(v[1] / 8) * 8,
    Math.round(v[2] / 20) * 20,
  ];
}

interface StudioViewportProps {
  queryLiveSnap?: (
    partId: string,
    colorId: number,
    nearPosZUp: [number, number, number]
  ) => Promise<{ status: 'GREEN' | 'AMBER' | 'RED'; reason: string; ldrawLine?: string } | null>;
}

export const StudioViewport: React.FC<StudioViewportProps> = ({ queryLiveSnap }) => {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const sceneMgrRef = useRef<SceneManager | null>(null);
  const transformMgrRef = useRef<TransformControlsManager | null>(null);
  const overlayMgrRef = useRef<StudioOverlayManager | null>(null);
  const activeTrackerRef = useRef<ViewportEpochTracker | null>(null);
  const programmaticFitInProgressRef = useRef<boolean>(false);
  const preDragPoseRef = useRef<{ pieceId: string; pos: Vec3Tuple; rot: Mat3 } | null>(null);
  const lastSnapTsRef = useRef<number>(0);
  const lastAutoFittedNonceRef = useRef<number>(0);
  const lastManualFitNonceRef = useRef<number>(0);
  const lastRetryNonceRef = useRef<number>(0);
  const diagnosticCaptureInProgressRef = useRef<boolean>(false);
  const diagnosticHighlightRef = useRef<Record<string, string>>({});
  const [webglReady, setWebglReady] = useState<boolean>(true);

  const sceneId = useStudioStore((s) => s.sceneId);
  const sceneRevision = useStudioStore((s) => s.sceneRevision);
  const documentEpoch = useStudioStore((s) => s.documentEpoch);
  const lastDocumentEpochRef = useRef<number>(documentEpoch);
  const mpdText = useStudioStore((s) => s.mpdText);
  const documentFilename = useStudioStore((s) => s.documentFilename);
  const parsedDoc = useStudioStore((s) => s.parsedDoc);
  const cameraAutoFitNonce = useStudioStore((s) => s.cameraAutoFitNonce);
  const fitRequestNonce = useStudioStore((s) => s.fitRequestNonce);
  const requestCameraFit = useStudioStore((s) => s.requestCameraFit);
  const retryDisplayNonce = useStudioStore((s) => s.retryDisplayNonce);
  const retryViewportDisplay = useStudioStore((s) => s.retryViewportDisplay);
  const setViewportLoadReport = useStudioStore((s) => s.setViewportLoadReport);
  const setViewportDiagnostics = useStudioStore((s) => s.setViewportDiagnostics);
  const viewportDiagnostics = useStudioStore((s) => s.viewportDiagnostics);
  const displayMode = useStudioStore((s) => s.displayMode);
  const loadedBrickCount = useStudioStore((s) => s.loadedBrickCount);
  const expectedBrickCount = useStudioStore((s) => s.expectedBrickCount);
  const foundationPolicy = useStudioStore((s) => s.foundationPolicy);
  const selectedBrickIds = useStudioStore((s) => s.selectedBrickIds);
  const setSelectedBrickIds = useStudioStore((s) => s.setSelectedBrickIds);
  const currentBuildStep = useStudioStore((s) => s.currentBuildStep);
  const xrayCoreCutawayEnabled = useStudioStore((s) => s.xrayCoreCutawayEnabled);
  const stressHeatmapEnabled = useStudioStore((s) => s.stressHeatmapEnabled);
  const coreSkinExposureMap = useStudioStore((s) => s.coreSkinExposureMap);
  const utilizationByInstanceId = useStudioStore((s) => s.utilizationByInstanceId);
  const lockedInstanceIds = useStudioStore((s) => s.lockedInstanceIds);
  const pendingDiff = useStudioStore((s) => s.pendingDiff);
  const cameraRegistration = useStudioStore((s) => s.cameraRegistration);
  const cameraLockEnabled = useStudioStore((s) => s.cameraLockEnabled);
  const gizmoMode = useStudioStore((s) => s.gizmoMode);
  const setGizmoMode = useStudioStore((s) => s.setGizmoMode);
  const updateBrickTransformOrColor = useStudioStore((s) => s.updateBrickTransformOrColor);
  const setPortSnapFeedback = useStudioStore((s) => s.setPortSnapFeedback);
  const sceneCertState = useStudioStore((s) => s.sceneCertState);
  const portSnapStatus = useStudioStore((s) => s.portSnapStatus);
  const lastSnapDiagnostic = useStudioStore((s) => s.lastSnapDiagnostic);
  const undo = useStudioStore((s) => s.undo);
  const redo = useStudioStore((s) => s.redo);
  const undoCount = useStudioStore((s) => s.undoStack.length);
  const redoCount = useStudioStore((s) => s.redoStack.length);

  const activeBrickId = selectedBrickIds[0] ?? null;
  const activeLeaf = useMemo(
    () => parsedDoc.leaves.find((l) => l.brickInstanceId === activeBrickId) ?? null,
    [parsedDoc, activeBrickId]
  );

  const visibleModel = useMemo(
    () => mpdDocumentToViewerModel(parsedDoc, currentBuildStep),
    [parsedDoc, currentBuildStep]
  );

  const authBootChecked = useStudioStore((s) => s.authBootChecked);
  const authRequired = useStudioStore((s) => s.authRequired);
  const authenticated = useStudioStore((s) => s.authenticated);
  const isAuthorized = isStudioSessionAuthorized({ authBootChecked, authRequired, authenticated });
  const wasAuthorizedRef = useRef<boolean>(isAuthorized);

  const runProgrammaticFit = useCallback((sm: SceneManager): boolean => {
    programmaticFitInProgressRef.current = true;
    try {
      return sm.fitCameraToModelBounds();
    } finally {
      programmaticFitInProgressRef.current = false;
    }
  }, []);

  useEffect(() => {
    if (!isAuthorized) {
      wasAuthorizedRef.current = false;
      return;
    }
    void loadLDConfigFromServer('/api/parts/ldconfig');
  }, [isAuthorized]);

  const tryCommitInteractiveTransform = useCallback(
    async (
      pieceId: string,
      nextPosLDraw: Vec3Tuple,
      nextRotLDraw: Mat3,
      label: string
    ): Promise<boolean> => {
      const storeNow = useStudioStore.getState();
      if (storeNow.lockedInstanceIds.includes(pieceId)) {
        setPortSnapFeedback('RED', 'Brick is Hero-Locked');
        return false;
      }
      const trialMpd = updateBrickInMPDText(
        storeNow.mpdText,
        pieceId,
        { worldPosLDraw: nextPosLDraw, worldRotLDraw: nextRotLDraw },
        { scope: 'INSTANCE_ONLY', lockedInstanceIds: storeNow.lockedInstanceIds }
      );
      if (trialMpd === storeNow.mpdText) {
        setPortSnapFeedback('RED', 'Locked or unchanged pose');
        return false;
      }

      const baseMpdAtDrag = storeNow.mpdText;
      const baseEpochAtDrag = storeNow.documentEpoch;
      try {
        const resp = await studioFetch(`/api/session/${encodeURIComponent(storeNow.sceneId)}/validate-trial`, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            mpd_text: trialMpd,
            foundation_policy: storeNow.foundationPolicy,
          }),
        });
        if (!resp.ok) {
          setPortSnapFeedback('RED', `Trial validation error (${resp.status})`);
          return false;
        }
        const syncRes = await resp.json();
        const postTrialState = useStudioStore.getState();
        if (postTrialState.mpdText !== baseMpdAtDrag || postTrialState.documentEpoch !== baseEpochAtDrag) {
          setPortSnapFeedback('AMBER', 'Scene changed during drag — discarded stale move');
          return false;
        }
        if (
          syncRes.certification_state === 'INVALID_SCENE_GEOMETRY' ||
          Number(syncRes.collision_skips || 0) > 0
        ) {
          setPortSnapFeedback('RED', 'Collision blocked — reverted to legal pose');
          return false;
        }
        const committed = updateBrickTransformOrColor(
          pieceId,
          { worldPosLDraw: nextPosLDraw, worldRotLDraw: nextRotLDraw },
          label,
          'INSTANCE_ONLY'
        );
        if (committed) {
          setPortSnapFeedback(
            syncRes.is_stable ? 'GREEN' : 'AMBER',
            syncRes.is_stable ? 'Solver-verified legal move committed' : 'Placed (check equilibrium)'
          );
        }
        return committed;
      } catch {
        const committed = updateBrickTransformOrColor(
          pieceId,
          { worldPosLDraw: nextPosLDraw, worldRotLDraw: nextRotLDraw },
          label,
          'INSTANCE_ONLY'
        );
        if (committed) {
          useStudioStore.getState().setLiveMetrics({
            sceneCertState: 'UNCHECKED',
            utilizationByInstanceId: {},
            utilizationAvailable: false,
            portStatus: null,
            snapDiagnostic: 'Offline edit (pending physics sync)',
          });
        }
        return committed;
      }
    },
    [setPortSnapFeedback, updateBrickTransformOrColor]
  );

  // Initialize Three.js `SceneManager` + `TransformControlsManager` + user orbit ownership tracking (`Phase Y4.1`)
  useEffect(() => {
    const el = containerRef.current;
    if (!el) return;
    try {
      const forceNoWebgl = Boolean(
        typeof window !== 'undefined' &&
          (window as unknown as Record<string, unknown>).__MIXER_FORCE_NO_WEBGL__
      );
      const probeCanvas = document.createElement('canvas');
      const gl = forceNoWebgl
        ? null
        : probeCanvas.getContext('webgl2') || probeCanvas.getContext('webgl');
      if (!gl) {
        setWebglReady(false);
        return;
      }
      const sm = new SceneManager(el, {
        partLoaderOptions: {
          partsLibraryPath: '/ldraw/',
          smoothNormals: true,
        },
        backgroundColor: 0x0f172a,
        gridEnabled: true,
        axesEnabled: false,
      });
      const tm = new TransformControlsManager(sm.camera, sm.renderer, sm.scene, sm.getOrbitControls());
      sceneMgrRef.current = sm;
      transformMgrRef.current = tm;
      overlayMgrRef.current = new StudioOverlayManager(sm);
      setWebglReady(true);

      const raycaster = new THREE.Raycaster();
      const pointer = new THREE.Vector2();
      let pointerDownXY: [number, number] | null = null;
      let isPointerDown = false;

      const onOrbitStart = () => {
        if (!programmaticFitInProgressRef.current && !tm.dragging) {
          activeTrackerRef.current?.markCameraTouched();
        }
      };

      const onWheel = () => {
        if (!programmaticFitInProgressRef.current) {
          activeTrackerRef.current?.markCameraTouched();
        }
      };

      const onPointerDown = (ev: PointerEvent) => {
        isPointerDown = true;
        pointerDownXY = [ev.clientX, ev.clientY];
      };

      const onPointerMove = (ev: PointerEvent) => {
        if (!isPointerDown || !pointerDownXY || tm.dragging || programmaticFitInProgressRef.current) return;
        const dist = Math.hypot(ev.clientX - pointerDownXY[0], ev.clientY - pointerDownXY[1]);
        if (dist > 3) {
          activeTrackerRef.current?.markCameraTouched();
        }
      };

      const onPointerUp = (ev: PointerEvent) => {
        isPointerDown = false;
        if (!pointerDownXY || tm.dragging) return;
        const dist = Math.hypot(ev.clientX - pointerDownXY[0], ev.clientY - pointerDownXY[1]);
        pointerDownXY = null;
        if (dist > 5) return;

        const rect = sm.renderer.domElement.getBoundingClientRect();
        if (rect.width <= 0 || rect.height <= 0) return;
        pointer.x = ((ev.clientX - rect.left) / rect.width) * 2 - 1;
        pointer.y = -((ev.clientY - rect.top) / rect.height) * 2 + 1;
        raycaster.setFromCamera(pointer, sm.camera);
        const hits = raycaster.intersectObjects(sm.getSelectableObjects(), true);
        for (const hit of hits) {
          let cur: THREE.Object3D | null = hit.object;
          while (cur) {
            const pid = sm.getPieceIdForObject(cur);
            if (pid) {
              useStudioStore.getState().setSelectedBrickIds([pid]);
              return;
            }
            cur = cur.parent;
          }
        }
      };

      const orbitControls = sm.getOrbitControls();
      orbitControls.addEventListener('start', onOrbitStart);
      sm.renderer.domElement.addEventListener('wheel', onWheel, { passive: true });
      sm.renderer.domElement.addEventListener('pointerdown', onPointerDown);
      sm.renderer.domElement.addEventListener('pointermove', onPointerMove);
      sm.renderer.domElement.addEventListener('pointerup', onPointerUp);

      const onTransformStart = () => {
        const selId = useStudioStore.getState().selectedBrickIds[0];
        if (!selId) return;
        const pData = sm.getPieceById(selId);
        if (!pData) return;
        const tr = getLDrawTransformFromObject(pData.object);
        preDragPoseRef.current = {
          pieceId: selId,
          pos: [tr.position.x, tr.position.y, tr.position.z],
          rot: [...tr.rotationMatrix] as Mat3,
        };
      };

      const onTransformChange = () => {
        const now = performance.now();
        if (now - lastSnapTsRef.current < 40 || !queryLiveSnap) return;
        lastSnapTsRef.current = now;
        const selId = useStudioStore.getState().selectedBrickIds[0];
        if (!selId) return;
        const pData = sm.getPieceById(selId);
        if (!pData) return;
        const tr = getLDrawTransformFromObject(pData.object);
        const snappedPos = snapLDrawVec([tr.position.x, tr.position.y, tr.position.z]);
        const zup = ldrawPoseToTopoZUp(snappedPos, [...tr.rotationMatrix] as Mat3);
        const partClean = pData.piece.partId.replace(/\.dat$/i, '');
        void queryLiveSnap(partClean, pData.piece.colorCode, zup.pos);
      };

      const onTransformEnd = () => {
        const startSnap = preDragPoseRef.current;
        preDragPoseRef.current = null;
        if (!startSnap) return;
        const pData = sm.getPieceById(startSnap.pieceId);
        if (!pData) return;
        const tr = getLDrawTransformFromObject(pData.object);
        const snappedPos = snapLDrawVec([tr.position.x, tr.position.y, tr.position.z]);
        const nextRot = [...tr.rotationMatrix] as Mat3;
        void tryCommitInteractiveTransform(startSnap.pieceId, snappedPos, nextRot, 'Gizmo drag brick').then(
          (ok) => {
            if (!ok && sceneMgrRef.current) {
              const curObj = sceneMgrRef.current.getPieceById(startSnap.pieceId)?.object;
              if (curObj) {
                applyLDrawTransformToObject(
                  curObj,
                  new THREE.Vector3(startSnap.pos[0], startSnap.pos[1], startSnap.pos[2]),
                  startSnap.rot
                );
              }
            }
          }
        );
      };

      tm.addEventListener(TransformControlsEvents.TRANSFORM_STARTED, onTransformStart as THREE.EventListener<any, any, any>);
      tm.addEventListener(TransformControlsEvents.TRANSFORM_CHANGED, onTransformChange as THREE.EventListener<any, any, any>);
      tm.addEventListener(TransformControlsEvents.TRANSFORM_ENDED, onTransformEnd as THREE.EventListener<any, any, any>);

      return () => {
        orbitControls.removeEventListener('start', onOrbitStart);
        sm.renderer.domElement.removeEventListener('wheel', onWheel);
        sm.renderer.domElement.removeEventListener('pointerdown', onPointerDown);
        sm.renderer.domElement.removeEventListener('pointermove', onPointerMove);
        sm.renderer.domElement.removeEventListener('pointerup', onPointerUp);
        activeTrackerRef.current?.dispose();
        activeTrackerRef.current = null;
        tm.dispose();
        overlayMgrRef.current?.dispose();
        sm.dispose();
        transformMgrRef.current = null;
        overlayMgrRef.current = null;
        sceneMgrRef.current = null;
      };
    } catch {
      setWebglReady(false);
    }
  }, [queryLiveSnap, tryCommitInteractiveTransform]);

  // Sync gizmo mode (`translate` | `rotate`, never `scale`) and attach gizmo to selected unlocked brick (`F08`)
  useEffect(() => {
    const sm = sceneMgrRef.current;
    const tm = transformMgrRef.current;
    if (!sm || !tm || !webglReady) return;
    tm.setMode(gizmoMode);
    if (activeBrickId && !lockedInstanceIds.includes(activeBrickId)) {
      const pData = sm.getPieceById(activeBrickId);
      if (pData) {
        tm.attach(pData.object);
        return;
      }
    }
    tm.detach();
  }, [gizmoMode, activeBrickId, lockedInstanceIds, webglReady, visibleModel]);

  // Report Simplified preview state when WebGL is unavailable (`X4.3` & `Y4.1`)
  useEffect(() => {
    if (!webglReady) {
      const curRev = useStudioStore.getState().sceneRevision;
      const diag = createInitialViewportDiagnostics(curRev, visibleModel.pieces.length);
      diag.statusPhase = 'SIMPLIFIED_NO_WEBGL';
      diag.statusPillText = 'Simplified preview';
      setViewportLoadReport('SIMPLIFIED_NO_WEBGL', 0, visibleModel.pieces.length);
      setViewportDiagnostics(diag);
    }
  }, [webglReady, visibleModel.pieces.length, setViewportDiagnostics, setViewportLoadReport]);

  // Explicit user "Fit model" button handler — marks camera touched so late `.dat` completions never snap it away (`Y4.1`)
  useEffect(() => {
    const sm = sceneMgrRef.current;
    if (!sm || !webglReady) return;
    if (fitRequestNonce > 0 && fitRequestNonce !== lastManualFitNonceRef.current) {
      lastManualFitNonceRef.current = fitRequestNonce;
      activeTrackerRef.current?.markCameraTouched();
      runProgrammaticFit(sm);
      activeTrackerRef.current?.recordFitCompleted();
      if (typeof window !== 'undefined') {
        const s = useStudioStore.getState();
        (window as unknown as Record<string, unknown>).__MIXER_LAST_FITTED_TOTAL_NONCE__ =
          s.cameraAutoFitNonce + s.fitRequestNonce;
      }
    }
  }, [fitRequestNonce, runProgrammaticFit, webglReady]);

  // Reconcile visible `0 STEP` slice with per-instance streaming progress, `onAfterRender` pixel confirmation,
  // provisional framing, camera-ownership preservation, and epoch-scoped timer cancellation (`Phase Y4.1`)
  useEffect(() => {
    const sm = sceneMgrRef.current;
    if (!sm || !webglReady || !isAuthorized) return;
    let cancelled = false;
    let unregisterPostRender: (() => void) | null = null;
    let epochTracker: ViewportEpochTracker | null = null;

    if (!wasAuthorizedRef.current) {
      wasAuthorizedRef.current = true;
      sm.clearPartGeometryCache();
      sm.clearModel();
    }

    if (retryDisplayNonce !== lastRetryNonceRef.current) {
      lastRetryNonceRef.current = retryDisplayNonce;
      lastDocumentEpochRef.current = documentEpoch;
      transformMgrRef.current?.detach();
      sm.clearPartGeometryCache();
      sm.clearModel();
    } else if (documentEpoch !== lastDocumentEpochRef.current) {
      lastDocumentEpochRef.current = documentEpoch;
      transformMgrRef.current?.detach();
      sm.clearModel();
    }

    const targetRev = useStudioStore.getState().sceneRevision;
    const targetFitNonce = useStudioStore.getState().cameraAutoFitNonce;
    const autoFitRequestedForEpoch = lastAutoFittedNonceRef.current !== targetFitNonce;
    let provisionalFitReady = !autoFitRequestedForEpoch;

    const publishSnapshot = (snap: ViewportEpochDiagnostics) => {
      if (cancelled) return;
      if (typeof window !== 'undefined') {
        (window as unknown as Record<string, unknown>).__MIXER_VIEWPORT_DIAGNOSTICS__ = snap;
      }
      setViewportDiagnostics(snap);

      let nextMode: ViewportDisplayMode = 'WEBGL_OK';
      if (snap.inFlightInstances === 0) {
        if (snap.expectedInstances === 0) {
          nextMode = 'WEBGL_OK';
        } else if (snap.drawableInstances === 0) {
          nextMode = 'ZERO_DRAWABLE_PARTS';
        } else if (snap.drawableInstances < snap.expectedInstances) {
          nextMode = 'PARTIAL_GEOMETRY';
        }
      }
      setViewportLoadReport(nextMode, snap.drawableInstances, snap.expectedInstances);
    };

    const applyActiveOverlaysAndGizmo = () => {
      const sNow = useStudioStore.getState();
      overlayMgrRef.current?.applyOverlays({
        xrayCoreCutawayEnabled: sNow.xrayCoreCutawayEnabled,
        stressHeatmapEnabled: sNow.stressHeatmapEnabled,
        coreSkinExposureMap: sNow.coreSkinExposureMap,
        utilizationByInstanceId: sNow.utilizationByInstanceId,
        lockedInstanceIds: sNow.lockedInstanceIds,
        addedDiffIds: sNow.pendingDiff?.addedIds ?? [],
        diagnosticHighlightByInstanceId: diagnosticHighlightRef.current,
      });
      const selId = sNow.selectedBrickIds[0] ?? null;
      if (selId && !sNow.lockedInstanceIds.includes(selId)) {
        const pData = sm.getPieceById(selId);
        if (pData) transformMgrRef.current?.attach(pData.object);
      }
    };

    const maybeFrameAndRender = (tracker: ViewportEpochTracker, epoch: number) => {
      if (cancelled || !sm.isReconcileEpochCurrent(epoch)) return;
      const snap = tracker.getSnapshot();
      if (snap.expectedInstances === 0) {
        provisionalFitReady = true;
        sm.renderFrame();
        return;
      }
      if (snap.drawableInstances < 1) {
        if (snap.inFlightInstances === 0) {
          provisionalFitReady = true;
          sm.renderFrame();
        }
        return;
      }

      if (autoFitRequestedForEpoch && !tracker.cameraTouchedByUser && !diagnosticCaptureInProgressRef.current) {
        provisionalFitReady = true;
        const fitted = runProgrammaticFit(sm);
        if (fitted) {
          lastAutoFittedNonceRef.current = targetFitNonce;
          if (typeof window !== 'undefined') {
            (window as unknown as Record<string, unknown>).__MIXER_LAST_FITTED_TOTAL_NONCE__ =
              targetFitNonce + useStudioStore.getState().fitRequestNonce;
          }
          if (snap.inFlightInstances === 0) {
            tracker.recordFitCompleted();
          }
        } else {
          provisionalFitReady = false;
        }
      } else {
        provisionalFitReady = true;
        sm.renderFrame();
      }
    };

    reconcileScene(sm, visibleModel, {
      sceneRevision: targetRev,
      onEpochStarted: ({ epoch, sceneRevision: rev, expectedInstances, reusedDrawableInstances, inFlightEntries }) => {
        epochTracker = new ViewportEpochTracker({
          sceneRevision: rev,
          reconcileEpoch: epoch,
          expectedInstances,
          isEpochCurrent: () => !cancelled && sm.isReconcileEpochCurrent(epoch),
          onChange: publishSnapshot,
        });
        activeTrackerRef.current = epochTracker;

        unregisterPostRender = sm.registerEpochPostRenderHook(epoch, rev, () => {
          if (cancelled || !epochTracker || !sm.isReconcileEpochCurrent(epoch)) return;
          if (!provisionalFitReady) return;
          epochTracker.notifyFrameRendered();
        });

        epochTracker.beginInventoryPass(reusedDrawableInstances, inFlightEntries);
        if (reusedDrawableInstances >= 1 || expectedInstances === 0) {
          applyActiveOverlaysAndGizmo();
          maybeFrameAndRender(epochTracker, epoch);
        }
      },
      onInstanceSettled: ({ epoch, instanceKey, partId, superseded, isLoadedDatPiece }) => {
        if (cancelled || !epochTracker || !sm.isReconcileEpochCurrent(epoch)) return;
        epochTracker.recordInstanceSettled(instanceKey, partId, { superseded, isLoadedDatPiece });
        if (!superseded) {
          applyActiveOverlaysAndGizmo();
          maybeFrameAndRender(epochTracker, epoch);
        }
      },
    })
      .then((stats) => {
        if (cancelled || stats.superseded || !epochTracker) return;
        applyActiveOverlaysAndGizmo();
        maybeFrameAndRender(epochTracker, epochTracker.reconcileEpoch);
      })
      .catch(() => {
        if (!cancelled) {
          setViewportLoadReport(
            visibleModel.pieces.length > 0 ? 'ZERO_DRAWABLE_PARTS' : 'WEBGL_OK',
            0,
            visibleModel.pieces.length
          );
        }
      });

    return () => {
      cancelled = true;
      unregisterPostRender?.();
      epochTracker?.dispose();
      if (activeTrackerRef.current === epochTracker) {
        activeTrackerRef.current = null;
      }
    };
  }, [
    visibleModel,
    documentEpoch,
    cameraAutoFitNonce,
    retryDisplayNonce,
    webglReady,
    isAuthorized,
    runProgrammaticFit,
    setViewportDiagnostics,
    setViewportLoadReport,
  ]);

  // Promote server revision token in-place on the active epoch without restarting `.dat` reconciliation
  useEffect(() => {
    const sm = sceneMgrRef.current;
    sm?.updateActiveSceneRevision(sceneRevision);
    activeTrackerRef.current?.updateSceneRevision(sceneRevision);
  }, [sceneRevision]);

  // Re-apply visual overlays/gizmo cleanly on non-geometry state toggles without restarting `.dat` reconciliation
  useEffect(() => {
    const sm = sceneMgrRef.current;
    if (!sm || !webglReady) return;
    overlayMgrRef.current?.applyOverlays({
      xrayCoreCutawayEnabled,
      stressHeatmapEnabled,
      coreSkinExposureMap,
      utilizationByInstanceId,
      lockedInstanceIds,
      addedDiffIds: pendingDiff?.addedIds ?? [],
      diagnosticHighlightByInstanceId: diagnosticHighlightRef.current,
    });
    if (activeBrickId && !lockedInstanceIds.includes(activeBrickId)) {
      const pData = sm.getPieceById(activeBrickId);
      if (pData) transformMgrRef.current?.attach(pData.object);
    }
    sm.renderFrame();
  }, [
    webglReady,
    xrayCoreCutawayEnabled,
    stressHeatmapEnabled,
    coreSkinExposureMap,
    utilizationByInstanceId,
    lockedInstanceIds,
    pendingDiff,
    activeBrickId,
  ]);

  // Align camera to estimated view direction when `cameraLockEnabled` (`Extended-3`)
  useEffect(() => {
    const sm = sceneMgrRef.current;
    if (!sm || !webglReady) return;
    const controls = sm.getOrbitControls();
    if (cameraLockEnabled && cameraRegistration) {
      const [vx, vy, vz] = cameraRegistration.view_dir_ldu;
      const dist = 360;
      sm.camera.position.set(-vx * dist, -vz * dist + 60, -vy * dist);
      sm.camera.lookAt(0, 40, 0);
      controls.enableRotate = false;
    } else {
      controls.enableRotate = true;
    }
  }, [cameraLockEnabled, cameraRegistration, webglReady]);

  // Read-only active-document snapshot & live diagnostic clutch-highlight hooks for UAT (`Issue #18a`)
  useEffect(() => {
    if (typeof window === 'undefined') return;
    const win = window as unknown as Record<string, unknown>;
    const getActiveSnapshot = () => {
      const s = useStudioStore.getState();
      return {
        mpdText: s.mpdText,
        documentFilename: s.documentFilename,
        sceneRevision: s.sceneRevision,
        documentEpoch: s.documentEpoch,
        totalBuildSteps: s.parsedDoc.totalBuildSteps,
        currentBuildStep: s.currentBuildStep,
        leafCount: s.parsedDoc.leaves.length,
      };
    };
    const setDiagnosticHighlights = (highlightMap: Record<string, string> | null) => {
      diagnosticHighlightRef.current = highlightMap ? { ...highlightMap } : {};
      const sm = sceneMgrRef.current;
      const sNow = useStudioStore.getState();
      overlayMgrRef.current?.applyOverlays({
        xrayCoreCutawayEnabled: sNow.xrayCoreCutawayEnabled,
        stressHeatmapEnabled: sNow.stressHeatmapEnabled,
        coreSkinExposureMap: sNow.coreSkinExposureMap,
        utilizationByInstanceId: sNow.utilizationByInstanceId,
        lockedInstanceIds: sNow.lockedInstanceIds,
        addedDiffIds: sNow.pendingDiff?.addedIds ?? [],
        diagnosticHighlightByInstanceId: diagnosticHighlightRef.current,
      });
      sm?.renderFrame();
    };
    const captureDiagnostic6View = (opts?: { tileSizePx?: number; shadedSupersample?: 1 | 2 }) => {
      const sm = sceneMgrRef.current;
      if (!sm) return null;
      diagnosticCaptureInProgressRef.current = true;
      try {
        return sm.captureSixViewContactSheet(opts);
      } finally {
        diagnosticCaptureInProgressRef.current = false;
      }
    };
    const waitNextAnimationFrame = () =>
      new Promise<void>((resolve) => {
        if (typeof window !== 'undefined' && typeof window.requestAnimationFrame === 'function') {
          window.requestAnimationFrame(() => resolve());
        } else {
          setTimeout(resolve, 16);
        }
      });
    const stepAndAwaitSettled = async (targetStep: number) => {
      const s0 = useStudioStore.getState();
      const clampedStep = Math.max(0, Math.min(Math.max(0, s0.parsedDoc.totalBuildSteps - 1), Math.floor(targetStep)));
      const expectedLeaves = s0.parsedDoc.leaves.filter((lf) => lf.globalStepIndex <= clampedStep).length;
      if (s0.currentBuildStep !== clampedStep) {
        s0.setCurrentBuildStep(clampedStep);
      }
      const deadline = performance.now() + 15000;
      while (performance.now() < deadline) {
        await waitNextAnimationFrame();
        const st = useStudioStore.getState();
        if (
          st.currentBuildStep === clampedStep &&
          st.expectedBrickCount === expectedLeaves &&
          st.loadedBrickCount === expectedLeaves &&
          (expectedLeaves === 0 || st.viewportDiagnostics.statusPhase === 'LOADED_COMPLETE')
        ) {
          await waitNextAnimationFrame();
          return;
        }
      }
    };
    const captureConstructionFilmstripHook = async (opts?: ConstructionFilmstripOptions) => {
      const sm = sceneMgrRef.current;
      if (!sm) return null;
      diagnosticCaptureInProgressRef.current = true;
      try {
        return await captureConstructionFilmstrip(
          {
            sm,
            getLeavesAndSteps: () => {
              const st = useStudioStore.getState();
              return {
                leaves: st.parsedDoc.leaves,
                totalBuildSteps: st.parsedDoc.totalBuildSteps,
                currentBuildStep: st.currentBuildStep,
              };
            },
            stepAndAwaitSettled,
          },
          opts
        );
      } finally {
        diagnosticCaptureInProgressRef.current = false;
      }
    };
    win.__MIXER_GET_ACTIVE_DOCUMENT_SNAPSHOT__ = getActiveSnapshot;
    win.__MIXER_SET_DIAGNOSTIC_CLUTCH_HIGHLIGHTS__ = setDiagnosticHighlights;
    win.__MIXER_CAPTURE_DIAGNOSTIC_6VIEW__ = captureDiagnostic6View;
    win.__MIXER_CAPTURE_CONSTRUCTION_FILMSTRIP__ = captureConstructionFilmstripHook;
    return () => {
      if (win.__MIXER_GET_ACTIVE_DOCUMENT_SNAPSHOT__ === getActiveSnapshot) {
        delete win.__MIXER_GET_ACTIVE_DOCUMENT_SNAPSHOT__;
      }
      if (win.__MIXER_SET_DIAGNOSTIC_CLUTCH_HIGHLIGHTS__ === setDiagnosticHighlights) {
        delete win.__MIXER_SET_DIAGNOSTIC_CLUTCH_HIGHLIGHTS__;
      }
      if (win.__MIXER_CAPTURE_DIAGNOSTIC_6VIEW__ === captureDiagnostic6View) {
        delete win.__MIXER_CAPTURE_DIAGNOSTIC_6VIEW__;
      }
      if (win.__MIXER_CAPTURE_CONSTRUCTION_FILMSTRIP__ === captureConstructionFilmstripHook) {
        delete win.__MIXER_CAPTURE_CONSTRUCTION_FILMSTRIP__;
      }
    };
  }, []);

  // Global keyboard shortcuts: Cmd/Ctrl+Z (Undo) & Cmd/Ctrl+Shift+Z (Redo)
  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      const target = e.target as HTMLElement | null;
      if (target && (target.tagName === 'INPUT' || target.tagName === 'TEXTAREA' || target.tagName === 'SELECT')) {
        return;
      }
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === 'z') {
        e.preventDefault();
        if (e.shiftKey) {
          redo();
        } else {
          undo();
        }
      }
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [undo, redo]);

  const handleStepNudge = async (dx: number, dy: number, dz: number) => {
    if (!activeLeaf) return;
    const nextPos: Vec3Tuple = [
      activeLeaf.worldPosLDraw[0] + dx,
      activeLeaf.worldPosLDraw[1] + dy,
      activeLeaf.worldPosLDraw[2] + dz,
    ];
    await tryCommitInteractiveTransform(
      activeLeaf.brickInstanceId,
      nextPos,
      activeLeaf.worldRotLDraw,
      `Nudge ${activeLeaf.brickInstanceId} (${dx},${dy},${dz})`
    );
  };

  const handleRotateAxis90 = async (axisMat: Mat3, axisLabel: string) => {
    if (!activeLeaf) return;
    const nextRot = mat3Mul(activeLeaf.worldRotLDraw, axisMat);
    await tryCommitInteractiveTransform(
      activeLeaf.brickInstanceId,
      activeLeaf.worldPosLDraw,
      nextRot,
      `Rotate 90° ${axisLabel} ${activeLeaf.brickInstanceId}`
    );
  };

  const handleDownloadCurrentMpd = useCallback(() => {
    const raw = useStudioStore.getState().mpdText;
    const fname = useStudioStore.getState().documentFilename || 'model.mpd';
    const blob = new Blob([raw], { type: 'text/plain;charset=utf-8' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = fname;
    document.body.appendChild(a);
    a.click();
    document.body.removeChild(a);
    URL.revokeObjectURL(url);
  }, []);

  const handleSnapPreview = async () => {
    if (!activeLeaf || !queryLiveSnap) return;
    await queryLiveSnap(activeLeaf.partId, activeLeaf.resolvedColorId, activeLeaf.worldPosTopoZUp);
  };

  const visibleLeaves = useMemo(
    () => parsedDoc.leaves.filter((l) => l.globalStepIndex <= currentBuildStep),
    [parsedDoc, currentBuildStep]
  );

  const snapBadgeInfo = useMemo(() => {
    if (sceneCertState === 'INVALID_SCENE_GEOMETRY') {
      return { cls: 'snap-red', text: 'Scene Invalid: Collision / Unsupported Geometry' };
    }
    if (sceneCertState === 'EMPTY_SCENE') {
      return { cls: 'snap-amber', text: 'Scene Empty' };
    }
    if (portSnapStatus === 'RED') {
      return { cls: 'snap-red', text: `Snap Rejected: ${lastSnapDiagnostic || 'Collision'}` };
    }
    if (portSnapStatus === 'AMBER' || sceneCertState === 'UNSTABLE') {
      return { cls: 'snap-amber', text: `Unstable / Caution: ${lastSnapDiagnostic || 'Check Support'}` };
    }
    if (sceneCertState === 'CERTIFIED_STABLE') {
      return {
        cls: 'snap-green',
        text: lastSnapDiagnostic ? `Snap OK: ${lastSnapDiagnostic}` : 'Warm Physics: Equilibrium Stable',
      };
    }
    return { cls: 'snap-neutral', text: 'Physics: Checking...' };
  }, [sceneCertState, portSnapStatus, lastSnapDiagnostic]);

  void sceneId;
  void mpdText;
  void documentFilename;
  void foundationPolicy;

  return (
    <div
      className="studio-viewport-wrapper"
      data-testid="studio-3d-viewport"
      data-fit-nonce={cameraAutoFitNonce + fitRequestNonce}
    >
      {/* Top HUD Bar (`Phase Y4.2`: Status pill + active Fit model, Retry display, and Save MPD controls) */}
      {webglReady && (
      <div className="viewport-hud-top">
        <div className="hud-pill-group">
          <button
            type="button"
            className="hud-btn"
            onClick={() => requestCameraFit()}
            data-testid="btn-fit-model"
            title="Frame the entire brick model cleanly inside the viewport"
          >
            Fit model
          </button>
          <button
            type="button"
            className="hud-btn"
            onClick={() => retryViewportDisplay()}
            data-testid="btn-viewport-retry-display"
            title="Clear part cache and reload 3D brick meshes"
          >
            Retry display
          </button>
          <button
            type="button"
            className="hud-btn"
            onClick={handleDownloadCurrentMpd}
            data-testid="btn-viewport-save-mpd"
            title="Download current LDraw MPD document"
          >
            Save MPD
          </button>
          <button
            type="button"
            className={`hud-btn ${gizmoMode === 'translate' ? 'active' : ''}`}
            onClick={() => setGizmoMode('translate')}
            data-testid="btn-gizmo-translate"
            title="Rigid LDU Grid Translate (20 LDU XY / 8 LDU Vertical)"
          >
            Move (LDU)
          </button>
          <button
            type="button"
            className={`hud-btn ${gizmoMode === 'rotate' ? 'active' : ''}`}
            onClick={() => setGizmoMode('rotate')}
            data-testid="btn-gizmo-rotate"
            title="Rigid 90° Discrete Brick Rotation (Scale Stretch Disabled)"
          >
            Rotate (90°)
          </button>
          <button
            type="button"
            className="hud-btn"
            disabled={undoCount === 0}
            onClick={() => undo()}
            data-testid="btn-undo"
          >
            Undo ({undoCount})
          </button>
          <button
            type="button"
            className="hud-btn"
            disabled={redoCount === 0}
            onClick={() => redo()}
            data-testid="btn-redo"
          >
            Redo ({redoCount})
          </button>
        </div>

        <div className="hud-badges">
          <span
            className={`hud-badge ${
              viewportDiagnostics.statusPhase === 'FIRST_PIECES_VISIBLE' ||
              viewportDiagnostics.statusPhase === 'STALLED_PARTIAL' ||
              viewportDiagnostics.statusPhase === 'LOADED_PARTIAL'
                ? 'snap-amber'
                : viewportDiagnostics.statusPhase === 'ZERO_DRAWABLE'
                ? 'snap-red'
                : 'snap-neutral'
            }`}
            data-testid="viewport-load-status-pill"
          >
            {viewportDiagnostics.statusPillText}
          </span>
          <span className={`hud-badge ${snapBadgeInfo.cls}`} data-testid="badge-port-snap">
            {snapBadgeInfo.text}
          </span>
          <span className="hud-badge" data-testid="badge-visible-bricks">
            {displayMode === 'PARTIAL_GEOMETRY'
              ? `Loaded ${loadedBrickCount} of ${expectedBrickCount} pieces`
              : displayMode === 'ZERO_DRAWABLE_PARTS'
              ? `0 of ${expectedBrickCount} pieces loaded`
              : `Visible Bricks: ${visibleLeaves.length} / ${parsedDoc.leaves.length}`}
          </span>
          {xrayCoreCutawayEnabled && (
            <span className="hud-badge badge-xray" data-testid="badge-xray-active">
              X-Ray Core Cutaway (15% Skin)
            </span>
          )}
          {cameraLockEnabled && (
            <span className="hud-badge badge-camlock" data-testid="badge-camera-locked">
              Aligned to Estimated View
            </span>
          )}
        </div>
      </div>
      )}

      {/* Precision Rigid LDU & Port-Snap Inspector Bar (`F08`) */}
      {webglReady && (
      <div className="viewport-hud-bottom" data-testid="interactive-gizmo-bar">
        <select
          value={activeBrickId ?? ''}
          onChange={(e) => setSelectedBrickIds(e.target.value ? [e.target.value] : [])}
          className="hud-select"
          data-testid="select-active-brick"
        >
          <option value="">Select brick to move / snap...</option>
          {visibleLeaves.map((lf) => (
            <option key={lf.brickInstanceId} value={lf.brickInstanceId}>
              {lf.brickInstanceId} ({lf.partId} · X={lf.worldPosLDraw[0]}, Y={lf.worldPosLDraw[1]}, Z={lf.worldPosLDraw[2]})
            </option>
          ))}
        </select>

        {activeLeaf && (
          <div className="hud-pill-group">
            <button type="button" className="hud-btn" onClick={() => void handleStepNudge(20, 0, 0)} data-testid="btn-step-x-plus">
              +20 X
            </button>
            <button type="button" className="hud-btn" onClick={() => void handleStepNudge(-20, 0, 0)} data-testid="btn-step-x-minus">
              -20 X
            </button>
            <button type="button" className="hud-btn" onClick={() => void handleStepNudge(0, -24, 0)} data-testid="btn-step-y-up">
              +1 Course Up
            </button>
            <button type="button" className="hud-btn" onClick={() => void handleStepNudge(0, 0, 20)} data-testid="btn-step-z-plus">
              +20 Z
            </button>
            <button type="button" className="hud-btn" onClick={() => void handleRotateAxis90(ROT_X_90_LDRAW, 'X')} data-testid="btn-rotate-x-90">
              90° X
            </button>
            <button type="button" className="hud-btn" onClick={() => void handleRotateAxis90(ROT_Y_90_LDRAW, 'Y')} data-testid="btn-rotate-yaw-90">
              Yaw 90°
            </button>
            <button type="button" className="hud-btn" onClick={() => void handleRotateAxis90(ROT_Z_90_LDRAW, 'Z')} data-testid="btn-rotate-z-90">
              90° Z
            </button>
            <button type="button" className="hud-btn" onClick={() => void handleSnapPreview()} data-testid="btn-query-port-snap">
              Probe Snap
            </button>
          </div>
        )}
      </div>
      )}

      {/* Three.js WebGL Canvas Mount */}
      <div
        ref={containerRef}
        className="viewport-canvas-mount"
        style={{ display: webglReady ? 'block' : 'none' }}
      />

      {/* Explicit Simplified Preview Fallback if WebGL is Unavailable (`X4.3`) */}
      {!webglReady && (
        <div className="simplified-preview-container" data-testid="simplified-preview-banner">
          <div className="simplified-preview-bar">
            <strong>Simplified preview</strong>
            <span>3D WebGL is unavailable in this browser; showing 2D brick preview while keeping your full LDraw MPD intact.</span>
            <button
              type="button"
              className="hud-btn"
              onClick={handleDownloadCurrentMpd}
              data-testid="btn-simplified-download-mpd"
            >
              Download model
            </button>
          </div>
          <svg className="viewport-svg-fallback" viewBox="-260 -260 520 420" data-testid="viewport-svg-fallback">
            {visibleLeaves.map((lf) => {
              const [lx, ly, lz] = lf.worldPosLDraw;
              const isoX = (lx - lz) * 0.65;
              const isoY = ly * 0.75 + (lx + lz) * 0.28;
              const col = getColorEntry(lf.resolvedColorId);
              const role = coreSkinExposureMap[lf.brickInstanceId] ?? 'EXTERIOR_SKIN';
              const op = xrayCoreCutawayEnabled && role === 'EXTERIOR_SKIN' ? 0.18 : col.alpha / 255;
              const isSel = selectedBrickIds.includes(lf.brickInstanceId);
              return (
                <rect
                  key={lf.brickInstanceId}
                  x={isoX - 18}
                  y={isoY - 10}
                  width={36}
                  height={20}
                  rx={2}
                  fill={col.value}
                  fillOpacity={op}
                  stroke={isSel ? '#38bdf8' : lockedInstanceIds.includes(lf.brickInstanceId) ? '#f59e0b' : col.edge}
                  strokeWidth={isSel || lockedInstanceIds.includes(lf.brickInstanceId) ? 2.4 : 1}
                  style={{ cursor: 'pointer' }}
                  onClick={() => setSelectedBrickIds([lf.brickInstanceId])}
                />
              );
            })}
          </svg>
        </div>
      )}
    </div>
  );
};
