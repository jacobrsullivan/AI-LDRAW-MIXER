import React, { useState } from 'react';
import { openStudioEventSource, studioFetch } from '../api/studioClient';
import { captureJobSubmissionContext, useStudioStore } from '../state/useStudioStore';

export const SubmodelTreePanel: React.FC = () => {
  const sceneId = useStudioStore((s) => s.sceneId);
  const parsedDoc = useStudioStore((s) => s.parsedDoc);
  const mpdText = useStudioStore((s) => s.mpdText);
  const sceneRevision = useStudioStore((s) => s.sceneRevision);
  const activeJobId = useStudioStore((s) => s.activeJobId);
  const setActiveJobId = useStudioStore((s) => s.setActiveJobId);
  const foundationPolicy = useStudioStore((s) => s.foundationPolicy);
  const catalogLicensePolicy = useStudioStore((s) => s.catalogLicensePolicy);
  const localityPolicy = useStudioStore((s) => s.localityPolicy);
  const buildActiveInventorySnapshot = useStudioStore((s) => s.buildActiveInventorySnapshot);

  const activeSubmodelInstanceId = useStudioStore((s) => s.activeSubmodelInstanceId);
  const selectSubmodelInstance = useStudioStore((s) => s.selectSubmodelInstance);
  const lockedInstanceIds = useStudioStore((s) => s.lockedInstanceIds);
  const toggleLockSubmodel = useStudioStore((s) => s.toggleLockSubmodel);
  const applyCertifiedJobResult = useStudioStore((s) => s.applyCertifiedJobResult);
  const pendingDiff = useStudioStore((s) => s.pendingDiff);
  const acceptPendingDiff = useStudioStore((s) => s.acceptPendingDiff);
  const revertPendingDiff = useStudioStore((s) => s.revertPendingDiff);

  const [repromptText, setRepromptText] = useState<string>('taller crenellated watchtower with spire');
  const [submodelStatus, setSubmodelStatus] = useState<string>('');

  const handleSubmodelReprompt = async (editMode: 'ADD_OR_REPROMPT' | 'REPAIR_STABILIZE') => {
    const submissionCtx = captureJobSubmissionContext(useStudioStore.getState());
    setSubmodelStatus(
      editMode === 'REPAIR_STABILIZE'
        ? 'Running Hero-Locked TopoBrickKernel.repair()...'
        : `Re-prompting submodel ${activeSubmodelInstanceId || 'root'} under active inventory/policy constraints...`
    );

    const targetIds = activeSubmodelInstanceId ? [activeSubmodelInstanceId] : [];
    const siblingLockedIds = parsedDoc.leaves
      .filter((l) => (activeSubmodelInstanceId ? l.ownerSubmodelInstanceId !== activeSubmodelInstanceId : false))
      .map((l) => l.brickInstanceId);
    const mergedLocks = Array.from(new Set([...lockedInstanceIds, ...siblingLockedIds]));

    // F05: Preserve the user's active inventorySnapshot, catalogLicensePolicy, foundationPolicy, and localityPolicy!
    const payload: Record<string, unknown> = {
      request_id: `uc5-${Date.now()}-${Math.random().toString(36).slice(2, 6)}`,
      scene_id: sceneId,
      text_prompt: repromptText || 'watchtower spire',
      existing_mpd_text: mpdText,
      base_scene_revision: sceneRevision.startsWith('rev-local-') ? null : sceneRevision,
      edit_mode: editMode,
      required_cert_profile: 'CERT_IMPORTED_EDIT_STATIC',
      foundation_policy: foundationPolicy,
      baseplate_in_bom: foundationPolicy === 'CLUTCHED_BASEPLATE',
      catalog_license_policy: catalogLicensePolicy,
      locality_policy: localityPolicy,
      inventory_snapshot: buildActiveInventorySnapshot(),
      locked_instance_ids: mergedLocks,
      edit_scope: {
        target_submodel_instance_ids: targetIds,
      },
    };

    let es: EventSource | null = null;
    try {
      const resp = await studioFetch('/api/architect/jobs', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload),
      });
      if (!resp.ok) {
        const errObj = await resp.json().catch(() => ({}));
        setSubmodelStatus(`Edit request failed: ${errObj.detail || resp.status}`);
        return;
      }
      const { job_id: jobId } = await resp.json();
      setActiveJobId(jobId);

      es = openStudioEventSource(`/api/architect/jobs/${jobId}/events`);
      if (es) {
        es.onmessage = (ev) => {
          try {
            const parsed = JSON.parse(ev.data);
            if (parsed.stage && parsed.message) {
              setSubmodelStatus(`[${parsed.stage}] ${parsed.message}`);
            }
          } catch {}
        };
      }

      for (let i = 0; i < 450; i++) {
        await new Promise((r) => setTimeout(r, 120));
        const st = await studioFetch(`/api/architect/jobs/${jobId}`);
        if (!st.ok) break;
        const data = await st.json();
        if (data.state === 'TERMINAL' && data.result) {
          const res = data.result;
          setSubmodelStatus(`${res.terminal_status}: ${res.stopping_reason || ''}`);
          if (res.mpd_text) {
            applyCertifiedJobResult(res, submissionCtx, {
              label: `Submodel edit (${activeSubmodelInstanceId || 'scene'})`,
              computeDiffAgainstCurrent: true,
            });
          }
          return;
        }
      }
      setSubmodelStatus('Timed out waiting for submodel edit result.');
    } catch (err) {
      setSubmodelStatus(err instanceof Error ? err.message : String(err));
    } finally {
      es?.close();
      setActiveJobId(null);
    }
  };

  return (
    <section className="studio-panel" data-testid="submodel-tree-panel">
      <div className="panel-header">
        <h3>Modular .mpd Submodel Tree</h3>
        <span className="subtle-count">{parsedDoc.submodelInstances.length} submodels</span>
      </div>
      {lockedInstanceIds.length > 0 && (
        <div className="kv-line" data-testid="locked-instances-summary">
          <span>Locked instances ({lockedInstanceIds.length}):</span>
          <code>{lockedInstanceIds.join(', ')}</code>
        </div>
      )}

      {parsedDoc.submodelInstances.length === 0 ? (
        <div className="empty-submodels-note">
          Flat single-block model ({parsedDoc.leaves.length} bricks in <code>{parsedDoc.rootBlockName}</code>).
        </div>
      ) : (
        <ul className="submodel-list" data-testid="submodel-tree-list">
          {parsedDoc.submodelInstances.map((sub) => {
            const isSelected = activeSubmodelInstanceId === sub.submodelInstanceId;
            const isLocked =
              sub.leafBrickIds.length > 0 && sub.leafBrickIds.every((id) => lockedInstanceIds.includes(id));
            return (
              <li
                key={sub.submodelInstanceId}
                className={`submodel-item ${isSelected ? 'selected' : ''} ${isLocked ? 'locked' : ''}`}
                data-testid={`submodel-row-${sub.submodelInstanceId}`}
              >
                <button
                  type="button"
                  className="submodel-select-btn"
                  onClick={() =>
                    selectSubmodelInstance(isSelected ? null : sub.submodelInstanceId)
                  }
                  data-testid={`btn-select-submodel-${sub.submodelInstanceId}`}
                >
                  <strong>{sub.displayName}</strong>
                  <span className="submodel-meta">
                    {sub.submodelInstanceId} · {sub.leafBrickIds.length} pcs
                  </span>
                </button>
                <button
                  type="button"
                  className={`lock-btn ${isLocked ? 'locked' : ''}`}
                  onClick={() => toggleLockSubmodel(sub.submodelInstanceId)}
                  data-testid={`btn-lock-submodel-${sub.submodelInstanceId}`}
                  title="Hero-Lock submodel world SE(3) poses"
                >
                  {isLocked ? 'Locked' : 'Lock'}
                </button>
              </li>
            );
          })}
        </ul>
      )}

      {/* Single-Submodel Re-Prompt & Hero-Locked Repair */}
      <div className="submodel-reprompt-box">
        <label className="field-label">
          Scoped Co-Build / Submodel Re-Prompt ({activeSubmodelInstanceId || 'Selected Submodel'})
          <input
            type="text"
            value={repromptText}
            onChange={(e) => setRepromptText(e.target.value)}
            placeholder="e.g., taller crenellated watchtower with spire"
            data-testid="submodel-reprompt-input"
          />
        </label>
        <div className="action-row">
          <button
            type="button"
            className="secondary-btn"
            disabled={Boolean(activeJobId)}
            onClick={() => handleSubmodelReprompt('ADD_OR_REPROMPT')}
            data-testid="btn-reprompt-submodel"
          >
            {activeJobId ? 'Busy...' : 'Re-Prompt Submodel'}
          </button>
          <button
            type="button"
            className="secondary-btn"
            disabled={Boolean(activeJobId)}
            onClick={() => handleSubmodelReprompt('REPAIR_STABILIZE')}
            data-testid="btn-repair-stabilize"
          >
            Hero-Locked Repair
          </button>
        </div>
      </div>

      {pendingDiff && (
        <div className="diff-review-banner" data-testid="diff-review-banner">
          <span>
            3D Diff: <strong>+{pendingDiff.addedIds.length} added</strong> /{' '}
            <strong>-{pendingDiff.removedCount} replaced</strong>
          </span>
          <div className="diff-btn-group">
            <button
              type="button"
              className="hud-btn active"
              onClick={acceptPendingDiff}
              data-testid="btn-accept-diff"
            >
              Accept
            </button>
            <button
              type="button"
              className="hud-btn"
              onClick={revertPendingDiff}
              data-testid="btn-revert-diff"
            >
              Revert (Cmd+Z)
            </button>
          </div>
        </div>
      )}

      {submodelStatus && (
        <div className="job-stage-log" data-testid="submodel-edit-status">
          {submodelStatus}
        </div>
      )}
    </section>
  );
};
