import React, { useCallback, useEffect, useRef, useState } from 'react';
import { studioFetch } from '../api/studioClient';
import {
  JobRunnerControls,
  PreflightResponse,
  SuggestedPartAdditionDTO,
  fetchPreflightPreview,
  monitorArchitectJobUntilTerminal,
  runArchitectBuildSubmission,
} from './JobMonitorController';
import { InspectDiagnosticsCard } from './InspectDiagnosticsCard';
import { ReferenceAttachmentControl } from './ReferenceAttachmentControl';
import {
  CatalogLicenseType,
  FoundationPolicyType,
  JobSubmissionContext,
  LocalityPolicyType,
  ScalePresetType,
  SurfaceStyleType,
  isStudioSessionAuthorized,
  useStudioStore,
} from '../state/useStudioStore';

export type { JobRunnerControls, SuggestedPartAdditionDTO };

const PRESET_PIECE_LABELS: Record<string, string> = {
  '10698-nested-400': '400 pcs',
  '10698-1': '790 pcs',
  '10698-nested-150': '150 pcs',
  'adversarial-sparse-odd': 'Sparse odd',
  'adversarial-monochrome': 'Monochrome',
  'adversarial-no-beams': 'Short bin',
};

const SCALE_LABELS: Record<ScalePresetType, string> = {
  AUTO: 'Auto',
  MINI: 'Compact',
  CALIBRATED: 'Standard',
  MAX_HOLLOW_SHELL: 'Hollow-Shell',
  MEGASTRUCTURE: 'Large (90s max)',
};

interface Props {
  onSuggestedAdditionsChange: (items: SuggestedPartAdditionDTO[]) => void;
  onRegisterControls?: (controls: JobRunnerControls) => void;
}

export const GenerativeArchitectPanel: React.FC<Props> = ({
  onSuggestedAdditionsChange,
  onRegisterControls,
}) => {
  const sceneId = useStudioStore((s) => s.sceneId);
  const authBootChecked = useStudioStore((s) => s.authBootChecked);
  const authRequired = useStudioStore((s) => s.authRequired);
  const authenticated = useStudioStore((s) => s.authenticated);
  const isAuthorized = isStudioSessionAuthorized({ authBootChecked, authRequired, authenticated });
  const activeWorkspaceTab = useStudioStore((s) => s.activeWorkspaceTab);
  const setActiveWorkspaceTab = useStudioStore((s) => s.setActiveWorkspaceTab);
  const workflowMode = useStudioStore((s) => s.workflowMode);
  const inventoryScope = useStudioStore((s) => s.inventoryScope);
  const setInventoryScope = useStudioStore((s) => s.setInventoryScope);
  const referenceMode = useStudioStore((s) => s.referenceMode);
  const scalePreset = useStudioStore((s) => s.scalePreset);
  const setScalePreset = useStudioStore((s) => s.setScalePreset);
  const surfaceStyle = useStudioStore((s) => s.surfaceStyle);
  const setSurfaceStyle = useStudioStore((s) => s.setSurfaceStyle);
  const foundationPolicy = useStudioStore((s) => s.foundationPolicy);
  const setFoundationPolicy = useStudioStore((s) => s.setFoundationPolicy);
  const catalogLicense = useStudioStore((s) => s.catalogLicensePolicy);
  const setCatalogLicense = useStudioStore((s) => s.setCatalogLicensePolicy);
  const localityPolicy = useStudioStore((s) => s.localityPolicy);
  const setLocalityPolicy = useStudioStore((s) => s.setLocalityPolicy);
  const allowHiddenFiller = useStudioStore((s) => s.allowHiddenFiller);
  const setAllowHiddenFiller = useStudioStore((s) => s.setAllowHiddenFiller);
  const allowFootprintSplits = useStudioStore((s) => s.allowFootprintSplits);
  const setAllowFootprintSplits = useStudioStore((s) => s.setAllowFootprintSplits);
  const buildActiveInventorySnapshot = useStudioStore((s) => s.buildActiveInventorySnapshot);
  const activePresetId = useStudioStore((s) => s.activePresetId);
  const uploadedInventoryRawText = useStudioStore((s) => s.uploadedInventoryRawText);
  const uploadedInventoryFormat = useStudioStore((s) => s.uploadedInventoryFormat);

  const uploadedPhotoDataUrl = useStudioStore((s) => s.uploadedPhotoDataUrl);
  const uploadedMeshUploadId = useStudioStore((s) => s.uploadedMeshUploadId);
  const prompt = useStudioStore((s) => s.promptText);
  const setPrompt = useStudioStore((s) => s.setPromptText);
  const activeJobId = useStudioStore((s) => s.activeJobId);
  const statusDisconnectedJobId = useStudioStore((s) => s.statusDisconnectedJobId);
  const parsedDoc = useStudioStore((s) => s.parsedDoc);
  const currentBuildStep = useStudioStore((s) => s.currentBuildStep);
  const setCurrentBuildStep = useStudioStore((s) => s.setCurrentBuildStep);

  const [referenceExpanded, setReferenceExpanded] = useState<boolean>(false);
  const [preflight, setPreflight] = useState<PreflightResponse | null>(null);
  const [jobStageMsg, setJobStageMsg] = useState<string>('');
  const [jobStatusBadge, setJobStatusBadge] = useState<string | null>(null);
  const lastSubCtxRef = useRef<JobSubmissionContext | null>(null);

  useEffect(() => {
    if (!isAuthorized) return;
    const timer = setTimeout(async () => {
      const data = await fetchPreflightPreview({
        request_id: `pf-${Date.now()}`,
        scene_id: sceneId,
        text_prompt: prompt || 'castle',
        scale_preset: scalePreset,
        surface_style: surfaceStyle,
        foundation_policy: foundationPolicy,
        baseplate_in_bom: foundationPolicy === 'CLUTCHED_BASEPLATE',
        catalog_license_policy: catalogLicense,
        inventory_snapshot: buildActiveInventorySnapshot(),
      });
      if (data) setPreflight(data);
    }, 100);
    return () => clearTimeout(timer);
  }, [
    prompt,
    scalePreset,
    surfaceStyle,
    foundationPolicy,
    catalogLicense,
    allowHiddenFiller,
    allowFootprintSplits,
    workflowMode,
    inventoryScope,
    activePresetId,
    uploadedInventoryRawText,
    uploadedInventoryFormat,
    sceneId,
    isAuthorized,
    buildActiveInventorySnapshot,
  ]);

  const handleRetryStatusCheck = useCallback(async () => {
    const disId = useStudioStore.getState().statusDisconnectedJobId;
    if (!disId || !lastSubCtxRef.current) return;
    await monitorArchitectJobUntilTerminal(
      disId,
      lastSubCtxRef.current,
      {
        setJobStageMsg,
        setJobStatusBadge,
        onSuggestedAdditionsChange,
      },
      { isReconnectRetry: true }
    );
  }, [onSuggestedAdditionsChange]);

  const handleGenerate = useCallback(
    async (presetOverride?: ScalePresetType) => {
      await runArchitectBuildSubmission({
        presetOverride,
        uploadedMeshUploadId,
        lastSubCtxRef,
        cbs: {
          setJobStageMsg,
          setJobStatusBadge,
          onSuggestedAdditionsChange,
        },
      });
    },
    [onSuggestedAdditionsChange, uploadedMeshUploadId]
  );

  const handleCancel = useCallback(async () => {
    const jid = useStudioStore.getState().activeJobId;
    if (!jid) return;
    await studioFetch(`/api/architect/jobs/${jid}/cancel`, { method: 'POST' });
    setJobStageMsg('Cancelling job…');
  }, []);

  useEffect(() => {
    onRegisterControls?.({
      cancelActiveJob: handleCancel,
      retryStatusCheck: handleRetryStatusCheck,
      triggerBuild: handleGenerate,
    });
  }, [handleCancel, handleGenerate, handleRetryStatusCheck, onRegisterControls]);

  const isOpenParts = inventoryScope === 'OPEN_CATALOG';
  const kitSummaryText =
    uploadedInventoryFormat !== 'PRESET_SET' && uploadedInventoryRawText
      ? 'Custom list'
      : PRESET_PIECE_LABELS[activePresetId] ?? activePresetId;

  const showReferenceDrawer =
    referenceExpanded ||
    referenceMode !== 'NONE' ||
    Boolean(uploadedPhotoDataUrl) ||
    Boolean(uploadedMeshUploadId);

  if (activeWorkspaceTab === 'settings') {
    return (
      <section className="studio-panel" data-testid="settings-workspace-panel">
        <div className="panel-header">
          <h3>Build Settings &amp; Scale Policies</h3>
          <button
            type="button"
            className="hud-btn"
            onClick={() => setActiveWorkspaceTab('build')}
            data-testid="btn-settings-back-to-build"
          >
            Back to Build
          </button>
        </div>

        {preflight && (
          <div className="preflight-card" data-testid="preflight-summary-card">
            <div className="preflight-card-top">
              <strong>Size &amp; Budget Estimate</strong>
              <span className="latency-chip" data-testid="preflight-latency-ms">
                {preflight.elapsed_ms} ms
              </span>
            </div>
            <p className="preflight-summary-text" data-testid="preflight-summary-text">
              {preflight.human_summary}
            </p>
            <div className="preset-pill-row">
              {preflight.scale_presets.map((sp) => (
                <button
                  key={sp.preset_id}
                  type="button"
                  className={`preset-pill ${scalePreset === sp.preset_id ? 'active' : ''}`}
                  onClick={() => setScalePreset(sp.preset_id as ScalePresetType)}
                  data-testid={`scale-preset-${sp.preset_id}`}
                >
                  {sp.preset_id} ({sp.studs_xy[0]}×{sp.studs_xy[1]} st · ~{sp.est_pieces}p)
                </button>
              ))}
            </div>
            {preflight.warnings.length > 0 && (
              <div className="preflight-warnings">
                {preflight.warnings.map((w, idx) => (
                  <div key={idx} className="warning-line">
                    {w}
                  </div>
                ))}
              </div>
            )}
          </div>
        )}

        <div className="dials-grid">
          <label className="field-label">
            Build Size Preset
            <select
              value={scalePreset}
              onChange={(e) => setScalePreset(e.target.value as ScalePresetType)}
              data-testid="select-scale-preset"
            >
              <option value="MINI">Compact (MINI — fastest, ~8–12 studs)</option>
              <option value="CALIBRATED">Standard (CALIBRATED — recommended ~14–22 studs)</option>
              <option value="MAX_HOLLOW_SHELL">Hollow-Shell Medium (~20–26 studs, saves core bricks)</option>
              <option value="MEGASTRUCTURE">Large (MEGASTRUCTURE — up to 28+ studs, 90s cap)</option>
            </select>
            <span className="setting-implication-note">
              Large builds dynamically reserve 10s for verification and may fall back to Standard if solver time runs low.
            </span>
          </label>

          <label className="field-label">
            Surface Style
            <select
              value={surfaceStyle}
              onChange={(e) => setSurfaceStyle(e.target.value as SurfaceStyleType)}
              data-testid="select-surface-style"
            >
              <option value="CLASSIC_STUDDED">Classic Studded</option>
              <option value="SMOOTH_STUDLESS">Smooth Studless (SNOT/Tile)</option>
            </select>
            <span className="setting-implication-note">
              Studless caps exposed top studs with tiles while preserving structural attachment interfaces.
            </span>
          </label>

          <label className="field-label">
            Foundation Policy
            <select
              value={foundationPolicy}
              onChange={(e) => setFoundationPolicy(e.target.value as FoundationPolicyType)}
              data-testid="select-foundation-policy"
            >
              <option value="TABLE_FRICTION_ONLY">Tabletop Friction (Freestanding, No Baseplate)</option>
              <option value="CLUTCHED_BASEPLATE">Clutched Baseplate (Studded Ground Sheet)</option>
            </select>
            <span className="setting-implication-note">
              Tabletop checks freestanding center-of-mass &amp; cantilever balance; Baseplate adds ground stud clutch.
            </span>
          </label>

          <label className="field-label">
            Catalog License Policy
            <select
              value={catalogLicense}
              onChange={(e) => setCatalogLicense(e.target.value as CatalogLicenseType)}
              data-testid="select-catalog-license"
            >
              <option value="FULL_COMPILED_CATALOG">Full Compiled Catalog (16,089 parts)</option>
              <option value="ATTRIBUTION_ONLY_CATALOG">Commercial-Safe CC-BY-4.0 Only</option>
            </select>
            <span className="setting-implication-note">
              Attribution-Only excludes CC-BY-SA-4.0 shadow records for commercial-clean BOMs.
            </span>
          </label>

          <label className="field-label">
            Inference Locality
            <select
              value={localityPolicy}
              onChange={(e) => setLocalityPolicy(e.target.value as LocalityPolicyType)}
              data-testid="select-locality-policy"
            >
              <option value="LOCAL_ONLY">Local Neural (MLX/MPS if cached) + Physics</option>
              <option value="OFFLINE">Deterministic Offline Templates + Physics</option>
            </select>
            <span className="setting-implication-note">
              Offline runs 100% deterministic CSG macros with zero neural checkpoint loads.
            </span>
          </label>
        </div>

        <div className="checkbox-row">
          <label>
            <input
              type="checkbox"
              checked={allowHiddenFiller}
              onChange={(e) => setAllowHiddenFiller(e.target.checked)}
              data-testid="toggle-hidden-core-filler"
            />
            Allow Hidden Core Color Substitution (uses off-color interior bricks when exterior skin hides them)
          </label>
          <label>
            <input
              type="checkbox"
              checked={allowFootprintSplits}
              onChange={(e) => setAllowFootprintSplits(e.target.checked)}
              data-testid="toggle-footprint-splits"
            />
            Allow Same-Footprint Brick Splits (substitutes e.g. two 2×2 bricks when 2×4 stock runs out)
          </label>
        </div>
      </section>
    );
  }

  if (activeWorkspaceTab === 'inspect') {
    return <InspectDiagnosticsCard jobStatusBadge={jobStatusBadge} jobStageMsg={jobStageMsg} />;
  }

  return (
    <section className="studio-panel" data-testid="generative-architect-panel">
      <div className="panel-header">
        <h3>Build Model</h3>
        {jobStatusBadge && (
          <span
            className={`status-pill status-${jobStatusBadge.toLowerCase()}`}
            data-testid="badge-job-terminal-status"
          >
            {jobStatusBadge}
          </span>
        )}
      </div>

      <label className="field-label">
        What would you like to build?
        <textarea
          rows={3}
          value={prompt}
          onChange={(e) => setPrompt(e.target.value)}
          placeholder="e.g., twin-wing red biplane, commercial airliner, medieval castle with watchtower…"
          data-testid="architect-prompt-input"
        />
      </label>

      <div className="action-row">
        <button
          id="studio-btn-generate-build"
          type="button"
          className="primary-generate-btn"
          disabled={Boolean(activeJobId)}
          onClick={() => void handleGenerate()}
          data-testid="btn-generate-build"
        >
          {activeJobId ? 'Building & Certifying…' : 'Build'}
        </button>
        {activeJobId && (
          <button
            type="button"
            className="cancel-btn"
            onClick={() => void handleCancel()}
            data-testid="btn-cancel-job"
          >
            Cancel
          </button>
        )}
        {statusDisconnectedJobId && !activeJobId && (
          <button
            type="button"
            className="hud-btn"
            onClick={() => void handleRetryStatusCheck()}
            data-testid="btn-retry-status-check"
          >
            Retry status check
          </button>
        )}
        {jobStatusBadge === 'SESSION_UNREACHABLE' && !activeJobId && (
          <button
            type="button"
            className="hud-btn"
            onClick={() => void handleGenerate()}
            data-testid="btn-retry-session-build"
          >
            Retry build
          </button>
        )}
      </div>

      <div className="parts-choice-row" data-testid="parts-choice-row">
        <button
          type="button"
          className={`mode-tab ${isOpenParts ? 'active' : ''}`}
          onClick={() => setInventoryScope('OPEN_CATALOG')}
          data-testid="mode-tab-EXTENDED_2"
        >
          All parts
        </button>
        <button
          type="button"
          className={`mode-tab ${!isOpenParts ? 'active' : ''}`}
          onClick={() => setInventoryScope('FINITE_KIT')}
          data-testid="mode-tab-EXTENDED_1"
        >
          My kit · {kitSummaryText}
        </button>
        <button
          type="button"
          className={`hud-btn ${showReferenceDrawer ? 'active' : ''}`}
          onClick={() => setReferenceExpanded((v) => !v)}
          data-testid="btn-toggle-reference"
        >
          {showReferenceDrawer ? 'Hide reference' : '+ Add reference'}
        </button>
      </div>

      {!isOpenParts && (
        <div className="compact-kit-hint">
          <span>Using finite kit ({kitSummaryText}).</span>
          <button
            type="button"
            className="inline-link-btn"
            onClick={() => setActiveWorkspaceTab('inspect')}
            data-testid="btn-choose-kit-inspect"
          >
            Choose kit / parts list →
          </button>
        </div>
      )}

      <ReferenceAttachmentControl
        expanded={referenceExpanded}
        onRebuildOpenCatalog={() => void handleGenerate()}
        onErrorMsg={setJobStageMsg}
      />

      <div className="compact-settings-summary" data-testid="compact-settings-summary">
        <span>
          {SCALE_LABELS[scalePreset]} ·{' '}
          {foundationPolicy === 'CLUTCHED_BASEPLATE' ? 'Baseplate' : 'Tabletop'} ·{' '}
          {catalogLicense === 'ATTRIBUTION_ONLY_CATALOG' ? 'CC-BY-4.0' : 'Full catalog'}
        </span>
        <button
          type="button"
          className="inline-link-btn"
          onClick={() => setActiveWorkspaceTab('settings')}
          data-testid="btn-change-settings"
        >
          Change
        </button>
      </div>

      {jobStageMsg && (
        <div className="job-stage-log" data-testid="job-stage-message">
          {jobStageMsg}
        </div>
      )}

      {parsedDoc.totalBuildSteps > 1 && (
        <div className="step-scrubber-box" data-testid="step-scrubber-container">
          <div className="scrubber-header">
            <span>Build Steps</span>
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
      )}
    </section>
  );
};
