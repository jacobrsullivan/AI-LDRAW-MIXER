import React, { useCallback, useEffect, useRef, useState } from 'react';
import Editor from '@monaco-editor/react';
import {
  fetchStudioAuthStatus,
  loginStudioSession,
  openStudioWebSocket,
  studioFetch,
} from './api/studioClient';
import {
  clearActiveTabAutoSync,
  confirmTabSyncSucceeded,
  hasUnconfirmedTabSyncSha,
  recordDispatchedTabSyncSha,
  registerActiveTabAutoSync,
  registerStarterSyncAbortController,
} from './api/sessionSyncHelper';
import { DocumentBar } from './components/DocumentBar';
import { IntentInterpretationCard } from './components/IntentInterpretationCard';
import { SceneClockDiagnosticsCard } from './components/SceneClockDiagnosticsCard';
import { StudioStatusBanner } from './components/StudioStatusBanner';
import { StudioViewport } from './components/StudioViewport';
import {
  GenerativeArchitectPanel,
  JobRunnerControls,
  SuggestedPartAdditionDTO,
} from './panels/GenerativeArchitectPanel';
import { InventoryLedgerPanel } from './panels/InventoryLedgerPanel';
import { SubmodelTreePanel } from './panels/SubmodelTreePanel';
import {
  ScalePresetType,
  SceneCertState,
  isSceneCurrentlyVerified,
  isStudioSessionAuthorized,
  useStudioStore,
} from './state/useStudioStore';
import { computeStampedMpdSha256, sha256HexSync } from './state/documentEnvelope';
import { INITIAL_STARTER_MPD } from './state/verifiedDocumentSlice';

export const StudioApp: React.FC = () => {
  const sceneId = useStudioStore((s) => s.sceneId);
  const mpdText = useStudioStore((s) => s.mpdText);
  const parsedDoc = useStudioStore((s) => s.parsedDoc);
  const parseError = useStudioStore((s) => s.parseError);
  const foundationPolicy = useStudioStore((s) => s.foundationPolicy);
  const authBootChecked = useStudioStore((s) => s.authBootChecked);
  const authRequired = useStudioStore((s) => s.authRequired);
  const authenticated = useStudioStore((s) => s.authenticated);
  const isAuthorized = isStudioSessionAuthorized({ authBootChecked, authRequired, authenticated });
  const activeWorkspaceTab = useStudioStore((s) => s.activeWorkspaceTab);
  const isVerified = useStudioStore((s) => isSceneCurrentlyVerified(s));
  const intentInterpretation = useStudioStore((s) => s.intentInterpretation);
  const targetFidelity = useStudioStore((s) => s.targetFidelity);
  const historicalEvidenceStatus = useStudioStore((s) => s.historicalEvidenceStatus);
  const bundleVersion = useStudioStore((s) => s.bundleVersion);
  const loadMPDScene = useStudioStore((s) => s.loadMPDScene);
  const syncServerSceneRevision = useStudioStore((s) => s.syncServerSceneRevision);
  const setLiveMetrics = useStudioStore((s) => s.setLiveMetrics);
  const setPortSnapFeedback = useStudioStore((s) => s.setPortSnapFeedback);

  const [suggestedAdditions, setSuggestedAdditions] = useState<SuggestedPartAdditionDTO[]>([]);
  const [showMonacoPane, setShowMonacoPane] = useState<boolean>(false);
  const [authTokenInput, setAuthTokenInput] = useState<string>('');
  const [authErrorMsg, setAuthErrorMsg] = useState<string | null>(null);
  const [authSubmitting, setAuthSubmitting] = useState<boolean>(false);
  const wsRef = useRef<WebSocket | null>(null);
  const syncSeqRef = useRef<number>(0);
  const thisTabIssuedStarterSyncRef = useRef<boolean>(false);
  const inFlightStarterStampedShaRef = useRef<string>(computeStampedMpdSha256(INITIAL_STARTER_MPD));
  const jobControlsRef = useRef<JobRunnerControls | null>(null);

  const handleRegisterJobControls = useCallback((controls: JobRunnerControls) => {
    jobControlsRef.current = controls;
  }, []);

  // V3.2 (`N09`): Probe `/api/auth/status` on Studio startup
  useEffect(() => {
    void fetchStudioAuthStatus();
  }, []);

  const handleAuthSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!authTokenInput.trim()) {
      setAuthErrorMsg('Enter the server authentication token.');
      return;
    }
    setAuthSubmitting(true);
    setAuthErrorMsg(null);
    const res = await loginStudioSession(authTokenInput);
    setAuthSubmitting(false);
    if (!res.ok) {
      setAuthErrorMsg(res.error || 'Authentication failed.');
    } else {
      setAuthTokenInput('');
    }
  };

  // Open persistent per-tab WebSocket `/api/session/{sceneId}/live` once authenticated (`F08`, `N09`, `Z2.1`)
  useEffect(() => {
    if (!isAuthorized) return;
    let ws: WebSocket | null = null;
    try {
      ws = openStudioWebSocket(`/api/session/${encodeURIComponent(sceneId)}/live`);
      wsRef.current = ws;
      if (ws) {
        ws.onmessage = (ev) => {
          try {
            const msg = JSON.parse(ev.data);
            if (msg.op === 'constrain' && msg.result && Array.isArray(msg.result.candidates)) {
              const top = msg.result.candidates[0];
              if (top) {
                setPortSnapFeedback(top.status, `${top.reason} (${top.validation_mode})`);
              } else if (msg.result.base_scene_valid === false) {
                setPortSnapFeedback('RED', 'Base scene has invalid geometry');
              }
            }
          } catch {}
        };
      }
    } catch {
      wsRef.current = null;
    }
    return () => {
      wsRef.current = null;
      try {
        ws?.close();
      } catch {}
    };
  }, [sceneId, isAuthorized, setPortSnapFeedback]);

  const queryLiveSnap = useCallback(
    async (partId: string, colorId: number, nearPosZUp: [number, number, number]) => {
      const ws = wsRef.current;
      if (ws && ws.readyState === WebSocket.OPEN) {
        ws.send(
          JSON.stringify({
            op: 'constrain',
            params: {
              part_id: partId,
              color_id: colorId,
              near_pos_ldu: nearPosZUp,
              max_candidates: 4,
              foundation_policy: foundationPolicy,
            },
          })
        );
      }
      try {
        const resp = await studioFetch(`/api/session/${encodeURIComponent(sceneId)}/constrain`, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            part_id: partId,
            color_id: colorId,
            near_pos_ldu: nearPosZUp,
            max_candidates: 4,
            foundation_policy: foundationPolicy,
          }),
        });
        if (!resp.ok) return null;
        const data = await resp.json();
        const top = data.candidates?.[0];
        if (!top) {
          setPortSnapFeedback('RED', 'No compatible port nearby');
          return null;
        }
        setPortSnapFeedback(top.status, `${top.reason} (${top.validation_mode})`);
        return {
          status: top.status,
          reason: top.reason,
          ldrawLine: top.ldraw_type1_line,
        };
      } catch {
        return null;
      }
    },
    [sceneId, foundationPolicy, setPortSnapFeedback]
  );

  // Transactional warm physics sync (`W2.1`/`W2.2`, `A03`, `F01`, `N04`, `X2.2`, `Z1.2` / `App. A Z1.2`):
  //   - Verifies content SHA-256 on quota-truncated refresh envelopes before restoring identity/clean state
  //   - Retries `409` on `EXPECT_SCENE_ABSENT` ONLY when server bytes match this tab's own superseded starter write
  //     AND local `(mpdText, mutationSeq, documentFilename)` has not changed during `GET /state`
  //   - Preserves both local work and competing server revisions on genuine conflicts (`CONFLICT` + Save As)
  useEffect(() => {
    if (parseError || !isAuthorized) return;
    let cancelled = false;
    const abortCtrl = new AbortController();
    const snapAtDispatch = useStudioStore.getState();
    const isInitialStarterSync =
      !snapAtDispatch.userHasEditedOrOpenedScene &&
      snapAtDispatch.documentOrigin === 'starter' &&
      snapAtDispatch.mutationSeq === 0 &&
      !snapAtDispatch.pendingQuotaEnvelope;
    if (isInitialStarterSync) {
      thisTabIssuedStarterSyncRef.current = true;
      inFlightStarterStampedShaRef.current = computeStampedMpdSha256(mpdText);
      registerStarterSyncAbortController(abortCtrl);
    }
    syncSeqRef.current += 1;
    const mySeq = syncSeqRef.current;
    const syncedMpdSnapshot = mpdText;
    const capturedStampedSha = computeStampedMpdSha256(syncedMpdSnapshot);
    const capturedMutationSeq = snapAtDispatch.mutationSeq;
    const capturedDocFilename = snapAtDispatch.documentFilename;
    const initialExpectedRev = snapAtDispatch.lastKnownServerRevision;
    useStudioStore.getState().setSessionSyncState('SYNCING');
    const syncDelayTimer = setTimeout(() => {
      if (!cancelled && mySeq === syncSeqRef.current) {
        useStudioStore.getState().setSessionSyncState('DELAYED');
      }
    }, 1200);

    const syncTaskPromise = (async () => {
      try {
        // Quota-truncated refresh recovery (`App. A Z1.2`): verify server content SHA-256 BEFORE seeding or restoring name!
        const quotaEnv = useStudioStore.getState().pendingQuotaEnvelope;
        if (quotaEnv) {
          const stResp = await studioFetch(`/api/session/${encodeURIComponent(sceneId)}/state`, {
            signal: abortCtrl.signal,
          });
          if (cancelled || mySeq !== syncSeqRef.current) return;
          useStudioStore.getState().clearPendingQuotaEnvelope();
          if (stResp.ok) {
            const stJson = await stResp.json();
            if (stJson.exists && typeof stJson.stamped_mpd_text === 'string') {
              const serverSha = sha256HexSync(stJson.stamped_mpd_text.trim());
              if (serverSha === quotaEnv.contentSha256) {
                const okRestored = useStudioStore.getState().openModelDocument(
                  stJson.stamped_mpd_text,
                  quotaEnv.documentFilename,
                  {
                    documentOrigin: quotaEnv.documentOrigin,
                    lockedInstanceIds: quotaEnv.lockedInstanceIds,
                    verifiedSceneRevision: quotaEnv.verifiedSceneRevision ? stJson.scene_revision : null,
                    verifiedUiSettingsFingerprint: quotaEnv.verifiedUiSettingsFingerprint,
                    verifiedArtifactContextSha256: quotaEnv.verifiedArtifactContextSha256,
                    inventoryReport: quotaEnv.inventoryReport,
                  }
                );
                if (okRestored) {
                  useStudioStore.getState().syncServerSceneRevision(stJson.scene_revision);
                  confirmTabSyncSucceeded(sceneId);
                  if (quotaEnv.isDirty) {
                    useStudioStore.setState((s) => ({ mutationSeq: s.lastSavedMutationSeq + 1 }));
                  }
                }
                return;
              }
              // Server bytes do NOT match saved fingerprint -> surface incomplete recovery & keep recoverable bytes dirty/unverified!
              useStudioStore.getState().openModelDocument(
                stJson.stamped_mpd_text,
                `recovered-${quotaEnv.documentFilename}`,
                { documentOrigin: 'opened' }
              );
              useStudioStore.getState().syncServerSceneRevision(stJson.scene_revision);
              useStudioStore.setState((s) => ({
                mutationSeq: s.lastSavedMutationSeq + 1,
                staleResultNotice:
                  'Refresh recovery was incomplete (session storage quota was exceeded and server scene differs from your last edit). Review carefully before saving.',
              }));
              return;
            }
          }
          useStudioStore.setState({
            staleResultNotice:
              'Refresh recovery was incomplete (session storage quota was exceeded and prior server session was absent).',
          });
          return;
        }

        const postSync = async (expectedBaseRevision: string) => {
          recordDispatchedTabSyncSha(sceneId, syncedMpdSnapshot);
          return studioFetch(`/api/session/${encodeURIComponent(sceneId)}/sync`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            signal: abortCtrl.signal,
            body: JSON.stringify({
              mpd_text: syncedMpdSnapshot,
              foundation_policy: foundationPolicy,
              expected_base_revision: expectedBaseRevision,
            }),
          });
        };

        let syncResp = await postSync(initialExpectedRev);

        // Writer-identified `409` handling on `EXPECT_SCENE_ABSENT` (`UAT-003` & `App. A Z1.2`)
        if (
          syncResp.status === 409 &&
          initialExpectedRev === 'EXPECT_SCENE_ABSENT' &&
          !cancelled &&
          mySeq === syncSeqRef.current
        ) {
          const stateResp = await studioFetch(`/api/session/${encodeURIComponent(sceneId)}/state`, {
            signal: abortCtrl.signal,
          });
          if (stateResp.ok && !cancelled && mySeq === syncSeqRef.current) {
            const stateJson = await stateResp.json();
            const curNow = useStudioStore.getState();
            const localStillMatchesDispatch =
              curNow.mpdText === syncedMpdSnapshot &&
              curNow.mutationSeq === capturedMutationSeq &&
              curNow.documentFilename === capturedDocFilename;

            if (!localStillMatchesDispatch) {
              // Local document/edit changed while `GET /state` was pending — yield to the newer `syncSeq`!
              return;
            }

            if (stateJson.exists && typeof stateJson.scene_revision === 'string') {
              const serverStampedText =
                typeof stateJson.stamped_mpd_text === 'string' ? stateJson.stamped_mpd_text : '';
              const serverStampedSha = sha256HexSync(serverStampedText.trim());

              if (serverStampedSha === capturedStampedSha) {
                // Server already holds the exact scene bytes we are syncing!
                syncServerSceneRevision(stateJson.scene_revision);
                confirmTabSyncSucceeded(sceneId);
                return;
              }

              if (
                (thisTabIssuedStarterSyncRef.current &&
                  serverStampedSha === inFlightStarterStampedShaRef.current) ||
                hasUnconfirmedTabSyncSha(sceneId, serverStampedSha)
              ) {
                // Proven: server revision is THIS tab's own superseded unconfirmed write, and local state still matches!
                thisTabIssuedStarterSyncRef.current = false;
                syncServerSceneRevision(stateJson.scene_revision);
                syncResp = await postSync(stateJson.scene_revision);
              } else if (
                !curNow.userHasEditedOrOpenedScene &&
                curNow.documentOrigin === 'starter' &&
                curNow.mutationSeq === 0 &&
                serverStampedText
              ) {
                // Untouched starter tab attaching to an existing session with no local edits
                loadMPDScene(serverStampedText, {
                  label: 'Reconcile server scene',
                  sceneRevision: stateJson.scene_revision,
                  recordHistory: false,
                });
                return;
              } else {
                // Genuine competing external writer -> preserve BOTH local work and server revision!
                curNow.setCompetingSyncConflict(stateJson.scene_revision, serverStampedText || null);
                return;
              }
            }
          }
        }

        if (
          syncResp.status === 409 &&
          initialExpectedRev !== 'EXPECT_SCENE_ABSENT' &&
          !cancelled &&
          mySeq === syncSeqRef.current
        ) {
          const errBody = await syncResp.json().catch(() => ({}));
          const curServerRev = String(errBody?.detail?.current_scene_revision ?? '');
          if (
            (curServerRev === 'SCENE_NOT_FOUND' ||
              curServerRev === '__SCENE_ABSENT__' ||
              curServerRev === 'EXPECT_SCENE_ABSENT') &&
            !cancelled &&
            mySeq === syncSeqRef.current
          ) {
            syncResp = await postSync('EXPECT_SCENE_ABSENT');
          } else if (!cancelled && mySeq === syncSeqRef.current) {
            const stateResp = await studioFetch(`/api/session/${encodeURIComponent(sceneId)}/state`, {
              signal: abortCtrl.signal,
            });
            if (stateResp.ok && !cancelled && mySeq === syncSeqRef.current) {
              const stateJson = await stateResp.json();
              if (stateJson.exists && typeof stateJson.scene_revision === 'string') {
                const srvText = typeof stateJson.stamped_mpd_text === 'string' ? stateJson.stamped_mpd_text : '';
                const srvSha = srvText ? sha256HexSync(srvText.trim()) : '';
                if (srvSha && srvSha === capturedStampedSha) {
                  syncServerSceneRevision(stateJson.scene_revision);
                  confirmTabSyncSucceeded(sceneId);
                  return;
                }
                if (srvSha && hasUnconfirmedTabSyncSha(sceneId, srvSha)) {
                  syncServerSceneRevision(stateJson.scene_revision);
                  syncResp = await postSync(stateJson.scene_revision);
                } else {
                  useStudioStore
                    .getState()
                    .setCompetingSyncConflict(
                      stateJson.scene_revision,
                      srvText || null
                    );
                  return;
                }
              }
            }
          }
        }

        if (!syncResp.ok || cancelled || mySeq !== syncSeqRef.current) {
          if (!cancelled && mySeq === syncSeqRef.current) {
            useStudioStore
              .getState()
              .setSessionSyncState(syncResp.status === 409 ? 'CONFLICT' : 'UNREACHABLE');
          }
          if (!syncResp.ok && isInitialStarterSync && !cancelled) {
            useStudioStore.getState().setStarterSyncState('FAILED');
          }
          return;
        }
        const syncData = await syncResp.json();
        if (cancelled || mySeq !== syncSeqRef.current || useStudioStore.getState().mpdText !== syncedMpdSnapshot) {
          return;
        }
        if (syncData.scene_revision) {
          const authRev =
            typeof syncData.authoritative_scene_revision === 'string' && syncData.authoritative_scene_revision
              ? syncData.authoritative_scene_revision
              : syncData.scene_revision;
          syncServerSceneRevision(syncData.scene_revision, authRev);
          confirmTabSyncSucceeded(sceneId);
        }

        const cState = (syncData.certification_state as SceneCertState) || 'UNCHECKED';
        const isInvalid =
          cState === 'INVALID_SCENE_GEOMETRY' ||
          cState === 'EMPTY_SCENE' ||
          Number(syncData.collision_skips || 0) > 0;

        setLiveMetrics({
          sceneCertState: isInvalid
            ? cState === 'EMPTY_SCENE'
              ? 'EMPTY_SCENE'
              : 'INVALID_SCENE_GEOMETRY'
            : syncData.is_stable
            ? 'CERTIFIED_STABLE'
            : 'UNSTABLE',
          utilizationByInstanceId: syncData.utilization_by_instance_id ?? {},
          utilizationAvailable: Boolean(syncData.utilization_available),
          collidingLeafIds: syncData.colliding_leaf_ids ?? [],
          coreSkinMap: syncData.core_skin_exposure_map ?? undefined,
          portStatus: isInvalid ? 'RED' : syncData.is_stable ? 'GREEN' : 'AMBER',
          snapDiagnostic: isInvalid
            ? `Collisions: ${syncData.collision_skips || 0}, Unknown: ${(syncData.unknown_leaf_ids || []).length}`
            : null,
        });
      } catch {
        if (!cancelled && !abortCtrl.signal.aborted && mySeq === syncSeqRef.current) {
          useStudioStore.getState().setSessionSyncState('UNREACHABLE');
        }
        if (isInitialStarterSync && !cancelled && !abortCtrl.signal.aborted) {
          useStudioStore.getState().setStarterSyncState('FAILED');
        }
      } finally {
        clearTimeout(syncDelayTimer);
        if (isInitialStarterSync) {
          registerStarterSyncAbortController(null);
        }
      }
    })();
    registerActiveTabAutoSync(sceneId, syncedMpdSnapshot, syncTaskPromise);
    void syncTaskPromise.finally(() => {
      clearActiveTabAutoSync(syncTaskPromise);
    });
    return () => {
      cancelled = true;
      clearTimeout(syncDelayTimer);
      abortCtrl.abort();
    };
  }, [
    mpdText,
    foundationPolicy,
    parseError,
    isAuthorized,
    sceneId,
    loadMPDScene,
    setLiveMetrics,
    syncServerSceneRevision,
  ]);

  const showMpdSourcePanel = activeWorkspaceTab === 'inspect' || showMonacoPane;

  return (
    <div className="studio-shell" data-testid="studio-app-shell">
      {authRequired && !authenticated && (
        <div className="studio-auth-backdrop" data-testid="studio-auth-modal">
          <form className="studio-auth-card" onSubmit={handleAuthSubmit}>
            <h2>Unlock AI-LDRAW-MIXER Studio</h2>
            <p>
              This Studio instance is protected with <code>--auth-token</code>. Enter the token to establish an
              encrypted same-site session cookie for HTTP, SSE, WebSocket, and LDraw part loading.
            </p>
            <input
              type="password"
              value={authTokenInput}
              onChange={(e) => setAuthTokenInput(e.target.value)}
              placeholder="Studio bearer / session token"
              autoFocus
              data-testid="input-studio-auth-token"
            />
            {authErrorMsg && (
              <div className="studio-auth-error" data-testid="studio-auth-error">
                {authErrorMsg}
              </div>
            )}
            <button
              type="submit"
              className="primary-generate-btn"
              disabled={authSubmitting}
              data-testid="btn-submit-studio-auth"
            >
              {authSubmitting ? 'Verifying…' : 'Unlock Studio'}
            </button>
          </form>
        </div>
      )}

      {/* Persistent Document & Workspace Tab Bar (`Build · Settings · Inspect`, `X4.1` & `X4.2`) */}
      <DocumentBar
        showMonacoDrawer={showMonacoPane}
        onToggleMonacoDrawer={() => setShowMonacoPane((v) => !v)}
      />

      {/* Persistent `aria-live` Status & Actionable Recovery Banner across all 3 tabs (`X4.3`) */}
      <StudioStatusBanner
        onCancelJob={() => void jobControlsRef.current?.cancelActiveJob()}
        onRetryStatusCheck={() => void jobControlsRef.current?.retryStatusCheck()}
        onRetryBuildWithPreset={(presetOverride?: ScalePresetType) =>
          void jobControlsRef.current?.triggerBuild(presetOverride)
        }
      />

      <main className={`studio-workspace workspace-tab-${activeWorkspaceTab}`}>
        <aside className="studio-sidebar-left" data-testid={`sidebar-${activeWorkspaceTab}`}>
          <GenerativeArchitectPanel
            onSuggestedAdditionsChange={setSuggestedAdditions}
            onRegisterControls={handleRegisterJobControls}
          />
          {activeWorkspaceTab === 'inspect' && (
            <>
              <SceneClockDiagnosticsCard />
              <IntentInterpretationCard
                intentInterpretation={intentInterpretation}
                targetFidelity={targetFidelity}
                historicalEvidenceStatus={historicalEvidenceStatus}
                bundleVersion={bundleVersion}
              />
              <InventoryLedgerPanel suggestedAdditions={suggestedAdditions} />
              <SubmodelTreePanel />
            </>
          )}
        </aside>

        {/* Continuously Mounted 3D Viewport (>= 75% width in Build mode; orbit preserved across tab switches!) */}
        <section className="studio-center-stage">
          <StudioViewport queryLiveSnap={queryLiveSnap} />
          {showMpdSourcePanel && (
            <div className="monaco-drawer" data-testid="monaco-mpd-drawer">
              <div className="monaco-drawer-header">
                <span>
                  Live Canonical Multi-Part Document (<code>.mpd</code>) Source
                </span>
                <div className="monaco-delta-badges" data-testid="mpd-live-verify-delta">
                  <span>
                    {parsedDoc.leaves.length} bricks · {parsedDoc.totalBuildSteps} step(s)
                  </span>
                  {parseError ? (
                    <span className="parse-error-pill" data-testid="monaco-parse-error">
                      {parseError}
                    </span>
                  ) : (
                    <span className={`doc-verify-chip ${isVerified ? 'verified' : 'unverified'}`}>
                      {isVerified ? 'Verified' : 'Unverified (Edited)'}
                    </span>
                  )}
                </div>
              </div>
              <textarea
                className="mpd-raw-textarea"
                data-testid="mpd-raw-textarea"
                aria-label="Canonical MPD Source Text"
                rows={4}
                value={mpdText}
                onChange={(e) => {
                  const val = e.target.value;
                  if (val !== mpdText) {
                    loadMPDScene(val, { label: 'MPD source edit', verifiedSceneRevision: null });
                  }
                }}
              />
              <Editor
                height="150px"
                defaultLanguage="plaintext"
                theme="vs-dark"
                value={mpdText}
                onChange={(val) => {
                  if (typeof val === 'string' && val !== mpdText) {
                    loadMPDScene(val, { label: 'Monaco edit', verifiedSceneRevision: null });
                  }
                }}
                options={{ minimap: { enabled: false }, fontSize: 12, scrollBeyondLastLine: false }}
              />
            </div>
          )}
        </section>
      </main>
    </div>
  );
};
