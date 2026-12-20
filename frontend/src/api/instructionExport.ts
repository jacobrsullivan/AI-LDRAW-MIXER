import { trackMixerEvent } from './analytics';
/**
 * Export a booklet: ask the server for a checked plan, draw each picture here, then collect the PDF.
 */

import { studioFetch } from './studioClient';
import type { VerifiedBundleComponents } from '../state/verifiedDocumentSlice';
import type { ParsedMPDDocument } from '../ldraw-mpd/mpdParser';
import type { InstructionDrawing } from '../core-viewer/three/instructionStepRenderer';

export interface InstructionExportOptions {
  density: 'beginner' | 'standard' | 'expert';
  page_size: 'a4' | 'letter';
  theme: 'screen' | 'print';
}

export type InstructionExportPhase = 'planning' | 'loading' | 'drawing' | 'layout';

export interface InstructionExportProgress {
  phase: InstructionExportPhase;
  done: number;
  total: number;
}

export interface InstructionExportResult {
  pdf: Blob;
  filename: string;
  /** Main-model step (from 0) in which each brick appears; sub-assemblies appear when they are attached. */
  stepOfBrick: Map<string, number>;
  stepCount: number;
  steppedMpdUrl: string;
}

/** The verified model: a `.mixer.zip`, or the same files unpacked. The server verifies either one again. */
export type InstructionSource = Blob | VerifiedBundleComponents;

export interface InstructionExportRequest {
  source: InstructionSource;
  title: string;
  options: InstructionExportOptions;
  owned?: Record<string, number>;
  signal: AbortSignal;
  onProgress: (p: InstructionExportProgress) => void;
  /** Throws when the model changed after the export began. */
  assertUnchanged: () => void;
}

/** Extract finite coloured kit counts (`'part:colour' -> quantity`) from the Studio state when active. */
export function ownedFromStudioState(state: {
  inventoryScope?: string;
  inventoryReport?: { mode?: string; supplied?: Record<string, number> } | null;
  dictInventoryMode?: string;
  dictColoredCounts?: Record<string, number>;
}): Record<string, number> | undefined {
  const normalize = (raw: Record<string, number>): Record<string, number> => {
    const out: Record<string, number> = {};
    for (const [k, v] of Object.entries(raw)) {
      const text = k.trim().toLowerCase();
      if (!text.includes(':')) continue;
      const [part, color] = text.split(':', 2);
      const clean = `${part.replace(/\.dat$/, '')}:${color}`;
      out[clean] = (out[clean] ?? 0) + Number(v || 0);
    }
    return out;
  };
  if (state.inventoryReport?.mode === 'FINITE_COLORED' && state.inventoryReport.supplied) {
    return normalize(state.inventoryReport.supplied);
  }
  if (
    state.inventoryScope === 'FINITE_KIT' &&
    state.dictInventoryMode === 'FINITE_COLORED' &&
    state.dictColoredCounts &&
    Object.keys(state.dictColoredCounts).length > 0
  ) {
    return normalize(state.dictColoredCounts);
  }
  return undefined;
}

interface PlanStep {
  instance_ids: string[];
}

async function blobToBase64(blob: Blob): Promise<string> {
  const bytes = new Uint8Array(await blob.arrayBuffer());
  let text = '';
  for (let i = 0; i < bytes.length; i += 0x8000) {
    text += String.fromCharCode(...bytes.subarray(i, i + 0x8000));
  }
  return btoa(text);
}

export async function readableError(resp: Response): Promise<string> {
  const body = (await resp.json().catch(() => null)) as { detail?: unknown } | null;
  const detail = body?.detail;
  if (typeof detail === 'string') return detail;
  if (detail && typeof detail === 'object' && typeof (detail as { message?: unknown }).message === 'string') {
    return (detail as { message: string }).message;
  }
  return `The server answered with an error (${resp.status}).`;
}

export async function exportInstructions(req: InstructionExportRequest): Promise<InstructionExportResult> {
  const { signal, onProgress, assertUnchanged } = req;
  onProgress({ phase: 'planning', done: 0, total: 1 });
  const source =
    req.source instanceof Blob
      ? { zip_base64: await blobToBase64(req.source) }
      : { verified_bundle_components: req.source };
  const planRequestBody = JSON.stringify({
    ...source,
    title: req.title,
    options: req.options,
    ...(req.owned ? { owned: req.owned } : {}),
  });
  const requestFreshPlan = async () => {
    const resp = await studioFetch('/api/instructions/plan', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: planRequestBody,
      signal,
    });
    if (!resp.ok) throw new Error(await readableError(resp));
    return (await resp.json()) as {
      plan_id: string;
      plan: { assemblies: Array<{ id: string; steps: PlanStep[] }> };
      drawing: InstructionDrawing;
    };
  };

  let { plan_id, plan, drawing } = await requestFreshPlan();
  assertUnchanged();

  // Loaded on demand so the renderer costs nothing until somebody exports a booklet.
  const { InstructionStepRenderer } = await import('../core-viewer/three/instructionStepRenderer');
  const total = drawing.images.length;
  onProgress({ phase: 'loading', done: 0, total });
  const drawnPictures: Array<{ id: string; blob: Blob; visibleShare: number; arrowAdded: boolean }> = [];
  const uploadPicture = (targetPlanId: string, pic: { id: string; blob: Blob; visibleShare: number; arrowAdded: boolean }) => {
    const query = `visible_share=${pic.visibleShare}&arrow_added=${pic.arrowAdded}`;
    return studioFetch(
      `/api/instructions/${encodeURIComponent(targetPlanId)}/images/${encodeURIComponent(pic.id)}?${query}`,
      { method: 'PUT', headers: { 'Content-Type': 'image/png' }, body: pic.blob, signal }
    );
  };
  const reseedPlanAndReplayUploads = async () => {
    const fresh = await requestFreshPlan();
    plan_id = fresh.plan_id;
    plan = fresh.plan;
    for (const prevPic of drawnPictures) {
      signal.throwIfAborted();
      const replayPut = await uploadPicture(plan_id, prevPic);
      if (!replayPut.ok) throw new Error(await readableError(replayPut));
    }
  };

  const renderer = new InstructionStepRenderer(drawing);
  try {
    await renderer.prepare(signal);
    for (let i = 0; i < total; i++) {
      signal.throwIfAborted();
      assertUnchanged();
      const picture = await renderer.draw(drawing.images[i]);
      drawnPictures.push(picture);
      const put = await uploadPicture(plan_id, picture);
      if (put.status === 404) {
        // Serverless container scale-out / cold instance recovery without re-rendering WebGL
        await reseedPlanAndReplayUploads();
      } else if (!put.ok) {
        throw new Error(await readableError(put));
      }
      onProgress({ phase: 'drawing', done: i + 1, total });
    }
  } finally {
    renderer.dispose();
  }

  assertUnchanged();
  onProgress({ phase: 'layout', done: total, total });
  let pdfResp = await studioFetch(`/api/instructions/${encodeURIComponent(plan_id)}/pdf`, { method: 'POST', signal });
  if (pdfResp.status === 404) {
    await reseedPlanAndReplayUploads();
    pdfResp = await studioFetch(`/api/instructions/${encodeURIComponent(plan_id)}/pdf`, { method: 'POST', signal });
  }
  if (!pdfResp.ok) throw new Error(await readableError(pdfResp));
  const pdf = await pdfResp.blob();
  signal.throwIfAborted();
  assertUnchanged();
  const main = plan.assemblies[0].steps;
  const named = /filename="([^"]+)"/.exec(pdfResp.headers.get('Content-Disposition') ?? '');
  trackMixerEvent('instruction_booklet_export', {
    build_route: 'instructions_pdf',
    scene_name: named ? named[1] : 'building-instructions.pdf',
    piece_count: String(main.length),
  });
  return {
    pdf,
    filename: named ? named[1] : 'building-instructions.pdf',
    stepOfBrick: new Map(main.flatMap((s, k) => s.instance_ids.map((id) => [id, k] as [string, number]))),
    stepCount: main.length,
    steppedMpdUrl: `/api/instructions/${encodeURIComponent(plan_id)}/stepped.mpd`,
  };
}

/** The same model with its bricks numbered by booklet step, so the existing step slider follows the booklet. */
export function withInstructionSteps(
  doc: ParsedMPDDocument,
  stepOfBrick: Map<string, number>,
  stepCount: number
): ParsedMPDDocument {
  if (!doc.leaves.every((leaf) => stepOfBrick.has(leaf.brickInstanceId))) return doc;
  return {
    ...doc,
    leaves: doc.leaves.map((leaf) => ({ ...leaf, globalStepIndex: stepOfBrick.get(leaf.brickInstanceId)! })),
    totalBuildSteps: stepCount,
  };
}
