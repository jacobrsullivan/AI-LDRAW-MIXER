import React from 'react';
import {
  IntentInterpretationDTO,
  TargetFidelityDTO,
} from '../state/verifiedDocumentSlice';

interface IntentInterpretationCardProps {
  intentInterpretation: IntentInterpretationDTO | null;
  targetFidelity: TargetFidelityDTO | null;
  historicalEvidenceStatus: string | null;
  bundleVersion: string | null;
}

function describeFidelityMode(
  targetFidelity: TargetFidelityDTO | null,
  historicalStatus: string | null
): { badge: string; detail: string } {
  if (!targetFidelity) {
    if (historicalStatus === 'HISTORICAL_V3_0_NOT_RECORDED') {
      return {
        badge: 'Historical v3.0 bundle (not recorded)',
        detail:
          'Mechanical equilibrium and 5-bucket inventory conservation are verified; v3.1 target-fidelity records were not recorded in v3.0.',
      };
    }
    return {
      badge: 'No target record on current scene',
      detail: 'Generate a build or open a verified v3.1 bundle to inspect target-fidelity evidence.',
    };
  }
  switch (targetFidelity.fidelity_mode) {
    case 'REPLAYABLE_PROCEDURAL_DSL':
      return {
        badge: 'Replayable 3D procedural recipe (verified)',
        detail:
          'Target CSG mesh, LDU realization shift, and 5×5×6 LDU volumetric overlap are independently replayed during verification.',
      };
    case 'RECORDED_MEDIA_CONDITIONED':
      return {
        badge: 'Recorded at build time (source media not bundled)',
        detail:
          'Conditioned field and source-photo overlap were measured at generation time; original reference media is not embedded in the archive.',
      };
    case 'NOT_APPLICABLE':
      return {
        badge: 'Not applicable (imported scene edit)',
        detail:
          'Transactional imported LDraw scene edits verify retained-brick immutability, delta operations, and equilibrium rather than a standalone target mesh.',
      };
    default:
      return {
        badge: String(targetFidelity.fidelity_mode),
        detail: '',
      };
  }
}

export const IntentInterpretationCard: React.FC<IntentInterpretationCardProps> = ({
  intentInterpretation,
  targetFidelity,
  historicalEvidenceStatus,
  bundleVersion,
}) => {
  if (!intentInterpretation && !targetFidelity && !historicalEvidenceStatus) {
    return null;
  }

  const fidInfo = describeFidelityMode(targetFidelity, historicalEvidenceStatus);
  const tx = (targetFidelity?.winning_candidate_transformation ?? {}) as Record<string, unknown>;
  const vis = (targetFidelity?.visual_scores ?? {}) as Record<string, unknown>;

  return (
    <section
      className="studio-panel provenance-fidelity-card"
      data-testid="inspect-provenance-fidelity-card"
    >
      <div className="panel-header-row">
        <h3>Interpretation &amp; Target Fidelity</h3>
        {bundleVersion && (
          <code className="rev-badge" data-testid="inspect-bundle-version-badge">
            bundle v{bundleVersion}
          </code>
        )}
      </div>

      {intentInterpretation ? (
        <div className="provenance-block" data-testid="inspect-intent-interpretation">
          <div className="kv-line">
            <span>Match status:</span>
            <strong data-testid="inspect-match-status">{intentInterpretation.match_status}</strong>
          </div>
          <div className="kv-line">
            <span>Evidence source:</span>
            <code data-testid="inspect-evidence-source">{intentInterpretation.evidence_source}</code>
          </div>
          {intentInterpretation.accepted_archetype_id && (
            <div className="kv-line">
              <span>Accepted archetype:</span>
              <code data-testid="inspect-accepted-archetype">{intentInterpretation.accepted_archetype_id}</code>
            </div>
          )}
          {intentInterpretation.executed_target_id && (
            <div className="kv-line">
              <span>Executed target:</span>
              <code data-testid="inspect-executed-target">{intentInterpretation.executed_target_id}</code>
            </div>
          )}
          {intentInterpretation.edit_action_summary && (
            <div className="kv-line">
              <span>Edit action:</span>
              <span>{intentInterpretation.edit_action_summary}</span>
            </div>
          )}
          {Array.isArray(intentInterpretation.unchecked_modifiers) &&
            intentInterpretation.unchecked_modifiers.length > 0 && (
              <div className="kv-line" data-testid="inspect-unchecked-modifiers">
                <span>Unchecked modifiers:</span>
                <span>{intentInterpretation.unchecked_modifiers.join(', ')}</span>
              </div>
            )}
        </div>
      ) : (
        historicalEvidenceStatus && (
          <p className="muted-caption" data-testid="inspect-historical-interpretation-note">
            Historical bundle ({historicalEvidenceStatus}): prompt interpretation was not recorded in earlier bundle versions.
          </p>
        )
      )}

      <div className="provenance-block" data-testid="inspect-target-fidelity">
        <div className="kv-line">
          <span>Target fidelity:</span>
          <strong data-testid="inspect-target-fidelity-badge">{fidInfo.badge}</strong>
        </div>
        {fidInfo.detail && <p className="muted-caption">{fidInfo.detail}</p>}
        {typeof tx.transformation_source === 'string' && (
          <div className="kv-line">
            <span>Candidate transform:</span>
            <code data-testid="inspect-transformation-source">{tx.transformation_source}</code>
          </div>
        )}
        {typeof vis.target_volumetric_iou === 'number' && (
          <div className="kv-line">
            <span>3D 5×5×6 volumetric IoU:</span>
            <code>{Number(vis.target_volumetric_iou).toFixed(4)}</code>
          </div>
        )}
        {typeof vis.target_reprojection_status === 'string' && (
          <div className="kv-line">
            <span>2D target reprojection:</span>
            <code data-testid="inspect-2d-target-status">
              {vis.target_reprojection_status}
              {typeof vis.silhouette_iou_2d === 'number'
                ? ` (${Number(vis.silhouette_iou_2d).toFixed(4)})`
                : ''}
            </code>
          </div>
        )}
        {typeof vis.source_photo_status === 'string' && vis.source_photo_status !== 'NOT_APPLICABLE' && (
          <div className="kv-line">
            <span>2D source-photo IoU:</span>
            <code data-testid="inspect-2d-photo-status">
              {vis.source_photo_status}
              {typeof vis.source_photo_silhouette_iou_2d === 'number'
                ? ` (${Number(vis.source_photo_silhouette_iou_2d).toFixed(4)})`
                : ''}
            </code>
          </div>
        )}
      </div>
    </section>
  );
};
