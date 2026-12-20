/**
 * Verified Document Continuity, Custom Kit + Lock Restoration & History Snapshot Helpers
 * (`frontend/src/state/verifiedDocumentSlice.ts`, `Phase Y3.3` & `Phase Y5.2`).
 *
 * Preserves full `VerifiedConstraintContext` (`PRESET_SET`, `REBRICKABLE_CSV`, `BRICKLINK_XML`,
 * `LDR_MPD`, and custom `DICT` finite inventories + `locked_instance_ids`), `verified_bundle_components`
 * (for loose-companion & `.mixer.zip` re-export when the producing `job_id` is absent),
 * `IntentInterpretation` / `TargetFidelityRecord` provenance, and snapshot undo/redo bindings.
 */

import { ParsedMPDDocument, parseMPDDocument } from '../ldraw-mpd/mpdParser';
import { stampMissingMixerInstanceTags } from '../ldraw-mpd/mpdSerializer';
import type { ViewportEpochDiagnostics } from '../core-viewer/three/viewportLoadTracker';

export type { ViewportEpochDiagnostics };

export type RigidGizmoMode = 'translate' | 'rotate';
export type StudioWorkflowMode = 'EXTENDED_1' | 'EXTENDED_2' | 'EXTENDED_3' | 'UPLOADED_MESH';
export type InventoryScopeType = 'FINITE_KIT' | 'OPEN_CATALOG';
export type ReferenceModeType = 'NONE' | 'PHOTO' | 'MESH';
export type ScalePresetType = 'AUTO' | 'MINI' | 'CALIBRATED' | 'MAX_HOLLOW_SHELL' | 'MEGASTRUCTURE';
export type SurfaceStyleType = 'CLASSIC_STUDDED' | 'SMOOTH_STUDLESS';
export type FoundationPolicyType = 'TABLE_FRICTION_ONLY' | 'CLUTCHED_BASEPLATE';
export type CatalogLicenseType = 'FULL_COMPILED_CATALOG' | 'ATTRIBUTION_ONLY_CATALOG';
export type LocalityPolicyType = 'LOCAL_ONLY' | 'OFFLINE';
export type SceneCertState =
  | 'CERTIFIED_STABLE'
  | 'UNSTABLE'
  | 'INVALID_SCENE_GEOMETRY'
  | 'EMPTY_SCENE'
  | 'UNCHECKED';
export type StarterSyncState = 'PENDING' | 'SYNCED' | 'FAILED';
export type StudioWorkspaceTab = 'build' | 'settings' | 'inspect';
export type ViewportDisplayMode =
  | 'WEBGL_OK'
  | 'SIMPLIFIED_NO_WEBGL'
  | 'ZERO_DRAWABLE_PARTS'
  | 'PARTIAL_GEOMETRY';
export type ErrorFocusTarget = 'open' | 'save' | 'build' | null;

export type InventoryFormatKind =
  | 'LDR_MPD'
  | 'REBRICKABLE_CSV'
  | 'BRICKLINK_XML'
  | 'PRESET_SET'
  | 'DICT';

export interface VerifiedBundleComponents {
  bundle_version: string;
  mpd_text: string;
  cert_json_text: string;
  sidecar_json_text: string;
  bundle_json_text: string;
}

export interface IntentInterpretationDTO {
  raw_prompt: string;
  canonical_prompt_sha256: string;
  match_status: string;
  evidence_source: string;
  recognized_subject_span?: string | null;
  accepted_archetype_id?: string | null;
  executed_target_id?: string | null;
  assumed_interpretation_summary?: string;
  edit_action_summary?: string | null;
  requested_motion?: string;
  accepted_static_interpretation?: boolean;
  checked_requirements?: string[];
  unchecked_modifiers?: string[];
  proposed_alternatives?: string[];
}

export interface TargetFidelityDTO {
  fidelity_mode: 'REPLAYABLE_PROCEDURAL_DSL' | 'RECORDED_MEDIA_CONDITIONED' | 'NOT_APPLICABLE' | string;
  delivered_mpd_sha256: string;
  target_identifier?: string;
  coordinate_convention?: Record<string, unknown>;
  caller_target_spec?: Record<string, unknown>;
  winning_candidate_transformation?: Record<string, unknown>;
  replay_recipe_dsl_json?: string | null;
  overlap_threshold_policy?: Record<string, number>;
  visual_scores?: Record<string, unknown>;
}

export interface FailedJobRequestSnapshot {
  scalePreset: ScalePresetType;
  foundationPolicy: FoundationPolicyType;
  inventoryScope: InventoryScopeType;
  inventoryMode: string;
}

export interface LastTerminalJobInfo {
  jobId: string;
  terminalStatus: string;
  stoppingReason: string;
  budgetExhaustionKind: string | null;
  requestedDims: [number, number, number] | null;
  achievedDims: [number, number, number] | null;
  detachedArtifactAvailable: boolean;
  datAlignmentStatus: string;
  physicalValidationStatus: string;
  landmarkNotes: string[];
  quarantinedMoldsSkipped: string[];
  providerSelectionDiagnostics: Record<string, unknown>;
  vlmEvaluated: boolean;
  failedRequestSnapshot?: FailedJobRequestSnapshot | null;
  intentInterpretation?: IntentInterpretationDTO | null;
}

export interface InventoryLedgerSummary {
  mode: string;
  is_total_stock?: boolean;
  supplied: Record<string, number>;
  usable_under_policy: Record<string, number>;
  reserved: Record<string, number>;
  used: Record<string, number>;
  remaining: Record<string, number>;
}

export interface CameraRegistrationInfo {
  projection_type: string;
  view_dir_ldu: [number, number, number];
  grounding_confidence?: number;
}

export interface DiffHighlightSummary {
  addedIds: string[];
  removedCount: number;
  previousMpdText: string | null;
}

export interface HistorySnapshot {
  label: string;
  mpdText: string;
  sceneRevision: string;
  verifiedSceneRevision: string | null;
  verifiedConstraintHash: string | null;
  verifiedUiSettingsFingerprint: string | null;
  verifiedArtifactContextSha256: string | null;
  verifiedBundleComponents: VerifiedBundleComponents | null;
  certifiedBundleResultForExport: Record<string, unknown> | null;
  certifiedBundleJobId: string | null;
  intentInterpretation: IntentInterpretationDTO | null;
  targetFidelity: TargetFidelityDTO | null;
  historicalEvidenceStatus: string | null;
  bundleVersion: string | null;
  lockedInstanceIds: string[];
  inventoryReport: InventoryLedgerSummary | null;
  coreSkinExposureMap: Record<string, 'EXTERIOR_SKIN' | 'OCCLUDED_CORE'>;
  utilizationByInstanceId: Record<string, number>;
  utilizationAvailable: boolean;
  reprojectionMetrics: Record<string, number>;
  activeProviders: Record<string, string>;
}

export interface ConstraintHashInputs {
  workflowMode: StudioWorkflowMode;
  inventoryScope?: InventoryScopeType;
  foundationPolicy: FoundationPolicyType;
  catalogLicensePolicy: CatalogLicenseType;
  localityPolicy?: LocalityPolicyType;
  allowHiddenFiller: boolean;
  allowFootprintSplits: boolean;
  uploadedInventoryFormat: InventoryFormatKind;
  activePresetId: string;
  uploadedInventoryRawText: string | null;
  lockedInstanceIds?: string[];
}

export interface JobSubmissionContext {
  submittedRevision: string;
  submittedUiSettingsFingerprint: string;
  submittedMpdText?: string;
}

export const INITIAL_STARTER_MPD = `0 FILE courtyard_keep.ldr
0 !MIXER_INST sub_walls_0
1 71 0 0 0 1 0 0 0 1 0 0 0 1 curtain_walls.ldr
0 !MIXER_INST sub_tower_0
1 72 20 -48 0 1 0 0 0 1 0 0 0 1 single_watchtower.ldr
0 NOFILE

0 FILE curtain_walls.ldr
0 !MIXER_INST inst_00001
1 71 10 -24 30 0 0 -1 0 1 0 1 0 0 3001.dat
0 !MIXER_INST inst_00002
1 71 50 -24 30 0 0 -1 0 1 0 1 0 0 3001.dat
0 STEP
0 !MIXER_INST inst_00003
1 71 30 -48 30 0 0 -1 0 1 0 1 0 0 3001.dat
0 NOFILE

0 FILE single_watchtower.ldr
0 !MIXER_INST inst_00004
1 72 10 -24 10 0 0 -1 0 1 0 1 0 0 3003.dat
0 STEP
0 !MIXER_INST inst_00005
1 4 0 -48 10 0 0 -1 0 1 0 1 0 0 3039.dat
0 NOFILE
`;

export const CLEAR_VERIFICATION_FIELDS = {
  verifiedSceneRevision: null,
  verifiedConstraintHash: null,
  verifiedUiSettingsFingerprint: null,
  verifiedArtifactContextSha256: null,
} as const;

export function fnv1aHex(raw: string): string {
  let h = 2166136261;
  for (let i = 0; i < raw.length; i++) {
    h ^= raw.charCodeAt(i);
    h = Math.imul(h, 16777619);
  }
  return (h >>> 0).toString(16).padStart(8, '0');
}

export function computeClientRevision(mpdText: string): string {
  return `rev-local-${fnv1aHex(mpdText.trim())}`;
}

export function resolveEffectiveInventoryScope(s: {
  workflowMode: StudioWorkflowMode;
  inventoryScope?: InventoryScopeType;
}): InventoryScopeType {
  if (s.inventoryScope) return s.inventoryScope;
  return s.workflowMode === 'EXTENDED_2' ? 'OPEN_CATALOG' : 'FINITE_KIT';
}

export function computeUiSettingsFingerprint(s: ConstraintHashInputs): string {
  const invMode = resolveEffectiveInventoryScope(s) === 'OPEN_CATALOG' ? 'OPEN_CATALOG' : 'FINITE_COLORED';
  const invIdentity =
    invMode === 'OPEN_CATALOG'
      ? 'OPEN'
      : s.uploadedInventoryFormat !== 'PRESET_SET' && s.uploadedInventoryRawText
      ? `${s.uploadedInventoryFormat}:${fnv1aHex(s.uploadedInventoryRawText)}`
      : `PRESET:${s.activePresetId}`;
  const sortedLocks = Array.from(
    new Set((s.lockedInstanceIds ?? []).map((x) => x.trim()).filter(Boolean))
  ).sort();
  const canonical = JSON.stringify({
    invMode,
    invIdentity,
    foundationPolicy: s.foundationPolicy,
    catalogLicensePolicy: s.catalogLicensePolicy,
    localityPolicy: s.localityPolicy ?? 'LOCAL_ONLY',
    allowHiddenFiller: s.allowHiddenFiller,
    allowFootprintSplits: s.allowFootprintSplits,
    lockedInstanceIds: sortedLocks,
  });
  return `uifp-${fnv1aHex(canonical)}`;
}

export const computeConstraintContextHash = computeUiSettingsFingerprint;

export function captureJobSubmissionContext(
  s: { sceneRevision: string; mpdText?: string } & ConstraintHashInputs
): JobSubmissionContext {
  return {
    submittedRevision: s.sceneRevision,
    submittedUiSettingsFingerprint: computeUiSettingsFingerprint(s),
    submittedMpdText: s.mpdText,
  };
}

export function isSceneCurrentlyVerified(
  s: {
    parseError: string | null;
    inventoryReport: InventoryLedgerSummary | null;
    sceneRevision: string;
    verifiedSceneRevision: string | null;
    verifiedUiSettingsFingerprint: string | null;
    verifiedArtifactContextSha256: string | null;
  } & ConstraintHashInputs
): boolean {
  if (s.parseError !== null || s.inventoryReport === null) return false;
  if (!s.verifiedSceneRevision || s.verifiedSceneRevision !== s.sceneRevision) return false;
  if (!s.verifiedUiSettingsFingerprint || !s.verifiedArtifactContextSha256) return false;
  if (s.verifiedArtifactContextSha256.length !== 64) return false;
  return s.verifiedUiSettingsFingerprint === computeUiSettingsFingerprint(s);
}

export function isDocumentDirty(s: { mutationSeq: number; lastSavedMutationSeq: number }): boolean {
  return s.mutationSeq !== s.lastSavedMutationSeq;
}

export function getOrCreateTabSceneId(): string {
  try {
    if (typeof window !== 'undefined' && window.sessionStorage) {
      const existing = window.sessionStorage.getItem('mixer_studio_scene_id');
      if (existing) return existing;
      const rand =
        typeof crypto !== 'undefined' && typeof crypto.randomUUID === 'function'
          ? crypto.randomUUID().slice(0, 12)
          : Math.random().toString(36).slice(2, 14);
      const created = `studio-tab-${rand}`;
      window.sessionStorage.setItem('mixer_studio_scene_id', created);
      return created;
    }
  } catch {}
  return `studio-mem-${Math.random().toString(36).slice(2, 10)}`;
}

export function buildInventorySnapshotPayload(s: {
  workflowMode: StudioWorkflowMode;
  inventoryScope?: InventoryScopeType;
  allowHiddenFiller: boolean;
  allowFootprintSplits: boolean;
  uploadedInventoryFormat: InventoryFormatKind;
  uploadedInventoryRawText: string | null;
  activePresetId: string;
  isTotalStock: boolean;
  allowMoldAliasSubstitution: boolean;
  dictInventoryMode: 'FINITE_COLORED' | 'FINITE_SHAPE_ONLY';
  dictColoredCounts: Record<string, number>;
  dictShapeCounts: Record<string, number>;
}): Record<string, unknown> {
  if (resolveEffectiveInventoryScope(s) === 'OPEN_CATALOG') {
    return {
      mode: 'OPEN_CATALOG',
      allow_hidden_color_substitution: s.allowHiddenFiller,
      allow_same_footprint_split: s.allowFootprintSplits,
    };
  }
  if (s.uploadedInventoryFormat === 'DICT') {
    return {
      mode: s.dictInventoryMode,
      format_kind: 'DICT',
      colored_counts: s.dictColoredCounts,
      shape_counts: s.dictShapeCounts,
      is_total_stock: s.isTotalStock,
      allow_mold_alias_substitution: s.allowMoldAliasSubstitution,
      allow_hidden_color_substitution: s.allowHiddenFiller,
      allow_same_footprint_split: s.allowFootprintSplits,
    };
  }
  if (s.uploadedInventoryFormat !== 'PRESET_SET' && s.uploadedInventoryRawText) {
    return {
      mode: 'FINITE_COLORED',
      format_kind: s.uploadedInventoryFormat,
      raw_payload: s.uploadedInventoryRawText,
      is_total_stock: s.isTotalStock,
      allow_mold_alias_substitution: s.allowMoldAliasSubstitution,
      allow_hidden_color_substitution: s.allowHiddenFiller,
      allow_same_footprint_split: s.allowFootprintSplits,
    };
  }
  return {
    mode: 'FINITE_COLORED',
    format_kind: 'PRESET_SET',
    preset_id: s.activePresetId,
    is_total_stock: s.isTotalStock,
    allow_mold_alias_substitution: s.allowMoldAliasSubstitution,
    allow_hidden_color_substitution: s.allowHiddenFiller,
    allow_same_footprint_split: s.allowFootprintSplits,
  };
}

export function captureHistorySnapshot(
  state: Omit<HistorySnapshot, 'label'>,
  label: string
): HistorySnapshot {
  return {
    label,
    mpdText: state.mpdText,
    sceneRevision: state.sceneRevision,
    verifiedSceneRevision: state.verifiedSceneRevision,
    verifiedConstraintHash: state.verifiedConstraintHash,
    verifiedUiSettingsFingerprint: state.verifiedUiSettingsFingerprint,
    verifiedArtifactContextSha256: state.verifiedArtifactContextSha256,
    verifiedBundleComponents: state.verifiedBundleComponents ? { ...state.verifiedBundleComponents } : null,
    certifiedBundleResultForExport: state.certifiedBundleResultForExport,
    certifiedBundleJobId: state.certifiedBundleJobId,
    intentInterpretation: state.intentInterpretation,
    targetFidelity: state.targetFidelity,
    historicalEvidenceStatus: state.historicalEvidenceStatus,
    bundleVersion: state.bundleVersion,
    lockedInstanceIds: [...state.lockedInstanceIds],
    inventoryReport: state.inventoryReport,
    coreSkinExposureMap: { ...state.coreSkinExposureMap },
    utilizationByInstanceId: { ...state.utilizationByInstanceId },
    utilizationAvailable: state.utilizationAvailable,
    reprojectionMetrics: { ...state.reprojectionMetrics },
    activeProviders: { ...state.activeProviders },
  };
}

export interface RestoredVerifiedContextConfig {
  workflowMode: 'EXTENDED_1' | 'EXTENDED_2';
  foundationPolicy?: 'TABLE_FRICTION_ONLY' | 'CLUTCHED_BASEPLATE';
  catalogLicensePolicy?: 'FULL_COMPILED_CATALOG' | 'ATTRIBUTION_ONLY_CATALOG';
  allowHiddenFiller?: boolean;
  allowFootprintSplits?: boolean;
  isTotalStock: boolean;
  allowMoldAliasSubstitution: boolean;
  inventoryFormat: InventoryFormatKind;
  presetId: string;
  rawInventoryText: string | null;
  dictInventoryMode: 'FINITE_COLORED' | 'FINITE_SHAPE_ONLY';
  dictColoredCounts: Record<string, number>;
  dictShapeCounts: Record<string, number>;
  lockedInstanceIds: string[];
}

export function extractRestoredContextFromVerifiedBundle(
  ctx: Record<string, unknown> | null | undefined,
  currentPresetId: string
): RestoredVerifiedContextConfig | null {
  if (!ctx || typeof ctx !== 'object') {
    return null;
  }

  const foundationPolicy =
    ctx.foundation_policy === 'TABLE_FRICTION_ONLY' || ctx.foundation_policy === 'CLUTCHED_BASEPLATE'
      ? ctx.foundation_policy
      : undefined;
  const catalogLicensePolicy =
    ctx.catalog_license_policy === 'FULL_COMPILED_CATALOG' ||
    ctx.catalog_license_policy === 'ATTRIBUTION_ONLY_CATALOG'
      ? ctx.catalog_license_policy
      : undefined;

  const rawLocks = Array.isArray(ctx.locked_instance_ids) ? ctx.locked_instance_ids : [];
  const lockedInstanceIds = Array.from(
    new Set(rawLocks.map((v) => String(v || '').trim()).filter(Boolean))
  ).sort();

  const invSnap = (ctx.inventory_input_snapshot ?? {}) as Record<string, unknown>;
  const modeStr = String(invSnap.mode ?? 'OPEN_CATALOG');
  const allowHiddenFiller =
    typeof invSnap.allow_hidden_color_substitution === 'boolean'
      ? invSnap.allow_hidden_color_substitution
      : undefined;
  const allowFootprintSplits =
    typeof invSnap.allow_same_footprint_split === 'boolean'
      ? invSnap.allow_same_footprint_split
      : undefined;
  const isTotalStock = typeof invSnap.is_total_stock === 'boolean' ? invSnap.is_total_stock : true;
  const allowMoldAliasSubstitution =
    typeof invSnap.allow_mold_alias_substitution === 'boolean'
      ? invSnap.allow_mold_alias_substitution
      : true;

  if (modeStr === 'OPEN_CATALOG') {
    return {
      workflowMode: 'EXTENDED_2',
      foundationPolicy,
      catalogLicensePolicy,
      allowHiddenFiller,
      allowFootprintSplits,
      isTotalStock,
      allowMoldAliasSubstitution,
      inventoryFormat: 'PRESET_SET',
      presetId: currentPresetId,
      rawInventoryText: null,
      dictInventoryMode: 'FINITE_COLORED',
      dictColoredCounts: {},
      dictShapeCounts: {},
      lockedInstanceIds,
    };
  }

  const fmtRaw = String(invSnap.format_kind ?? 'PRESET_SET');
  if (fmtRaw === 'PRESET_SET' && typeof invSnap.preset_id === 'string' && invSnap.preset_id) {
    return {
      workflowMode: 'EXTENDED_1',
      foundationPolicy,
      catalogLicensePolicy,
      allowHiddenFiller,
      allowFootprintSplits,
      isTotalStock,
      allowMoldAliasSubstitution,
      inventoryFormat: 'PRESET_SET',
      presetId: invSnap.preset_id,
      rawInventoryText: null,
      dictInventoryMode: 'FINITE_COLORED',
      dictColoredCounts: {},
      dictShapeCounts: {},
      lockedInstanceIds,
    };
  }

  if (
    (fmtRaw === 'REBRICKABLE_CSV' || fmtRaw === 'BRICKLINK_XML' || fmtRaw === 'LDR_MPD') &&
    typeof invSnap.raw_payload === 'string'
  ) {
    return {
      workflowMode: 'EXTENDED_1',
      foundationPolicy,
      catalogLicensePolicy,
      allowHiddenFiller,
      allowFootprintSplits,
      isTotalStock,
      allowMoldAliasSubstitution,
      inventoryFormat: fmtRaw,
      presetId: currentPresetId,
      rawInventoryText: invSnap.raw_payload,
      dictInventoryMode: 'FINITE_COLORED',
      dictColoredCounts: {},
      dictShapeCounts: {},
      lockedInstanceIds,
    };
  }

  const colRaw = (invSnap.colored_counts ?? {}) as Record<string, unknown>;
  const shpRaw = (invSnap.shape_counts ?? {}) as Record<string, unknown>;
  const dictColoredCounts: Record<string, number> = {};
  for (const k of Object.keys(colRaw).sort()) {
    const n = Number(colRaw[k]);
    if (Number.isFinite(n) && n >= 0) {
      dictColoredCounts[k] = Math.trunc(n);
    }
  }
  const dictShapeCounts: Record<string, number> = {};
  for (const k of Object.keys(shpRaw).sort()) {
    const n = Number(shpRaw[k]);
    if (Number.isFinite(n) && n >= 0) {
      dictShapeCounts[k] = Math.trunc(n);
    }
  }
  const canonicalJson = JSON.stringify({
    mode: modeStr === 'FINITE_SHAPE_ONLY' ? 'FINITE_SHAPE_ONLY' : 'FINITE_COLORED',
    colored_counts: dictColoredCounts,
    shape_counts: dictShapeCounts,
    is_total_stock: isTotalStock,
    allow_mold_alias_substitution: allowMoldAliasSubstitution,
  });

  return {
    workflowMode: 'EXTENDED_1',
    foundationPolicy,
    catalogLicensePolicy,
    allowHiddenFiller,
    allowFootprintSplits,
    isTotalStock,
    allowMoldAliasSubstitution,
    inventoryFormat: 'DICT',
    presetId: currentPresetId,
    rawInventoryText: canonicalJson,
    dictInventoryMode: modeStr === 'FINITE_SHAPE_ONLY' ? 'FINITE_SHAPE_ONLY' : 'FINITE_COLORED',
    dictColoredCounts,
    dictShapeCounts,
    lockedInstanceIds,
  };
}

export interface OpenModelDocumentOptions {
  hasWritableHandle?: boolean;
  documentOrigin?: 'starter' | 'opened' | 'generated' | 'example';
  verifiedSceneRevision?: string | null;
  verifiedUiSettingsFingerprint?: string | null;
  verifiedArtifactContextSha256?: string | null;
  lockedInstanceIds?: string[];
  inventoryReport?: InventoryLedgerSummary | null;
  coreSkinExposureMap?: Record<string, 'EXTERIOR_SKIN' | 'OCCLUDED_CORE'>;
  activeProviders?: Record<string, string>;
  datAlignmentStatus?: string;
  verifiedBundleComponents?: VerifiedBundleComponents | null;
  certifiedBundleResultForExport?: Record<string, unknown> | null;
  intentInterpretation?: IntentInterpretationDTO | null;
  targetFidelity?: TargetFidelityDTO | null;
  historicalEvidenceStatus?: string | null;
  bundleVersion?: string | null;
}

export interface LoadMPDSceneOptions {
  label?: string;
  atomicOpen?: boolean;
  sceneRevision?: string;
  verifiedSceneRevision?: string | null;
  verifiedUiSettingsFingerprint?: string | null;
  verifiedArtifactContextSha256?: string | null;
  expectedCurrentRevision?: string;
  expectedCurrentMpdText?: string;
  recordHistory?: boolean;
  coreSkinExposureMap?: Record<string, 'EXTERIOR_SKIN' | 'OCCLUDED_CORE'>;
  inventoryReport?: InventoryLedgerSummary | null;
  cameraRegistration?: CameraRegistrationInfo | null;
  reprojectionMetrics?: Record<string, number>;
  activeProviders?: Record<string, string>;
  computeDiffAgainstCurrent?: boolean;
  autoFitCamera?: boolean;
  markCleanAsOpened?: boolean;
  markUserEdited?: boolean;
}

export function buildOpenDocumentPostLoadPatch(
  filename: string,
  curSceneRevision: string,
  nextLocks: string[],
  opts: OpenModelDocumentOptions
) {
  const shouldBindVerified = Boolean(
    opts.verifiedUiSettingsFingerprint &&
      opts.verifiedArtifactContextSha256 &&
      opts.verifiedArtifactContextSha256.length === 64
  );
  return {
    documentFilename: filename,
    hasWritableFileHandle: Boolean(opts.hasWritableHandle),
    undoStack: [] as HistorySnapshot[],
    redoStack: [] as HistorySnapshot[],
    pendingDiff: null,
    selectedBrickIds: [] as string[],
    activeSubmodelInstanceId: null,
    lockedInstanceIds: nextLocks,
    fileErrorMsg: null,
    verifiedBundleComponents: shouldBindVerified ? opts.verifiedBundleComponents ?? null : null,
    certifiedBundleResultForExport: shouldBindVerified ? opts.certifiedBundleResultForExport ?? null : null,
    certifiedBundleJobId: null,
    intentInterpretation: opts.intentInterpretation ?? null,
    targetFidelity: opts.targetFidelity ?? null,
    historicalEvidenceStatus: opts.historicalEvidenceStatus ?? null,
    bundleVersion: opts.bundleVersion ?? null,
    verifiedSceneRevision: shouldBindVerified ? curSceneRevision : null,
    verifiedConstraintHash: shouldBindVerified ? opts.verifiedUiSettingsFingerprint! : null,
    verifiedUiSettingsFingerprint: shouldBindVerified ? opts.verifiedUiSettingsFingerprint! : null,
    verifiedArtifactContextSha256: shouldBindVerified ? opts.verifiedArtifactContextSha256! : null,
    lastTerminalJob: opts.datAlignmentStatus
      ? ({
          jobId: 'opened-bundle',
          terminalStatus: 'SUCCEEDED',
          stoppingReason: `Opened verified bundle (${filename}).`,
          budgetExhaustionKind: null,
          requestedDims: null,
          achievedDims: null,
          detachedArtifactAvailable: false,
          datAlignmentStatus: opts.datAlignmentStatus,
          physicalValidationStatus: 'UNKNOWN',
          landmarkNotes: [],
          quarantinedMoldsSkipped: [],
          providerSelectionDiagnostics: {},
          vlmEvaluated: false,
        } satisfies LastTerminalJobInfo)
      : null,
  };
}

export function buildCertifiedJobPostLoadPatch(resultPayload: Record<string, unknown>) {
  const rawComps = resultPayload.verified_bundle_components as VerifiedBundleComponents | null | undefined;
  const validComps =
    rawComps &&
    typeof rawComps.mpd_text === 'string' &&
    typeof rawComps.cert_json_text === 'string' &&
    typeof rawComps.sidecar_json_text === 'string' &&
    typeof rawComps.bundle_json_text === 'string'
      ? rawComps
      : null;
  return {
    verifiedBundleComponents: validComps,
    certifiedBundleResultForExport: resultPayload,
    certifiedBundleJobId: typeof resultPayload.job_id === 'string' ? resultPayload.job_id : null,
    intentInterpretation:
      (resultPayload.intent_interpretation as IntentInterpretationDTO | null | undefined) ?? null,
    targetFidelity: (resultPayload.target_fidelity as TargetFidelityDTO | null | undefined) ?? null,
    historicalEvidenceStatus: null,
    bundleVersion: '3.1',
  };
}

export function restoreHistorySnapshotPatch(
  state: ConstraintHashInputs & { mutationSeq: number },
  snap: HistorySnapshot,
  nextUndo: HistorySnapshot[],
  nextRedo: HistorySnapshot[]
) {
  const nextDoc = parseMPDDocument(snap.mpdText);
  const currentUiFp = computeUiSettingsFingerprint({
    ...state,
    lockedInstanceIds: [...snap.lockedInstanceIds],
  });
  const ctxMatches =
    snap.verifiedUiSettingsFingerprint !== null &&
    snap.verifiedArtifactContextSha256 !== null &&
    snap.verifiedSceneRevision === snap.sceneRevision &&
    snap.verifiedUiSettingsFingerprint === currentUiFp;
  return {
    mpdText: snap.mpdText,
    parsedDoc: nextDoc,
    parseError: null,
    sceneRevision: snap.sceneRevision,
    verifiedSceneRevision: ctxMatches ? snap.verifiedSceneRevision : null,
    verifiedConstraintHash: ctxMatches ? snap.verifiedUiSettingsFingerprint : null,
    verifiedUiSettingsFingerprint: ctxMatches ? snap.verifiedUiSettingsFingerprint : null,
    verifiedArtifactContextSha256: ctxMatches ? snap.verifiedArtifactContextSha256 : null,
    verifiedBundleComponents: ctxMatches ? snap.verifiedBundleComponents : null,
    certifiedBundleResultForExport: ctxMatches ? snap.certifiedBundleResultForExport : null,
    certifiedBundleJobId: ctxMatches ? snap.certifiedBundleJobId : null,
    intentInterpretation: snap.intentInterpretation,
    targetFidelity: snap.targetFidelity,
    historicalEvidenceStatus: snap.historicalEvidenceStatus,
    bundleVersion: snap.bundleVersion,
    lockedInstanceIds: [...snap.lockedInstanceIds],
    inventoryReport: snap.inventoryReport,
    coreSkinExposureMap: { ...snap.coreSkinExposureMap },
    utilizationByInstanceId: { ...snap.utilizationByInstanceId },
    utilizationAvailable: snap.utilizationAvailable,
    reprojectionMetrics: { ...snap.reprojectionMetrics },
    activeProviders: { ...snap.activeProviders },
    currentBuildStep: nextDoc.totalBuildSteps - 1,
    mutationSeq: state.mutationSeq + 1,
    userHasEditedOrOpenedScene: true,
    undoStack: nextUndo,
    redoStack: nextRedo,
    pendingDiff: null,
  };
}

export function buildLoadMPDSceneTransition<
  S extends ConstraintHashInputs &
    Omit<HistorySnapshot, 'label'> & {
      parsedDoc: ParsedMPDDocument;
      lastKnownServerRevision: string;
      mutationSeq: number;
      lastSavedMutationSeq: number;
      userHasEditedOrOpenedScene: boolean;
      cameraAutoFitNonce: number;
      cameraRegistration: CameraRegistrationInfo | null;
      cameraLockEnabled: boolean;
      undoStack: HistorySnapshot[];
      redoStack: HistorySnapshot[];
    },
>(
  state: S,
  rawMpdText: string,
  opts: LoadMPDSceneOptions
): { ok: true; patch: Record<string, unknown> } | { ok: false; patch: Record<string, unknown> } {
  const promotedSameLocalScene =
    typeof opts.expectedCurrentMpdText === 'string' &&
    typeof opts.expectedCurrentRevision === 'string' &&
    opts.expectedCurrentRevision.startsWith('rev-local-') &&
    !state.sceneRevision.startsWith('rev-local-') &&
    state.mpdText === opts.expectedCurrentMpdText;
  if (
    opts.expectedCurrentRevision &&
    state.sceneRevision !== opts.expectedCurrentRevision &&
    !promotedSameLocalScene
  ) {
    return {
      ok: false,
      patch: {
        staleResultNotice: `Scene changed while job ran (${opts.expectedCurrentRevision} -> ${state.sceneRevision}); kept your newer scene.`,
      },
    };
  }

  let stamped: string;
  let nextDoc: ParsedMPDDocument;
  try {
    stamped = stampMissingMixerInstanceTags(rawMpdText);
    nextDoc = parseMPDDocument(stamped);
  } catch (err) {
    if (opts.atomicOpen) {
      return {
        ok: false,
        patch: {},
      };
    }
    return {
      ok: false,
      patch: {
        mpdText: rawMpdText,
        parseError: err instanceof Error ? err.message : String(err),
        mutationSeq: state.mutationSeq + 1,
        userHasEditedOrOpenedScene: true,
        verifiedBundleComponents: null,
        certifiedBundleResultForExport: null,
        certifiedBundleJobId: null,
        ...CLEAR_VERIFICATION_FIELDS,
        sceneCertState: 'INVALID_SCENE_GEOMETRY',
        portSnapStatus: 'RED',
      },
    };
  }

  const nextRev = opts.sceneRevision ?? computeClientRevision(stamped);
  const hasCompleteVerificationMeta = Boolean(
    opts.verifiedSceneRevision &&
      opts.verifiedUiSettingsFingerprint &&
      opts.verifiedArtifactContextSha256 &&
      opts.verifiedArtifactContextSha256.length === 64
  );
  const nextVerifiedRev = hasCompleteVerificationMeta ? opts.verifiedSceneRevision! : null;
  const nextVerifiedUiFp = hasCompleteVerificationMeta ? opts.verifiedUiSettingsFingerprint! : null;
  const nextVerifiedArtifactSha = hasCompleteVerificationMeta ? opts.verifiedArtifactContextSha256! : null;
  const settingsDriftedDuringJob =
    hasCompleteVerificationMeta && nextVerifiedUiFp !== computeUiSettingsFingerprint(state);

  const nextUndo =
    opts.recordHistory !== false
      ? [...state.undoStack.slice(-49), captureHistorySnapshot(state, opts.label ?? 'Update MPD scene')]
      : state.undoStack;

  let diff: DiffHighlightSummary | null = null;
  if (opts.computeDiffAgainstCurrent) {
    const prevIds = new Set(state.parsedDoc.leaves.map((l) => l.brickInstanceId));
    const nextIds = new Set(nextDoc.leaves.map((l) => l.brickInstanceId));
    diff = {
      addedIds: Array.from(nextIds).filter((id) => !prevIds.has(id)),
      removedCount: Array.from(prevIds).filter((id) => !nextIds.has(id)).length,
      previousMpdText: state.mpdText,
    };
  }

  const nextServerRev =
    opts.sceneRevision && !opts.sceneRevision.startsWith('rev-local-')
      ? opts.sceneRevision
      : state.lastKnownServerRevision;
  const nextMutSeq =
    opts.markCleanAsOpened || opts.recordHistory !== false ? state.mutationSeq + 1 : state.mutationSeq;
  const nextSavedSeq = opts.markCleanAsOpened ? nextMutSeq : state.lastSavedMutationSeq;

  return {
    ok: true,
    patch: {
      mpdText: stamped,
      parsedDoc: nextDoc,
      parseError: null,
      sceneRevision: nextRev,
      lastKnownServerRevision: nextServerRev,
      verifiedSceneRevision: nextVerifiedRev,
      verifiedConstraintHash: nextVerifiedUiFp,
      verifiedUiSettingsFingerprint: nextVerifiedUiFp,
      verifiedArtifactContextSha256: nextVerifiedArtifactSha,
      mutationSeq: nextMutSeq,
      lastSavedMutationSeq: nextSavedSeq,
      userHasEditedOrOpenedScene:
        opts.markUserEdited !== undefined
          ? opts.markUserEdited
          : opts.recordHistory !== false
          ? true
          : state.userHasEditedOrOpenedScene,
      cameraAutoFitNonce: opts.autoFitCamera ? state.cameraAutoFitNonce + 1 : state.cameraAutoFitNonce,
      verifiedBundleComponents: hasCompleteVerificationMeta ? state.verifiedBundleComponents : null,
      certifiedBundleResultForExport: hasCompleteVerificationMeta ? state.certifiedBundleResultForExport : null,
      certifiedBundleJobId: hasCompleteVerificationMeta ? state.certifiedBundleJobId : null,
      staleResultNotice: settingsDriftedDuringJob
        ? 'Settings changed while job ran; result loaded under its original submission context (marked Unverified for current settings).'
        : null,
      currentBuildStep: nextDoc.totalBuildSteps - 1,
      undoStack: nextUndo,
      redoStack: opts.recordHistory !== false ? [] : state.redoStack,
      coreSkinExposureMap: opts.coreSkinExposureMap ?? state.coreSkinExposureMap,
      inventoryReport: opts.inventoryReport !== undefined ? opts.inventoryReport : state.inventoryReport,
      cameraRegistration: opts.cameraRegistration !== undefined ? opts.cameraRegistration : state.cameraRegistration,
      cameraLockEnabled: opts.cameraRegistration ? true : state.cameraLockEnabled,
      reprojectionMetrics: opts.reprojectionMetrics ?? state.reprojectionMetrics,
      activeProviders: opts.activeProviders ?? state.activeProviders,
      pendingDiff: diff,
    },
  };
}
