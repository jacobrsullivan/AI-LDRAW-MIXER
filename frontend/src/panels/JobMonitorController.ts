/**
 * Architect Build Job Submission, SSE/Poll Monitor, Preflight & Media Upload Controller
 * (`frontend/src/panels/JobMonitorController.ts`, `Phase Y5.2`).
 *
 * Extracted from `GenerativeArchitectPanel.tsx` so the panel stays cleanly within its
 * `<= 650` LOC UI responsibility ceiling while keeping job-polling, status-disconnect,
 * and restart-resynchronization state transitions deterministic.
 */

import { trackMixerEvent } from '../api/analytics';
import { isPublicDemoRuntime, openStudioEventSource, studioFetch } from '../api/studioClient';
import { resolveSubmissionSceneRevision } from '../api/sessionSyncHelper';
import {
  FailedJobRequestSnapshot,
  IntentInterpretationDTO,
} from '../state/verifiedDocumentSlice';
import {
  JobSubmissionContext,
  ScalePresetType,
  useStudioStore,
} from '../state/useStudioStore';

export interface SuggestedPartAdditionDTO {
  part_id: string;
  color_id: number;
  suggested_quantity: number;
  reason: string;
}

export interface JobRunnerControls {
  cancelActiveJob: () => Promise<void>;
  retryStatusCheck: () => Promise<void>;
  triggerBuild: (presetOverride?: ScalePresetType) => Promise<void>;
}

export interface ScalePresetOption {
  preset_id: 'MINI' | 'CALIBRATED' | 'MAX_HOLLOW_SHELL' | 'MEGASTRUCTURE';
  label: string;
  scale_factor: number;
  studs_xy: [number, number];
  courses_z: number;
  est_pieces: number;
  feasible: boolean;
}

export interface PreflightResponse {
  compatible: boolean;
  selected_route: string;
  capability_tier: string;
  subject_category: string | null;
  recommended_scale_factor: number | null;
  proposed_studs_xy: [number, number] | null;
  proposed_courses_z: number | null;
  hollow_shell_volume_savings_pct: number;
  hidden_core_filler_savings_pct: number;
  human_summary: string;
  scale_presets: ScalePresetOption[];
  warnings: string[];
  elapsed_ms: number;
}

export interface JobMonitorCallbacks {
  setJobStageMsg: (msg: string) => void;
  setJobStatusBadge: (badge: string | null) => void;
  onSuggestedAdditionsChange: (items: SuggestedPartAdditionDTO[]) => void;
}

export async function fetchPreflightPreview(payload: Record<string, unknown>): Promise<PreflightResponse | null> {
  try {
    const resp = await studioFetch('/api/architect/preflight', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    });
    if (!resp.ok) return null;
    return (await resp.json()) as PreflightResponse;
  } catch {
    return null;
  }
}

export const VERCEL_DEMO_MAX_MESH_BYTES = 2_800_000;

export async function uploadMeshFileToServer(
  file: File
): Promise<{ ok: true; uploadId: string } | { ok: false; error: string }> {
  if (isPublicDemoRuntime() && file.size > VERCEL_DEMO_MAX_MESH_BYTES) {
    return {
      ok: false,
      error:
        'In the hosted Vercel demo, mesh uploads must be under 2.8 MB (4.5 MB serverless payload limit). Run `uvx ai-ldraw-mixer` locally for meshes up to 25 MB.',
    };
  }
  const dataUrl = await new Promise<string>((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(String(reader.result || ''));
    reader.onerror = () => reject(reader.error || new Error('Failed to read mesh file.'));
    reader.readAsDataURL(file);
  });
  const resp = await studioFetch('/api/architect/upload-media', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ filename: file.name, content_base64: dataUrl }),
  });
  if (resp.ok) {
    const j = await resp.json();
    return { ok: true, uploadId: String(j.upload_id || '') };
  }
  const err = await resp.json().catch(() => ({}));
  return { ok: false, error: `Mesh upload failed: ${err.detail || resp.status}` };
}

export async function monitorArchitectJobUntilTerminal(
  jobId: string,
  submissionCtx: JobSubmissionContext,
  cbs: JobMonitorCallbacks,
  opts?: { isReconnectRetry?: boolean; submittedRequestSnapshot?: FailedJobRequestSnapshot | null }
): Promise<void> {
  let es: EventSource | null = null;
  const st0 = useStudioStore.getState();
  const wasReconnect = Boolean(opts?.isReconnectRetry || st0.statusDisconnectedJobId === jobId);
  st0.setStatusDisconnectedJobId(null);
  st0.setActiveJobProgress(jobId, 'Monitoring build job…');
  cbs.setJobStatusBadge('RUNNING');

  try {
    es = openStudioEventSource(`/api/architect/jobs/${jobId}/events`);
    if (es) {
      es.onmessage = (ev) => {
        try {
          const parsed = JSON.parse(ev.data);
          const line =
            parsed.stage && parsed.message
              ? `[${parsed.stage}] ${parsed.message}`
              : parsed.message || '';
          if (line) {
            cbs.setJobStageMsg(line);
            useStudioStore.getState().setActiveJobProgress(jobId, line);
          }
        } catch {}
      };
    }

    let consecutivePollFailures = 0;
    for (let poll = 0; poll < 650; poll++) {
      await new Promise((r) => setTimeout(r, 150));
      let stResp: Response;
      try {
        stResp = await studioFetch(`/api/architect/jobs/${jobId}`);
      } catch {
        consecutivePollFailures += 1;
        if (consecutivePollFailures >= 2) {
          useStudioStore.getState().setStatusDisconnectedJobId(jobId);
          cbs.setJobStatusBadge('STATUS_DISCONNECTED');
          cbs.setJobStageMsg('Lost connection to Studio job status — Retry status check.');
          return;
        }
        continue;
      }
      if (!stResp.ok) {
        consecutivePollFailures += 1;
        if (consecutivePollFailures >= 2) {
          useStudioStore.getState().setStatusDisconnectedJobId(jobId);
          cbs.setJobStatusBadge('STATUS_DISCONNECTED');
          cbs.setJobStageMsg(`Status check failed (${stResp.status}) — Retry status check.`);
          return;
        }
        continue;
      }
      consecutivePollFailures = 0;
      const stData = await stResp.json();
      if (stData.state === 'TERMINAL' && stData.result) {
        const res = stData.result;
        cbs.setJobStatusBadge(res.terminal_status);
        cbs.setJobStageMsg(res.stopping_reason || res.terminal_status);
        cbs.onSuggestedAdditionsChange(res.heuristic_suggested_additions ?? []);

        const reqDims = Array.isArray(res.requested_dims_studs_plates)
          ? (res.requested_dims_studs_plates as [number, number, number])
          : null;
        const achDims = Array.isArray(res.achieved_dims_studs_plates)
          ? (res.achieved_dims_studs_plates as [number, number, number])
          : null;

        const storeTerm = useStudioStore.getState();
        storeTerm.setLastTerminalJob({
          jobId,
          terminalStatus: String(res.terminal_status ?? ''),
          stoppingReason: String(res.stopping_reason ?? ''),
          budgetExhaustionKind: res.budget_exhaustion_kind ? String(res.budget_exhaustion_kind) : null,
          requestedDims: reqDims,
          achievedDims: achDims,
          detachedArtifactAvailable: Boolean(res.detached_artifact_available),
          datAlignmentStatus: String(res.dat_alignment_status ?? 'UNCHECKED'),
          physicalValidationStatus: String(res.physical_validation_status ?? 'UNKNOWN'),
          landmarkNotes: Array.isArray(res.landmark_substitutions_or_omissions)
            ? res.landmark_substitutions_or_omissions.map(String)
            : [],
          quarantinedMoldsSkipped: Array.isArray(res.quarantined_kit_molds_skipped)
            ? res.quarantined_kit_molds_skipped.map(String)
            : [],
          providerSelectionDiagnostics:
            (res.provider_selection_diagnostics as Record<string, unknown> | undefined) ?? {},
          vlmEvaluated: Boolean(res.vlm_evaluated),
          failedRequestSnapshot: opts?.submittedRequestSnapshot ?? null,
          intentInterpretation:
            (res.intent_interpretation as IntentInterpretationDTO | null | undefined) ?? null,
        });

        if (
          res.terminal_status === 'NO_CERTIFIED_RESULT_WITHIN_BUDGET' ||
          res.terminal_status === 'STALE_REVISION_CONFLICT' ||
          res.terminal_status === 'UNSUPPORTED_CAPABILITY'
        ) {
          storeTerm.setLastErrorFocusTarget('build');
        }

        if (res.mpd_text) {
          if (wasReconnect) {
            // Evict any poisoned `.dat` / `ldconfig` entries from the offline disconnect window BEFORE loading (`UAT-006`)
            storeTerm.retryViewportDisplay();
          }
          const completedRoute =
            storeTerm.referenceMode === 'PHOTO' || storeTerm.workflowMode === 'EXTENDED_3'
              ? 'route_b_photo'
              : storeTerm.referenceMode === 'MESH' || storeTerm.workflowMode === 'UPLOADED_MESH'
              ? 'route_mesh'
              : 'route_a_prompt';
          trackMixerEvent('build_complete', {
            build_route: completedRoute,
            action_label: String(res.terminal_status ?? 'SUCCEEDED'),
          });
          storeTerm.applyCertifiedJobResult(
            {
              ...res,
              job_id: jobId,
              ...(stData.verified_bundle_components
                ? { verified_bundle_components: stData.verified_bundle_components }
                : {}),
            },
            submissionCtx,
            {
            label: `Generated: ${(storeTerm.promptText || '').slice(0, 28)}`,
          });
        }
        return;
      }
    }
    cbs.setJobStatusBadge('STATUS_DISCONNECTED');
    cbs.setJobStageMsg('Polling window paused — Retry status check.');
    useStudioStore.getState().setStatusDisconnectedJobId(jobId);
  } finally {
    es?.close();
    useStudioStore.getState().setActiveJobProgress(null, '');
  }
}

export async function runArchitectBuildSubmission(opts: {
  presetOverride?: ScalePresetType;
  uploadedMeshUploadId: string | null;
  lastSubCtxRef: { current: JobSubmissionContext | null };
  cbs: JobMonitorCallbacks;
}): Promise<void> {
  const { presetOverride, uploadedMeshUploadId, lastSubCtxRef, cbs } = opts;
  const storeNow = useStudioStore.getState();
  const effectivePreset = presetOverride ?? storeNow.scalePreset;
  if (presetOverride && presetOverride !== storeNow.scalePreset) {
    storeNow.setScalePreset(presetOverride);
  }

  cbs.setJobStatusBadge('RUNNING');
  cbs.setJobStageMsg('Syncing Studio session…');
  storeNow.setSessionSyncErrorMsg(null);
  storeNow.setLastTerminalJob(null);
  storeNow.setLastErrorFocusTarget(null);

  const resolvedRev = await resolveSubmissionSceneRevision();
  if (!resolvedRev.ok) {
    if (resolvedRev.conflict) {
      cbs.setJobStatusBadge('STALE_REVISION_CONFLICT');
    } else {
      cbs.setJobStatusBadge('SESSION_UNREACHABLE');
      useStudioStore.getState().setSessionSyncErrorMsg(resolvedRev.error);
    }
    cbs.setJobStageMsg(resolvedRev.error);
    useStudioStore.getState().setLastErrorFocusTarget('build');
    return;
  }

  const { baseSceneRevision, submissionCtx } = resolvedRev;
  lastSubCtxRef.current = submissionCtx;
  cbs.setJobStageMsg('Submitting build job…');

  const cur = useStudioStore.getState();
  const invSnap = cur.buildActiveInventorySnapshot();
  const submittedRequestSnapshot: FailedJobRequestSnapshot = {
    scalePreset: effectivePreset,
    foundationPolicy: cur.foundationPolicy,
    inventoryScope: cur.inventoryScope,
    inventoryMode: String(invSnap.mode || 'FINITE_COLORED'),
  };
  const reqPayload: Record<string, unknown> = {
    request_id: `studio-${Date.now()}-${Math.random().toString(36).slice(2, 7)}`,
    scene_id: cur.sceneId,
    base_scene_revision: baseSceneRevision,
    text_prompt: cur.promptText || 'brick sculpture',
    scale_preset: effectivePreset,
    surface_style: cur.surfaceStyle,
    foundation_policy: cur.foundationPolicy,
    baseplate_in_bom: cur.foundationPolicy === 'CLUTCHED_BASEPLATE',
    catalog_license_policy: cur.catalogLicensePolicy,
    locality_policy: cur.localityPolicy,
    inventory_snapshot: invSnap,
    budget: {
      max_wall_clock_s: 90.0,
      max_refinement_iterations: 2,
      max_kernel_realizations: 3,
    },
  };

  const effectiveMeshId = cur.uploadedMeshUploadId || uploadedMeshUploadId;
  if ((cur.referenceMode === 'PHOTO' || cur.workflowMode === 'EXTENDED_3') && cur.uploadedPhotoDataUrl) {
    reqPayload.image_base64 = cur.uploadedPhotoDataUrl;
  } else if ((cur.referenceMode === 'MESH' || cur.workflowMode === 'UPLOADED_MESH') && effectiveMeshId) {
    reqPayload.upload_id = effectiveMeshId;
  }

  const activeBuildRoute =
    (cur.referenceMode === 'PHOTO' || cur.workflowMode === 'EXTENDED_3') && cur.uploadedPhotoDataUrl
      ? 'route_b_photo'
      : (cur.referenceMode === 'MESH' || cur.workflowMode === 'UPLOADED_MESH') && effectiveMeshId
      ? 'route_mesh'
      : 'route_a_prompt';
  trackMixerEvent('build_submit', {
    build_route: activeBuildRoute,
    action_label: effectivePreset,
  });

  try {
    if (isPublicDemoRuntime()) {
      await streamArchitectBuildOnSingleConnection(reqPayload, submissionCtx, cbs, {
        submittedRequestSnapshot,
      });
      return;
    }
    const submitResp = await studioFetch('/api/architect/jobs', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(reqPayload),
    });
    if (!submitResp.ok) {
      const errObj = await submitResp.json().catch(() => ({}));
      cbs.setJobStatusBadge('ERROR');
      const msg = `Job submission failed: ${errObj.detail || submitResp.status}`;
      cbs.setJobStageMsg(msg);
      useStudioStore.getState().setSessionSyncErrorMsg(msg);
      useStudioStore.getState().setLastErrorFocusTarget('build');
      return;
    }
    const { job_id: jobId } = await submitResp.json();
    useStudioStore.getState().setActiveJobProgress(jobId, 'Queued…', Date.now());
    await monitorArchitectJobUntilTerminal(jobId, submissionCtx, cbs, {
      submittedRequestSnapshot,
    });
  } catch (err) {
    const msg = err instanceof Error ? err.message : String(err);
    cbs.setJobStatusBadge('ERROR');
    cbs.setJobStageMsg(msg);
    useStudioStore.getState().setSessionSyncErrorMsg(`Couldn't reach Studio session — ${msg}`);
    useStudioStore.getState().setLastErrorFocusTarget('build');
    useStudioStore.getState().setActiveJobProgress(null, '');
  }
}

function applyTerminalArchitectPayload(
  jobId: string,
  res: Record<string, unknown>,
  submissionCtx: JobSubmissionContext,
  cbs: JobMonitorCallbacks,
  opts?: { wasReconnect?: boolean; submittedRequestSnapshot?: FailedJobRequestSnapshot | null }
): void {
  cbs.setJobStatusBadge(String(res.terminal_status ?? ''));
  cbs.setJobStageMsg(String(res.stopping_reason || res.terminal_status || ''));
  cbs.onSuggestedAdditionsChange((res.heuristic_suggested_additions as SuggestedPartAdditionDTO[]) ?? []);

  const reqDims = Array.isArray(res.requested_dims_studs_plates)
    ? (res.requested_dims_studs_plates as [number, number, number])
    : null;
  const achDims = Array.isArray(res.achieved_dims_studs_plates)
    ? (res.achieved_dims_studs_plates as [number, number, number])
    : null;

  const storeTerm = useStudioStore.getState();
  storeTerm.setLastTerminalJob({
    jobId,
    terminalStatus: String(res.terminal_status ?? ''),
    stoppingReason: String(res.stopping_reason ?? ''),
    budgetExhaustionKind: res.budget_exhaustion_kind ? String(res.budget_exhaustion_kind) : null,
    requestedDims: reqDims,
    achievedDims: achDims,
    detachedArtifactAvailable: Boolean(res.detached_artifact_available),
    datAlignmentStatus: String(res.dat_alignment_status ?? 'UNCHECKED'),
    physicalValidationStatus: String(res.physical_validation_status ?? 'UNKNOWN'),
    landmarkNotes: Array.isArray(res.landmark_substitutions_or_omissions)
      ? res.landmark_substitutions_or_omissions.map(String)
      : [],
    quarantinedMoldsSkipped: Array.isArray(res.quarantined_kit_molds_skipped)
      ? res.quarantined_kit_molds_skipped.map(String)
      : [],
    providerSelectionDiagnostics:
      (res.provider_selection_diagnostics as Record<string, unknown> | undefined) ?? {},
    vlmEvaluated: Boolean(res.vlm_evaluated),
    failedRequestSnapshot: opts?.submittedRequestSnapshot ?? null,
    intentInterpretation:
      (res.intent_interpretation as IntentInterpretationDTO | null | undefined) ?? null,
  });

  if (
    res.terminal_status === 'NO_CERTIFIED_RESULT_WITHIN_BUDGET' ||
    res.terminal_status === 'STALE_REVISION_CONFLICT' ||
    res.terminal_status === 'UNSUPPORTED_CAPABILITY'
  ) {
    storeTerm.setLastErrorFocusTarget('build');
  }

  if (typeof res.mpd_text === 'string' && res.mpd_text) {
    if (opts?.wasReconnect) {
      storeTerm.retryViewportDisplay();
    }
    const completedRoute =
      storeTerm.referenceMode === 'PHOTO' || storeTerm.workflowMode === 'EXTENDED_3'
        ? 'route_b_photo'
        : storeTerm.referenceMode === 'MESH' || storeTerm.workflowMode === 'UPLOADED_MESH'
        ? 'route_mesh'
        : 'route_a_prompt';
    trackMixerEvent('build_complete', {
      build_route: completedRoute,
      action_label: String(res.terminal_status ?? 'SUCCEEDED'),
    });
    storeTerm.applyCertifiedJobResult({ ...res, job_id: jobId }, submissionCtx, {
      label: `Generated: ${(storeTerm.promptText || '').slice(0, 28)}`,
    });
  }
}

async function streamArchitectBuildOnSingleConnection(
  reqPayload: Record<string, unknown>,
  submissionCtx: JobSubmissionContext,
  cbs: JobMonitorCallbacks,
  opts?: { submittedRequestSnapshot?: FailedJobRequestSnapshot | null }
): Promise<void> {
  const resp = await studioFetch('/api/architect/jobs/stream', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(reqPayload),
  });
  if (!resp.ok) {
    const errObj = await resp.json().catch(() => ({}));
    cbs.setJobStatusBadge('ERROR');
    const msg = `Job submission failed: ${errObj.detail || resp.status}`;
    cbs.setJobStageMsg(msg);
    useStudioStore.getState().setSessionSyncErrorMsg(msg);
    useStudioStore.getState().setLastErrorFocusTarget('build');
    return;
  }
  if (!resp.body) {
    throw new Error('Streaming response body unavailable.');
  }

  let acceptedJobId = '';
  let receivedTerminal = false;
  const reader = resp.body.getReader();
  const decoder = new TextDecoder();
  let buffer = '';

  const processSseFrame = (rawFrame: string) => {
    const lines = rawFrame.split(/\r?\n/);
    let eventName = 'message';
    const dataLines: string[] = [];
    for (const ln of lines) {
      if (ln.startsWith('event:')) {
        eventName = ln.slice(6).trim();
      } else if (ln.startsWith('data:')) {
        dataLines.push(ln.slice(5).trimStart());
      }
    }
    if (dataLines.length === 0) return;
    const rawData = dataLines.join('\n');
    let parsed: Record<string, unknown>;
    try {
      parsed = JSON.parse(rawData) as Record<string, unknown>;
    } catch {
      return;
    }

    if (eventName === 'job_accepted') {
      acceptedJobId = String(parsed.job_id || '');
      if (acceptedJobId) {
        useStudioStore.getState().setActiveJobProgress(acceptedJobId, 'Queued…', Date.now());
      }
      return;
    }

    if (eventName === 'stage_event') {
      const stage = typeof parsed.stage === 'string' ? parsed.stage : '';
      const message = typeof parsed.message === 'string' ? parsed.message : '';
      const line = stage && message ? `[${stage}] ${message}` : message;
      if (line) {
        cbs.setJobStageMsg(line);
        if (acceptedJobId) {
          useStudioStore.getState().setActiveJobProgress(acceptedJobId, line);
        }
      }
      return;
    }

    if (eventName === 'terminal_result') {
      receivedTerminal = true;
      const finalJobId = String(parsed.job_id || acceptedJobId || 'stream-job');
      const resObj = (parsed.result as Record<string, unknown> | null) ?? null;
      if (resObj) {
        const mergedRes = parsed.verified_bundle_components
          ? { ...resObj, verified_bundle_components: parsed.verified_bundle_components }
          : resObj;
        applyTerminalArchitectPayload(finalJobId, mergedRes, submissionCtx, cbs, {
          submittedRequestSnapshot: opts?.submittedRequestSnapshot,
        });
      }
    }
  };

  try {
    while (true) {
      const { value, done } = await reader.read();
      if (done) break;
      buffer += decoder.decode(value, { stream: true });
      let sepIdx: number;
      while ((sepIdx = buffer.search(/\r?\n\r?\n/)) >= 0) {
        const match = /\r?\n\r?\n/.exec(buffer.slice(sepIdx));
        const sepLen = match ? match[0].length : 2;
        const frame = buffer.slice(0, sepIdx);
        buffer = buffer.slice(sepIdx + sepLen);
        if (frame.trim()) {
          processSseFrame(frame);
        }
      }
      if (receivedTerminal) break;
    }
    if (!receivedTerminal && buffer.trim()) {
      processSseFrame(buffer);
    }
    if (!receivedTerminal && acceptedJobId) {
      await monitorArchitectJobUntilTerminal(acceptedJobId, submissionCtx, cbs, {
        isReconnectRetry: true,
        submittedRequestSnapshot: opts?.submittedRequestSnapshot,
      });
    }
  } finally {
    try {
      await reader.cancel();
    } catch {}
    useStudioStore.getState().setActiveJobProgress(null, '');
  }
}
