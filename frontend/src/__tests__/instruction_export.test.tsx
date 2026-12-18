import React, { act } from 'react';
import { createRoot, Root } from 'react-dom/client';
import * as THREE from 'three';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { ownedFromStudioState, readableError, withInstructionSteps } from '../api/instructionExport';
import {
  anchorMaskArrow,
  brickMatrix,
  contrastRatio,
  drawnEdgeColor,
  drawnFillColor,
  outlineRing,
} from '../core-viewer/three/instructionStepRenderer';
import { InstructionExportDialog, progressText } from '../panels/InstructionExportDialog';
import { useStudioStore } from '../state/useStudioStore';

(globalThis as Record<string, unknown>).IS_REACT_ACT_ENVIRONMENT = true;

describe('instruction drawing rules', () => {
  it('gives every common colour an edge with at least 3:1 contrast', () => {
    // Black, Blue, Green, Red, Brown, White, Tan, Dark Blue, Dark Red, Reddish Brown, both bluish greys
    for (const color of [0, 1, 2, 4, 6, 15, 19, 272, 320, 70, 71, 72]) {
      const fill = drawnFillColor(color);
      expect(contrastRatio(fill, drawnEdgeColor(fill)), `colour ${color}`).toBeGreaterThanOrEqual(3);
    }
  });

  it('lightens black parts but leaves other colours alone', () => {
    expect(drawnFillColor(0)).toBe(0x2c2c2c);
    expect(drawnFillColor(4)).not.toBe(0x2c2c2c);
  });

  it('places bricks without mirroring them', () => {
    const turned = brickMatrix([10, -24, 30], [0, 0, -1, 0, 1, 0, 1, 0, 0]);
    expect(turned.determinant()).toBeCloseTo(1);
    expect(new THREE.Vector3(0, 0, 0).applyMatrix4(turned).toArray()).toEqual([10, -24, 30]);
  });

  it('outlines a shape without covering it', () => {
    const width = 9;
    const mask = new Uint8Array(81);
    mask[4 * width + 4] = 1;
    const ring = outlineRing(mask, width, 9, 2);
    expect(ring[4 * width + 4]).toBe(0);
    expect(ring.reduce((a, b) => a + b, 0)).toBe(24);
    expect(ring[4 * width + 1]).toBe(0);
  });

  it('anchors arrows across clear air or at the visible rim when socketed behind a front wall', () => {
    const size = 40;
    const clear = new Uint8Array(size * size);
    // Lifted brick visible in rows 24..30 (bottom-up WebGL rows -> canvas y around 250..400 of 1000)
    for (let r = 24; r <= 30; r++) for (let c = 18; c <= 22; c++) clear[r * size + c] = 1;
    const clearArrow = anchorMaskArrow(clear, clear, size, 1000, 1000, 120);
    expect(clearArrow).not.toBeNull();
    expect(clearArrow!.end.y - clearArrow!.start.y).toBeCloseTo(120, 0);

    // Deep-socket case: aloneMask extends down to row 4 (y ~ 900), front wall occludes rows 8..21, AND a tiny sliver peeks out at rows 4..6!
    const alone = new Uint8Array(size * size);
    const scene = new Uint8Array(size * size);
    for (let r = 4; r <= 32; r++) for (let c = 18; c <= 22; c++) alone[r * size + c] = 1;
    for (let r = 22; r <= 32; r++) for (let c = 18; c <= 22; c++) scene[r * size + c] = 1;
    for (let r = 4; r <= 6; r++) for (let c = 18; c <= 22; c++) scene[r * size + c] = 1;
    const rimArrow = anchorMaskArrow(scene, alone, size, 1000, 1000, 110);
    expect(rimArrow).not.toBeNull();
    expect(rimArrow!.start.y).toBeLessThan(450);
    expect(rimArrow!.end.y).toBeLessThan(520); // clamped near visible upper rim (~450), ignoring the tiny bottom sliver at ~900!

    // Front-draped tall sub-assembly reaching below `placed`: arrow presses downward from above its top instead of into empty air below.
    const placedBehind = new Uint8Array(size * size);
    for (let r = 10; r <= 20; r++) for (let c = 14; c <= 26; c++) placedBehind[r * size + c] = 1;
    const frontDraped = new Uint8Array(size * size);
    for (let r = 6; r <= 30; r++) for (let c = 18; c <= 22; c++) frontDraped[r * size + c] = 1;
    const topPress = anchorMaskArrow(frontDraped, frontDraped, size, 1000, 1000, 90, placedBehind);
    expect(topPress).not.toBeNull();
    expect(topPress!.end.y).toBeLessThan(250); // above top of frontDraped (row 30 -> y ~ 237), never down below row 6 (y ~ 850)!
  });
});

describe('export helpers', () => {
  it('explains errors in words', async () => {
    const say = (body: unknown) => readableError(new Response(JSON.stringify(body), { status: 422 }));
    expect(await say({ detail: { code: 'X', message: 'No building order was found.' } })).toBe(
      'No building order was found.'
    );
    expect(await say({ detail: 'Expired.' })).toBe('Expired.');
    expect(await readableError(new Response('oops', { status: 500 }))).toContain('500');
    expect(progressText({ phase: 'drawing', done: 3, total: 9 })).toBe('Drawing picture 3 of 9');
  });

  it('lets the step slider follow the booklet only when every brick is in it', () => {
    const doc = useStudioStore.getState().parsedDoc;
    const steps = new Map(doc.leaves.map((leaf, k) => [leaf.brickInstanceId, k] as [string, number]));
    const numbered = withInstructionSteps(doc, steps, doc.leaves.length);
    expect(numbered.totalBuildSteps).toBe(doc.leaves.length);
    expect(numbered.leaves.map((l) => l.globalStepIndex)).toEqual(doc.leaves.map((_, k) => k));
    steps.delete(doc.leaves[0].brickInstanceId);
    expect(withInstructionSteps(doc, steps, 9)).toBe(doc);
  });

  it('extracts finite coloured kit counts from Studio state and omits open catalogue', () => {
    expect(ownedFromStudioState({ inventoryScope: 'OPEN_CATALOG', inventoryReport: { mode: 'OPEN_CATALOG', supplied: {} } })).toBeUndefined();
    expect(
      ownedFromStudioState({
        inventoryScope: 'FINITE_KIT',
        inventoryReport: { mode: 'FINITE_COLORED', supplied: { '3001.dat:4': 2, '3023:15': 6 } },
      })
    ).toEqual({ '3001:4': 2, '3023:15': 6 });
  });
});

describe('InstructionExportDialog', () => {
  let host: HTMLDivElement;
  let root: Root;
  const onClose = vi.fn();
  const onDownload = vi.fn();

  const render = async (loadSource: () => Promise<Blob | null>) => {
    await act(async () => {
      root.render(
        <InstructionExportDialog title="desk" loadSource={loadSource} onDownload={onDownload} onClose={onClose} />
      );
    });
  };
  const find = (id: string) => host.querySelector<HTMLElement>(`[data-testid="${id}"]`);
  const click = async (id: string) => {
    await act(async () => {
      find(id)!.click();
    });
  };

  beforeEach(() => {
    host = document.createElement('div');
    document.body.appendChild(host);
    root = createRoot(host);
    onClose.mockReset();
    onDownload.mockReset();
  });
  afterEach(async () => {
    await act(async () => root.unmount());
    host.remove();
    vi.unstubAllGlobals();
  });

  it('shows the reason when the server refuses, and saves nothing', async () => {
    const detail = { code: 'NO_BUILD_ORDER', message: 'No building order was found.' };
    const fetchMock = vi.fn(async () => new Response(JSON.stringify({ detail }), { status: 422 }));
    vi.stubGlobal('fetch', fetchMock);
    await render(async () => new Blob(['zip']));
    await click('instruction-density-expert');
    await click('btn-instruction-start');
    await act(async () => {
      await vi.waitFor(() => expect(find('instruction-error')?.textContent).toBe(detail.message));
    });
    const sent = JSON.parse(String((fetchMock.mock.calls[0] as unknown as [string, RequestInit])[1].body));
    expect(sent.options).toEqual({ density: 'expert', page_size: 'a4', theme: 'screen' });
    expect(onDownload).not.toHaveBeenCalled();
  });

  it('stops when the model changes during the export', async () => {
    const before = useStudioStore.getState().sceneRevision;
    vi.stubGlobal(
      'fetch',
      vi.fn(async () => {
        useStudioStore.setState({ sceneRevision: 'rev-changed' });
        return new Response(JSON.stringify({ plan_id: 'x', plan: { assemblies: [] }, drawing: { images: [] } }));
      })
    );
    await render(async () => new Blob(['zip']));
    await click('btn-instruction-start');
    await act(async () => {
      await vi.waitFor(() => expect(find('instruction-error')?.textContent).toContain('model changed'));
    });
    expect(onDownload).not.toHaveBeenCalled();
    useStudioStore.setState({ sceneRevision: before });
  });

  it('cancels quietly and can start again', async () => {
    vi.stubGlobal('fetch', vi.fn(() => new Promise<Response>(() => {})));
    await render(async () => new Blob(['zip']));
    await click('btn-instruction-start');
    expect(find('instruction-progress')).not.toBeNull();
    await click('btn-instruction-cancel');
    expect(find('instruction-progress')).toBeNull();
    expect(find('instruction-error')).toBeNull();
    expect(find('btn-instruction-start')).not.toBeNull();
  });
});
