# Test Suite Index (`tests/`)

This directory contains the Python backend, FastAPI/WebSocket server, security/packaging remediation, and full-stack Playwright Chromium end-to-end (E2E) verification suites for **AI-LDRAW-MIXER** (`v0.8.1`), complemented by `50` frontend Vitest unit/component tests across `16` files under [`../frontend/src/__tests__/`](../frontend/src/__tests__) and the `80`-cell cross-browser UAT v2 harness under [`../UAT/`](../UAT/README.md).

---

## Quick Test Commands

Run from the repository root:

```bash
# Run the complete 176-test Python + Server + Remediation + Playwright E2E suite
OMP_NUM_THREADS=1 .venv/bin/pytest tests/ -q

# Run in sandboxed / CPU-only mode (explicitly disabling Apple Metal MLX initialization; 175 passed, 1 skipped)
MIXER_DISABLE_MLX=1 OMP_NUM_THREADS=1 .venv/bin/pytest tests/ -q

# Fast backend & remediation tests only (164 tests)
OMP_NUM_THREADS=1 .venv/bin/pytest tests/architect tests/server tests/remediation -q

# Run frontend TypeScript / React / strict MPD / Viewport lifecycle tests (50 Vitest tests across 16 files, 0 warnings)
cd frontend && npm test
```

> **Note on `tests/e2e_studio/` and `test_v3`:** Playwright Chromium E2E tests serve the compiled production frontend (`src/mixer_studio_server/static_ui/index.html` / `frontend/dist/index.html`). Run `cd frontend && npm run build` and mirror `dist/*` to `src/mixer_studio_server/static_ui/` whenever modifying frontend code (`test_v4` enforces byte-parity automatically).

---

## Directory Structure

```text
tests/
├── INDEX.md                           # This navigation guide
├── conftest.py                        # Shared official_ldraw_dir fixture (fail-closed when MIXER_REQUIRE_LDRAW=1)
├── architect/                         # Core mixer_architect & Phase E0/X0-X3/Y0-Y5 unit & integration gates (64 tests)
├── server/                            # FastAPI + WebSocket latency, BOM, framing & bundle I/O gates (8 tests)
├── e2e/                               # Full-stack Playwright Studio framing, bundle, restart & UAT sign-off gates (10 tests)
├── e2e_studio/                        # Headless Chromium Extended-1..3 & interactive gizmo/CoW journeys (2 tests)
├── fixtures/                          # Frozen v0.6.0, v3.0 bundle, v5.2.1 & v5.4.1 kernel contract golden fixtures
└── remediation/                       # v0.4.0 (M), v0.5.0 (V), v0.6.0 (W), v0.8.0 (Y), v0.8.1 (Z/R/UAT27), OSS & Issue #15 gates (92 tests)
```

---

## 1. Core Architect & Generative Pipeline (`tests/architect/` — 64 tests)

| File | Milestone / Gate | What It Verifies |
| :--- | :---: | :--- |
| [`architect/test_e0_upstream_kernel_parity.py`](architect/test_e0_upstream_kernel_parity.py) | `Gate E0` / `Gate X0` / `v5.4.1` | Verbatim 80-file SHA-256 parity of `vendor/topo_brick/` against published `topographical-tensors@v5.4.1` (`UPSTREAM_LOCK.json`, `0` local shims), clean-subprocess torch-free `topo_brick.api` (`SUPPORTED_CONSUMER_EXPORTS`), target-bound `build_relying_party_obligations()`, `verify_exported_mpd_roundtrip()` (`SO(3)` + inherited color `16`), non-zero world workbench frames, `TB-FIX-01..05` (`3957b.dat` `0.0 LDU` airplane mast seating, rotated asymmetric slopes, `Trans_Orange` `57`, `ground_plane_z_ldu = -24.0` `1.1.1` + legacy `1.1.0` replay), child-tower stud clutch, `InventoryShortfallReport`, and `< 1.0 s` `800+`-piece `HierarchicalMacroBlockPlanner` realization. |
| [`architect/test_stage_a_contracts_and_policies.py`](architect/test_stage_a_contracts_and_policies.py) | `Stage A` | Integer `LDU` conversions, `HalfStudPolicy`, `KernelCapabilityAdapter` fail-closed capability checks, `ProviderRegistry` license/locality rules, and 5-bucket inventory ingestion (`Set 10698-1`, Rebrickable CSV, BrickLink XML, LDraw `.mpd`). |
| [`architect/test_stage_b_deterministic_slice.py`](architect/test_stage_b_deterministic_slice.py) | `Stage B` | `BrickSceneDSL` integer stud/plate rescaling, watertight `manifold3d` macro compilation, `< 25 ms` pre-realization sanity filter, and deterministic castle `.mpd` + 3D air-BFS gate passability. |
| [`architect/test_stage_c_color_conservation.py`](architect/test_stage_c_color_conservation.py) | `Stage C` | Zero `(part_id, color_code)` overruns across `150 / 400 / 790` nested `10698-1` kits + 3 adversarial kits, courtyard portal ray-casting (`SKIN` vs. `CORE` filler), and baseplate reservation. |
| [`architect/test_stage_d_portfolio_and_composition.py`](architect/test_stage_d_portfolio_and_composition.py) | `Stage D` | Calibrated $O(s^2)+O(s^3)$ `EnvelopeSizer`, anti-double-hollowing, monotone `MARC-3` realized volume (`150 <= 400 <= 790`), multi-submodel joint `certify()`, and `spawn` worker pool execution. |
| [`architect/test_stage_e_v1_core_rc.py`](architect/test_stage_e_v1_core_rc.py) | `Stage E` | Held-out `MARC-2` (`n = 50`) architectural prompts & motion blocks, iterative refinement loop cycle termination, transactional `UC5` imported edits, and live local `Qwen3-VL-8B-4bit` MLX execution when cached. |
| [`architect/test_stage_f_route_b_qualification.py`](architect/test_stage_f_route_b_qualification.py) | `Stage F` | `Route B` mesh floater removal & Hausdorff distortion guard, quadruped grounding, `coverage_matte` vs. `material_opacity` separation, and `MARC-4` (`n = 30`) silhouette & de-lighting checks. |
| [`architect/test_stage_g_regression_and_release_gates.py`](architect/test_stage_g_regression_and_release_gates.py) | `Stage G` | CLI `models status/setup`, `catalog export-attribution-only`, `build`, `edit`, `verify`, deferred `HYBRID_COMPOSITE` / `FUNCTIONAL_MOTION` rejection, and 10-job memory ceiling. |
| [`architect/test_phase_e1_open_domain_and_submodel_edit.py`](architect/test_phase_e1_open_domain_and_submodel_edit.py) | `Gate E1` | Open-domain `Route A` templates (vehicles, vessels, bridges, mechs), all 8 `LandmarkDetailIndex` roles, `SMOOTH_STUDLESS` clutch protection, submodel-scoped re-prompting, and hero-locked structural repair. |
| [`architect/test_phase_e2_sculptural_route_b_and_dat_critic.py`](architect/test_phase_e2_sculptural_route_b_and_dat_critic.py) | `Gate E2` | Sculptural `Route B` organic subjects, Spherical-Harmonics + Retinex de-lighting (`>= 3.5 ΔE_00` shadow reduction), `< 40 ms` cached `.dat` 4-view renderer, and `dinov2-base` perceptual critic. |
| [`architect/test_x1_dat_alignment_and_3d_csg_color.py`](architect/test_x1_dat_alignment_and_3d_csg_color.py) | `Gate X1` | Preserved `v0.6.0` `+85.4 LDU` `3957b.dat` rejection via independent delivered-MPD `.dat`/joint verifier, `16,089`-ID audit & `44728` quarantine, separated `dat_alignment_status` vs. `physical_validation_status`, and 3D `(X, Y, Z)` biplane fuselage red (`>= 75%`) & mirrored wing white (`>= 85%`) assertions. |
| [`architect/test_x3_aircraft_archetypes_and_predicates.py`](architect/test_x3_aircraft_archetypes_and_predicates.py) | `Gate X3` | Upgraded `biplane` + `airliner` + `glider` + `delta_jet` archetypes, `BILATERAL_WINGSPAN_ASPECT` & `AFT_TAIL_EMPENNAGE` predicates (positive + wingless/asymmetric/tailless negatives), `provider_selection_diagnostics`, and `vlm_evaluated=False` / `human_recognition_status="UNMEASURED"`. |
| [`architect/test_y0_baseline_fixture_integrity.py`](architect/test_y0_baseline_fixture_integrity.py) | `Gate Y0` | Integrity of pre-`Y1` `v5.2.1` golden parity fixtures (`8` cases with paired per-instance pose/mold/color + `100%` `.dat` coverage) and baseline `3.0` `.mixer.zip`/loose bundles. |
| [`architect/test_y1_intent_coverage_and_interpretation.py`](architect/test_y1_intent_coverage_and_interpretation.py) | `Gate Y1` | Unified `IntentInterpretation` across preflight, CLI, router, synthesis, `Route B`, and imported edits (`"violin"`, media-less `"owl"`, `"plane"`, mesh-only, action-verb edit, `FUNCTIONAL_MOTION` block, negative predicate fixtures). |
| [`architect/test_y2_visual_measurement_availability_and_ranking.py`](architect/test_y2_visual_measurement_availability_and_ranking.py) | `Gate Y2` | 4-family `VisualCritiqueScores` provenance (`MEASURED 0.0` vs. `UNAVAILABLE` `None` vs. `MALFORMED_RESPONSE`), `0` `float(None)` crashes, and `cert_ok`-first ranking dominance. |
| [`architect/test_y5_kernel_contract_and_restart_recovery.py`](architect/test_y5_kernel_contract_and_restart_recovery.py) | `Gate Y5` | Exact parity of all `8` `v5.4.1` golden fixtures (`tests/fixtures/kernel_contract_v541/`) through `KernelCapabilityAdapter`, non-conflated catalog funnel denominators, 4-module LOC ceilings, AST import-direction rules, and single-authority multi-worker rejection. |

---

## 2. Studio HTTP & Warm WebSocket Server (`tests/server/` — 8 tests)

| File | Milestone / Gate | What It Verifies |
| :--- | :---: | :--- |
| [`server/test_phase_e3_studio_server.py`](server/test_phase_e3_studio_server.py) | `Gate E3` | `< 80 ms` `/api/architect/preflight` latency, BrickLink XML & Rebrickable CSV BOM export round-trips, LDraw `.dat`/`LDConfig.ldr` asset serving, and `< 25 ms` `p95` warm `/sync`, `/certify`, `/constrain`, and live WebSocket responses on a 300-brick scene. |
| [`server/test_x2_framing_sync_and_megastructure.py`](server/test_x2_framing_sync_and_megastructure.py) | `Gate X2` | Dynamic `MEGASTRUCTURE` sub-budgets (`10 s` reserve), verified `ESRCH` worker termination, requested vs. achieved dims, `budget_exhaustion_kind`, commit-time detached `.mpd`/`.mixer.zip` retention, and `/ldraw/unofficial/*` subpart normalization. |
| [`server/test_x4_bundle_io_and_verification.py`](server/test_x4_bundle_io_and_verification.py) | `Gate X4` | Built-in examples, `.mixer.zip` pack/verify round-trips, lone `.bundle.json` missing-companion rejection, and recomputed-digest spoofing rejection via full backend `verify_persisted_artifact_bundle()`. |

---

## 3. Full-Stack Browser E2E Journeys (`tests/e2e/` & `tests/e2e_studio/` — 12 tests)

| File | Milestone / Gate | What It Verifies |
| :--- | :---: | :--- |
| [`e2e_studio/test_phase_e5_playwright_journeys.py`](e2e_studio/test_phase_e5_playwright_journeys.py) | `Gate E5` | Real headless Chromium execution of `Extended-1` (finite kit + preflight + cutaway X-ray + `0 STEP` scrubber + BrickLink XML download), `Extended-2` (commercial-safe `CC-BY-4.0` + submodel re-prompt + `Undo`), and `Extended-3` (photo upload + split-view + revision invalidation on manual edits). |
| [`e2e_studio/test_m2_interactive_gizmo_and_snap.py`](e2e_studio/test_m2_interactive_gizmo_and_snap.py) | `Gate M2` | Interactive 3D gizmo transform propagation, server collision revert via `/validate-trial`, Copy-on-Write (`__cow_N.ldr`) submodel unsharing preserving locked siblings, live WebSocket port-snap guides, and SSE progress streaming. |
| [`e2e/test_x5_airplane_and_everyday_workspace.py`](e2e/test_x5_airplane_and_everyday_workspace.py) | `Gate X5` | Unattended WebGL Chromium brick-only NDC framing (`1440×900` & `768×900`), `> 2 s` delayed starter sync, late superseded assets, `MEGASTRUCTURE` recovery & detached copy, `Save MPD` / `Save MPD As…` / edit-during-save / `.mixer.zip` matrix, `"Simplified preview"` / `0-of-N` / `K-of-N` display states, post-error focus return, and blinded recognition pack builder/scorer. |
| [`e2e/test_y3_verified_bundle_reexport_and_fidelity.py`](e2e/test_y3_verified_bundle_reexport_and_fidelity.py) | `Gate Y3` | Fresh-tab `.mixer.zip` and loose-companion reopen/repack (with `job_id` deleted), custom CSV finite kit + `locked_instance_ids` restoration, `Route A` vs. `Route B` `Inspect` fidelity labels, and delayed-verify + edit/undo race guards. |
| [`e2e/test_y4_progressive_framing_and_stalled_dat_clocks.py`](e2e/test_y4_progressive_framing_and_stalled_dat_clocks.py) | `Gate Y4` | Partly reused scene + shared delayed mold (`2×`) + `404` mold (`1×`), `SceneManager.onAfterRender` brick-pixel screenshot confirmation before releasing held asset, `< 1000 ms` unheld first frame, user orbit ownership while loading, mid-retry revision cancellation, and 4-clock recovery separation. |
| [`e2e/test_y5_live_restart_recovery.py`](e2e/test_y5_live_restart_recovery.py) | `Gate Y5` | Live `uvicorn` subprocess restarts on the same port: unedited immediate Build (`EXPECT_SCENE_ABSENT` CAS reseed + `job_1` disk recovery), locally edited offline Build reseed, and competing-revision `STALE_REVISION_CONFLICT` stop. |
| [`e2e/test_z5_uat_26nov_signoff.py`](e2e/test_z5_uat_26nov_signoff.py) | `Gate Z5` | Live packaged `ai-ldraw-mixer serve` & `--auth-token` browser sign-off journeys (`UAT-010`, `UAT-003` SHA-256 byte checks, `UAT-011` F5 dirty refresh, `UAT-012`/`UAT-006` pre-login `0`-leak + reconnect draw, and `UAT-007` 3D WebGL occluded orbit reveal). |

---

## 4. `v0.4.0`–`v0.8.1` Audit, UAT & OSS Release Remediation Gates (`tests/remediation/` — 92 tests)

| File | Milestone / Gate | What It Verifies |
| :--- | :---: | :--- |
| [`remediation/test_m1_fail_closed_integrity.py`](remediation/test_m1_fail_closed_integrity.py) | `Gate M1` | Fail-closed `.mpd` reconstruction (`F01`), mandatory `FinalArtifactGate` + Delta-Trace Replay (`F02`/`F03`), `SceneRevisionStore` CAS conflict detection (`F04`), finite-stock submodel re-prompt bounds (`F05`), collision-free `0 !MIXER_INST` stamping (`F07`), and bounded queue/deadline admission (`F09`). |
| [`remediation/test_m2_sse_mlx_and_ws_safety.py`](remediation/test_m2_sse_mlx_and_ws_safety.py) | `Gate M2` | Public `Route A` neural MLX macro selection & `active_providers` disclosure (`F11`), `EventSource` SSE framing + `Last-Event-ID` replay (`F12`), honest `peak_utilization` reporting, and thread-safe concurrent `constrain` trials (`F13`). |
| [`remediation/test_m3_packaging_recovery_security_and_provenance.py`](remediation/test_m3_packaging_recovery_security_and_provenance.py) | `Gate M3` | Durable job/idempotency restart recovery & eviction (`F10`), localhost CORS/WS `Origin` + Bearer token + `upload_id` + `.mpd` DAG-bomb guards (`F16`), SHA-pinned model snapshot & lockfile parity + zero personal path leaks (`F17`), and isolated wheelhouse `.whl` install + CLI `build -> verify -> edit -> verify` (`F18`/`F19`). |
| [`remediation/test_m4_photo_metrics_and_benchmark_honesty.py`](remediation/test_m4_photo_metrics_and_benchmark_honesty.py) | `Gate M4` | Independent `source_photo_silhouette_iou_2d` sensitivity & post-repair ordering (`F15`), content-hashed `.dat` cache invalidation on file edits (§6.3), and live macOS `ri_phys_footprint` tracking (§8). |
| [`remediation/test_v1_unified_certification_boundary.py`](remediation/test_v1_unified_certification_boundary.py) | `Gate V1` | Strict `.mpd` pose/grammar rejection (`+0.4 LDU`, non-cubic rotation, inline Type-3 triangle, shadowed `3001.dat`, `N01`), planner-free `CERT_IMPORTED_EDIT_STATIC` verification + hash-bound `ImportedEditEvidence` across frontier/submodel/repair edits (`N02`), and exact `ledger.used`/`remaining` + full SHA-256 bundle tamper rejection (`N03`). |
| [`remediation/test_v2_transactions_context_and_cli_roundtrip.py`](remediation/test_v2_transactions_context_and_cli_roundtrip.py) | `Gate V2` | Concurrent first-build `EXPECT_SCENE_ABSENT` CAS race, `EMPTY_SCENE` revision updates, side-effect-free `/validate-trial` (`N04`), finite inventory inheritance on `cli.py edit` (`N06`), and spare-bin (`--spare-stock`) CLI `edit -> verify` round-trip (`N07`). |
| [`remediation/test_v3_server_auth_origins_and_supervision.py`](remediation/test_v3_server_auth_origins_and_supervision.py) | `Gate V3` | Exact-hostname `urlparse` Origin rejection (`localhost.evil.example`, `test-attacker.example`, `N08`), Playwright Chromium authenticated LAN Studio journey (`--allow-lan --auth-token` + `HttpOnly` cookie, `N09`), `spawn` hung-worker kill + 12-job eviction + upload recovery + streamed `413` (`N10`), and isolated `is_mlx_metal_usable()` sandbox probe (§6.1). |
| [`remediation/test_v4_docs_and_cli_smoke.py`](remediation/test_v4_docs_and_cli_smoke.py) | `Gate V4` | Attribution-only `.whl` `0 CC-BY-SA` content audit + isolated wheelhouse install + `frontend/dist` == `static_ui/` byte-parity (§6.2), executable `README.md` & `.kb/` CLI smoke tests (`N12`), and repo-wide Markdown link & `.kb/` frontmatter/index sync verification. |
| [`remediation/test_w1_bundle_context_and_levels.py`](remediation/test_w1_bundle_context_and_levels.py) | `Gate W1` | Canonical `VerifiedConstraintContext` golden digests, snapshot-to-ledger 6-field + `reserved` verification across total/spare stock (`A01`/`R02`), mandatory `.sidecar.json` & `v3.0`/`v2.0` omission matrix (`A02`), `VerificationLevel` reporting, and fail-closed `cli.py edit` on corrupt/tampered bundles. |
| [`remediation/test_w2_transactional_sync_and_ui_context.py`](remediation/test_w2_transactional_sync_and_ui_context.py) | `Gate W2` | Mandatory `expected_base_revision` on `/sync`, two-phase transactional split-publication interleaving probe (`X=80` vs. `X=160`, `A03`), `GET /api/session/{id}/state`, and atomic coordinator-to-warm-session synchronization under `scene_lock(scene_id)`. |
| [`remediation/test_w3_default_supervision_ipc_and_mlx_sandbox.py`](remediation/test_w3_default_supervision_ipc_and_mlx_sandbox.py) | `Gate W3` | Production-default non-daemonic session-leader `spawn` worker supervision across server & CLI (`A05`/`R05`), `READY` handshake + 4 KB non-blocking event IPC + SSE `Last-Event-ID` resume (`A08`/`R06`), and startup-scoped `"mlx"` isolation + end-to-end `torch` + `einops` + `segment_foreground_rgba()` qualification (`A09`/`R07`). |
| [`remediation/test_w4_strict_cert_mode_and_delta_replay.py`](remediation/test_w4_strict_cert_mode_and_delta_replay.py) | `Gate W4` | Authoritative `schema_version = "1.1.1"` with mandatory per-operation `color_id` (`COMPLETE_V3_BUNDLE`, legacy `"1.1.0"` behind `allow_legacy_v2`), mandatory `assembly_mode == "cubic_ldu"`, `FoundationPolicySpec` / tolerance / joint-assumption mutation rejection (`A06`/`R01`), multi-step overhanging `STRUCTURAL_REPAIR` positive control (`R04`), and color-complete constructive operation replay + 4-way state bijection (`A07`/`R08`). |
| [`remediation/test_w5_packaging_photo_metrics_and_docs.py`](remediation/test_w5_packaging_photo_metrics_and_docs.py) | `Gate W5` | External `.pth` bridge auditor + isolated wheelhouse dependency-closure verification (`§6.4`), `evaluate_camera_registered_reprojection()` + Kantorovich volume-bounded kit oracle + `--require-neural-providers` qualification (`§6.3`/`R09`), and `0.8.1` version parity. |
| [`remediation/test_y3_bundle_v31_and_target_replay.py`](remediation/test_y3_bundle_v31_and_target_replay.py) | `Gate Y3` | `PersistedArtifactBundleV3_1` (`3.1`, `3.0` preserving absent historical fields, opt-in `2.0`), `5x5x6 LDU` `Route A` target CSG replay across translated/downscaled/hollow candidates, tamper rejection, and `Route B` / imported-edit fidelity modes. |
| [`remediation/test_z0_uat_26nov_reproducers.py`](remediation/test_z0_uat_26nov_reproducers.py) | `Gate Z0` | Behavioral `2be2e16` UAT reproducers (`"castle"` `400-pc` & `OPEN_CATALOG` `SUCCEEDED`, `teapot` 3-feature relief, working vs. static gearbox routing, and 3D WebGL blinded study pack). |
| [`remediation/test_z3_teapot_three_feature_fidelity.py`](remediation/test_z3_teapot_three_feature_fidelity.py) | `Gate Z3` / `Gate R4` | `marc4c_01_teapot.jpg` 3-feature evaluation (unbridged spout overhang, `>= 40 LDU` bilateral dome belly taper, co-located enclosed loop-handle through-hole without outer-bbox bypass, and ceramic `ΔE_00` + `open_catalog_oracle_min_delta_e00`). |
| [`remediation/test_z4_castle_trace_and_motion.py`](remediation/test_z4_castle_trace_and_motion.py) | `Gate Z4` / `Gate R3` | `"castle"` & `"castle with arched gate"` `SUCCEEDED` + gate BFS + `execution_operations` tampered-trace rejection + working gearbox refusal vs. watertight 12-tooth spur-gear `.stl` static build. |
| [`remediation/test_r0_uat_rc2_reproducers.py`](remediation/test_r0_uat_rc2_reproducers.py) | `Gates R0, R2, R4` | Behavioral `v0.8.1-rc1 -> v0.8.1-rc2` backend/study reproducers: Studio Three.js `(X_tb, Z_tb, Y_tb)` handedness & landmark NDC parity across `ROTATABLE_WEBGL` + unbadged `STATIC_STARTING_VIEW` (`UAT-007`), and co-located handle through-hole + `>= 40 LDU` belly taper (`UAT-005`). |
| [`remediation/test_uat27_stage1_verifier_and_legacy.py`](remediation/test_uat27_stage1_verifier_and_legacy.py) | `27 Nov Stage 1` | Read-only legacy archive import (`44` Nov-25 attempts with `7` disagreements, `48` `rc1` & `52` `rc2` cells), offline verifier detection of unknown IDs, duplicate cells, missing roles, `+1`-byte newline edits, cross-attempt copied PNGs, forged login-only save claims, guided `record.py` role validation, blinded scorer hygiene, and `python -O` enforcement. |
| [`remediation/test_uat27_stage2_isolation_and_oracles.py`](remediation/test_uat27_stage2_isolation_and_oracles.py) | `27 Nov Stage 2` | `/api/health` candidate/UI/kernel digests, `IsolatedStudioService` dual `AI_LDRAW_MIXER_DATA_DIR` + `MIXER_DATA_DIR` isolation, mixed-origin guard, mid-write `INCOMPLETE` + missing-engine `BLOCKED` + independent `PASS` fault survival & linked reruns, and all `6` paired known-good / known-bad oracles under normal and `python -O` execution. |
| [`remediation/test_uat27_stage3_and_stage4_gates.py`](remediation/test_uat27_stage3_and_stage4_gates.py) | `27 Nov Stages 3–4` | Zero `ast.Assert` nodes across `UAT/uat_harness/`, operator worksheets, `10×` Chromium+Firefox critical race commissioning (`6/6` seeded faults), `80`-cell candidate dual-report evidence packs (`60 PASS`, `16 PENDING_REVIEW`, `4 NOT_RUN`), blinded study rehearsal (`UNMEASURED`), and clean-directory second-reviewer re-verification. |
| [`remediation/test_oss_release_hardening.py`](remediation/test_oss_release_hardening.py) | `OSS v0.8.1` | Streamed `.mixer.zip` decompression byte/member/symlink bomb guards, `POST /api/auth/session` per-IP failed-login throttling (`HTTP 429`) & `X-Forwarded-Proto: https` `Secure` cookies, `/ldraw/*` post-symlink containment, `torch`-free `scene_reconstructor` + Windows `resource` fallback, 1-command Studio launcher `LDRAW-CORE-VIEWER` parity (`--version`, auto-LDraw bootstrap, `--port`, `--no-open`, `--ldraw`, headless `serve`), and `.github/workflows/release.yml` GitHub Release + PyPI OIDC checks. |
| [`remediation/test_issue15_single_component_clutch.py`](remediation/test_issue15_single_component_clutch.py) | `Issue #15` | Table-excluded single-component mechanical brick clutch connectivity (`compute_mechanical_clutch_components`, `N + 1` flush lateral `z = 0` detached brick fail-closed rejection with and without `LDRAW_DIR`, `Route A` + `Route B` + finite-kit castle seam stitching & orphan pillar pruning, and `CERT_IMPORTED_EDIT_STATIC` component monotonicity). |

---

## 5. Frontend Unit & Lifecycle Suite (`../frontend/src/__tests__/` — 50 tests across 16 files)

| File | Framework | What It Verifies |
| :--- | :---: | :--- |
| [`../frontend/src/__tests__/mpd_and_store.test.ts`](../frontend/src/__tests__/mpd_and_store.test.ts) | Vitest | `0 FILE ... 0 NOFILE` `.mpd` round-tripping, `0 !MIXER_INST` persistence, `0 STEP` scrubbing, and revision-bound store state. |
| [`../frontend/src/__tests__/m1_cow_and_constraints.test.ts`](../frontend/src/__tests__/m1_cow_and_constraints.test.ts) | Vitest | Preamble preservation, Copy-on-Write submodel unsharing (`__cow_1.ldr`), and `verifiedSceneRevision` badge invalidation/restoration across `Undo/Redo`. |
| [`../frontend/src/__tests__/m2_viewport_lifecycle.test.tsx`](../frontend/src/__tests__/m2_viewport_lifecycle.test.tsx) | Vitest | Zero-warning `StudioViewport` 10-cycle StrictMode mount/unmount disposal (`0` leaked window listeners or animation frames). |
| [`../frontend/src/__tests__/v2_context_and_parser.test.ts`](../frontend/src/__tests__/v2_context_and_parser.test.ts) | Vitest | Composite `verifiedUiSettingsFingerprint` badge invalidation across policy/kit switches, `Undo` after kit switch, and parse failures, plus strict `MPDParseError` rejection (`N05`). |
| [`../frontend/src/__tests__/w2_async_context_and_sync.test.ts`](../frontend/src/__tests__/w2_async_context_and_sync.test.ts) | Vitest | Mid-flight settings drift invalidation (`submittedUiSettingsFingerprint` retained instead of live store recomputation, `A04`) and mandatory `constraint_context_sha256` enforcement (`R03`). |
| [`../frontend/src/__tests__/x2_framing_late_assets_and_sync.test.ts`](../frontend/src/__tests__/x2_framing_late_assets_and_sync.test.ts) | Vitest | Brick-only `fitCameraToModelBounds` NDC projection (`1440×900` & `768×900`), superseded-revision `.dat` guard, and `< 1.5 s` / `> 1.5 s` delayed starter-sync resolution. |
| [`../frontend/src/__tests__/x4_document_bar_tabs_and_recovery.test.tsx`](../frontend/src/__tests__/x4_document_bar_tabs_and_recovery.test.tsx) | Vitest | `Save MPD As…` non-mutation of original file, edit-during-save `mutationSeq` dirty retention, failed-save replacement abort, `Download MPD` fallback, `.mixer.zip` / missing-companion verification, and 3-tab job continuity. |
| [`../frontend/src/__tests__/y4_viewport_load_tracker_and_clocks.test.ts`](../frontend/src/__tests__/y4_viewport_load_tracker_and_clocks.test.ts) | Vitest | `ViewportEpochTracker` reused + shared-mold (`+2`) + `404` instance accounting, `onAfterRender` pixel-gate ordering, and 4-clock state separation. |
| [`../frontend/src/__tests__/z0_uat_26nov_reproducers.test.tsx`](../frontend/src/__tests__/z0_uat_26nov_reproducers.test.tsx) | Vitest | Behavioral `2be2e16` frontend UAT reproducers across `UAT-001`–`UAT-012`. |
| [`../frontend/src/__tests__/z1_document_integrity_and_sync.test.tsx`](../frontend/src/__tests__/z1_document_integrity_and_sync.test.tsx) | Vitest | Clean/dirty rejected Open byte preservation, writer-verified `409` vs. competing-writer conflict, quota-truncated SHA refresh, and fresh-build vs. edit handle targeting (`Gate Z1`). |
| [`../frontend/src/__tests__/z2_auth_and_reconnect_loader.test.tsx`](../frontend/src/__tests__/z2_auth_and_reconnect_loader.test.tsx) | Vitest | Zero pre-login protected requests, post-login `PartGeometryLoader` recovery, and epoch-isolated late failure safety (`Gate Z2`). |
| [`../frontend/src/__tests__/z3_orthogonal_stock_media_and_csv.test.tsx`](../frontend/src/__tests__/z3_orthogonal_stock_media_and_csv.test.tsx) | Vitest | `EXTENDED_1` default, `(400-pc, All parts, Custom CSV) × (Text, Photo, Mesh)` tab/payload/reopened-bundle matrix, and oracle-gated kit palette notice (`Gate Z3`). |
| [`../frontend/src/__tests__/z4_budget_retry_and_motion_banner.test.tsx`](../frontend/src/__tests__/z4_budget_retry_and_motion_banner.test.tsx) | Vitest | Tab/control-edit-resilient `failedRequestSnapshot` budget Retry diff, full 5-rung acyclic ladder termination (`banner-budget-ladder-exhausted`), and `banner-unsupported-capability` motion disclosure (`Gates Z4 & R3`). |
| [`../frontend/src/__tests__/r0_uat_rc2_reproducers.test.tsx`](../frontend/src/__tests__/r0_uat_rc2_reproducers.test.tsx) | Vitest | Behavioral `v0.8.1-rc1 -> v0.8.1-rc2` frontend reproducers for cross-document `Save MPD As…` handle hijacking (`UAT-013`) and bottom-rung retry cycling (`UAT-002`). |
| [`../frontend/src/__tests__/r1_save_as_document_epoch_isolation.test.tsx`](../frontend/src/__tests__/r1_save_as_document_epoch_isolation.test.tsx) | Vitest | `documentEpoch`-bound `SaveOperationToken` isolation across Open & fresh-Build replacements, `CERT_IMPORTED_EDIT_STATIC` handle continuity, and same-document edit-during-save `*` dirty retention (`Gate R1`). |
| [`../frontend/src/__tests__/r2_post_open_sync_and_reconcile.test.ts`](../frontend/src/__tests__/r2_post_open_sync_and_reconcile.test.ts) | Vitest | Same-tab post-open `/sync` single-flight joining & SHA-256 writer-provenance `409` reconciliation vs. competing writers (`UAT-001`, `UAT-003`, `UAT-009`), cross-document `reconcileScene` `(partId, colorCode)` replacement (`UAT-007`), and in-place `"rev-local-*" -> "rev-*"` promotion during in-flight nudges/jobs. |
