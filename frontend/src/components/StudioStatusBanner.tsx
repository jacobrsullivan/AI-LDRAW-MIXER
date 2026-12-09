import React, { useCallback, useEffect, useState } from 'react';
import { studioFetch } from '../api/studioClient';
import { ErrorFocusTarget, ScalePresetType, useStudioStore } from '../state/useStudioStore';

function returnFocusToTrigger(target: ErrorFocusTarget): void {
  if (typeof document === 'undefined' || !target) return;
  const idMap: Record<Exclude<ErrorFocusTarget, null>, string> = {
    open: 'studio-btn-open-model',
    save: 'studio-btn-save-model',
    build: 'studio-btn-generate-build',
  };
  const elId = idMap[target];
  setTimeout(() => {
    const el = document.getElementById(elId);
    if (el && typeof (el as HTMLElement).focus === 'function') {
      (el as HTMLElement).focus();
    }
  }, 0);
}

function downloadBlob(blob: Blob, filename: string): void {
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  document.body.removeChild(a);
  URL.revokeObjectURL(url);
}

interface StudioStatusBannerProps {
  onCancelJob: () => void;
  onRetryStatusCheck: () => void;
  onRetryBuildWithPreset: (presetOverride?: ScalePresetType) => void;
}

export const StudioStatusBanner: React.FC<StudioStatusBannerProps> = ({
  onCancelJob,
  onRetryStatusCheck,
  onRetryBuildWithPreset,
}) => {
  const activeJobId = useStudioStore((s) => s.activeJobId);
  const activeJobStage = useStudioStore((s) => s.activeJobStage);
  const activeJobStartedAtMs = useStudioStore((s) => s.activeJobStartedAtMs);
  const statusDisconnectedJobId = useStudioStore((s) => s.statusDisconnectedJobId);
  const sessionSyncErrorMsg = useStudioStore((s) => s.sessionSyncErrorMsg);
  const setSessionSyncErrorMsg = useStudioStore((s) => s.setSessionSyncErrorMsg);
  const fileErrorMsg = useStudioStore((s) => s.fileErrorMsg);
  const setFileErrorMsg = useStudioStore((s) => s.setFileErrorMsg);
  const lastErrorFocusTarget = useStudioStore((s) => s.lastErrorFocusTarget);
  const setLastErrorFocusTarget = useStudioStore((s) => s.setLastErrorFocusTarget);
  const lastTerminalJob = useStudioStore((s) => s.lastTerminalJob);
  const setLastTerminalJob = useStudioStore((s) => s.setLastTerminalJob);
  const staleResultNotice = useStudioStore((s) => s.staleResultNotice);
  const setStaleResultNotice = useStudioStore((s) => s.setStaleResultNotice);
  const competingServerRevision = useStudioStore((s) => s.competingServerRevision);
  const competingServerMpdText = useStudioStore((s) => s.competingServerMpdText);
  const setCompetingSyncConflict = useStudioStore((s) => s.setCompetingSyncConflict);
  const syncServerSceneRevision = useStudioStore((s) => s.syncServerSceneRevision);
  const displayMode = useStudioStore((s) => s.displayMode);
  const loadedBrickCount = useStudioStore((s) => s.loadedBrickCount);
  const expectedBrickCount = useStudioStore((s) => s.expectedBrickCount);
  const retryViewportDisplay = useStudioStore((s) => s.retryViewportDisplay);
  const setActiveWorkspaceTab = useStudioStore((s) => s.setActiveWorkspaceTab);
  const setScalePreset = useStudioStore((s) => s.setScalePreset);
  const openModelDocument = useStudioStore((s) => s.openModelDocument);
  const promptText = useStudioStore((s) => s.promptText);

  const [elapsedSec, setElapsedSec] = useState<number>(0);

  useEffect(() => {
    if (!activeJobId || !activeJobStartedAtMs) {
      setElapsedSec(0);
      return;
    }
    const tick = () => {
      setElapsedSec(Math.max(0, Math.floor((Date.now() - activeJobStartedAtMs) / 1000)));
    };
    tick();
    const id = setInterval(tick, 500);
    return () => clearInterval(id);
  }, [activeJobId, activeJobStartedAtMs]);

  const handleDownloadCurrentModel = useCallback(() => {
    const raw = useStudioStore.getState().mpdText;
    const fname = useStudioStore.getState().documentFilename || 'model.mpd';
    downloadBlob(new Blob([raw], { type: 'text/plain;charset=utf-8' }), fname);
  }, []);

  const handleDismissErrorAndReturnFocus = useCallback(() => {
    const focusTarget = useStudioStore.getState().lastErrorFocusTarget;
    setFileErrorMsg(null);
    setSessionSyncErrorMsg(null);
    setStaleResultNotice(null);
    if (lastTerminalJob && lastTerminalJob.terminalStatus !== 'SUCCEEDED') {
      setLastTerminalJob(null);
    }
    setLastErrorFocusTarget(null);
    if (focusTarget) {
      returnFocusToTrigger(focusTarget);
    }
  }, [lastTerminalJob, setFileErrorMsg, setLastErrorFocusTarget, setLastTerminalJob, setSessionSyncErrorMsg, setStaleResultNotice]);

  const handleDownloadDetachedCopy = useCallback(async () => {
    if (!lastTerminalJob?.jobId) return;
    const resp = await studioFetch(`/api/architect/jobs/${encodeURIComponent(lastTerminalJob.jobId)}/detached-bundle`);
    if (!resp.ok) return;
    const data = await resp.json();
    if (typeof data.mpd_text === 'string') {
      downloadBlob(
        new Blob([data.mpd_text], { type: 'text/plain;charset=utf-8' }),
        `detached-${lastTerminalJob.jobId}.mpd`
      );
    }
  }, [lastTerminalJob]);

  const handleOpenDetachedCopy = useCallback(async () => {
    if (!lastTerminalJob?.jobId) return;
    const resp = await studioFetch(`/api/architect/jobs/${encodeURIComponent(lastTerminalJob.jobId)}/detached-bundle`);
    if (!resp.ok) return;
    const data = await resp.json();
    if (typeof data.mpd_text === 'string') {
      openModelDocument(data.mpd_text, `detached-${lastTerminalJob.jobId}.mpd`, {
        hasWritableHandle: false,
      });
      setLastTerminalJob(null);
    }
  }, [lastTerminalJob, openModelDocument, setLastTerminalJob]);

  const subjectShort = (promptText || 'model').trim().slice(0, 36) || 'model';

  const hasFallbackSizeDiff = Boolean(
    lastTerminalJob &&
      (lastTerminalJob.terminalStatus === 'SUCCEEDED' || lastTerminalJob.terminalStatus === 'CERTIFIED_PARTIAL') &&
      lastTerminalJob.requestedDims &&
      lastTerminalJob.achievedDims &&
      (lastTerminalJob.requestedDims[0] !== lastTerminalJob.achievedDims[0] ||
        lastTerminalJob.requestedDims[1] !== lastTerminalJob.achievedDims[1])
  );

  return (
    <div className="studio-status-region" role="status" aria-live="polite" data-testid="studio-status-banner">
      {/* 1. Active Running / Queued Job Banner (visible across Build, Settings, Inspect) */}
      {activeJobId && (
        <div className="status-strip status-strip-running" data-testid="banner-running-job">
          <div className="status-strip-main">
            <span className="pulse-dot" />
            <strong data-testid="banner-active-job-id">{activeJobId}</strong>
            <span data-testid="banner-job-stage">{activeJobStage || 'Building & certifying…'}</span>
            <span className="elapsed-pill" data-testid="banner-job-elapsed">
              {elapsedSec}s
            </span>
          </div>
          <div className="hud-pill-group">
            <button
              type="button"
              className="cancel-btn"
              onClick={onCancelJob}
              data-testid="banner-btn-cancel"
            >
              Cancel
            </button>
          </div>
        </div>
      )}

      {/* 2. Session Unreachable Recovery */}
      {sessionSyncErrorMsg && !activeJobId && (
        <div className="status-strip status-strip-amber" data-testid="banner-session-unreachable">
          <span>{sessionSyncErrorMsg}</span>
          <div className="hud-pill-group">
            <button
              type="button"
              className="hud-btn active"
              onClick={() => onRetryBuildWithPreset()}
              data-testid="banner-btn-retry-session-build"
            >
              Retry build
            </button>
            <button
              type="button"
              className="hud-btn"
              onClick={handleDismissErrorAndReturnFocus}
              data-testid="btn-dismiss-session-error"
            >
              Dismiss
            </button>
          </div>
        </div>
      )}

      {/* 3. Status Poll Disconnect Recovery (Reconnects to SAME jobId — never labeled TIMED_OUT!) */}
      {statusDisconnectedJobId && !activeJobId && (
        <div className="status-strip status-strip-amber" data-testid="banner-status-disconnected">
          <span>
            Lost connection to build status for <code>{statusDisconnectedJobId}</code>. Your build may still be running on the server.
          </span>
          <div className="hud-pill-group">
            <button
              type="button"
              className="hud-btn active"
              onClick={onRetryStatusCheck}
              data-testid="banner-btn-retry-status"
            >
              Retry status check
            </button>
          </div>
        </div>
      )}

      {/* 4. Budget / Wall-Clock Exhaustion (`WALL_CLOCK_TIMEOUT` vs. `CANDIDATE_BUDGET_EXHAUSTED`, `App. A Z4`) */}
      {!activeJobId &&
        lastTerminalJob?.terminalStatus === 'NO_CERTIFIED_RESULT_WITHIN_BUDGET' &&
        (() => {
          const curSt = useStudioStore.getState();
          const baseSnap = lastTerminalJob.failedRequestSnapshot ?? {
            scalePreset: curSt.scalePreset,
            foundationPolicy: curSt.foundationPolicy,
            inventoryScope: curSt.inventoryScope,
            inventoryMode: curSt.inventoryScope === 'OPEN_CATALOG' ? 'OPEN_CATALOG' : 'FINITE_COLORED',
          };
          let nextScale: ScalePresetType = 'MINI';
          let nextFoundation = baseSnap.foundationPolicy;
          let nextScope = baseSnap.inventoryScope;
          let retryLabel = 'Retry at compact (MINI) size';
          let ladderExhausted = false;

          if (baseSnap.scalePreset === 'MEGASTRUCTURE' || baseSnap.scalePreset === 'MAX_HOLLOW_SHELL') {
            nextScale = 'CALIBRATED';
            retryLabel = 'Retry at standard size';
          } else if (baseSnap.scalePreset === 'CALIBRATED' || baseSnap.scalePreset === 'AUTO') {
            nextScale = 'MINI';
            retryLabel = 'Retry at compact (MINI) size';
          } else if (baseSnap.foundationPolicy === 'TABLE_FRICTION_ONLY') {
            nextScale = 'MINI';
            nextFoundation = 'CLUTCHED_BASEPLATE';
            retryLabel = 'Retry compact on clutched baseplate';
          } else if (baseSnap.inventoryScope === 'FINITE_KIT') {
            nextScale = 'MINI';
            nextFoundation = 'CLUTCHED_BASEPLATE';
            nextScope = 'OPEN_CATALOG';
            retryLabel = 'Retry compact with All parts';
          } else {
            ladderExhausted = true;
          }

          return (
            <div className="status-strip status-strip-amber" data-testid="banner-budget-exhausted">
              {ladderExhausted ? (
                <span data-testid="banner-budget-ladder-exhausted">
                  Even Compact size on a clutched baseplate with All parts could not certify &ldquo;{subjectShort}
                  &rdquo; within budget. Simplify the prompt or adjust structural settings before rebuilding.
                </span>
              ) : (
                <span data-testid="banner-budget-message">
                  {lastTerminalJob.budgetExhaustionKind === 'WALL_CLOCK_TIMEOUT'
                    ? `The large "${subjectShort}" exceeded the 90-second build limit before finishing static & .dat verification.`
                    : `The "${subjectShort}" build exhausted its candidate/refinement search budget (${
                        lastTerminalJob.budgetExhaustionKind || 'CANDIDATE_BUDGET_EXHAUSTED'
                      }) without certifying at this size.`}
                </span>
              )}
              <div className="hud-pill-group">
                {ladderExhausted ? (
                  <button
                    type="button"
                    className="hud-btn active"
                    onClick={() => {
                      setActiveWorkspaceTab('build');
                      setTimeout(() => {
                        const el = document.querySelector(
                          '[data-testid="architect-prompt-input"]'
                        ) as HTMLElement | null;
                        el?.focus();
                      }, 0);
                    }}
                    data-testid="banner-btn-edit-prompt-simplify"
                  >
                    Edit prompt to simplify
                  </button>
                ) : (
                  <button
                    type="button"
                    className="hud-btn active"
                    onClick={() => {
                      const live = useStudioStore.getState();
                      live.setScalePreset(nextScale);
                      live.setFoundationPolicy(nextFoundation);
                      live.setInventoryScope(nextScope);
                      setActiveWorkspaceTab('build');
                      onRetryBuildWithPreset(nextScale);
                    }}
                    data-testid="banner-btn-retry-standard-size"
                  >
                    {retryLabel}
                  </button>
                )}
                <button
                  type="button"
                  className="hud-btn"
                  onClick={() => setActiveWorkspaceTab('settings')}
                  data-testid="banner-btn-view-settings"
                >
                  View settings
                </button>
                <button
                  type="button"
                  className="hud-btn"
                  onClick={handleDismissErrorAndReturnFocus}
                  data-testid="btn-dismiss-budget-banner"
                >
                  Dismiss
                </button>
              </div>
            </div>
          );
        })()}

      {/* 4b. Unsupported Capability / Functional Motion Scope Guidance (`UAT-009` / `App. A Z4`) */}
      {!activeJobId && lastTerminalJob?.terminalStatus === 'UNSUPPORTED_CAPABILITY' && (
        <div className="status-strip status-strip-amber" data-testid="banner-unsupported-capability">
          <div>
            <strong data-testid="banner-unsupported-summary">
              {lastTerminalJob.intentInterpretation?.assumed_interpretation_summary ||
                lastTerminalJob.stoppingReason}
            </strong>
            {lastTerminalJob.intentInterpretation?.proposed_alternatives &&
              lastTerminalJob.intentInterpretation.proposed_alternatives.length > 0 && (
                <div className="unsupported-alternatives-list" data-testid="banner-unsupported-alternatives">
                  {' '}
                  Try: {lastTerminalJob.intentInterpretation.proposed_alternatives.join(' · ')}
                </div>
              )}
          </div>
          <div className="hud-pill-group">
            <button
              type="button"
              className="hud-btn active"
              onClick={() => {
                setActiveWorkspaceTab('build');
                setTimeout(() => {
                  const el = document.querySelector('[data-testid="architect-prompt-input"]') as HTMLElement | null;
                  el?.focus();
                }, 0);
              }}
              data-testid="banner-btn-edit-prompt"
            >
              Edit prompt
            </button>
            <button
              type="button"
              className="hud-btn"
              onClick={handleDismissErrorAndReturnFocus}
              data-testid="btn-dismiss-unsupported-banner"
            >
              Dismiss
            </button>
          </div>
        </div>
      )}

      {/* 5. Automatic Fallback Dimension Notice (`requested_dims_studs_plates` vs `achieved_dims_studs_plates`) */}
      {!activeJobId && hasFallbackSizeDiff && lastTerminalJob?.requestedDims && lastTerminalJob?.achievedDims && (
        <div className="status-strip status-strip-info" data-testid="banner-achieved-vs-requested-dims">
          <span>
            Built at{' '}
            <strong>
              {lastTerminalJob.achievedDims[0]}×{lastTerminalJob.achievedDims[1]}×{lastTerminalJob.achievedDims[2]}
            </strong>{' '}
            studs/plates (automatic fallback from requested{' '}
            <strong>
              {lastTerminalJob.requestedDims[0]}×{lastTerminalJob.requestedDims[1]}×{lastTerminalJob.requestedDims[2]}
            </strong>
            ).
          </span>
          <button
            type="button"
            className="hud-btn"
            onClick={() => setLastTerminalJob({ ...lastTerminalJob, requestedDims: lastTerminalJob.achievedDims })}
          >
            Got it
          </button>
        </div>
      )}

      {/* 5b. Competing Server Revision Conflict (`App. A Z1.2`: preserves both local work and server scene) */}
      {!activeJobId && competingServerRevision && (
        <div className="status-strip status-strip-amber" data-testid="banner-competing-sync-conflict">
          <span>
            Another session updated this scene on the server (<code>{competingServerRevision}</code>). Kept your local{' '}
            <strong>{useStudioStore.getState().documentFilename}</strong> intact without overwriting either version.
          </span>
          <div className="hud-pill-group">
            <button
              type="button"
              className="hud-btn active"
              onClick={() => {
                if (typeof window !== 'undefined') {
                  window.dispatchEvent(new Event('mixer:save-local-copy-as'));
                } else {
                  handleDownloadCurrentModel();
                }
              }}
              data-testid="banner-btn-save-conflict-copy"
            >
              Save local copy As…
            </button>
            {competingServerMpdText && (
              <button
                type="button"
                className="hud-btn"
                onClick={() => {
                  const srvRev = competingServerRevision;
                  const srvTxt = competingServerMpdText;
                  setCompetingSyncConflict(null, null);
                  openModelDocument(srvTxt, `server-${srvRev}.mpd`, {
                    hasWritableHandle: false,
                    documentOrigin: 'opened',
                  });
                  syncServerSceneRevision(srvRev);
                }}
                data-testid="banner-btn-load-server-version"
              >
                Load server version
              </button>
            )}
            <button
              type="button"
              className="hud-btn"
              onClick={() => setCompetingSyncConflict(null, null)}
              data-testid="btn-dismiss-competing-conflict"
            >
              Dismiss
            </button>
          </div>
        </div>
      )}

      {/* 6. Stale Scene Revision Conflict (`detachedArtifactAvailable` vs admission-time conflict) */}
      {!activeJobId &&
        (lastTerminalJob?.terminalStatus === 'STALE_REVISION_CONFLICT' || staleResultNotice) && (
          <div className="status-strip status-strip-amber" data-testid="stale-result-banner">
            <span>
              {staleResultNotice ||
                'The scene was edited while this build ran. Kept your newer edits in the workspace.'}
            </span>
            <div className="hud-pill-group">
              {lastTerminalJob?.detachedArtifactAvailable ? (
                <>
                  <button
                    type="button"
                    className="hud-btn active"
                    onClick={() => void handleDownloadDetachedCopy()}
                    data-testid="banner-btn-download-detached"
                  >
                    Download generated copy
                  </button>
                  <button
                    type="button"
                    className="hud-btn"
                    onClick={() => void handleOpenDetachedCopy()}
                    data-testid="banner-btn-open-detached"
                  >
                    Open generated copy
                  </button>
                </>
              ) : (
                <button
                  type="button"
                  className="hud-btn active"
                  onClick={() => {
                    setLastTerminalJob(null);
                    setStaleResultNotice(null);
                    onRetryBuildWithPreset();
                  }}
                  data-testid="banner-btn-rebuild-current"
                >
                  Rebuild from current scene
                </button>
              )}
              <button
                type="button"
                className="hud-btn"
                onClick={handleDismissErrorAndReturnFocus}
                data-testid="btn-dismiss-stale-banner"
              >
                Dismiss
              </button>
            </div>
          </div>
        )}

      {/* 7. Three Explicit Degraded Display States (preserving certified MPD & Download model) */}
      {displayMode === 'SIMPLIFIED_NO_WEBGL' && (
        <div className="status-strip status-strip-info" data-testid="banner-display-simplified">
          <span>
            <strong>Simplified preview</strong> — WebGL is unavailable; showing 2D preview while keeping your certified MPD intact.
          </span>
          <button
            type="button"
            className="hud-btn active"
            onClick={handleDownloadCurrentModel}
            data-testid="banner-btn-download-model"
          >
            Download model
          </button>
        </div>
      )}

      {displayMode === 'ZERO_DRAWABLE_PARTS' && expectedBrickCount > 0 && (
        <div className="status-strip status-strip-red" data-testid="banner-display-zero-parts">
          <span>
            <strong>0 of {expectedBrickCount} pieces loaded</strong> — 3D part geometry could not be loaded for this model.
          </span>
          <div className="hud-pill-group">
            <button
              type="button"
              className="hud-btn active"
              onClick={retryViewportDisplay}
              data-testid="banner-btn-retry-display"
            >
              Retry display
            </button>
            <button
              type="button"
              className="hud-btn"
              onClick={handleDownloadCurrentModel}
              data-testid="banner-btn-download-model"
            >
              Download model
            </button>
          </div>
        </div>
      )}

      {displayMode === 'PARTIAL_GEOMETRY' && expectedBrickCount > 0 && (
        <div className="status-strip status-strip-amber" data-testid="banner-display-partial-parts">
          <span>
            <strong>
              Loaded {loadedBrickCount} of {expectedBrickCount} pieces
            </strong>{' '}
            — Framed available part meshes; {expectedBrickCount - loadedBrickCount} part file(s) missing.
          </span>
          <div className="hud-pill-group">
            <button
              type="button"
              className="hud-btn active"
              onClick={retryViewportDisplay}
              data-testid="banner-btn-retry-missing-parts"
            >
              Retry missing parts
            </button>
            <button
              type="button"
              className="hud-btn"
              onClick={handleDownloadCurrentModel}
              data-testid="banner-btn-download-model"
            >
              Download model
            </button>
          </div>
        </div>
      )}

      {/* 8. File / Bundle Verification Error Banner with Deterministic Post-Error Keyboard Focus Return */}
      {fileErrorMsg && (
        <div className="status-strip status-strip-red" role="alert" data-testid="file-error-banner">
          <span>{fileErrorMsg}</span>
          <button
            type="button"
            className="hud-btn"
            onClick={handleDismissErrorAndReturnFocus}
            data-testid="btn-dismiss-error"
          >
            Dismiss
          </button>
        </div>
      )}

      {void lastErrorFocusTarget}
    </div>
  );
};
