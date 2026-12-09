import React from 'react';
import { deriveFourClockSnapshot } from '../core-viewer/three/viewportLoadTracker';
import { useStudioStore } from '../state/useStudioStore';

/**
 * Revision-Bound Scene & Four-Clock Diagnostics Card (`Inspect` tab, `Phase Y4.2`).
 *
 * Surfaces independent states for `workerBuildClock`, `jobStatusPollClock`, `sessionSyncClock`,
 * and `viewportAssetClock`, plus per-epoch instance-exact drawable/reused/newlyLoaded/failed counts,
 * distinct `missingPartIds`, `stalledPartIds`, and rendered-frame latency (`firstDrawableFrameMs`).
 */
export const SceneClockDiagnosticsCard: React.FC = () => {
  const sceneRevision = useStudioStore((s) => s.sceneRevision);
  const lastKnownServerRevision = useStudioStore((s) => s.lastKnownServerRevision);
  const activeJobId = useStudioStore((s) => s.activeJobId);
  const statusDisconnectedJobId = useStudioStore((s) => s.statusDisconnectedJobId);
  const lastTerminalJob = useStudioStore((s) => s.lastTerminalJob);
  const sessionSyncState = useStudioStore((s) => s.sessionSyncState);
  const diag = useStudioStore((s) => s.viewportDiagnostics);

  const clocks = deriveFourClockSnapshot({
    activeJobId,
    statusDisconnectedJobId,
    lastTerminalJob,
    sessionSyncState,
    viewportDiagnostics: diag,
  });

  const effectiveJobId =
    activeJobId ?? statusDisconnectedJobId ?? lastTerminalJob?.jobId ?? 'none';

  return (
    <section
      className="studio-panel"
      data-testid="inspect-scene-clock-diagnostics-card"
    >
      <div className="panel-header">
        <h3>Scene &amp; Clock Diagnostics</h3>
        <span className="status-pill" data-testid="diag-reconcile-epoch">
          epoch #{diag.reconcileEpoch}
        </span>
      </div>

      <div className="diagnostics-kv-grid">
        <div>
          <span className="bucket-lbl">Worker Build Clock</span>
          <strong data-testid="clock-state-worker-build">{clocks.workerBuildClock}</strong>
        </div>
        <div>
          <span className="bucket-lbl">Job Status Poll Clock</span>
          <strong data-testid="clock-state-job-status-poll">{clocks.jobStatusPollClock}</strong>
        </div>
        <div>
          <span className="bucket-lbl">Session Sync Clock</span>
          <strong data-testid="clock-state-session-sync">{clocks.sessionSyncClock}</strong>
        </div>
        <div>
          <span className="bucket-lbl">Viewport Asset Clock</span>
          <strong data-testid="clock-state-viewport-asset">{clocks.viewportAssetClock}</strong>
        </div>
      </div>

      <div className="diagnostics-kv-grid" style={{ marginTop: 8 }}>
        <div>
          <span className="bucket-lbl">Job ID</span>
          <code data-testid="diag-clock-job-id">{effectiveJobId}</code>
        </div>
        <div>
          <span className="bucket-lbl">Client Scene Revision</span>
          <code data-testid="diag-clock-scene-revision">{sceneRevision}</code>
        </div>
        <div>
          <span className="bucket-lbl">Server Revision</span>
          <code data-testid="diag-clock-server-revision">{lastKnownServerRevision}</code>
        </div>
        <div>
          <span className="bucket-lbl">Drawable / Expected</span>
          <strong data-testid="diag-clock-drawable-counts">
            {diag.drawableInstances} / {diag.expectedInstances} (reused {diag.reusedDrawableInstances} + new{' '}
            {diag.newlyDrawableInstances})
          </strong>
        </div>
        <div>
          <span className="bucket-lbl">First Drawable Frame</span>
          <strong data-testid="diag-clock-first-frame-ms">
            {diag.firstDrawableFrameMs !== null ? `${diag.firstDrawableFrameMs} ms` : 'pending'}
          </strong>
        </div>
        <div>
          <span className="bucket-lbl">Camera Fit Completed</span>
          <strong data-testid="diag-clock-fit-completed-ms">
            {diag.fitCompletedMs !== null ? `${diag.fitCompletedMs} ms` : 'n/a'}
          </strong>
        </div>
        <div>
          <span className="bucket-lbl">Asset Load Elapsed</span>
          <strong data-testid="diag-clock-elapsed-asset-ms">{diag.elapsedAssetLoadMs} ms</strong>
        </div>
        <div>
          <span className="bucket-lbl">Failed Instances</span>
          <strong data-testid="diag-clock-failed-instances">{diag.failedInstances}</strong>
        </div>
      </div>

      <div className="job-stage-log" style={{ marginTop: 8 }}>
        <div>
          <strong>Missing .dat IDs:</strong>{' '}
          <span data-testid="diag-clock-missing-part-ids">
            {diag.missingPartIds.length > 0 ? diag.missingPartIds.join(', ') : 'none'}
          </span>
        </div>
        <div>
          <strong>Stalled .dat IDs (&ge; 1.5s):</strong>{' '}
          <span data-testid="diag-clock-stalled-part-ids">
            {diag.stalledPartIds.length > 0 ? diag.stalledPartIds.join(', ') : 'none'}
          </span>
        </div>
      </div>
    </section>
  );
};
