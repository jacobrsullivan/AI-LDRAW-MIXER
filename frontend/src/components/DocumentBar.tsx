import React, { useCallback, useEffect, useRef, useState } from 'react';
import { trackMixerEvent } from '../api/analytics';
import { isPublicDemoRuntime, studioFetch } from '../api/studioClient';
import { InstructionExportDialog } from '../panels/InstructionExportDialog';
import {
  CatalogLicenseType,
  FoundationPolicyType,
  InventoryLedgerSummary,
  StudioWorkspaceTab,
  computeUiSettingsFingerprint,
  isDocumentDirty,
  isSceneCurrentlyVerified,
  isStudioSessionAuthorized,
  useStudioStore,
} from '../state/useStudioStore';
import {
  IntentInterpretationDTO,
  TargetFidelityDTO,
  VerifiedBundleComponents,
  extractRestoredContextFromVerifiedBundle,
} from '../state/verifiedDocumentSlice';

export interface WritableFileHandleLike {
  name: string;
  getFile?: () => Promise<File>;
  createWritable: () => Promise<{
    write: (data: string | Blob | Uint8Array) => Promise<void>;
    close: () => Promise<void>;
  }>;
}

interface BuiltinExampleDTO {
  id: string;
  title: string;
  filename: string;
  description: string;
  mpd_text: string;
  certified_bundle?: boolean;
}

const FALLBACK_EXAMPLES: BuiltinExampleDTO[] = [
  {
    id: 'courtyard_keep',
    title: 'Courtyard Watchtower Keep',
    filename: 'courtyard_keep.ldr',
    description: 'Modular courtyard walls & watchtower starter scene.',
    mpd_text: `0 FILE courtyard_keep.ldr\n0 !MIXER_INST b1\n1 71 -20 -24 0 1 0 0 0 1 0 0 0 1 3001.dat\n0 !MIXER_INST b2\n1 4 20 -24 0 1 0 0 0 1 0 0 0 1 3001.dat\n0 NOFILE\n`,
  },
  {
    id: 'twin_wing_biplane',
    title: 'Red & White Twin-Wing Biplane',
    filename: 'twin_wing_biplane.mpd',
    description: 'Tabletop biplane with red fuselage & mirrored white wings.',
    mpd_text: `0 FILE twin_wing_biplane.ldr\n0 !MIXER_INST bp1\n1 15 -40 -24 0 1 0 0 0 1 0 0 0 1 3020.dat\n0 !MIXER_INST bp2\n1 15 40 -24 0 1 0 0 0 1 0 0 0 1 3020.dat\n0 !MIXER_INST bp3\n1 4 0 -48 0 1 0 0 0 1 0 0 0 1 3001.dat\n0 NOFILE\n`,
  },
];

function fileToBase64(file: File): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => {
      const res = String(reader.result || '');
      resolve(res.includes(',') ? res.split(',', 2)[1] : res);
    };
    reader.onerror = () => reject(reader.error || new Error('Failed to read file as base64.'));
    reader.readAsDataURL(file);
  });
}

function triggerBrowserDownload(blob: Blob, filename: string): void {
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  document.body.removeChild(a);
  URL.revokeObjectURL(url);
}

interface PendingReplacementAction {
  kind: 'open-input-files' | 'open-picker' | 'open-example' | 'reload';
  files?: File[];
  example?: BuiltinExampleDTO;
}

interface DocumentBarProps {
  showMonacoDrawer: boolean;
  onToggleMonacoDrawer: () => void;
}

export const DocumentBar: React.FC<DocumentBarProps> = ({
  showMonacoDrawer,
  onToggleMonacoDrawer,
}) => {
  const sceneId = useStudioStore((s) => s.sceneId);
  const sceneRevision = useStudioStore((s) => s.sceneRevision);
  const documentEpoch = useStudioStore((s) => s.documentEpoch);
  const documentFilename = useStudioStore((s) => s.documentFilename);
  const mutationSeq = useStudioStore((s) => s.mutationSeq);
  const lastSavedMutationSeq = useStudioStore((s) => s.lastSavedMutationSeq);
  const hasWritableFileHandle = useStudioStore((s) => s.hasWritableFileHandle);
  const activeWorkspaceTab = useStudioStore((s) => s.activeWorkspaceTab);
  const setActiveWorkspaceTab = useStudioStore((s) => s.setActiveWorkspaceTab);
  const isVerified = useStudioStore((s) => isSceneCurrentlyVerified(s));
  const verifiedBundleComponents = useStudioStore((s) => s.verifiedBundleComponents);
  const certifiedBundleJobId = useStudioStore((s) => s.certifiedBundleJobId);
  const certifiedBundleResult = useStudioStore((s) => s.certifiedBundleResultForExport);
  const openModelDocument = useStudioStore((s) => s.openModelDocument);
  const beginSaveOperation = useStudioStore((s) => s.beginSaveOperation);
  const completeSaveOperation = useStudioStore((s) => s.completeSaveOperation);
  const setFileErrorMsg = useStudioStore((s) => s.setFileErrorMsg);

  const authBootChecked = useStudioStore((s) => s.authBootChecked);
  const authRequired = useStudioStore((s) => s.authRequired);
  const authenticated = useStudioStore((s) => s.authenticated);
  const isAuthorized = isStudioSessionAuthorized({ authBootChecked, authRequired, authenticated });

  const isDirty = isDocumentDirty({ mutationSeq, lastSavedMutationSeq });

  const fileInputRef = useRef<HTMLInputElement | null>(null);
  const discardApprovedForInputRef = useRef<boolean>(false);
  const activeHandleRef = useRef<WritableFileHandleLike | null>(null);
  const openSeqRef = useRef<number>(0);
  const [examplesOpen, setExamplesOpen] = useState<boolean>(false);
  const [examples, setExamples] = useState<BuiltinExampleDTO[]>(FALLBACK_EXAMPLES);
  const [pendingAction, setPendingAction] = useState<PendingReplacementAction | null>(null);
  const [instructionsOpen, setInstructionsOpen] = useState<boolean>(false);
  const [savingEpoch, setSavingEpoch] = useState<number | null>(null);
  const savingBusy = savingEpoch === documentEpoch;

  const hasSavePicker =
    typeof window !== 'undefined' &&
    typeof (window as unknown as { showSaveFilePicker?: unknown }).showSaveFilePicker === 'function';

  useEffect(() => {
    if (!hasWritableFileHandle) {
      activeHandleRef.current = null;
    }
  }, [hasWritableFileHandle]);

  useEffect(() => {
    if (!isAuthorized) return;
    let mounted = true;
    (async () => {
      try {
        const resp = await studioFetch('/api/architect/examples');
        if (resp.ok && mounted) {
          const data = await resp.json();
          if (Array.isArray(data.examples) && data.examples.length > 0) {
            setExamples(data.examples);
          }
        }
      } catch {}
    })();
    return () => {
      mounted = false;
    };
  }, [isAuthorized]);

  const applyVerifiedBundleResponse = useCallback(
    (respJson: Record<string, unknown>, fallbackName: string, handle: WritableFileHandleLike | null) => {
      if (!respJson.passed || typeof respJson.mpd_text !== 'string') {
        const reasons = Array.isArray(respJson.reasons)
          ? respJson.reasons.map(String).join('; ')
          : 'Bundle verification failed.';
        setFileErrorMsg(`Could not verify bundle (${fallbackName}): ${reasons}`, 'open');
        return false;
      }

      // Align full UI constraint context (including custom CSV/XML/LDR_MPD/DICT kits + locked_instance_ids)
      // with the verified bundle BEFORE computing uiFp (`Phase Y3.3` & `N05`)
      const ctx = respJson.constraint_context as Record<string, unknown> | null | undefined;
      const restored = extractRestoredContextFromVerifiedBundle(
        ctx,
        useStudioStore.getState().activePresetId
      );
      if (restored) {
        const st = useStudioStore.getState();
        if (restored.foundationPolicy) {
          st.setFoundationPolicy(restored.foundationPolicy as FoundationPolicyType);
        }
        if (restored.catalogLicensePolicy) {
          st.setCatalogLicensePolicy(restored.catalogLicensePolicy as CatalogLicenseType);
        }
        if (typeof restored.allowHiddenFiller === 'boolean') {
          st.setAllowHiddenFiller(restored.allowHiddenFiller);
        }
        if (typeof restored.allowFootprintSplits === 'boolean') {
          st.setAllowFootprintSplits(restored.allowFootprintSplits);
        }
        st.setInventoryScope(restored.workflowMode === 'EXTENDED_2' ? 'OPEN_CATALOG' : 'FINITE_KIT');
        if (restored.workflowMode === 'EXTENDED_1') {
          st.setActiveInventorySource(
            restored.inventoryFormat,
            restored.presetId,
            restored.rawInventoryText,
            {
              isTotalStock: restored.isTotalStock,
              allowMoldAliasSubstitution: restored.allowMoldAliasSubstitution,
              dictInventoryMode: restored.dictInventoryMode,
              dictColoredCounts: restored.dictColoredCounts,
              dictShapeCounts: restored.dictShapeCounts,
            }
          );
        }
      }

      const restoredLocks = restored?.lockedInstanceIds ?? [];
      const uiFp = computeUiSettingsFingerprint({
        ...useStudioStore.getState(),
        lockedInstanceIds: restoredLocks,
      });
      const artSha =
        typeof respJson.artifact_context_sha256 === 'string' ? respJson.artifact_context_sha256 : null;
      const targetFilename = String(respJson.filename || fallbackName);
      const rawComponents = respJson.verified_bundle_components as VerifiedBundleComponents | null | undefined;
      const validComponents =
        rawComponents &&
        typeof rawComponents.mpd_text === 'string' &&
        typeof rawComponents.cert_json_text === 'string' &&
        typeof rawComponents.sidecar_json_text === 'string' &&
        typeof rawComponents.bundle_json_text === 'string'
          ? rawComponents
          : null;

      const ok = openModelDocument(respJson.mpd_text, targetFilename, {
        hasWritableHandle: Boolean(handle),
        verifiedUiSettingsFingerprint: uiFp,
        verifiedArtifactContextSha256: artSha,
        lockedInstanceIds: restoredLocks,
        verifiedBundleComponents: validComponents,
        intentInterpretation:
          (respJson.intent_interpretation as IntentInterpretationDTO | null | undefined) ?? null,
        targetFidelity: (respJson.target_fidelity as TargetFidelityDTO | null | undefined) ?? null,
        historicalEvidenceStatus:
          typeof respJson.historical_evidence_status === 'string' ? respJson.historical_evidence_status : null,
        bundleVersion: typeof respJson.bundle_version === 'string' ? respJson.bundle_version : null,
        inventoryReport: (respJson.inventory_ledger as InventoryLedgerSummary | null | undefined) ?? null,
        coreSkinExposureMap:
          (respJson.core_skin_exposure_map as Record<string, 'EXTERIOR_SKIN' | 'OCCLUDED_CORE'> | undefined) ?? {},
        activeProviders: (respJson.active_providers as Record<string, string> | undefined) ?? {},
        datAlignmentStatus:
          typeof respJson.dat_alignment_status === 'string' ? respJson.dat_alignment_status : undefined,
      });
      if (ok) {
        activeHandleRef.current = handle;
      }
      return ok;
    },
    [openModelDocument, setFileErrorMsg]
  );

  const processSelectedFiles = useCallback(
    async (files: File[], writableHandle: WritableFileHandleLike | null = null) => {
      if (files.length === 0) return;
      const myOpenSeq = ++openSeqRef.current;
      const mutSeqAtStart = useStudioStore.getState().mutationSeq;
      setFileErrorMsg(null);

      const isStaleOpen = () =>
        myOpenSeq !== openSeqRef.current ||
        useStudioStore.getState().mutationSeq !== mutSeqAtStart;

      // Case 1: Self-contained `.mixer.zip` (or `.zip`) bundle
      const zipFile = files.find((f) => f.name.toLowerCase().endsWith('.zip'));
      if (zipFile) {
        try {
          const b64 = await fileToBase64(zipFile);
          if (isStaleOpen()) return;
          const resp = await studioFetch('/api/architect/verify-bundle', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ filename: zipFile.name, zip_base64: b64 }),
          });
          const data = await resp.json().catch(() => ({ passed: false, reasons: [`HTTP ${resp.status}`] }));
          if (isStaleOpen()) return;
          applyVerifiedBundleResponse(data, zipFile.name, null);
        } catch (err) {
          if (isStaleOpen()) return;
          setFileErrorMsg(
            `Failed to open bundle ${zipFile.name}: ${err instanceof Error ? err.message : String(err)}`,
            'open'
          );
        }
        return;
      }

      // Case 2: `.bundle.json` (with or without companion `.mpd`, `.cert.json`, `.sidecar.json` files)
      const bundleJsonFile = files.find((f) => f.name.toLowerCase().endsWith('.bundle.json'));
      const anyJsonFile = files.find((f) => f.name.toLowerCase().endsWith('.json'));
      if (bundleJsonFile || anyJsonFile) {
        const primaryJson = bundleJsonFile ?? anyJsonFile!;
        try {
          const mpdF = files.find((f) => /\.(mpd|ldr)$/i.test(f.name));
          const certF = files.find((f) => f.name.toLowerCase().endsWith('.cert.json'));
          const sideF = files.find((f) => f.name.toLowerCase().endsWith('.sidecar.json'));
          const bunF = bundleJsonFile;

          const body: Record<string, unknown> = {
            filename: primaryJson.name,
            mpd_text: mpdF ? await mpdF.text() : null,
            cert_json_text: certF ? await certF.text() : null,
            sidecar_json_text: sideF ? await sideF.text() : null,
            bundle_json_text: bunF ? await bunF.text() : null,
          };
          if (isStaleOpen()) return;
          const resp = await studioFetch('/api/architect/verify-bundle', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(body),
          });
          const data = await resp.json().catch(() => ({ passed: false, reasons: [`HTTP ${resp.status}`] }));
          if (isStaleOpen()) return;
          applyVerifiedBundleResponse(data, primaryJson.name, null);
        } catch (err) {
          if (isStaleOpen()) return;
          setFileErrorMsg(
            `Failed to verify companion bundle: ${err instanceof Error ? err.message : String(err)}`,
            'open'
          );
        }
        return;
      }

      // Case 3: Standard `.ldr` / `.mpd` LDraw model document
      const modelFile = files.find((f) => /\.(mpd|ldr)$/i.test(f.name)) ?? files[0];
      try {
        const rawText = await modelFile.text();
        if (isStaleOpen()) return;
        const ok = openModelDocument(rawText, modelFile.name, {
          hasWritableHandle: Boolean(writableHandle),
          documentOrigin: 'opened',
        });
        if (ok) {
          activeHandleRef.current = writableHandle;
        } else {
          setFileErrorMsg(`Could not parse LDraw model ${modelFile.name}.`, 'open');
        }
      } catch (err) {
        if (isStaleOpen()) return;
        setFileErrorMsg(
          `Could not read ${modelFile.name}: ${err instanceof Error ? err.message : String(err)}`,
          'open'
        );
      }
    },
    [applyVerifiedBundleResponse, openModelDocument, setFileErrorMsg]
  );

  const performSave = useCallback(
    async (forceSaveAs: boolean): Promise<boolean> => {
      setFileErrorMsg(null);
      const saveToken = beginSaveOperation();
      const handleAtStart = activeHandleRef.current;
      const hasHandleAtStart =
        useStudioStore.getState().hasWritableFileHandle && Boolean(handleAtStart);
      const curName = saveToken.suggestedFilename;

      setSavingEpoch(saveToken.documentEpoch);
      try {
        // 1. Direct write to active handle on ordinary Save (leaves picker untouched)
        if (!forceSaveAs && hasHandleAtStart && handleAtStart) {
          const writable = await handleAtStart.createWritable();
          await writable.write(saveToken.contentSnapshot);
          await writable.close();
          setSavingEpoch((prev) => (prev === saveToken.documentEpoch ? null : prev));
          completeSaveOperation(saveToken, handleAtStart.name, true);
          return true;
        }

        // 2. File System Access API (`showSaveFilePicker`) for Save As or first Save when available
        const liveSavePicker =
          typeof window !== 'undefined'
            ? (
                window as unknown as {
                  showSaveFilePicker?: (opts?: Record<string, unknown>) => Promise<WritableFileHandleLike>;
                }
              ).showSaveFilePicker
            : undefined;
        if (typeof liveSavePicker === 'function') {
          const suggested = forceSaveAs
            ? curName.replace(/\.(mpd|ldr)$/i, '') + '-copy.mpd'
            : curName;
          const chosenHandle = await liveSavePicker({
            suggestedName: suggested,
            types: [
              {
                description: 'LDraw Model (.mpd / .ldr)',
                accept: { 'text/plain': ['.mpd', '.ldr'] },
              },
            ],
          });
          const writable = await chosenHandle.createWritable();
          await writable.write(saveToken.contentSnapshot);
          await writable.close();
          // Switch active handle ONLY if the same logical document still owns the workspace (`UAT-013` / `Phase R1`)!
          if (useStudioStore.getState().documentEpoch === saveToken.documentEpoch) {
            activeHandleRef.current = chosenHandle;
          }
          setSavingEpoch((prev) => (prev === saveToken.documentEpoch ? null : prev));
          const stillActive = completeSaveOperation(saveToken, chosenHandle.name, true);
          if (!stillActive && activeHandleRef.current === chosenHandle) {
            activeHandleRef.current = null;
          }
          return true;
        }

        // 3. Universal browser download fallback when `showSaveFilePicker` is unavailable
        const targetDownloadName = forceSaveAs
          ? curName.replace(/\.(mpd|ldr)$/i, '') + '-copy.mpd'
          : curName;
        const blob = new Blob([saveToken.contentSnapshot], { type: 'text/plain;charset=utf-8' });
        triggerBrowserDownload(blob, targetDownloadName);
        setSavingEpoch((prev) => (prev === saveToken.documentEpoch ? null : prev));
        completeSaveOperation(saveToken, targetDownloadName);
        return true;
      } catch (err) {
        const isAbort =
          err instanceof DOMException && (err.name === 'AbortError' || err.name === 'NotAllowedError');
        const msg = err instanceof Error ? err.message : String(err);
        if (useStudioStore.getState().documentEpoch === saveToken.documentEpoch) {
          if (isAbort || /abort|cancel/i.test(msg)) {
            useStudioStore.getState().setLastErrorFocusTarget('save');
            return false;
          }
          setFileErrorMsg(`Could not save ${curName}: ${msg}`, 'save');
        } else if (!isAbort && !/abort|cancel/i.test(msg)) {
          setFileErrorMsg(`Background save for ${curName} failed: ${msg}`, 'save');
        }
        return false;
      } finally {
        setSavingEpoch((prev) => (prev === saveToken.documentEpoch ? null : prev));
      }
    },
    [beginSaveOperation, completeSaveOperation, hasSavePicker, setFileErrorMsg]
  );

  useEffect(() => {
    if (typeof window === 'undefined') return;
    const onSaveCopyRequest = () => {
      void performSave(true);
    };
    window.addEventListener('mixer:save-local-copy-as', onSaveCopyRequest);
    return () => window.removeEventListener('mixer:save-local-copy-as', onSaveCopyRequest);
  }, [performSave]);

  const executeApprovedAction = useCallback(
    async (action: PendingReplacementAction) => {
      if (action.kind === 'open-input-files' && action.files) {
        await processSelectedFiles(action.files, null);
        return;
      }
      if (action.kind === 'open-example' && action.example) {
        const myOpenSeq = ++openSeqRef.current;
        const chosenEx = action.example;
        setExamplesOpen(false);
        setFileErrorMsg(null);
        if (chosenEx.certified_bundle) {
          try {
            const resp = await studioFetch(
              `/api/architect/examples/${encodeURIComponent(chosenEx.id)}/verified?v=2`
            );
            if (myOpenSeq !== openSeqRef.current) return;
            if (resp.ok) {
              const data = (await resp.json()) as Record<string, unknown>;
              if (myOpenSeq !== openSeqRef.current) return;
              if (applyVerifiedBundleResponse(data, chosenEx.filename, null)) {
                trackMixerEvent('example_bundle_load', {
                  scene_name: chosenEx.id,
                  build_route: 'certified_showcase',
                });
                return;
              }
            }
          } catch {
            // Fall back cleanly to inline mpd_text if verified endpoint is unreachable
          }
          if (myOpenSeq !== openSeqRef.current) return;
        }
        const ok = openModelDocument(chosenEx.mpd_text, chosenEx.filename, {
          hasWritableHandle: false,
          documentOrigin: 'example',
        });
        if (ok) {
          activeHandleRef.current = null;
          trackMixerEvent('example_bundle_load', {
            scene_name: chosenEx.id,
            build_route: 'starter_mpd',
          });
        }
        return;
      }
      if (action.kind === 'reload' && activeHandleRef.current?.getFile) {
        try {
          const freshFile = await activeHandleRef.current.getFile();
          await processSelectedFiles([freshFile], activeHandleRef.current);
        } catch (err) {
          setFileErrorMsg(
            `Reload failed: ${err instanceof Error ? err.message : String(err)}`,
            'open'
          );
        }
        return;
      }
      if (action.kind === 'open-picker') {
        const liveOpenPicker =
          typeof window !== 'undefined'
            ? (
                window as unknown as {
                  showOpenFilePicker?: (opts?: Record<string, unknown>) => Promise<WritableFileHandleLike[]>;
                }
              ).showOpenFilePicker
            : undefined;
        const useNativePicker =
          typeof liveOpenPicker === 'function' &&
          Boolean((window as unknown as Record<string, unknown>).__MIXER_USE_FS_PICKER__);
        if (useNativePicker && liveOpenPicker) {
          try {
            const handles = await liveOpenPicker({ multiple: true });
            if (handles && handles.length > 0) {
              const loadedFiles: File[] = [];
              for (const h of handles) {
                if (h.getFile) {
                  loadedFiles.push(await h.getFile());
                }
              }
              const singleLdrawHandle =
                handles.length === 1 && /\.(mpd|ldr)$/i.test(handles[0].name) ? handles[0] : null;
              await processSelectedFiles(loadedFiles, singleLdrawHandle);
            }
          } catch (err) {
            const msg = err instanceof Error ? err.message : String(err);
            if (!/abort|cancel/i.test(msg)) {
              setFileErrorMsg(`Could not open file: ${msg}`, 'open');
            }
          }
        } else {
          fileInputRef.current?.click();
        }
      }
    },
    [applyVerifiedBundleResponse, openModelDocument, processSelectedFiles, setFileErrorMsg]
  );

  const requestOrRunReplacement = useCallback(
    (action: PendingReplacementAction) => {
      setExamplesOpen(false);
      if (action.kind === 'open-picker') {
        discardApprovedForInputRef.current = false;
      }
      if (isDocumentDirty(useStudioStore.getState())) {
        setPendingAction(action);
        return;
      }
      void executeApprovedAction(action);
    },
    [executeApprovedAction]
  );

  const handleGuardSaveAndContinue = async () => {
    const act = pendingAction;
    if (!act) return;
    const saved = await performSave(false);
    // CRITICAL (`X4.1` / `Appendix A`): Cancelled or failed save — or a concurrent edit during save — MUST abort replacement!
    if (!saved || isDocumentDirty(useStudioStore.getState())) {
      setPendingAction(null);
      return;
    }
    setPendingAction(null);
    await executeApprovedAction(act);
  };

  const handleGuardDiscard = async () => {
    const act = pendingAction;
    setPendingAction(null);
    if (act) {
      if (act.kind === 'open-picker') {
        discardApprovedForInputRef.current = true;
      }
      await executeApprovedAction(act);
    }
  };

  const handleFileInputChange = (e: React.ChangeEvent<HTMLInputElement>) => {
    const selected = Array.from(e.target.files ?? []);
    e.target.value = '';
    const alreadyApproved = discardApprovedForInputRef.current;
    discardApprovedForInputRef.current = false;
    if (selected.length === 0) return;
    if (alreadyApproved) {
      void processSelectedFiles(selected, null);
      return;
    }
    requestOrRunReplacement({ kind: 'open-input-files', files: selected });
  };

  const documentStem = () =>
    (documentFilename || 'model').replace(/\.(mpd|ldr|mixer\.zip|zip)$/i, '') || 'model';

  /** The certified model as a `.mixer.zip`. Shows the reason and returns null when there is none. */
  const fetchVerifiedBundle = async (): Promise<Blob | null> => {
    const stem = documentStem();
    const pack = (body: Record<string, unknown>) =>
      studioFetch('/api/architect/pack-bundle', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ filename_stem: stem, ...body }),
      });
    try {
      let resp: Response;
      if (certifiedBundleJobId && !isPublicDemoRuntime()) {
        resp = await studioFetch(
          `/api/architect/jobs/${encodeURIComponent(certifiedBundleJobId)}/bundle.mixer.zip?filename_stem=${encodeURIComponent(stem)}`
        );
        if (resp.status === 404 && verifiedBundleComponents) {
          resp = await pack({ verified_bundle_components: verifiedBundleComponents });
        } else if (resp.status === 404 && certifiedBundleResult) {
          resp = await pack({ result_payload: certifiedBundleResult });
        }
      } else if (verifiedBundleComponents) {
        resp = await pack({ verified_bundle_components: verifiedBundleComponents });
      } else if (certifiedBundleJobId) {
        resp = await studioFetch(
          `/api/architect/jobs/${encodeURIComponent(certifiedBundleJobId)}/bundle.mixer.zip?filename_stem=${encodeURIComponent(stem)}`
        );
        if (resp.status === 404 && certifiedBundleResult) {
          resp = await pack({ result_payload: certifiedBundleResult });
        }
      } else if (certifiedBundleResult) {
        resp = await pack({ result_payload: certifiedBundleResult });
      } else {
        setFileErrorMsg('Generate or open a certified build first to export a .mixer.zip bundle.', 'save');
        return null;
      }
      if (!resp.ok) {
        const err = await resp.json().catch(() => ({}));
        setFileErrorMsg(`Bundle export failed: ${err.detail || resp.status}`, 'save');
        return null;
      }
      return await resp.blob();
    } catch (err) {
      setFileErrorMsg(`Bundle export failed: ${err instanceof Error ? err.message : String(err)}`, 'save');
      return null;
    }
  };

  const handleDownloadVerifiedBundle = async () => {
    const blob = await fetchVerifiedBundle();
    if (blob) triggerBrowserDownload(blob, `${documentStem()}.mixer.zip`);
  };

  const workspaceTabs: Array<{ id: StudioWorkspaceTab; label: string }> = [
    { id: 'build', label: 'Build' },
    { id: 'settings', label: 'Settings' },
    { id: 'inspect', label: 'Inspect' },
  ];

  const primarySaveLabel = hasWritableFileHandle || hasSavePicker ? 'Save MPD' : 'Download MPD';
  const canExportVerifiedBundle =
    isVerified && Boolean(verifiedBundleComponents || certifiedBundleJobId || certifiedBundleResult);

  return (
    <>
      <header className="studio-topbar" data-testid="document-bar">
        <div className="docbar-left">
          <div className="brand-title">
            <span className="brand-dot" />
            <h1>AI-LDRAW-MIXER</h1>
          </div>

          <div className="docbar-file-actions">
            <input
              id="studio-input-open-model-files"
              ref={fileInputRef}
              type="file"
              multiple
              accept=".ldr,.mpd,.zip,.json"
              tabIndex={-1}
              aria-hidden="true"
              style={{
                position: 'fixed',
                left: -9999,
                top: -9999,
                width: 1,
                height: 1,
                opacity: 0,
                pointerEvents: 'none',
              }}
              onChange={handleFileInputChange}
              data-testid="input-open-model-files"
            />
            <label
              id="studio-btn-open-model"
              htmlFor="studio-input-open-model-files"
              role="button"
              tabIndex={0}
              className="hud-btn"
              onClick={(e) => {
                const stNow = useStudioStore.getState();
                const hasNativeOpen =
                  typeof window !== 'undefined' &&
                  typeof (window as unknown as { showOpenFilePicker?: unknown }).showOpenFilePicker === 'function' &&
                  Boolean((window as unknown as Record<string, unknown>).__MIXER_USE_FS_PICKER__);
                if (isDocumentDirty(stNow) || hasNativeOpen) {
                  e.preventDefault();
                  requestOrRunReplacement({ kind: 'open-picker' });
                } else {
                  setExamplesOpen(false);
                  discardApprovedForInputRef.current = false;
                }
              }}
              onKeyDown={(e) => {
                if (e.key === 'Enter' || e.key === ' ') {
                  e.preventDefault();
                  requestOrRunReplacement({ kind: 'open-picker' });
                }
              }}
              data-testid="btn-open-model"
            >
              Open model…
            </label>

            <div className="examples-dropdown-wrap">
              <button
                type="button"
                className="hud-btn"
                aria-expanded={examplesOpen}
                onClick={() => setExamplesOpen((v) => !v)}
                data-testid="btn-open-examples"
              >
                Examples ▾
              </button>
              {examplesOpen && (
                <div className="examples-popover" role="menu" data-testid="examples-menu">
                  {examples.map((ex) => (
                    <button
                      key={ex.id}
                      type="button"
                      role="menuitem"
                      className="example-menu-item"
                      onClick={() => requestOrRunReplacement({ kind: 'open-example', example: ex })}
                      data-testid={`example-item-${ex.id}`}
                    >
                      <strong>{ex.title}</strong>
                      <span>{ex.description}</span>
                    </button>
                  ))}
                </div>
              )}
            </div>

            {hasWritableFileHandle && activeHandleRef.current?.getFile && (
              <button
                type="button"
                className="hud-btn"
                onClick={() => requestOrRunReplacement({ kind: 'reload' })}
                data-testid="btn-reload-model"
              >
                Reload
              </button>
            )}

            <span className="doc-filename-chip" data-testid="doc-filename-badge">
              {documentFilename}
              {isDirty && (
                <strong
                  className="dirty-asterisk"
                  title="Unsaved changes"
                  aria-label="Unsaved changes"
                  data-testid="doc-dirty-indicator"
                >
                  *
                </strong>
              )}
            </span>

            <span
              className={`doc-verify-chip ${isVerified ? 'verified' : 'unverified'}`}
              data-testid="doc-verified-pill"
            >
              {isVerified ? 'Verified' : 'Unverified'}
            </span>

            <button
              id="studio-btn-save-model"
              type="button"
              className="hud-btn active"
              disabled={savingBusy}
              onClick={() => void performSave(false)}
              data-testid="btn-save-model"
            >
              {savingBusy ? 'Saving…' : primarySaveLabel}
            </button>

            <button
              type="button"
              className="hud-btn"
              disabled={savingBusy}
              onClick={() => void performSave(true)}
              data-testid="btn-save-as-model"
            >
              Save MPD As…
            </button>

            {canExportVerifiedBundle && (
              <button
                type="button"
                className="hud-btn"
                onClick={() => void handleDownloadVerifiedBundle()}
                data-testid="btn-download-verified-bundle"
              >
                Download verified bundle
              </button>
            )}

            <button
              type="button"
              className="hud-btn"
              disabled={!canExportVerifiedBundle}
              title={
                canExportVerifiedBundle
                  ? 'Make a PDF with numbered building steps and a parts list'
                  : 'Instructions need a verified model. Generate one, or open a .mixer.zip bundle.'
              }
              onClick={() => setInstructionsOpen(true)}
              data-testid="btn-export-instructions"
            >
              Export instructions
            </button>
          </div>
        </div>

        <nav className="workspace-tabs" role="tablist" aria-label="Studio workspace views">
          {workspaceTabs.map((t) => (
            <button
              key={t.id}
              type="button"
              role="tab"
              aria-selected={activeWorkspaceTab === t.id}
              className={`workspace-tab-btn ${activeWorkspaceTab === t.id ? 'active' : ''}`}
              onClick={() => setActiveWorkspaceTab(t.id)}
              data-testid={`workspace-tab-${t.id}`}
            >
              {t.label}
            </button>
          ))}
        </nav>

        <div className="topbar-right">
          <code className="rev-badge" data-testid="header-scene-id">
            {sceneId}
          </code>
          <code className="rev-badge" data-testid="header-scene-revision">
            {sceneRevision}
          </code>
          <button
            type="button"
            className={`hud-btn ${showMonacoDrawer || activeWorkspaceTab === 'inspect' ? 'active' : ''}`}
            onClick={onToggleMonacoDrawer}
            data-testid="btn-toggle-monaco"
          >
            {showMonacoDrawer ? 'Hide .mpd Source' : 'Inspect .mpd Source'}
          </button>
        </div>
      </header>

      {instructionsOpen && (
        <InstructionExportDialog
          title={documentStem()}
          loadSource={async () => verifiedBundleComponents ?? (await fetchVerifiedBundle())}
          onDownload={triggerBrowserDownload}
          onClose={() => setInstructionsOpen(false)}
        />
      )}

      {pendingAction && (
        <div
          className="unsaved-guard-banner"
          role="alertdialog"
          aria-label="Unsaved changes confirmation"
          data-testid="unsaved-changes-guard"
        >
          <span>
            <strong>{documentFilename}</strong> has unsaved edits. Save your changes before replacing the current scene?
          </span>
          <div className="hud-pill-group">
            <button
              type="button"
              className="hud-btn active"
              onClick={() => void handleGuardSaveAndContinue()}
              data-testid="btn-guard-save-and-continue"
            >
              Save &amp; Continue
            </button>
            <button
              type="button"
              className="hud-btn"
              onClick={() => void handleGuardDiscard()}
              data-testid="btn-guard-discard"
            >
              Discard changes
            </button>
            <button
              type="button"
              className="hud-btn"
              onClick={() => setPendingAction(null)}
              data-testid="btn-guard-cancel"
            >
              Cancel
            </button>
          </div>
        </div>
      )}
    </>
  );
};
