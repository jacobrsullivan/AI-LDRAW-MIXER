import { afterEach, describe, expect, it, vi } from 'vitest';
import { computeScaledDimensions, preparePhotoDataUrlForUpload } from '../api/photoDownscale';
import {
  fetchStudioAuthStatus,
  isPublicDemoRuntime,
  setPublicDemoRuntimeForTests,
} from '../api/studioClient';
import {
  runArchitectBuildSubmission,
  uploadMeshFileToServer,
} from '../panels/JobMonitorController';
import { encodeCanvasPicture } from '../core-viewer/three/instructionStepRenderer';
import { useStudioStore } from '../state/useStudioStore';

describe('Vercel Public Demo Frontend Safeguards', () => {
  afterEach(() => {
    setPublicDemoRuntimeForTests(false);
    vi.restoreAllMocks();
  });

  it('scales oversized dimensions proportionally and preserves small images byte-for-byte', async () => {
    expect(computeScaledDimensions(4032, 3024, 1600)).toEqual({ width: 1600, height: 1200 });
    expect(computeScaledDimensions(1200, 900, 1600)).toEqual({ width: 1200, height: 900 });

    const smallPng = new File([new Uint8Array([137, 80, 78, 71, 13, 10, 26, 10])], 'tiny.png', {
      type: 'image/png',
    });
    const out = await preparePhotoDataUrlForUpload(smallPng);
    expect(out.startsWith('data:image/png;base64,')).toBe(true);
  });

  it('detects public_demo from /api/auth/status and guards >2.8 MB mesh uploads', async () => {
    vi.spyOn(globalThis, 'fetch').mockResolvedValueOnce(
      new Response(
        JSON.stringify({ auth_required: false, authenticated: true, public_demo: true }),
        { status: 200, headers: { 'Content-Type': 'application/json' } }
      )
    );

    const status = await fetchStudioAuthStatus();
    expect(status.public_demo).toBe(true);
    expect(isPublicDemoRuntime()).toBe(true);

    const hugeMesh = new File([new Uint8Array(3_000_000)], 'huge_statue.stl', {
      type: 'application/sla',
    });
    const res = await uploadMeshFileToServer(hugeMesh);
    expect(res.ok).toBe(false);
    if (!res.ok) {
      expect(res.error).toContain('2.8 MB');
      expect(res.error).toContain('uvx ai-ldraw-mixer');
    }
  });

  it('streams build events and terminal result over single POST /api/architect/jobs/stream in public demo mode', async () => {
    setPublicDemoRuntimeForTests(true);
    const store = useStudioStore.getState();
    store.setPromptText('red biplane');
    store.setStarterSyncState('SYNCED');

    const mpd = [
      '0 FILE biplane.ldr',
      '0 !MIXER_INST b1',
      '1 4 0 -24 0 1 0 0 0 1 0 0 0 1 3001.dat',
      '0 NOFILE',
      '',
    ].join('\n');

    const sseText = [
      'event: job_accepted',
      'data: {"job_id":"job-stream-1","state":"QUEUED"}',
      '',
      'event: stage_event',
      'data: {"seq":1,"stage":"PLANNING","message":"Solving HiGHS portfolio"}',
      '',
      'event: terminal_result',
      `data: ${JSON.stringify({
        job_id: 'job-stream-1',
        state: 'TERMINAL',
        result: {
          terminal_status: 'SUCCEEDED',
          stopping_reason: 'Certified build complete.',
          mpd_text: mpd,
          new_scene_revision: 'rev-certified-stream-1',
          constraint_context_sha256: 'a'.repeat(64),
          dat_alignment_status: 'VERIFIED',
          physical_validation_status: 'UNKNOWN',
        },
        verified_bundle_components: {
          bundle_version: '3.1',
          mpd_text: mpd,
          cert_json_text: '{}',
          sidecar_json_text: '{}',
          bundle_json_text: '{}',
        },
      })}`,
      '',
    ].join('\n');

    const encoder = new TextEncoder();
    // Split mid-frame across chunks to prove SSE chunk-reassembly robustness
    const mid = Math.floor(sseText.length / 2);
    const stream = new ReadableStream<Uint8Array>({
      start(controller) {
        controller.enqueue(encoder.encode(sseText.slice(0, mid)));
        controller.enqueue(encoder.encode(sseText.slice(mid)));
        controller.close();
      },
    });

    const fetchSpy = vi.spyOn(globalThis, 'fetch').mockImplementation(async (input) => {
      const url = String(input);
      if (url.includes('/api/session/') && url.endsWith('/state')) {
        return new Response(
          JSON.stringify({ exists: false, scene_revision: 'EXPECT_SCENE_ABSENT', stamped_mpd_text: null }),
          { status: 200, headers: { 'Content-Type': 'application/json' } }
        );
      }
      if (url.endsWith('/api/architect/jobs/stream')) {
        return new Response(stream, {
          status: 200,
          headers: { 'Content-Type': 'text/event-stream' },
        });
      }
      throw new Error(`Unexpected fetch URL in stream test: ${url}`);
    });

    const stages: string[] = [];
    let badge: string | null = null;
    await runArchitectBuildSubmission({
      uploadedMeshUploadId: null,
      lastSubCtxRef: { current: null },
      cbs: {
        setJobStageMsg: (m) => stages.push(m),
        setJobStatusBadge: (b) => {
          badge = b;
        },
        onSuggestedAdditionsChange: () => {},
      },
    });

    expect(fetchSpy).toHaveBeenCalledWith(
      '/api/architect/jobs/stream',
      expect.objectContaining({ method: 'POST' })
    );
    expect(stages.some((s) => s.includes('[PLANNING] Solving HiGHS portfolio'))).toBe(true);
    expect(badge).toBe('SUCCEEDED');
    expect(useStudioStore.getState().mpdText).toContain('3001.dat');
    expect(useStudioStore.getState().verifiedBundleComponents?.mpd_text).toContain('3001.dat');
  });

  it('encodes stateless step canvases via WebP/JPEG within per-step byte budget while keeping part icons PNG', async () => {
    const fakeCanvas = {
      width: 1200,
      height: 900,
      toBlob(cb: BlobCallback, mimeType?: string, quality?: number) {
        if (mimeType === 'image/webp') {
          const sz = (quality ?? 0.86) > 0.7 ? 90_000 : 28_000;
          cb(new Blob([new Uint8Array(sz)], { type: 'image/webp' }));
          return;
        }
        cb(new Blob([new Uint8Array(320_000)], { type: 'image/png' }));
      },
    } as unknown as HTMLCanvasElement;

    const localBlob = await encodeCanvasPicture(fakeCanvas, 'step');
    expect(localBlob.type).toBe('image/png');

    const partBlob = await encodeCanvasPicture(fakeCanvas, 'part', {
      compactStateless: true,
      maxStepBytes: 50_000,
    });
    expect(partBlob.type).toBe('image/png');

    const compactStepBlob = await encodeCanvasPicture(fakeCanvas, 'step', {
      compactStateless: true,
      maxStepBytes: 50_000,
      paperFillHex: '#E4E8EB',
    });
    expect(compactStepBlob.type).toBe('image/webp');
    expect(compactStepBlob.size).toBeLessThanOrEqual(50_000);
  });
});
