/**
 * AI-LDRAW-MIXER Unified Studio Store (`useStudioStore.ts`, `v0.8.0`).
 *
 * Coordinates per-tab scene revisions, verified bundle continuity (`verifiedDocumentSlice.ts`),
 * instance-exact viewport diagnostics + 4-clock telemetry (`viewportLoadTracker.ts`), and
 * immutable Undo/Redo history snapshots (`<= 800` LOC ceiling, `Phase Y5.2`).
 */

import { create } from 'zustand';
import {
  Mat3,
  ParsedMPDDocument,
  Vec3Tuple,
  parseMPDDocument,
} from '../ldraw-mpd/mpdParser';
import { updateBrickInMPDText } from '../ldraw-mpd/mpdSerializer';
import {
  SessionSyncClockState,
  ViewportEpochDiagnostics,
  createInitialViewportDiagnostics,
} from '../core-viewer/three/viewportLoadTracker';
import {
  DocumentOrigin,
  SaveOperationToken,
  TabDocumentEnvelopeV1,
  buildCertifiedJobEnvelopePatch,
  buildCompleteSaveOperationPatch,
  buildSyncServerRevisionPatch,
  computeInventoryScopePatch,
  computeReferenceModePatch,
  computeWorkflowModePatch,
  createSaveOperationToken,
  hydrateTabEnvelopeFromSessionStorage,
  persistTabEnvelopeToSessionStorage,
  toggleLockIds,
} from './documentEnvelope';
import {
  CLEAR_VERIFICATION_FIELDS,
  CameraRegistrationInfo,
  CatalogLicenseType,
  ConstraintHashInputs,
  DiffHighlightSummary,
  ErrorFocusTarget,
  FoundationPolicyType,
  HistorySnapshot,
  INITIAL_STARTER_MPD,
  IntentInterpretationDTO,
  InventoryFormatKind,
  InventoryLedgerSummary,
  InventoryScopeType,
  JobSubmissionContext,
  LastTerminalJobInfo,
  LoadMPDSceneOptions,
  LocalityPolicyType,
  OpenModelDocumentOptions,
  ReferenceModeType,
  RigidGizmoMode,
  ScalePresetType,
  SceneCertState,
  StarterSyncState,
  StudioWorkflowMode,
  StudioWorkspaceTab,
  SurfaceStyleType,
  TargetFidelityDTO,
  VerifiedBundleComponents,
  ViewportDisplayMode,
  buildInventorySnapshotPayload,
  buildLoadMPDSceneTransition,
  buildOpenDocumentPostLoadPatch,
  captureHistorySnapshot,
  captureJobSubmissionContext,
  computeClientRevision,
  computeConstraintContextHash,
  computeUiSettingsFingerprint,
  getOrCreateTabSceneId,
  isDocumentDirty,
  isSceneCurrentlyVerified,
  restoreHistorySnapshotPatch,
} from './verifiedDocumentSlice';

export type {
  CameraRegistrationInfo, CatalogLicenseType, ConstraintHashInputs, DiffHighlightSummary, ErrorFocusTarget,
  FoundationPolicyType, HistorySnapshot, InventoryLedgerSummary, InventoryScopeType, JobSubmissionContext,
  LastTerminalJobInfo, LocalityPolicyType, ReferenceModeType, RigidGizmoMode, SaveOperationToken, ScalePresetType,
  SceneCertState, StarterSyncState, StudioWorkflowMode, StudioWorkspaceTab, SurfaceStyleType, ViewportDisplayMode,
};
export { captureJobSubmissionContext, computeConstraintContextHash, computeUiSettingsFingerprint, isDocumentDirty, isSceneCurrentlyVerified };

export interface StudioState {
  sceneId: string;
  workflowMode: StudioWorkflowMode;
  inventoryScope: InventoryScopeType;
  referenceMode: ReferenceModeType;
  mpdText: string;
  parsedDoc: ParsedMPDDocument;
  parseError: string | null;
  sceneRevision: string;
  lastKnownServerRevision: string;
  verifiedSceneRevision: string | null;
  verifiedConstraintHash: string | null;
  verifiedUiSettingsFingerprint: string | null;
  verifiedArtifactContextSha256: string | null;

  authBootChecked: boolean;
  authRequired: boolean;
  authenticated: boolean;

  starterSyncState: StarterSyncState;
  sessionSyncState: SessionSyncClockState;
  userHasEditedOrOpenedScene: boolean;
  cameraAutoFitNonce: number;
  fitRequestNonce: number;

  displayMode: ViewportDisplayMode;
  loadedBrickCount: number;
  expectedBrickCount: number;
  retryDisplayNonce: number;
  viewportDiagnostics: ViewportEpochDiagnostics;

  activeWorkspaceTab: StudioWorkspaceTab;
  promptText: string;

  documentEpoch: number;
  documentFilename: string;
  documentOrigin: DocumentOrigin;
  pendingQuotaEnvelope: TabDocumentEnvelopeV1 | null;
  competingServerRevision: string | null;
  competingServerMpdText: string | null;
  mutationSeq: number;
  lastSavedMutationSeq: number;
  hasWritableFileHandle: boolean;
  verifiedBundleComponents: VerifiedBundleComponents | null;
  certifiedBundleResultForExport: Record<string, unknown> | null;
  certifiedBundleJobId: string | null;
  intentInterpretation: IntentInterpretationDTO | null;
  targetFidelity: TargetFidelityDTO | null;
  historicalEvidenceStatus: string | null;
  bundleVersion: string | null;

  activeJobId: string | null;
  activeJobStage: string;
  activeJobStartedAtMs: number | null;
  statusDisconnectedJobId: string | null;
  sessionSyncErrorMsg: string | null;
  fileErrorMsg: string | null;
  lastErrorFocusTarget: ErrorFocusTarget;
  lastTerminalJob: LastTerminalJobInfo | null;
  staleResultNotice: string | null;

  scalePreset: ScalePresetType;
  surfaceStyle: SurfaceStyleType;
  foundationPolicy: FoundationPolicyType;
  catalogLicensePolicy: CatalogLicenseType;
  localityPolicy: LocalityPolicyType;
  allowHiddenFiller: boolean;
  allowFootprintSplits: boolean;

  selectedBrickIds: string[];
  activeSubmodelInstanceId: string | null;
  lockedInstanceIds: string[];
  gizmoMode: RigidGizmoMode;

  currentBuildStep: number;
  xrayCoreCutawayEnabled: boolean;
  stressHeatmapEnabled: boolean;
  sceneCertState: SceneCertState;
  portSnapStatus: 'GREEN' | 'AMBER' | 'RED' | null;
  lastSnapDiagnostic: string | null;

  coreSkinExposureMap: Record<string, 'EXTERIOR_SKIN' | 'OCCLUDED_CORE'>;
  utilizationByInstanceId: Record<string, number>;
  utilizationAvailable: boolean;
  collidingLeafIds: string[];
  activeProviders: Record<string, string>;

  inventoryReport: InventoryLedgerSummary | null;
  activePresetId: string;
  uploadedInventoryRawText: string | null;
  uploadedInventoryFormat: InventoryFormatKind;
  isTotalStock: boolean;
  allowMoldAliasSubstitution: boolean;
  dictInventoryMode: 'FINITE_COLORED' | 'FINITE_SHAPE_ONLY';
  dictColoredCounts: Record<string, number>;
  dictShapeCounts: Record<string, number>;

  uploadedPhotoDataUrl: string | null;
  uploadedPhotoFilename: string | null;
  uploadedMeshUploadId: string | null;
  uploadedMeshFilename: string | null;
  cameraRegistration: CameraRegistrationInfo | null;
  cameraLockEnabled: boolean;
  reprojectionMetrics: Record<string, number>;

  undoStack: HistorySnapshot[];
  redoStack: HistorySnapshot[];
  pendingDiff: DiffHighlightSummary | null;

  setAuthStatus: (authRequired: boolean, authenticated: boolean) => void;
  setStarterSyncState: (st: StarterSyncState) => void;
  setSessionSyncState: (st: SessionSyncClockState) => void;
  requestCameraFit: () => void;
  setViewportLoadReport: (mode: ViewportDisplayMode, loaded: number, expected: number) => void;
  setViewportDiagnostics: (diag: ViewportEpochDiagnostics) => void;
  retryViewportDisplay: () => void;
  setActiveWorkspaceTab: (tab: StudioWorkspaceTab) => void;
  setPromptText: (text: string) => void;
  setDocumentFilename: (name: string) => void;
  setHasWritableFileHandle: (has: boolean, filename?: string) => void;
  beginSaveOperation: () => SaveOperationToken;
  completeSaveOperation: (token: SaveOperationToken, savedFilename?: string, attachedWritableHandle?: boolean) => boolean;
  openModelDocument: (rawMpdText: string, filename: string, opts?: OpenModelDocumentOptions) => boolean;
  setActiveJobProgress: (jobId: string | null, stage?: string, startedAtMs?: number | null) => void;
  setStatusDisconnectedJobId: (jobId: string | null) => void;
  setSessionSyncErrorMsg: (msg: string | null) => void;
  setFileErrorMsg: (msg: string | null, focusTarget?: ErrorFocusTarget) => void;
  setLastErrorFocusTarget: (target: ErrorFocusTarget) => void;
  setLastTerminalJob: (info: LastTerminalJobInfo | null) => void;
  setWorkflowMode: (mode: StudioWorkflowMode) => void;
  setInventoryScope: (scope: InventoryScopeType) => void;
  setReferenceMode: (mode: ReferenceModeType) => void;
  setGizmoMode: (mode: RigidGizmoMode) => void;
  setActiveJobId: (jobId: string | null) => void;
  setStaleResultNotice: (msg: string | null) => void;
  setCompetingSyncConflict: (serverRevision: string | null, serverMpdText: string | null) => void;
  clearPendingQuotaEnvelope: () => void;
  setScalePreset: (v: ScalePresetType) => void;
  setSurfaceStyle: (v: SurfaceStyleType) => void;
  setFoundationPolicy: (v: FoundationPolicyType) => void;
  setCatalogLicensePolicy: (v: CatalogLicenseType) => void;
  setLocalityPolicy: (v: LocalityPolicyType) => void;
  setAllowHiddenFiller: (v: boolean) => void;
  setAllowFootprintSplits: (v: boolean) => void;
  buildActiveInventorySnapshot: () => Record<string, unknown>;

  loadMPDScene: (mpdText: string, opts?: LoadMPDSceneOptions) => boolean;
  applyCertifiedJobResult: (
    resultPayload: Record<string, unknown>,
    submissionCtx: JobSubmissionContext,
    opts?: {
      label?: string;
      computeDiffAgainstCurrent?: boolean;
    }
  ) => boolean;
  syncServerSceneRevision: (serverRevision: string, authoritativeRevision?: string) => void;
  updateBrickTransformOrColor: (
    brickInstanceId: string,
    updates: { worldPosLDraw?: Vec3Tuple; worldRotLDraw?: Mat3; colorId?: number },
    label?: string,
    scope?: 'INSTANCE_ONLY' | 'SHARED_DEFINITION'
  ) => boolean;
  setSelectedBrickIds: (ids: string[]) => void;
  selectSubmodelInstance: (submodelInstanceId: string | null) => void;
  toggleLockSubmodel: (submodelInstanceId: string) => void;
  toggleLockBricks: (brickIds: string[]) => void;
  setCurrentBuildStep: (step: number) => void;
  setXrayCoreCutawayEnabled: (enabled: boolean) => void;
  setStressHeatmapEnabled: (enabled: boolean) => void;
  setLiveMetrics: (payload: {
    sceneCertState: SceneCertState;
    utilizationByInstanceId: Record<string, number>;
    utilizationAvailable: boolean;
    collidingLeafIds?: string[];
    coreSkinMap?: Record<string, 'EXTERIOR_SKIN' | 'OCCLUDED_CORE'>;
    portStatus?: 'GREEN' | 'AMBER' | 'RED' | null;
    snapDiagnostic?: string | null;
  }) => void;
  setPortSnapFeedback: (status: 'GREEN' | 'AMBER' | 'RED' | null, diagnostic?: string | null) => void;
  setActiveInventorySource: (
    format: InventoryFormatKind,
    presetId: string,
    rawText: string | null,
    extra?: {
      isTotalStock?: boolean;
      allowMoldAliasSubstitution?: boolean;
      dictInventoryMode?: 'FINITE_COLORED' | 'FINITE_SHAPE_ONLY';
      dictColoredCounts?: Record<string, number>;
      dictShapeCounts?: Record<string, number>;
    }
  ) => void;
  setUploadedPhotoDataUrl: (dataUrl: string | null, filename?: string | null) => void;
  setUploadedMeshAttachment: (uploadId: string | null, filename: string | null) => void;
  setCameraLockEnabled: (locked: boolean) => void;
  acceptPendingDiff: () => void;
  revertPendingDiff: () => void;
  undo: () => boolean;
  redo: () => boolean;
}

const isVitestRuntime =
  (typeof process !== 'undefined' && Boolean(process.env?.VITEST || process.env?.NODE_ENV === 'test')) ||
  Boolean(import.meta.env?.MODE === 'test');

export function isStudioSessionAuthorized(s: {
  authBootChecked: boolean;
  authRequired: boolean;
  authenticated: boolean;
}): boolean {
  return s.authBootChecked && (!s.authRequired || s.authenticated);
}

const initialSceneId = getOrCreateTabSceneId();
const hydratedEnvelope = hydrateTabEnvelopeFromSessionStorage(initialSceneId);
const initialMpdText =
  hydratedEnvelope.kind === 'FULL_VERIFIED' ? hydratedEnvelope.mpdText : INITIAL_STARTER_MPD;
const initialDoc =
  hydratedEnvelope.kind === 'FULL_VERIFIED'
    ? hydratedEnvelope.parsedDoc
    : parseMPDDocument(INITIAL_STARTER_MPD);
const initialRev = computeClientRevision(initialMpdText);
const hydratedEnvMeta =
  hydratedEnvelope.kind === 'FULL_VERIFIED' ? hydratedEnvelope.envelope : null;

function restoreHistoryEntry(
  state: StudioState,
  snap: HistorySnapshot,
  nextUndo: HistorySnapshot[],
  nextRedo: HistorySnapshot[]
) {
  return restoreHistorySnapshotPatch(state, snap, nextUndo, nextRedo);
}

export const useStudioStore = create<StudioState>((set, get) => ({
  sceneId: initialSceneId,
  workflowMode: hydratedEnvMeta?.workflowMode ?? 'EXTENDED_1',
  inventoryScope:
    hydratedEnvMeta?.inventoryScope ??
    (hydratedEnvMeta?.workflowMode === 'EXTENDED_2' ? 'OPEN_CATALOG' : 'FINITE_KIT'),
  referenceMode: 'NONE',
  mpdText: initialMpdText,
  parsedDoc: initialDoc,
  parseError: null,
  sceneRevision: initialRev,
  lastKnownServerRevision: 'EXPECT_SCENE_ABSENT',
  verifiedSceneRevision:
    hydratedEnvMeta?.verifiedSceneRevision && hydratedEnvMeta.verifiedSceneRevision === initialRev
      ? hydratedEnvMeta.verifiedSceneRevision
      : hydratedEnvMeta?.verifiedUiSettingsFingerprint && hydratedEnvMeta?.verifiedArtifactContextSha256
      ? initialRev
      : null,
  verifiedConstraintHash: hydratedEnvMeta?.verifiedUiSettingsFingerprint ?? null,
  verifiedUiSettingsFingerprint: hydratedEnvMeta?.verifiedUiSettingsFingerprint ?? null,
  verifiedArtifactContextSha256: hydratedEnvMeta?.verifiedArtifactContextSha256 ?? null,

  authBootChecked: isVitestRuntime,
  authRequired: false,
  authenticated: isVitestRuntime,

  starterSyncState: 'PENDING',
  sessionSyncState: 'PENDING',
  userHasEditedOrOpenedScene: hydratedEnvMeta?.userHasEditedOrOpenedScene ?? false,
  cameraAutoFitNonce: 1,
  fitRequestNonce: 0,

  displayMode: 'WEBGL_OK',
  loadedBrickCount: initialDoc.leaves.length,
  expectedBrickCount: initialDoc.leaves.length,
  retryDisplayNonce: 0,
  viewportDiagnostics: createInitialViewportDiagnostics(initialRev, initialDoc.leaves.length),

  activeWorkspaceTab: 'build',
  promptText: 'medieval castle with a single watchtower',

  documentEpoch: 1,
  documentFilename: hydratedEnvMeta?.documentFilename ?? 'courtyard_keep.ldr',
  documentOrigin: hydratedEnvMeta?.documentOrigin ?? 'starter',
  pendingQuotaEnvelope:
    hydratedEnvelope.kind === 'QUOTA_METADATA_ONLY' ? hydratedEnvelope.envelope : null,
  competingServerRevision: null,
  competingServerMpdText: null,
  mutationSeq: hydratedEnvMeta?.isDirty ? 1 : 0,
  lastSavedMutationSeq: 0,
  hasWritableFileHandle: false,
  verifiedBundleComponents: hydratedEnvMeta?.verifiedBundleComponents ?? null,
  certifiedBundleResultForExport: null,
  certifiedBundleJobId: null,
  intentInterpretation: null,
  targetFidelity: null,
  historicalEvidenceStatus: null,
  bundleVersion: hydratedEnvMeta?.verifiedBundleComponents?.bundle_version ?? null,

  activeJobId: null,
  activeJobStage: '',
  activeJobStartedAtMs: null,
  statusDisconnectedJobId: null,
  sessionSyncErrorMsg: null,
  fileErrorMsg: null,
  lastErrorFocusTarget: null,
  lastTerminalJob: null,
  staleResultNotice: null,

  scalePreset: 'CALIBRATED',
  surfaceStyle: 'CLASSIC_STUDDED',
  foundationPolicy: 'TABLE_FRICTION_ONLY',
  catalogLicensePolicy: 'FULL_COMPILED_CATALOG',
  localityPolicy: 'LOCAL_ONLY',
  allowHiddenFiller: true,
  allowFootprintSplits: true,

  selectedBrickIds: [],
  activeSubmodelInstanceId: null,
  lockedInstanceIds: hydratedEnvMeta?.lockedInstanceIds ? [...hydratedEnvMeta.lockedInstanceIds] : [],
  gizmoMode: 'translate',

  currentBuildStep: initialDoc.totalBuildSteps - 1,
  xrayCoreCutawayEnabled: false,
  stressHeatmapEnabled: false,
  sceneCertState: 'UNCHECKED',
  portSnapStatus: null,
  lastSnapDiagnostic: null,

  coreSkinExposureMap: {},
  utilizationByInstanceId: {},
  utilizationAvailable: false,
  collidingLeafIds: [],
  activeProviders: {},

  inventoryReport: hydratedEnvMeta?.inventoryReport ?? null,
  activePresetId: hydratedEnvMeta?.activePresetId ?? '10698-nested-400',
  uploadedInventoryRawText: hydratedEnvMeta?.uploadedInventoryRawText ?? null,
  uploadedInventoryFormat: hydratedEnvMeta?.uploadedInventoryFormat ?? 'PRESET_SET',
  isTotalStock: true,
  allowMoldAliasSubstitution: true,
  dictInventoryMode: 'FINITE_COLORED',
  dictColoredCounts: {},
  dictShapeCounts: {},

  uploadedPhotoDataUrl: null,
  uploadedPhotoFilename: null,
  uploadedMeshUploadId: null,
  uploadedMeshFilename: null,
  cameraRegistration: null,
  cameraLockEnabled: false,
  reprojectionMetrics: {},

  undoStack: [],
  redoStack: [],
  pendingDiff: null,

  setAuthStatus: (authRequired, authenticated) =>
    set({ authBootChecked: true, authRequired, authenticated }),
  setStarterSyncState: (st) => set({ starterSyncState: st }),
  setSessionSyncState: (st) => set({ sessionSyncState: st }),
  requestCameraFit: () => set((s) => ({ fitRequestNonce: s.fitRequestNonce + 1 })),
  setViewportLoadReport: (mode, loaded, expected) =>
    set({ displayMode: mode, loadedBrickCount: loaded, expectedBrickCount: expected }),
  setViewportDiagnostics: (diag) => set({ viewportDiagnostics: diag }),
  retryViewportDisplay: () => set((s) => ({ retryDisplayNonce: s.retryDisplayNonce + 1 })),
  setActiveWorkspaceTab: (tab) => set({ activeWorkspaceTab: tab }),
  setPromptText: (text) => set({ promptText: text }),
  setDocumentFilename: (name) => set({ documentFilename: name }),
  setHasWritableFileHandle: (has, filename) =>
    set((s) => ({ hasWritableFileHandle: has, documentFilename: filename ?? s.documentFilename })),
  beginSaveOperation: () => createSaveOperationToken(get()),
  completeSaveOperation: (token, savedFilename, attachedWritableHandle) => {
    const res = buildCompleteSaveOperationPatch(get(), token, savedFilename, attachedWritableHandle);
    if (res.appliedToActiveDocument) {
      set(res.patch);
    }
    return res.appliedToActiveDocument;
  },

  openModelDocument: (rawMpdText, filename, opts = {}) => {
    const nextLocks = opts.lockedInstanceIds ? [...opts.lockedInstanceIds] : [];
    const ok = get().loadMPDScene(rawMpdText, {
      label: `Open ${filename}`,
      atomicOpen: true,
      recordHistory: false,
      autoFitCamera: true,
      markCleanAsOpened: true,
      markUserEdited: true,
      verifiedSceneRevision: opts.verifiedSceneRevision ?? null,
      verifiedUiSettingsFingerprint: opts.verifiedUiSettingsFingerprint ?? null,
      verifiedArtifactContextSha256: opts.verifiedArtifactContextSha256 ?? null,
      inventoryReport: opts.inventoryReport !== undefined ? opts.inventoryReport : null,
      coreSkinExposureMap: opts.coreSkinExposureMap ?? {},
      activeProviders: opts.activeProviders ?? {},
    });
    if (!ok) {
      set({
        fileErrorMsg: `Could not parse LDraw model ${filename}.`,
        lastErrorFocusTarget: 'open',
      });
      return false;
    }
    set((s) => ({
      documentEpoch: s.documentEpoch + 1,
      ...buildOpenDocumentPostLoadPatch(filename, s.sceneRevision, nextLocks, opts),
      documentOrigin: opts.documentOrigin ?? 'opened',
      pendingQuotaEnvelope: null,
      competingServerRevision: null,
      competingServerMpdText: null,
    }));
    return true;
  },

  setActiveJobProgress: (jobId, stage = '', startedAtMs) =>
    set((s) => ({
      activeJobId: jobId,
      activeJobStage: stage,
      activeJobStartedAtMs:
        jobId === null
          ? null
          : startedAtMs !== undefined
          ? startedAtMs
          : s.activeJobStartedAtMs ?? Date.now(),
    })),
  setStatusDisconnectedJobId: (jobId) => set({ statusDisconnectedJobId: jobId }),
  setSessionSyncErrorMsg: (msg) =>
    set((s) => ({
      sessionSyncErrorMsg: msg,
      sessionSyncState: msg ? 'UNREACHABLE' : s.sessionSyncState,
      lastErrorFocusTarget: msg ? 'build' : s.lastErrorFocusTarget,
    })),
  setFileErrorMsg: (msg, focusTarget) =>
    set((s) => ({
      fileErrorMsg: msg,
      lastErrorFocusTarget: focusTarget !== undefined ? focusTarget : s.lastErrorFocusTarget,
    })),
  setLastErrorFocusTarget: (target) => set({ lastErrorFocusTarget: target }),
  setLastTerminalJob: (info) => set({ lastTerminalJob: info }),

  setWorkflowMode: (mode) => set((s) => computeWorkflowModePatch(s, mode)),
  setInventoryScope: (scope) => set((s) => computeInventoryScopePatch(s, scope)),
  setReferenceMode: (mode) => set((s) => computeReferenceModePatch(s, mode)),
  setGizmoMode: (mode) => set({ gizmoMode: mode }),
  setActiveJobId: (jobId) => set({ activeJobId: jobId }),
  setStaleResultNotice: (msg) => set({ staleResultNotice: msg }),
  setCompetingSyncConflict: (serverRevision, serverMpdText) =>
    set({
      competingServerRevision: serverRevision,
      competingServerMpdText: serverMpdText,
      sessionSyncState: serverRevision ? 'CONFLICT' : get().sessionSyncState,
    }),
  clearPendingQuotaEnvelope: () => set({ pendingQuotaEnvelope: null }),
  setScalePreset: (v) => set({ scalePreset: v }),
  setSurfaceStyle: (v) => set({ surfaceStyle: v }),
  setFoundationPolicy: (v) =>
    set((s) =>
      s.foundationPolicy === v
        ? {}
        : { foundationPolicy: v, ...CLEAR_VERIFICATION_FIELDS, sceneCertState: 'UNCHECKED', portSnapStatus: null }
    ),
  setCatalogLicensePolicy: (v) =>
    set((s) => (s.catalogLicensePolicy === v ? {} : { catalogLicensePolicy: v, ...CLEAR_VERIFICATION_FIELDS })),
  setLocalityPolicy: (v) =>
    set((s) => (s.localityPolicy === v ? {} : { localityPolicy: v, ...CLEAR_VERIFICATION_FIELDS })),
  setAllowHiddenFiller: (v) =>
    set((s) => (s.allowHiddenFiller === v ? {} : { allowHiddenFiller: v, ...CLEAR_VERIFICATION_FIELDS })),
  setAllowFootprintSplits: (v) =>
    set((s) => (s.allowFootprintSplits === v ? {} : { allowFootprintSplits: v, ...CLEAR_VERIFICATION_FIELDS })),

  buildActiveInventorySnapshot: () => buildInventorySnapshotPayload(get()),

  loadMPDScene: (rawMpdText, opts = {}) => {
    const res = buildLoadMPDSceneTransition(get(), rawMpdText, opts);
    set(res.patch as Partial<StudioState>);
    return res.ok;
  },

  applyCertifiedJobResult: (resultPayload, submissionCtx, opts = {}) => {
    const termStatus = String(resultPayload.terminal_status ?? '');
    const mpdText = typeof resultPayload.mpd_text === 'string' ? resultPayload.mpd_text : null;
    if (!mpdText) return false;

    const isCertifiedStatus = termStatus === 'SUCCEEDED' || termStatus === 'CERTIFIED_PARTIAL';
    const artifactCtxSha =
      typeof resultPayload.constraint_context_sha256 === 'string'
        ? resultPayload.constraint_context_sha256.trim()
        : '';

    if (isCertifiedStatus && artifactCtxSha.length !== 64) {
      set({
        staleResultNotice:
          'Rejected server job payload: certified result is missing mandatory constraint_context_sha256.',
      });
      throw new Error('Certified ArchitectResult is missing mandatory constraint_context_sha256.');
    }

    const newRev =
      typeof resultPayload.new_scene_revision === 'string' && resultPayload.new_scene_revision
        ? resultPayload.new_scene_revision
        : undefined;

    const ok = get().loadMPDScene(mpdText, {
      label: opts.label,
      sceneRevision: newRev,
      verifiedSceneRevision: isCertifiedStatus ? newRev ?? null : null,
      verifiedUiSettingsFingerprint: isCertifiedStatus ? submissionCtx.submittedUiSettingsFingerprint : null,
      verifiedArtifactContextSha256: isCertifiedStatus ? artifactCtxSha : null,
      expectedCurrentRevision: submissionCtx.submittedRevision,
      expectedCurrentMpdText: submissionCtx.submittedMpdText,
      coreSkinExposureMap:
        (resultPayload.core_skin_exposure_map as Record<string, 'EXTERIOR_SKIN' | 'OCCLUDED_CORE'> | undefined) ?? {},
      inventoryReport: (resultPayload.inventory_ledger as InventoryLedgerSummary | null | undefined) ?? null,
      cameraRegistration: (resultPayload.camera_registration as CameraRegistrationInfo | null | undefined) ?? null,
      reprojectionMetrics: (resultPayload.reprojection_metrics as Record<string, number> | undefined) ?? {},
      activeProviders: (resultPayload.active_providers as Record<string, string> | undefined) ?? {},
      computeDiffAgainstCurrent: opts.computeDiffAgainstCurrent,
      autoFitCamera: true,
      markUserEdited: true,
    });
    if (ok && isCertifiedStatus) {
      const curSt = get();
      set(
        buildCertifiedJobEnvelopePatch(
          resultPayload,
          curSt.promptText,
          curSt.uploadedPhotoFilename || curSt.uploadedMeshFilename,
          curSt.documentEpoch
        )
      );
    }
    return ok;
  },

  syncServerSceneRevision: (serverRevision, authoritativeRevision) =>
    set((s) => buildSyncServerRevisionPatch(s, serverRevision, authoritativeRevision)),

  updateBrickTransformOrColor: (
    brickInstanceId,
    updates,
    label = 'Transform brick',
    scope = 'INSTANCE_ONLY'
  ) => {
    const state = get();
    const nextMpd = updateBrickInMPDText(state.mpdText, brickInstanceId, updates, {
      scope,
      lockedInstanceIds: state.lockedInstanceIds,
    });
    if (nextMpd === state.mpdText) return false;
    return get().loadMPDScene(nextMpd, {
      label,
      recordHistory: true,
      verifiedSceneRevision: null,
    });
  },

  setSelectedBrickIds: (ids) => set({ selectedBrickIds: ids }),

  selectSubmodelInstance: (submodelInstanceId) =>
    set((s) => {
      if (!submodelInstanceId) return { activeSubmodelInstanceId: null, selectedBrickIds: [] };
      const sub = s.parsedDoc.submodelInstances.find((x) => x.submodelInstanceId === submodelInstanceId);
      return { activeSubmodelInstanceId: submodelInstanceId, selectedBrickIds: sub ? [...sub.leafBrickIds] : [] };
    }),

  toggleLockSubmodel: (submodelInstanceId) =>
    set((s) => {
      const sub = s.parsedDoc.submodelInstances.find((x) => x.submodelInstanceId === submodelInstanceId);
      return sub ? { lockedInstanceIds: toggleLockIds(s.lockedInstanceIds, sub.leafBrickIds) } : {};
    }),

  toggleLockBricks: (brickIds) =>
    set((s) => ({ lockedInstanceIds: toggleLockIds(s.lockedInstanceIds, brickIds) })),

  setCurrentBuildStep: (step) => {
    const maxStep = Math.max(0, get().parsedDoc.totalBuildSteps - 1);
    set({ currentBuildStep: Math.max(0, Math.min(maxStep, step)) });
  },

  setXrayCoreCutawayEnabled: (enabled) => set({ xrayCoreCutawayEnabled: enabled }),
  setStressHeatmapEnabled: (enabled) => set({ stressHeatmapEnabled: enabled }),

  setLiveMetrics: (payload) =>
    set((s) => ({
      sceneCertState: payload.sceneCertState,
      utilizationByInstanceId: payload.utilizationByInstanceId,
      utilizationAvailable: payload.utilizationAvailable,
      collidingLeafIds: payload.collidingLeafIds ?? [],
      coreSkinExposureMap: payload.coreSkinMap ?? s.coreSkinExposureMap,
      portSnapStatus: payload.portStatus !== undefined ? payload.portStatus : s.portSnapStatus,
      lastSnapDiagnostic: payload.snapDiagnostic !== undefined ? payload.snapDiagnostic : s.lastSnapDiagnostic,
    })),

  setPortSnapFeedback: (status, diagnostic = null) =>
    set({ portSnapStatus: status, lastSnapDiagnostic: diagnostic }),

  setActiveInventorySource: (format, presetId, rawText, extra) =>
    set((s) => ({
      uploadedInventoryFormat: format,
      activePresetId: presetId,
      uploadedInventoryRawText: rawText,
      isTotalStock: extra?.isTotalStock ?? (format === 'PRESET_SET' ? true : s.isTotalStock),
      allowMoldAliasSubstitution:
        extra?.allowMoldAliasSubstitution ?? (format === 'PRESET_SET' ? true : s.allowMoldAliasSubstitution),
      dictInventoryMode: extra?.dictInventoryMode ?? 'FINITE_COLORED',
      dictColoredCounts: extra?.dictColoredCounts ?? {},
      dictShapeCounts: extra?.dictShapeCounts ?? {},
      ...CLEAR_VERIFICATION_FIELDS,
    })),

  setUploadedPhotoDataUrl: (dataUrl, filename) =>
    set((s) => ({
      uploadedPhotoDataUrl: dataUrl,
      uploadedPhotoFilename: dataUrl === null ? null : filename !== undefined ? filename : s.uploadedPhotoFilename,
    })),
  setUploadedMeshAttachment: (uploadId, filename) =>
    set({ uploadedMeshUploadId: uploadId, uploadedMeshFilename: filename }),
  setCameraLockEnabled: (locked) => set({ cameraLockEnabled: locked }),
  acceptPendingDiff: () => set({ pendingDiff: null }),

  revertPendingDiff: () => {
    const state = get();
    if (!state.pendingDiff?.previousMpdText) {
      set({ pendingDiff: null });
      return;
    }
    get().undo();
    set({ pendingDiff: null });
  },

  undo: () => {
    const state = get();
    if (state.undoStack.length === 0) return false;
    const prev = state.undoStack[state.undoStack.length - 1];
    set(
      restoreHistoryEntry(
        state,
        prev,
        state.undoStack.slice(0, -1),
        [...state.redoStack, captureHistorySnapshot(state, 'Redo snapshot')]
      )
    );
    return true;
  },

  redo: () => {
    const state = get();
    if (state.redoStack.length === 0) return false;
    const nxt = state.redoStack[state.redoStack.length - 1];
    set(
      restoreHistoryEntry(
        state,
        nxt,
        [...state.undoStack, captureHistorySnapshot(state, 'Undo snapshot')],
        state.redoStack.slice(0, -1)
      )
    );
    return true;
  },
}));

if (typeof window !== 'undefined') {
  useStudioStore.subscribe((state) => {
    persistTabEnvelopeToSessionStorage(state);
  });
  (window as unknown as Record<string, unknown>).__MIXER_STUDIO_STORE__ = useStudioStore;
}
