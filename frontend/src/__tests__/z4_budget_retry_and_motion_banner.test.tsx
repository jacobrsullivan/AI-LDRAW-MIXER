import React, { act } from 'react';
import { createRoot } from 'react-dom/client';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { StudioStatusBanner } from '../components/StudioStatusBanner';
import { GenerativeArchitectPanel, JobRunnerControls } from '../panels/GenerativeArchitectPanel';
import { useStudioStore } from '../state/useStudioStore';
import { INITIAL_STARTER_MPD } from '../state/verifiedDocumentSlice';

(globalThis as Record<string, unknown>).IS_REACT_ACT_ENVIRONMENT = true;

describe('Gate Z4 — Failed-Snapshot-Diff Budget Retry Across Tab/Control Edits & Unsupported Motion Banner', () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    window.sessionStorage.clear();
    useStudioStore.getState().loadMPDScene(INITIAL_STARTER_MPD, { recordHistory: false });
    useStudioStore.setState({
      authBootChecked: true,
      authRequired: false,
      authenticated: true,
      starterSyncState: 'SYNCED',
      activeWorkspaceTab: 'build',
      scalePreset: 'CALIBRATED',
      foundationPolicy: 'TABLE_FRICTION_ONLY',
      inventoryScope: 'FINITE_KIT',
      promptText: 'castle',
      lastTerminalJob: null,
    });
  });

  afterEach(() => {
    vi.restoreAllMocks();
    window.sessionStorage.clear();
  });

  it('UAT-002 (App. A Z4): Retry compares against failed job snapshot and submits strictly more conservative settings even after tab/control edits', async () => {
    const submittedPayloads: Array<Record<string, unknown>> = [];
    let syncedRev: string | null = null;

    vi.spyOn(globalThis, 'fetch').mockImplementation(async (input, init) => {
      const url = typeof input === 'string' ? input : (input as Request).url;
      if (url.includes('/api/session/') && url.endsWith('/sync')) {
        syncedRev = 'rev-srv-z4';
        return new Response(JSON.stringify({ scene_revision: syncedRev }), { status: 200 });
      }
      if (url.includes('/api/session/') && url.endsWith('/state')) {
        return new Response(
          JSON.stringify(syncedRev ? { exists: true, scene_revision: syncedRev } : { exists: false }),
          { status: 200 }
        );
      }
      if (url.endsWith('/api/architect/jobs')) {
        const parsed = JSON.parse(String(init?.body || '{}')) as Record<string, unknown>;
        submittedPayloads.push(parsed);
        return new Response(JSON.stringify({ job_id: `job-z4-${submittedPayloads.length}` }), { status: 200 });
      }
      if (url.includes('/api/architect/jobs/job-z4-1')) {
        return new Response(
          JSON.stringify({
            state: 'TERMINAL',
            result: {
              terminal_status: 'NO_CERTIFIED_RESULT_WITHIN_BUDGET',
              stopping_reason: 'Candidate budget exhausted.',
              budget_exhaustion_kind: 'CANDIDATE_BUDGET_EXHAUSTED',
            },
          }),
          { status: 200 }
        );
      }
      if (url.includes('/api/architect/jobs/job-z4-2')) {
        return new Response(
          JSON.stringify({
            state: 'TERMINAL',
            result: {
              terminal_status: 'SUCCEEDED',
              mpd_text: INITIAL_STARTER_MPD,
              new_scene_revision: 'rev-srv-z4-ok',
              constraint_context_sha256: 'e'.repeat(64),
            },
          }),
          { status: 200 }
        );
      }
      return new Response(
        JSON.stringify({ compatible: true, human_summary: 'OK', elapsed_ms: 2, scale_presets: [], warnings: [], examples: [] }),
        { status: 200 }
      );
    });

    let runnerControls: JobRunnerControls | null = null;
    const host = document.createElement('div');
    document.body.appendChild(host);
    const root = createRoot(host);

    await act(async () => {
      root.render(
        <>
          <StudioStatusBanner
            onCancelJob={() => void runnerControls?.cancelActiveJob()}
            onRetryStatusCheck={() => void runnerControls?.retryStatusCheck()}
            onRetryBuildWithPreset={(p) => void runnerControls?.triggerBuild(p)}
          />
          <GenerativeArchitectPanel
            onSuggestedAdditionsChange={() => {}}
            onRegisterControls={(c) => {
              runnerControls = c;
            }}
          />
        </>
      );
    });

    // 1. Submit initial CALIBRATED job -> fails with NO_CERTIFIED_RESULT_WITHIN_BUDGET
    await act(async () => {
      (host.querySelector('[data-testid="btn-generate-build"]') as HTMLButtonElement).click();
      await new Promise((r) => setTimeout(r, 220));
    });
    expect(submittedPayloads.length).toBe(1);
    expect(submittedPayloads[0].scale_preset).toBe('CALIBRATED');
    expect(host.querySelector('[data-testid="banner-budget-exhausted"]')).not.toBeNull();

    // 2. User switches tabs Build -> Settings -> Inspect -> Build AND tweaks scalePreset to MEGASTRUCTURE then back to CALIBRATED!
    await act(async () => {
      useStudioStore.getState().setActiveWorkspaceTab('settings');
      useStudioStore.getState().setScalePreset('MEGASTRUCTURE');
      useStudioStore.getState().setActiveWorkspaceTab('inspect');
      useStudioStore.getState().setScalePreset('CALIBRATED');
      useStudioStore.getState().setActiveWorkspaceTab('build');
    });

    // 3. Click banner Retry CTA -> MUST submit MINI (strictly different from failed CALIBRATED snapshot!)
    await act(async () => {
      (host.querySelector('[data-testid="banner-btn-retry-standard-size"]') as HTMLButtonElement).click();
      await new Promise((r) => setTimeout(r, 220));
    });
    expect(submittedPayloads.length).toBe(2);
    expect(submittedPayloads[1].scale_preset).toBe('MINI');
    expect(submittedPayloads[1].scale_preset).not.toBe(submittedPayloads[0].scale_preset);

    await act(async () => {
      root.unmount();
    });
    document.body.removeChild(host);
  });

  it('UAT-009 (App. A Z4): renders explicit banner-unsupported-capability with static-scope explanation and static-only alternatives', async () => {
    const host = document.createElement('div');
    document.body.appendChild(host);
    const root = createRoot(host);

    await act(async () => {
      useStudioStore.setState({
        lastTerminalJob: {
          jobId: 'job-motion-1',
          terminalStatus: 'UNSUPPORTED_CAPABILITY',
          stoppingReason: 'Functional moving mechanisms are outside Tier V1 static certification scope.',
          budgetExhaustionKind: null,
          requestedDims: null,
          achievedDims: null,
          detachedArtifactAvailable: false,
          datAlignmentStatus: 'UNCHECKED',
          physicalValidationStatus: 'UNKNOWN',
          landmarkNotes: [],
          quarantinedMoldsSkipped: [],
          providerSelectionDiagnostics: {},
          vlmEvaluated: false,
          intentInterpretation: {
            raw_prompt: 'fully working motorised gearbox with moving gears',
            canonical_prompt_sha256: 'a'.repeat(64),
            match_status: 'FUNCTIONAL_MOTION_UNSUPPORTED',
            evidence_source: 'NONE',
            assumed_interpretation_summary:
              'Functional moving mechanism (working motorised gearbox) is outside Tier V1 static certification scope; request a static pose.',
            proposed_alternatives: [
              'Re-prompt for a static display pose without moving mechanisms.',
            ],
          },
        },
      });
      root.render(
        <StudioStatusBanner
          onCancelJob={() => {}}
          onRetryStatusCheck={() => {}}
          onRetryBuildWithPreset={() => {}}
        />
      );
    });

    const banner = host.querySelector('[data-testid="banner-unsupported-capability"]');
    expect(banner).not.toBeNull();
    expect(banner?.textContent).toContain('outside Tier V1 static certification scope');
    expect(banner?.textContent).toContain('static display pose');

    await act(async () => {
      root.unmount();
    });
    document.body.removeChild(host);
  });

  it('Phase R3 (UAT-002): walking the full 5-rung budget retry ladder visits 5 distinct configurations with zero repeats and terminates cleanly', async () => {
    const submittedTuples: string[] = [];
    let syncedRev: string | null = null;

    vi.spyOn(globalThis, 'fetch').mockImplementation(async (input, init) => {
      const url = typeof input === 'string' ? input : (input as Request).url;
      if (url.includes('/api/session/') && url.endsWith('/sync')) {
        syncedRev = 'rev-srv-r3';
        return new Response(JSON.stringify({ scene_revision: syncedRev }), { status: 200 });
      }
      if (url.includes('/api/session/') && url.endsWith('/state')) {
        return new Response(
          JSON.stringify(syncedRev ? { exists: true, scene_revision: syncedRev } : { exists: false }),
          { status: 200 }
        );
      }
      if (url.endsWith('/api/architect/jobs')) {
        const parsed = JSON.parse(String(init?.body || '{}')) as Record<string, unknown>;
        const inv = (parsed.inventory_snapshot || {}) as Record<string, unknown>;
        submittedTuples.push(`${parsed.scale_preset}|${parsed.foundation_policy}|${inv.mode}`);
        return new Response(JSON.stringify({ job_id: `job-r3-${submittedTuples.length}` }), { status: 200 });
      }
      if (url.includes('/api/architect/jobs/job-r3-')) {
        return new Response(
          JSON.stringify({
            state: 'TERMINAL',
            result: {
              terminal_status: 'NO_CERTIFIED_RESULT_WITHIN_BUDGET',
              stopping_reason: 'Candidate budget exhausted.',
              budget_exhaustion_kind: 'CANDIDATE_BUDGET_EXHAUSTED',
            },
          }),
          { status: 200 }
        );
      }
      return new Response(
        JSON.stringify({ compatible: true, human_summary: 'OK', elapsed_ms: 2, scale_presets: [], warnings: [], examples: [] }),
        { status: 200 }
      );
    });

    useStudioStore.setState({
      scalePreset: 'MEGASTRUCTURE',
      foundationPolicy: 'TABLE_FRICTION_ONLY',
      inventoryScope: 'FINITE_KIT',
    });

    let runnerControls: JobRunnerControls | null = null;
    const host = document.createElement('div');
    document.body.appendChild(host);
    const root = createRoot(host);
    try {
      await act(async () => {
        root.render(
          <>
            <StudioStatusBanner
              onCancelJob={() => void runnerControls?.cancelActiveJob()}
              onRetryStatusCheck={() => void runnerControls?.retryStatusCheck()}
              onRetryBuildWithPreset={(p) => void runnerControls?.triggerBuild(p)}
            />
            <GenerativeArchitectPanel
              onSuggestedAdditionsChange={() => {}}
              onRegisterControls={(c) => {
                runnerControls = c;
              }}
            />
          </>
        );
      });

      // Step 1: Submit initial MEGASTRUCTURE build
      await act(async () => {
        (host.querySelector('[data-testid="btn-generate-build"]') as HTMLButtonElement).click();
        await new Promise((r) => setTimeout(r, 200));
      });

      // Steps 2..5: Click Retry CTA until the ladder reaches its terminal state
      for (let step = 0; step < 4; step++) {
        const btn = host.querySelector('[data-testid="banner-btn-retry-standard-size"]') as HTMLButtonElement | null;
        expect(btn).not.toBeNull();
        await act(async () => {
          btn!.click();
          await new Promise((r) => setTimeout(r, 200));
        });
      }

      expect(submittedTuples).toEqual([
        'MEGASTRUCTURE|TABLE_FRICTION_ONLY|FINITE_COLORED',
        'CALIBRATED|TABLE_FRICTION_ONLY|FINITE_COLORED',
        'MINI|TABLE_FRICTION_ONLY|FINITE_COLORED',
        'MINI|CLUTCHED_BASEPLATE|FINITE_COLORED',
        'MINI|CLUTCHED_BASEPLATE|OPEN_CATALOG',
      ]);
      expect(new Set(submittedTuples).size).toBe(5);

      // After rung 5 fails, automatic retry button MUST disappear and terminal guidance MUST appear!
      expect(host.querySelector('[data-testid="banner-btn-retry-standard-size"]')).toBeNull();
      expect(host.querySelector('[data-testid="banner-budget-ladder-exhausted"]')).not.toBeNull();
      expect(host.querySelector('[data-testid="banner-btn-edit-prompt-simplify"]')).not.toBeNull();
    } finally {
      await act(async () => {
        root.unmount();
      });
      document.body.removeChild(host);
    }
  });
});
