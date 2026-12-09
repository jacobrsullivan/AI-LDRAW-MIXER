import React from 'react';
import { useStudioStore } from '../state/useStudioStore';

interface InspectDiagnosticsCardProps {
  jobStatusBadge: string | null;
  jobStageMsg: string;
}

export const InspectDiagnosticsCard: React.FC<InspectDiagnosticsCardProps> = ({
  jobStatusBadge,
  jobStageMsg,
}) => {
  const lastTerminalJob = useStudioStore((s) => s.lastTerminalJob);
  const parsedDoc = useStudioStore((s) => s.parsedDoc);
  const currentBuildStep = useStudioStore((s) => s.currentBuildStep);
  const setCurrentBuildStep = useStudioStore((s) => s.setCurrentBuildStep);
  const stressHeatmapEnabled = useStudioStore((s) => s.stressHeatmapEnabled);
  const setStressHeatmapEnabled = useStudioStore((s) => s.setStressHeatmapEnabled);
  const utilizationAvailable = useStudioStore((s) => s.utilizationAvailable);
  const activeProviders = useStudioStore((s) => s.activeProviders);
  const providerEntries = Object.entries(activeProviders);

  return (
    <section className="studio-panel" data-testid="inspect-diagnostics-card">
      <div className="panel-header">
        <h3>Verification, .dat Seating &amp; Provider Evidence</h3>
        {jobStatusBadge && (
          <span
            className={`status-pill status-${jobStatusBadge.toLowerCase()}`}
            data-testid="badge-job-terminal-status"
          >
            {jobStatusBadge}
          </span>
        )}
      </div>

      <div className="checkbox-row">
        <label
          title={!utilizationAvailable ? 'Solve static equilibrium first to inspect measured joint stresses' : ''}
        >
          <input
            type="checkbox"
            checked={stressHeatmapEnabled && utilizationAvailable}
            disabled={!utilizationAvailable}
            onChange={(e) => setStressHeatmapEnabled(e.target.checked)}
            data-testid="toggle-stress-heatmap"
          />
          Joint Stress Heatmap {!utilizationAvailable ? '(Pending Solver)' : ''}
        </label>
      </div>

      <div className="diagnostics-kv-grid">
        <div>
          <span className="bucket-lbl">LDraw .dat &amp; Joint Seating</span>
          <strong data-testid="diag-dat-alignment-status">
            {lastTerminalJob?.datAlignmentStatus || 'UNCHECKED'}
          </strong>
        </div>
        <div>
          <span className="bucket-lbl">Physical Validation</span>
          <strong data-testid="diag-physical-validation-status">
            {lastTerminalJob?.physicalValidationStatus || 'UNKNOWN'}
          </strong>
        </div>
        <div>
          <span className="bucket-lbl">Visual Critic VLM</span>
          <strong data-testid="diag-vlm-evaluated">
            {lastTerminalJob?.vlmEvaluated ? 'Evaluated' : 'Unevaluated (Deterministic Geometry)'}
          </strong>
        </div>
      </div>

      {lastTerminalJob && lastTerminalJob.landmarkNotes.length > 0 && (
        <div className="job-stage-log" data-testid="diag-landmark-notes">
          <strong>Landmark substitutions/omissions:</strong> {lastTerminalJob.landmarkNotes.join('; ')}
        </div>
      )}

      {lastTerminalJob && lastTerminalJob.quarantinedMoldsSkipped.length > 0 && (
        <div className="job-stage-log" data-testid="diag-quarantined-molds">
          <strong>Quarantined kit molds skipped:</strong> {lastTerminalJob.quarantinedMoldsSkipped.join(', ')}
        </div>
      )}

      {providerEntries.length > 0 && (
        <div className="provider-provenance-row" data-testid="badge-active-providers">
          {providerEntries.map(([role, prov]) => (
            <span key={role} className="provider-chip">
              {role}: <code>{prov}</code>
            </span>
          ))}
        </div>
      )}

      {jobStageMsg && (
        <div className="job-stage-log" data-testid="job-stage-message">
          {jobStageMsg}
        </div>
      )}

      <div className="step-scrubber-box" data-testid="step-scrubber-container">
        <div className="scrubber-header">
          <span>0 STEP Build Instruction Scrubber</span>
          <strong data-testid="step-scrubber-label">
            Step {currentBuildStep + 1} / {parsedDoc.totalBuildSteps}
          </strong>
        </div>
        <input
          type="range"
          min={0}
          max={Math.max(0, parsedDoc.totalBuildSteps - 1)}
          value={currentBuildStep}
          onChange={(e) => setCurrentBuildStep(parseInt(e.target.value, 10))}
          data-testid="build-step-scrubber"
        />
      </div>
    </section>
  );
};
