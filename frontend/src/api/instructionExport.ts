import { trackMixerEvent } from './analytics';
/**
 * Export a booklet: ask the server for a checked plan, draw each picture here, then collect the PDF.
 *
 * On stateless multi-instance serverless containers (`isPublicDemoRuntime() === true`), pictures are
 * drawn locally in WebGL with zero per-picture network calls and submitted in one atomic binary
 * `POST /api/instructions/compile-pdf` request so container scale-out / load-balancing never drops
 * mid-booklet state.
 */

import { isPublicDemoRuntime, studioFetch } from './studioClient';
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

export function packStatelessCompilePdfEnvelope(
  planRequestObj: Record<string, unknown>,
  planObj: unknown,
  drawnPictures: Array<{ id: string; blob: Blob; visibleShare: number; arrowAdded: boolean }>
): Blob {
  const manifest = JSON.stringify({
    plan_request: planRequestObj,
    plan: planObj,
    pictures: drawnPictures.map((p) => ({
      id: p.id,
      byte_length: p.blob.size,
      visible_share: p.visibleShare,
      arrow_added: p.arrowAdded,
    })),
  });
  const manifestBytes = new TextEncoder().encode(manifest);
  const header = new Uint8Array(4);
  new DataView(header.buffer).setUint32(0, manifestBytes.byteLength, false);
  return new Blob([header, manifestBytes, ...drawnPictures.map((p) => p.blob)], {
    type: 'application/octet-stream',
  });
}

export async function exportInstructions(req: InstructionExportRequest): Promise<InstructionExportResult> {
  const { signal, onProgress, assertUnchanged } = req;
  onProgress({ phase: 'planning', done: 0, total: 1 });
  const source =
    req.source instanceof Blob
      ? { zip_base64: await blobToBase64(req.source) }
      : { verified_bundle_components: req.source };
  const planRequestObj: Record<string, unknown> = {
    ...source,
    title: req.title,
    options: req.options,
    ...(req.owned ? { owned: req.owned } : {}),
  };
  const planResp = await studioFetch('/api/instructions/plan', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(planRequestObj),
    signal,
  });
  if (!planResp.ok) throw new Error(await readableError(planResp));
  const { plan_id, plan, drawing, stepped_mpd_text } = (await planResp.json()) as {
    plan_id: string;
    plan: { assemblies: Array<{ id: string; steps: PlanStep[] }> };
    drawing: InstructionDrawing;
    stepped_mpd_text?: string;
  };
  assertUnchanged();

  const useStatelessCompile = isPublicDemoRuntime();

  // Loaded on demand so the renderer costs nothing until somebody exports a booklet.
  const { InstructionStepRenderer } = await import('../core-viewer/three/instructionStepRenderer');
  const total = drawing.images.length;
  const nonPartCount = Math.max(1, drawing.images.filter((img) => img.kind !== 'part').length);
  const encodeOptions = useStatelessCompile
    ? {
        compactStateless: true,
        maxStepBytes: Math.max(28_000, Math.floor(2_900_000 / nonPartCount)),
        paperFillHex: req.options.theme === 'screen' ? '#E4E8EB' : '#FFFFFF',
      }
    : undefined;
  onProgress({ phase: 'loading', done: 0, total });
  const drawnPictures: Array<{ id: string; blob: Blob; visibleShare: number; arrowAdded: boolean }> = [];
  const renderer = new InstructionStepRenderer(drawing);
  try {
    await renderer.prepare(signal);
    for (let i = 0; i < total; i++) {
      signal.throwIfAborted();
      assertUnchanged();
      const picture = await renderer.draw(drawing.images[i], encodeOptions);
      drawnPictures.push(picture);
      if (!useStatelessCompile) {
        const query = `visible_share=${picture.visibleShare}&arrow_added=${picture.arrowAdded}`;
        const put = await studioFetch(
          `/api/instructions/${encodeURIComponent(plan_id)}/images/${encodeURIComponent(picture.id)}?${query}`,
          { method: 'PUT', headers: { 'Content-Type': 'image/png' }, body: picture.blob, signal }
        );
        if (!put.ok) throw new Error(await readableError(put));
      }
      onProgress({ phase: 'drawing', done: i + 1, total });
    }
  } finally {
    renderer.dispose();
  }

  assertUnchanged();
  onProgress({ phase: 'layout', done: total, total });
  const pdfResp = useStatelessCompile
    ? await studioFetch('/api/instructions/compile-pdf', {
        method: 'POST',
        headers: { 'Content-Type': 'application/octet-stream' },
        body: packStatelessCompilePdfEnvelope(planRequestObj, plan, drawnPictures),
        signal,
      })
    : await studioFetch(`/api/instructions/${encodeURIComponent(plan_id)}/pdf`, {
        method: 'POST',
        signal,
      });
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
  const steppedMpdUrl =
    useStatelessCompile && typeof stepped_mpd_text === 'string' && stepped_mpd_text.length > 0
      ? URL.createObjectURL(new Blob([stepped_mpd_text], { type: 'text/plain;charset=utf-8' }))
      : `/api/instructions/${encodeURIComponent(plan_id)}/stepped.mpd`;
  return {
    pdf,
    filename: named ? named[1] : 'building-instructions.pdf',
    stepOfBrick: new Map(main.flatMap((s, k) => s.instance_ids.map((id) => [id, k] as [string, number]))),
    stepCount: main.length,
    steppedMpdUrl,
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
