/**
 * Transactional Document Envelope, Synchronous SHA-256 Content Identity,
 * SessionStorage Refresh Hydration & Subject Filename Derivation
 * (`frontend/src/state/documentEnvelope.ts`, `Phase Z1` / `App. A Z1`).
 */

import { parseMPDDocument } from '../ldraw-mpd/mpdParser';
import { stampMissingMixerInstanceTags } from '../ldraw-mpd/mpdSerializer';
import {
  CLEAR_VERIFICATION_FIELDS,
  type IntentInterpretationDTO,
  type InventoryFormatKind,
  type InventoryLedgerSummary,
  type InventoryScopeType,
  type ReferenceModeType,
  type StudioWorkflowMode,
  type VerifiedBundleComponents,
  type ViewportEpochDiagnostics,
  buildCertifiedJobPostLoadPatch,
  computeUiSettingsFingerprint,
  type ConstraintHashInputs,
} from './verifiedDocumentSlice';

export type DocumentOrigin = 'starter' | 'opened' | 'generated' | 'example';

const SHA256_K = new Uint32Array([
  0x428a2f98, 0x71374491, 0xb5c0fbcf, 0xe9b5dba5, 0x3956c25b, 0x59f111f1, 0x923f82a4, 0xab1c5ed5,
  0xd807aa98, 0x12835b01, 0x243185be, 0x550c7dc3, 0x72be5d74, 0x80deb1fe, 0x9bdc06a7, 0xc19bf174,
  0xe49b69c1, 0xefbe4786, 0x0fc19dc6, 0x240ca1cc, 0x2de92c6f, 0x4a7484aa, 0x5cb0a9dc, 0x76f988da,
  0x983e5152, 0xa831c66d, 0xb00327c8, 0xbf597fc7, 0xc6e00bf3, 0xd5a79147, 0x06ca6351, 0x14292967,
  0x27b70a85, 0x2e1b2138, 0x4d2c6dfc, 0x53380d13, 0x650a7354, 0x766a0abb, 0x81c2c92e, 0x92722c85,
  0xa2bfe8a1, 0xa81a664b, 0xc24b8b70, 0xc76c51a3, 0xd192e819, 0xd6990624, 0xf40e3585, 0x106aa070,
  0x19a4c116, 0x1e376c08, 0x2748774c, 0x34b0bcb5, 0x391c0cb3, 0x4ed8aa4a, 0x5b9cca4f, 0x682e6ff3,
  0x748f82ee, 0x78a5636f, 0x84c87814, 0x8cc70208, 0x90befffa, 0xa4506ceb, 0xbef9a3f7, 0xc67178f2,
]);

function rotr32(x: number, n: number): number {
  return (x >>> n) | (x << (32 - n));
}

/**
 * Pure synchronous FIPS 180-4 SHA-256 hex digest over UTF-8 bytes.
 * Used to verify content identity synchronously during store hydration and `409` writer checks.
 */
export function sha256HexSync(text: string): string {
  const bytes = new TextEncoder().encode(text);
  const bitLenHi = Math.floor((bytes.length * 8) / 0x100000000);
  const bitLenLo = (bytes.length * 8) >>> 0;
  const paddedLen = (((bytes.length + 9 + 63) >> 6) << 6);
  const buf = new Uint8Array(paddedLen);
  buf.set(bytes);
  buf[bytes.length] = 0x80;
  const view = new DataView(buf.buffer);
  view.setUint32(paddedLen - 8, bitLenHi, false);
  view.setUint32(paddedLen - 4, bitLenLo, false);

  let h0 = 0x6a09e667;
  let h1 = 0xbb67ae85;
  let h2 = 0x3c6ef372;
  let h3 = 0xa54ff53a;
  let h4 = 0x510e527f;
  let h5 = 0x9b05688c;
  let h6 = 0x1f83d9ab;
  let h7 = 0x5be0cd19;
  const w = new Uint32Array(64);

  for (let offset = 0; offset < paddedLen; offset += 64) {
    for (let i = 0; i < 16; i++) {
      w[i] = view.getUint32(offset + i * 4, false);
    }
    for (let i = 16; i < 64; i++) {
      const s0 = rotr32(w[i - 15], 7) ^ rotr32(w[i - 15], 18) ^ (w[i - 15] >>> 3);
      const s1 = rotr32(w[i - 2], 17) ^ rotr32(w[i - 2], 19) ^ (w[i - 2] >>> 10);
      w[i] = (w[i - 16] + s0 + w[i - 7] + s1) >>> 0;
    }

    let a = h0;
    let b = h1;
    let c = h2;
    let d = h3;
    let e = h4;
    let f = h5;
    let g = h6;
    let h = h7;

    for (let i = 0; i < 64; i++) {
      const S1 = rotr32(e, 6) ^ rotr32(e, 11) ^ rotr32(e, 25);
      const ch = (e & f) ^ (~e & g);
      const temp1 = (h + S1 + ch + SHA256_K[i] + w[i]) >>> 0;
      const S0 = rotr32(a, 2) ^ rotr32(a, 13) ^ rotr32(a, 22);
      const maj = (a & b) ^ (a & c) ^ (b & c);
      const temp2 = (S0 + maj) >>> 0;

      h = g;
      g = f;
      f = e;
      e = (d + temp1) >>> 0;
      d = c;
      c = b;
      b = a;
      a = (temp1 + temp2) >>> 0;
    }

    h0 = (h0 + a) >>> 0;
    h1 = (h1 + b) >>> 0;
    h2 = (h2 + c) >>> 0;
    h3 = (h3 + d) >>> 0;
    h4 = (h4 + e) >>> 0;
    h5 = (h5 + f) >>> 0;
    h6 = (h6 + g) >>> 0;
    h7 = (h7 + h) >>> 0;
  }

  return [h0, h1, h2, h3, h4, h5, h6, h7]
    .map((v) => v.toString(16).padStart(8, '0'))
    .join('');
}

export function computeStampedMpdSha256(rawMpdText: string): string {
  try {
    const stamped = stampMissingMixerInstanceTags(rawMpdText);
    return sha256HexSync(stamped.trim());
  } catch {
    return sha256HexSync(rawMpdText.trim());
  }
}

export interface TabDocumentEnvelopeV1 {
  schemaVersion: 1;
  sceneId: string;
  contentSha256: string;
  mpdText: string | null;
  quotaTruncated: boolean;
  documentFilename: string;
  documentOrigin: DocumentOrigin;
  isDirty: boolean;
  userHasEditedOrOpenedScene: boolean;
  lockedInstanceIds: string[];
  workflowMode: StudioWorkflowMode;
  inventoryScope?: InventoryScopeType;
  activePresetId: string;
  uploadedInventoryFormat: InventoryFormatKind;
  uploadedInventoryRawText: string | null;
  verifiedSceneRevision: string | null;
  verifiedUiSettingsFingerprint: string | null;
  verifiedArtifactContextSha256: string | null;
  verifiedBundleComponents: VerifiedBundleComponents | null;
  inventoryReport: InventoryLedgerSummary | null;
}

export function tabEnvelopeStorageKey(sceneId: string): string {
  return `mixer_studio_tab_envelope_v1:${sceneId}`;
}

export function persistTabEnvelopeToSessionStorage(state: {
  sceneId: string;
  mpdText: string;
  parseError: string | null;
  documentFilename: string;
  documentOrigin: DocumentOrigin;
  mutationSeq: number;
  lastSavedMutationSeq: number;
  userHasEditedOrOpenedScene: boolean;
  lockedInstanceIds: string[];
  workflowMode: StudioWorkflowMode;
  inventoryScope?: InventoryScopeType;
  activePresetId: string;
  uploadedInventoryFormat: InventoryFormatKind;
  uploadedInventoryRawText: string | null;
  verifiedSceneRevision: string | null;
  verifiedUiSettingsFingerprint: string | null;
  verifiedArtifactContextSha256: string | null;
  verifiedBundleComponents: VerifiedBundleComponents | null;
  inventoryReport: InventoryLedgerSummary | null;
}): void {
  if (typeof window === 'undefined' || !window.sessionStorage) return;
  if (state.parseError !== null) return;
  const key = tabEnvelopeStorageKey(state.sceneId);
  if (!state.userHasEditedOrOpenedScene && state.documentOrigin === 'starter' && state.mutationSeq === 0) {
    try {
      window.sessionStorage.removeItem(key);
    } catch {}
    return;
  }

  const contentSha256 = sha256HexSync(state.mpdText.trim());
  const fullEnvelope: TabDocumentEnvelopeV1 = {
    schemaVersion: 1,
    sceneId: state.sceneId,
    contentSha256,
    mpdText: state.mpdText,
    quotaTruncated: false,
    documentFilename: state.documentFilename,
    documentOrigin: state.documentOrigin,
    isDirty: state.mutationSeq !== state.lastSavedMutationSeq,
    userHasEditedOrOpenedScene: state.userHasEditedOrOpenedScene,
    lockedInstanceIds: [...state.lockedInstanceIds],
    workflowMode: state.workflowMode,
    inventoryScope: state.inventoryScope,
    activePresetId: state.activePresetId,
    uploadedInventoryFormat: state.uploadedInventoryFormat,
    uploadedInventoryRawText: state.uploadedInventoryRawText,
    verifiedSceneRevision: state.verifiedSceneRevision,
    verifiedUiSettingsFingerprint: state.verifiedUiSettingsFingerprint,
    verifiedArtifactContextSha256: state.verifiedArtifactContextSha256,
    verifiedBundleComponents: state.verifiedBundleComponents,
    inventoryReport: state.inventoryReport,
  };

  try {
    window.sessionStorage.setItem(key, JSON.stringify(fullEnvelope));
  } catch {
    // QuotaExceededError fallback (`App. A Z1.2`): store metadata + contentSha256 without inline mpdText
    try {
      const metaOnly: TabDocumentEnvelopeV1 = {
        ...fullEnvelope,
        mpdText: null,
        quotaTruncated: true,
        verifiedBundleComponents: null,
        uploadedInventoryRawText: null,
      };
      window.sessionStorage.setItem(key, JSON.stringify(metaOnly));
    } catch {}
  }
}

export type HydratedTabEnvelopeResult =
  | { kind: 'NONE' }
  | {
      kind: 'FULL_VERIFIED';
      envelope: TabDocumentEnvelopeV1;
      mpdText: string;
      parsedDoc: ReturnType<typeof parseMPDDocument>;
    }
  | {
      kind: 'QUOTA_METADATA_ONLY';
      envelope: TabDocumentEnvelopeV1;
    };

export function hydrateTabEnvelopeFromSessionStorage(sceneId: string): HydratedTabEnvelopeResult {
  if (typeof window === 'undefined' || !window.sessionStorage) {
    return { kind: 'NONE' };
  }
  try {
    const raw = window.sessionStorage.getItem(tabEnvelopeStorageKey(sceneId));
    if (!raw) return { kind: 'NONE' };
    const parsed = JSON.parse(raw) as Partial<TabDocumentEnvelopeV1>;
    if (
      parsed.schemaVersion !== 1 ||
      parsed.sceneId !== sceneId ||
      typeof parsed.contentSha256 !== 'string' ||
      parsed.contentSha256.length !== 64 ||
      typeof parsed.documentFilename !== 'string'
    ) {
      return { kind: 'NONE' };
    }
    const env = parsed as TabDocumentEnvelopeV1;
    if (typeof env.mpdText === 'string' && !env.quotaTruncated) {
      const actualSha = sha256HexSync(env.mpdText.trim());
      if (actualSha !== env.contentSha256) {
        return { kind: 'NONE' };
      }
      const doc = parseMPDDocument(env.mpdText);
      return {
        kind: 'FULL_VERIFIED',
        envelope: env,
        mpdText: env.mpdText,
        parsedDoc: doc,
      };
    }
    if (env.quotaTruncated) {
      return { kind: 'QUOTA_METADATA_ONLY', envelope: env };
    }
  } catch {}
  return { kind: 'NONE' };
}

export function sanitizeSubjectFilenameStem(raw: string): string {
  const withoutExt = raw
    .trim()
    .replace(/\.(mixer\.zip|bundle\.json|cert\.json|sidecar\.json|mpd|ldr|stl|obj|ply|off|glb|jpg|jpeg|png|webp)$/i, '');
  const stopWords = new Set(['a', 'an', 'the', 'build', 'make', 'create', 'generate', 'model', 'of', 'with']);
  const tokens = withoutExt
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, ' ')
    .trim()
    .split(/\s+/)
    .filter(Boolean);
  const filtered = tokens.filter((t) => !stopWords.has(t));
  const chosen = (filtered.length > 0 ? filtered : tokens).slice(0, 5).join('_');
  return chosen.slice(0, 48).replace(/^_+|_+$/g, '') || 'generated_model';
}

export interface SaveOperationToken {
  documentEpoch: number;
  sceneId: string;
  mutationSeqAtStart: number;
  contentSnapshot: string;
  suggestedFilename: string;
}

export function createSaveOperationToken(s: {
  documentEpoch: number;
  sceneId: string;
  mutationSeq: number;
  mpdText: string;
  documentFilename: string;
}): SaveOperationToken {
  return {
    documentEpoch: s.documentEpoch,
    sceneId: s.sceneId,
    mutationSeqAtStart: s.mutationSeq,
    contentSnapshot: s.mpdText,
    suggestedFilename: s.documentFilename || 'model.mpd',
  };
}

export function buildCompleteSaveOperationPatch(
  s: { documentEpoch: number; sceneId: string; documentFilename: string },
  token: SaveOperationToken,
  savedFilename?: string,
  attachedWritableHandle?: boolean
): {
  appliedToActiveDocument: boolean;
  patch: {
    lastSavedMutationSeq?: number;
    documentFilename?: string;
    hasWritableFileHandle?: boolean;
    fileErrorMsg?: null;
  };
} {
  if (s.documentEpoch !== token.documentEpoch || s.sceneId !== token.sceneId) {
    return { appliedToActiveDocument: false, patch: {} };
  }
  return {
    appliedToActiveDocument: true,
    patch: {
      lastSavedMutationSeq: token.mutationSeqAtStart,
      documentFilename: savedFilename ?? s.documentFilename,
      ...(attachedWritableHandle !== undefined
        ? { hasWritableFileHandle: attachedWritableHandle }
        : {}),
      fileErrorMsg: null,
    },
  };
}

export function isEditOrRepairJobResult(resultPayload: Record<string, unknown>): boolean {
  if (resultPayload.imported_edit_evidence != null) {
    return true;
  }
  if (resultPayload.cert_profile === 'CERT_IMPORTED_EDIT_STATIC') {
    return true;
  }
  const interp = resultPayload.intent_interpretation as IntentInterpretationDTO | null | undefined;
  return interp?.match_status === 'IMPORTED_SCENE_EDIT';
}

/**
 * Derive `<slug>.mpd` ONLY for fresh generative builds (`Route A` / `Route B`).
 * Returns `null` on transactional imported edits or structural repairs (`App. A Z1`)
 * so `Save MPD` continues targeting the user's opened document!
 */
export function deriveGeneratedDocumentFilename(
  resultPayload: Record<string, unknown>,
  fallbackPrompt: string,
  fallbackMediaFilename?: string | null
): string | null {
  if (isEditOrRepairJobResult(resultPayload)) {
    return null;
  }
  const interp = resultPayload.intent_interpretation as IntentInterpretationDTO | null | undefined;

  const candidateRaw =
    (typeof interp?.recognized_subject_span === 'string' && interp.recognized_subject_span.trim()) ||
    (fallbackPrompt && fallbackPrompt.trim()) ||
    (fallbackMediaFilename && fallbackMediaFilename.trim()) ||
    (typeof interp?.accepted_archetype_id === 'string' && interp.accepted_archetype_id.trim()) ||
    (typeof interp?.executed_target_id === 'string' && interp.executed_target_id.split(':').pop()?.trim()) ||
    'generated_model';

  const stem = sanitizeSubjectFilenameStem(candidateRaw);
  return `${stem}.mpd`;
}

export function computeWorkflowModePatch(
  s: { inventoryScope: InventoryScopeType; referenceMode: ReferenceModeType },
  mode: StudioWorkflowMode
) {
  if (mode === 'EXTENDED_2' || mode === 'EXTENDED_1') {
    const nextScope: InventoryScopeType = mode === 'EXTENDED_2' ? 'OPEN_CATALOG' : 'FINITE_KIT';
    const nextWf: StudioWorkflowMode =
      s.referenceMode === 'MESH' ? 'UPLOADED_MESH' : s.referenceMode === 'PHOTO' ? 'EXTENDED_3' : mode;
    return s.inventoryScope !== nextScope
      ? { workflowMode: nextWf, inventoryScope: nextScope, ...CLEAR_VERIFICATION_FIELDS }
      : { workflowMode: nextWf, inventoryScope: nextScope };
  }
  const nextRef: ReferenceModeType = mode === 'UPLOADED_MESH' ? 'MESH' : 'PHOTO';
  return { workflowMode: mode, referenceMode: nextRef };
}

export function computeInventoryScopePatch(
  s: { inventoryScope: InventoryScopeType; referenceMode: ReferenceModeType },
  scope: InventoryScopeType
) {
  const nextWf: StudioWorkflowMode =
    s.referenceMode === 'MESH'
      ? 'UPLOADED_MESH'
      : s.referenceMode === 'PHOTO'
      ? 'EXTENDED_3'
      : scope === 'OPEN_CATALOG'
      ? 'EXTENDED_2'
      : 'EXTENDED_1';
  return s.inventoryScope !== scope
    ? { inventoryScope: scope, workflowMode: nextWf, ...CLEAR_VERIFICATION_FIELDS }
    : { inventoryScope: scope, workflowMode: nextWf };
}

export function computeReferenceModePatch(
  s: { inventoryScope: InventoryScopeType },
  mode: ReferenceModeType
) {
  const nextWf: StudioWorkflowMode =
    mode === 'MESH'
      ? 'UPLOADED_MESH'
      : mode === 'PHOTO'
      ? 'EXTENDED_3'
      : s.inventoryScope === 'OPEN_CATALOG'
      ? 'EXTENDED_2'
      : 'EXTENDED_1';
  return { referenceMode: mode, workflowMode: nextWf };
}

export function buildCertifiedJobEnvelopePatch(
  resultPayload: Record<string, unknown>,
  promptText: string,
  mediaFilename: string | null,
  currentDocumentEpoch: number
) {
  const derivedFreshFilename = deriveGeneratedDocumentFilename(resultPayload, promptText, mediaFilename);
  return {
    ...buildCertifiedJobPostLoadPatch(resultPayload),
    ...(derivedFreshFilename !== null
      ? {
          documentEpoch: currentDocumentEpoch + 1,
          documentFilename: derivedFreshFilename,
          documentOrigin: 'generated' as DocumentOrigin,
          hasWritableFileHandle: false,
          pendingQuotaEnvelope: null,
        }
      : {}),
  };
}

export function toggleLockIds(currentLocked: string[], targetIds: string[]): string[] {
  const lockedSet = new Set(currentLocked);
  const allLocked = targetIds.length > 0 && targetIds.every((id) => lockedSet.has(id));
  targetIds.forEach((id) => (allLocked ? lockedSet.delete(id) : lockedSet.add(id)));
  return Array.from(lockedSet);
}

export function buildSyncServerRevisionPatch(
  s: ConstraintHashInputs & {
    sceneRevision: string;
    viewportDiagnostics: ViewportEpochDiagnostics;
    verifiedSceneRevision: string | null;
    verifiedUiSettingsFingerprint: string | null;
    verifiedArtifactContextSha256: string | null;
  },
  serverRevision: string,
  authoritativeRevision?: string
) {
  return {
    sceneRevision: serverRevision,
    lastKnownServerRevision: authoritativeRevision ?? serverRevision,
    starterSyncState: 'SYNCED' as const,
    sessionSyncState: 'SYNCED' as const,
    sessionSyncErrorMsg: null,
    viewportDiagnostics:
      s.viewportDiagnostics.sceneRevision === s.sceneRevision
        ? { ...s.viewportDiagnostics, sceneRevision: serverRevision }
        : s.viewportDiagnostics,
    verifiedSceneRevision:
      s.verifiedSceneRevision &&
      s.verifiedSceneRevision === s.sceneRevision &&
      s.verifiedUiSettingsFingerprint === computeUiSettingsFingerprint(s) &&
      s.verifiedArtifactContextSha256 !== null
        ? serverRevision
        : s.verifiedSceneRevision,
  };
}
