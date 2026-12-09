import React from 'react';
import { uploadMeshFileToServer } from './JobMonitorController';
import { PhotoComparisonPanel } from './PhotoComparisonPanel';
import { useStudioStore } from '../state/useStudioStore';

interface ReferenceAttachmentControlProps {
  expanded: boolean;
  onRebuildOpenCatalog?: () => void;
  onErrorMsg: (msg: string) => void;
}

export const ReferenceAttachmentControl: React.FC<ReferenceAttachmentControlProps> = ({
  expanded,
  onRebuildOpenCatalog,
  onErrorMsg,
}) => {
  const referenceMode = useStudioStore((s) => s.referenceMode);
  const setReferenceMode = useStudioStore((s) => s.setReferenceMode);
  const uploadedPhotoDataUrl = useStudioStore((s) => s.uploadedPhotoDataUrl);
  const uploadedPhotoFilename = useStudioStore((s) => s.uploadedPhotoFilename);
  const setUploadedPhotoDataUrl = useStudioStore((s) => s.setUploadedPhotoDataUrl);
  const uploadedMeshUploadId = useStudioStore((s) => s.uploadedMeshUploadId);
  const uploadedMeshFilename = useStudioStore((s) => s.uploadedMeshFilename);
  const setUploadedMeshAttachment = useStudioStore((s) => s.setUploadedMeshAttachment);

  const handleUploadMesh = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    try {
      const out = await uploadMeshFileToServer(file);
      if (out.ok) {
        setUploadedMeshAttachment(out.uploadId || null, file.name);
        setReferenceMode('MESH');
      } else {
        onErrorMsg(out.error);
      }
    } catch (err) {
      onErrorMsg(`Mesh upload failed: ${err instanceof Error ? err.message : String(err)}`);
    }
  };

  const activeAttachmentLabel =
    referenceMode === 'MESH' && uploadedMeshFilename
      ? `3D Mesh: ${uploadedMeshFilename}`
      : referenceMode === 'PHOTO' && (uploadedPhotoFilename || uploadedPhotoDataUrl)
      ? `Photo: ${uploadedPhotoFilename || 'reference_image'}`
      : uploadedMeshFilename
      ? `3D Mesh: ${uploadedMeshFilename}`
      : uploadedPhotoFilename
      ? `Photo: ${uploadedPhotoFilename}`
      : null;

  const handleClearAttachment = () => {
    setUploadedPhotoDataUrl(null, null);
    setUploadedMeshAttachment(null, null);
    setReferenceMode('NONE');
  };

  const showDrawer =
    expanded ||
    referenceMode !== 'NONE' ||
    Boolean(uploadedPhotoDataUrl) ||
    Boolean(uploadedMeshUploadId);

  const isMeshTabActive = referenceMode === 'MESH';

  return (
    <>
      {activeAttachmentLabel && (
        <div className="compact-kit-hint" data-testid="active-reference-badge">
          <span>
            Active reference — <strong>{activeAttachmentLabel}</strong>
          </span>
          <button
            type="button"
            className="inline-link-btn"
            onClick={handleClearAttachment}
            data-testid="btn-clear-reference"
          >
            Clear
          </button>
        </div>
      )}

      {showDrawer && (
        <div className="reference-drawer" data-testid="reference-drawer">
          <div className="mode-tab-row">
            <button
              type="button"
              className={`mode-tab ${!isMeshTabActive ? 'active' : ''}`}
              onClick={() => setReferenceMode('PHOTO')}
              data-testid="mode-tab-EXTENDED_3"
            >
              Photo Reference
            </button>
            <button
              type="button"
              className={`mode-tab ${isMeshTabActive ? 'active' : ''}`}
              onClick={() => setReferenceMode('MESH')}
              data-testid="mode-tab-UPLOADED_MESH"
            >
              3D Mesh (.stl/.obj)
            </button>
          </div>
          {isMeshTabActive ? (
            <label className="field-label">
              Upload Watertight Mesh (.stl / .obj / .ply / .off)
              <input
                type="file"
                accept=".stl,.obj,.ply,.off,.glb"
                onChange={handleUploadMesh}
                data-testid="input-upload-mesh"
              />
              {uploadedMeshFilename && (
                <span className="setting-implication-note" data-testid="mesh-attached-filename">
                  Selected mesh: <strong>{uploadedMeshFilename}</strong>
                </span>
              )}
            </label>
          ) : (
            <PhotoComparisonPanel onRebuildOpenCatalog={onRebuildOpenCatalog} />
          )}
        </div>
      )}
    </>
  );
};
