import React, { act } from 'react';
import { createRoot } from 'react-dom/client';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { DocumentBar } from '../components/DocumentBar';
import { GenerativeArchitectPanel } from '../panels/GenerativeArchitectPanel';
import { PhotoComparisonPanel } from '../panels/PhotoComparisonPanel';
import { useStudioStore } from '../state/useStudioStore';
import { INITIAL_STARTER_MPD } from '../state/verifiedDocumentSlice';

(globalThis as Record<string, unknown>).IS_REACT_ACT_ENVIRONMENT = true;

const SAMPLE_CSV = 'Part,Color,Quantity,Is Spare\n3001,4,24,False\n3003,15,16,False\n';

describe('Gate Z3 — EXTENDED_1 Default, (400-pc, All parts, Custom CSV) x (Text, Photo, Mesh) Matrix & Kit Oracle Notice', () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    window.sessionStorage.clear();
    useStudioStore.getState().loadMPDScene(INITIAL_STARTER_MPD, { recordHistory: false });
    useStudioStore.setState({
      authBootChecked: true,
      authRequired: false,
      authenticated: true,
      starterSyncState: 'SYNCED',
      workflowMode: 'EXTENDED_1',
      inventoryScope: 'FINITE_KIT',
      referenceMode: 'NONE',
      activePresetId: '10698-nested-400',
      uploadedInventoryFormat: 'PRESET_SET',
      uploadedInventoryRawText: null,
      uploadedPhotoDataUrl: null,
      uploadedPhotoFilename: null,
      uploadedMeshUploadId: null,
      uploadedMeshFilename: null,
      activeWorkspaceTab: 'build',
      reprojectionMetrics: {},
    });
  });

  afterEach(() => {
    vi.restoreAllMocks();
    window.sessionStorage.clear();
  });

  it('UAT-004 & UAT-008 (App. A Z3a): exercises (400-pc, All parts, Custom CSV) x (Text, Photo, Mesh) across tab switches, job payloads, and reopened bundle ledgers', async () => {
    const submittedPayloads: Array<Record<string, unknown>> = [];

    let syncedServerRev: string | null = null;
    vi.spyOn(globalThis, 'fetch').mockImplementation(async (input, init) => {
      const url = typeof input === 'string' ? input : (input as Request).url;
      if (url.includes('/api/architect/upload-media')) {
        return new Response(JSON.stringify({ upload_id: 'mesh-id-99' }), { status: 200 });
      }
      if (url.includes('/api/session/') && url.endsWith('/sync')) {
        syncedServerRev = 'rev-srv-1';
        return new Response(JSON.stringify({ scene_revision: 'rev-srv-1' }), { status: 200 });
      }
      if (url.includes('/api/session/') && url.endsWith('/state')) {
        return new Response(
          JSON.stringify(syncedServerRev ? { exists: true, scene_revision: syncedServerRev } : { exists: false }),
          { status: 200 }
        );
      }
      if (url.endsWith('/api/architect/jobs')) {
        const parsed = JSON.parse(String(init?.body || '{}')) as Record<string, unknown>;
        submittedPayloads.push(parsed);
        return new Response(JSON.stringify({ job_id: `job-${submittedPayloads.length}` }), { status: 200 });
      }
      if (url.includes('/api/architect/jobs/job-')) {
        return new Response(
          JSON.stringify({
            state: 'TERMINAL',
            result: {
              terminal_status: 'SUCCEEDED',
              mpd_text: INITIAL_STARTER_MPD,
              new_scene_revision: 'rev-srv-2',
              constraint_context_sha256: 'c'.repeat(64),
              inventory_ledger: {
                mode: 'FINITE_COLORED',
                supplied: { '3001:4': 24, '3003:15': 16 },
                usable_under_policy: { '3001:4': 24, '3003:15': 16 },
                reserved: {},
                used: { '3001:4': 3 },
                remaining: { '3001:4': 21, '3003:15': 16 },
              },
            },
          }),
          { status: 200 }
        );
      }
      if (url.endsWith('/api/architect/verify-bundle')) {
        return new Response(
          JSON.stringify({
            passed: true,
            verification_level: 'COMPLETE_V3_1_BUNDLE',
            bundle_version: '3.1',
            filename: 'csv_teapot.mpd',
            mpd_text: INITIAL_STARTER_MPD,
            artifact_context_sha256: 'd'.repeat(64),
            constraint_context: {
              foundation_policy: 'TABLE_FRICTION_ONLY',
              catalog_license_policy: 'FULL_COMPILED_CATALOG',
              inventory_input_snapshot: {
                mode: 'FINITE_COLORED',
                format_kind: 'REBRICKABLE_CSV',
                raw_payload: SAMPLE_CSV,
                is_total_stock: true,
                allow_mold_alias_substitution: true,
                allow_hidden_color_substitution: true,
                allow_same_footprint_split: true,
              },
            },
            inventory_ledger: {
              mode: 'FINITE_COLORED',
              supplied: { '3001:4': 24, '3003:15': 16 },
              usable_under_policy: { '3001:4': 24, '3003:15': 16 },
              reserved: {},
              used: { '3001:4': 3 },
              remaining: { '3001:4': 21, '3003:15': 16 },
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

    const host = document.createElement('div');
    document.body.appendChild(host);
    const root = createRoot(host);

    await act(async () => {
      root.render(
        <>
          <DocumentBar showMonacoDrawer={false} onToggleMonacoDrawer={() => {}} />
          <GenerativeArchitectPanel onSuggestedAdditionsChange={() => {}} />
        </>
      );
    });

    // 1. Fresh default MUST be EXTENDED_1 / FINITE_KIT (`400-pc`)
    expect(useStudioStore.getState().workflowMode).toBe('EXTENDED_1');
    expect(useStudioStore.getState().inventoryScope).toBe('FINITE_KIT');

    // 2. Test full 3x3 stock x media matrix across tab switches!
    const scopes = [
      {
        label: '400-pc',
        apply: () => {
          useStudioStore.getState().setActiveInventorySource('PRESET_SET', '10698-nested-400', null);
          useStudioStore.getState().setInventoryScope('FINITE_KIT');
        },
        expectMode: 'FINITE_COLORED',
        expectFmt: 'PRESET_SET',
      },
      {
        label: 'All parts',
        apply: () => {
          useStudioStore.getState().setInventoryScope('OPEN_CATALOG');
        },
        expectMode: 'OPEN_CATALOG',
        expectFmt: undefined,
      },
      {
        label: 'Custom CSV',
        apply: () => {
          useStudioStore.getState().setActiveInventorySource('REBRICKABLE_CSV', '10698-nested-400', SAMPLE_CSV);
          useStudioStore.getState().setInventoryScope('FINITE_KIT');
        },
        expectMode: 'FINITE_COLORED',
        expectFmt: 'REBRICKABLE_CSV',
      },
    ] as const;

    const mediaModes = ['NONE', 'PHOTO', 'MESH'] as const;

    for (const sc of scopes) {
      for (const mm of mediaModes) {
        await act(async () => {
          sc.apply();
          if (mm === 'NONE') {
            useStudioStore.getState().setUploadedPhotoDataUrl(null, null);
            useStudioStore.getState().setUploadedMeshAttachment(null, null);
            useStudioStore.getState().setReferenceMode('NONE');
          } else if (mm === 'PHOTO') {
            useStudioStore.getState().setUploadedPhotoDataUrl('data:image/jpeg;base64,AA==', 'teapot_ref.jpg');
            useStudioStore.getState().setReferenceMode('PHOTO');
          } else {
            useStudioStore.getState().setUploadedMeshAttachment('mesh-id-99', 'cabin_ref.glb');
            useStudioStore.getState().setReferenceMode('MESH');
          }
        });

        // Round-trip tabs: Build -> Settings -> Inspect -> Build
        for (const tab of ['settings', 'inspect', 'build'] as const) {
          await act(async () => {
            useStudioStore.getState().setActiveWorkspaceTab(tab);
          });
        }

        const snap = useStudioStore.getState().buildActiveInventorySnapshot();
        expect(snap.mode).toBe(sc.expectMode);
        if (sc.expectFmt) {
          expect(snap.format_kind).toBe(sc.expectFmt);
        }
        if (mm === 'PHOTO') {
          expect(host.querySelector('[data-testid="active-reference-badge"]')?.textContent).toContain('teapot_ref.jpg');
        } else if (mm === 'MESH') {
          expect(host.querySelector('[data-testid="active-reference-badge"]')?.textContent).toContain('cabin_ref.glb');
        }
      }
    }

    // 3. Submit Custom CSV + Mesh job and verify exact submitted payload!
    await act(async () => {
      (host.querySelector('[data-testid="btn-generate-build"]') as HTMLButtonElement).click();
      await new Promise((r) => setTimeout(r, 200));
    });
    expect(submittedPayloads.length).toBe(1);
    const subInv = submittedPayloads[0].inventory_snapshot as Record<string, unknown>;
    expect(subInv.mode).toBe('FINITE_COLORED');
    expect(subInv.format_kind).toBe('REBRICKABLE_CSV');
    expect(subInv.raw_payload).toBe(SAMPLE_CSV);
    expect(submittedPayloads[0].upload_id).toBe('mesh-id-99');

    // 4. Reopen `.mixer.zip` bundle and verify Custom CSV ledger & inventoryScope restore cleanly!
    await act(async () => {
      useStudioStore.getState().setInventoryScope('OPEN_CATALOG');
    });
    const zipFile = new File(['PK-zip'], 'csv_teapot.mixer.zip', { type: 'application/zip' });
    (window as unknown as Record<string, unknown>).__MIXER_USE_FS_PICKER__ = true;
    (window as unknown as Record<string, unknown>).showOpenFilePicker = vi.fn(async () => [
      {
        name: 'csv_teapot.mixer.zip',
        getFile: async () => zipFile,
      },
    ]);
    await act(async () => {
      (host.querySelector('[data-testid="btn-open-model"]') as HTMLButtonElement).click();
      await new Promise((r) => setTimeout(r, 20));
    });
    const discardBtn =
      (host.querySelector('[data-testid="btn-guard-discard"]') as HTMLButtonElement | null) ||
      (host.querySelector('[data-testid="btn-unsaved-discard"]') as HTMLButtonElement | null);
    if (discardBtn) {
      await act(async () => {
        discardBtn.click();
        await new Promise((r) => setTimeout(r, 80));
      });
    } else {
      await act(async () => {
        await new Promise((r) => setTimeout(r, 80));
      });
    }
    delete (window as unknown as Record<string, unknown>).__MIXER_USE_FS_PICKER__;
    delete (window as unknown as Record<string, unknown>).showOpenFilePicker;
    expect(useStudioStore.getState().inventoryScope).toBe('FINITE_KIT');
    expect(useStudioStore.getState().uploadedInventoryFormat).toBe('REBRICKABLE_CSV');
    expect(useStudioStore.getState().inventoryReport?.supplied).toEqual({ '3001:4': 24, '3003:15': 16 });

    await act(async () => {
      root.unmount();
    });
    document.body.removeChild(host);
  });

  it('UAT-005 (App. A Z3b): kit-palette shortfall notice appears ONLY when oracle_kit_palette_min_delta_e00 proves kit lacks hues', async () => {
    let rebuildTriggered = 0;
    const host = document.createElement('div');
    document.body.appendChild(host);
    const root = createRoot(host);

    await act(async () => {
      useStudioStore.setState({
        inventoryScope: 'FINITE_KIT',
        uploadedPhotoDataUrl: 'data:image/jpeg;base64,AA==',
        uploadedPhotoFilename: 'marc4c_01_teapot.jpg',
        // Case A: Kit actually HAS matching colours (`oracle_kit_palette_min_delta_e00 = 5.5`), even if mean_delta_e00 = 15!
        reprojectionMetrics: {
          source_photo_mean_delta_e00: 15.0,
          oracle_kit_palette_min_delta_e00: 5.5,
          open_catalog_oracle_min_delta_e00: 3.8,
        },
      });
      root.render(<PhotoComparisonPanel onRebuildOpenCatalog={() => { rebuildTriggered += 1; }} />);
    });

    // Must NOT falsely blame the kit when kit oracle ΔE_00 is low!
    expect(host.querySelector('[data-testid="kit-palette-shortfall-notice"]')).toBeNull();

    // Case B: Kit genuinely lacks matching hues (`oracle_kit_palette_min_delta_e00 = 17.8`, open oracle = `4.1`)
    await act(async () => {
      useStudioStore.setState({
        reprojectionMetrics: {
          source_photo_mean_delta_e00: 19.2,
          oracle_kit_palette_min_delta_e00: 17.8,
          open_catalog_oracle_min_delta_e00: 4.1,
        },
      });
    });
    expect(host.querySelector('[data-testid="kit-palette-shortfall-notice"]')).not.toBeNull();

    await act(async () => {
      (host.querySelector('[data-testid="btn-rebuild-open-catalog"]') as HTMLButtonElement).click();
    });
    expect(useStudioStore.getState().inventoryScope).toBe('OPEN_CATALOG');
    expect(rebuildTriggered).toBe(1);

    await act(async () => {
      root.unmount();
    });
    document.body.removeChild(host);
  });
});
