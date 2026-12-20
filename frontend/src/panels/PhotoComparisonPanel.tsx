import React from 'react';
import { preparePhotoDataUrlForUpload } from '../api/photoDownscale';
import { useStudioStore } from '../state/useStudioStore';

interface PhotoComparisonPanelProps {
  onRebuildOpenCatalog?: () => void;
}

export const PhotoComparisonPanel: React.FC<PhotoComparisonPanelProps> = ({
  onRebuildOpenCatalog,
}) => {
  const inventoryScope = useStudioStore((s) => s.inventoryScope);
  const setInventoryScope = useStudioStore((s) => s.setInventoryScope);
  const setReferenceMode = useStudioStore((s) => s.setReferenceMode);
  const uploadedPhotoDataUrl = useStudioStore((s) => s.uploadedPhotoDataUrl);
  const uploadedPhotoFilename = useStudioStore((s) => s.uploadedPhotoFilename);
  const setUploadedPhotoDataUrl = useStudioStore((s) => s.setUploadedPhotoDataUrl);
  const cameraLockEnabled = useStudioStore((s) => s.cameraLockEnabled);
  const setCameraLockEnabled = useStudioStore((s) => s.setCameraLockEnabled);
  const reprojectionMetrics = useStudioStore((s) => s.reprojectionMetrics);
  const activeProviders = useStudioStore((s) => s.activeProviders);

  const handlePhotoSelect = (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    const chosenName = file.name;
    void (async () => {
      const dataUrl = await preparePhotoDataUrlForUpload(file);
      if (!dataUrl) return;
      // `Phase Z3.1` (`UAT-004`): attach photo & set referenceMode WITHOUT mutating inventoryScope!
      setUploadedPhotoDataUrl(dataUrl, chosenName);
      setReferenceMode('PHOTO');
      setCameraLockEnabled(true);
    })();
  };

  const photoIou = reprojectionMetrics.source_photo_silhouette_iou_2d ?? reprojectionMetrics.silhouette_iou_2d;
  const meanDe00 = reprojectionMetrics.source_photo_mean_delta_e00 ?? reprojectionMetrics.visible_pixel_mean_delta_e00;
  const dinoSim = reprojectionMetrics.dinov2_cosine_similarity;
  const kitOracleDe00 = reprojectionMetrics.oracle_kit_palette_min_delta_e00;
  const openOracleDe00 = reprojectionMetrics.open_catalog_oracle_min_delta_e00 ?? 0;
  const criticProv = activeProviders.perceptual_critic || 'pending';

  // `App. A Z3b`: Attribute colour shortfall to finite stock ONLY when oracle palette proves kit lacks hues!
  const hasVerifiedKitPaletteShortfall =
    inventoryScope === 'FINITE_KIT' &&
    typeof kitOracleDe00 === 'number' &&
    kitOracleDe00 >= 12.0 &&
    kitOracleDe00 - openOracleDe00 >= 5.0;

  return (
    <section className="studio-panel" data-testid="photo-comparison-panel">
      <div className="panel-header">
        <h3>Photo Reference &amp; Split-View (Ext-3)</h3>
        {uploadedPhotoDataUrl && (
          <button
            type="button"
            className={`hud-btn ${cameraLockEnabled ? 'active' : ''}`}
            onClick={() => setCameraLockEnabled(!cameraLockEnabled)}
            data-testid="btn-toggle-camera-lock"
          >
            {cameraLockEnabled ? 'Unlock 360° Tabletop Orbit' : 'Align to Estimated View'}
          </button>
        )}
      </div>

      <label className="field-label">
        Upload Reference Photo (.png / .jpg / .webp)
        <input
          type="file"
          accept="image/png,image/jpeg,image/webp"
          onChange={handlePhotoSelect}
          data-testid="input-upload-photo"
        />
        <span className="setting-implication-note">
          Single-photo builds synthesize a front-registered 2.5D sculptural brick relief preserving aspect &amp; silhouette openings.
        </span>
        {uploadedPhotoFilename && (
          <span className="setting-implication-note" data-testid="photo-attached-filename">
            Selected photo: <strong>{uploadedPhotoFilename}</strong>
          </span>
        )}
      </label>

      {hasVerifiedKitPaletteShortfall && (
        <div className="job-stage-log" data-testid="kit-palette-shortfall-notice">
          <span>
            Selected finite kit lacks close colour matches for this photo (kit oracle ΔE_00{' '}
            {kitOracleDe00.toFixed(1)}).{' '}
          </span>
          <button
            type="button"
            className="inline-link-btn"
            onClick={() => {
              setInventoryScope('OPEN_CATALOG');
              onRebuildOpenCatalog?.();
            }}
            data-testid="btn-rebuild-open-catalog"
          >
            Rebuild with All parts →
          </button>
        </div>
      )}

      {uploadedPhotoDataUrl && (
        <div className="photo-split-view-card" data-testid="photo-split-view">
          <div className="photo-preview-frame">
            <img
              src={uploadedPhotoDataUrl}
              alt="Uploaded reference subject"
              className="reference-photo-img"
              data-testid="img-uploaded-photo"
            />
            <div className="delight-badge">2.5D Matte + SH/Retinex De-Lighting ({criticProv})</div>
          </div>

          <div className="reprojection-metrics-grid">
            <div className="metric-box">
              <span>2D Silhouette IoU</span>
              <strong data-testid="metric-silhouette-iou">
                {photoIou !== undefined ? `${(photoIou * 100).toFixed(1)}%` : 'Pending Build'}
              </strong>
            </div>
            <div className="metric-box">
              <span>Visible ΔE_00</span>
              <strong data-testid="metric-delta-e00">
                {meanDe00 !== undefined ? meanDe00.toFixed(2) : '—'}
              </strong>
            </div>
            <div className="metric-box">
              <span>Perceptual Sim</span>
              <strong data-testid="metric-dinov2-sim">
                {dinoSim !== undefined ? dinoSim.toFixed(3) : '—'}
              </strong>
            </div>
          </div>
        </div>
      )}
    </section>
  );
};
