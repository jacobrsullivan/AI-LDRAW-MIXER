# AI-LDRAW-MIXER .kb index

One line per document, status in parentheses. Update this file and the folder
INDEX in the same change that adds, renames or re-statuses a document. The
rules of the road are in [README.md](README.md).

## Architecture

- [System design](architecture/system-design.md) (current) — components,
  boundaries, invariants and key flows of AI-LDRAW-MIXER (`v0.8.1`, `topo_brick` `v5.4.1`, `UAT v2`)
- [Data model](architecture/data-model.md) (current) — 6-stage contracts,
  `IntentInterpretation`, `TargetFidelityRecord`, 5-bucket inventory ledgers, `documentEpoch` tab/save envelopes, schema `1.1.1` `.cert.json` / `v3.1` `.mixer.zip` bundles, UAT v2 manifests, storage and lifecycles
- [Engineering best practices](architecture/engineering-best-practices.md)
  (current) — toolchain, `.github/workflows/{ci,release}.yml` (GitHub Release + PyPI OIDC Trusted Publishing), `176`-test `pytest` + `50`-test `Vitest` gates, UAT v2 `100/100` `10×` commissioning & `0`-`assert` offline verifier rules, AST import-direction & LOC ceilings, fail-closed conventions, and change checklist

## Operations

- [SRE best practices](operations/sre-best-practices.md) (current) —
  1-command `uvx ai-ldraw-mixer` / PyPI launch & headless `serve`, single-authority worker guard (`workers == 1`), workstation/LAN deployment, `/api/health` `candidate_digest` probes, `.mixer.zip` safety, and Studio recovery runbook (`v0.8.1`, `topo_brick` `v5.4.1`)
- [Provision local models and build attribution-only wheels](operations/local-models-and-clean-wheel.md)
  (current) — runnable steps for SHA-pinned weight setup, `0 CC-BY-SA` wheel packaging (`0attribution_only`, `S8` provenance), PyPI OIDC Trusted Publishing (`release.yml`), and `COMPLETE_V3_1_BUNDLE` wheelhouse verification

## Product

- [First principles](product/first-principles.md) (current) — the five
  fail-closed, conservation, evidence-honesty, physics, and licensing commitments
- [Primary use cases](product/primary-use-cases.md) (current) — actors, core
  workflows (`Extended-1..3`, `UC1..5`, `v3.1` `.mixer.zip` verification) and explicit non-goals
- [UX overview](product/ux-overview.md) (current) — persistent Document Bar (`documentEpoch` `Save MPD As…`, `<slug>.mixer.zip` & loose-companion repack),
  orthogonal stock/reference `Build · Settings · Inspect` workspace, 4-clock diagnostics, camera ownership while loading, and recovery conventions

## Investigations

Newest first; see [investigations/INDEX.md](investigations/INDEX.md).

- [How v0.8.1-rc3 closed post-open sync races, cross-document mesh reconciliation, Firefox chooser throttling, and ceramic support colors across 100x commissioning and the 80-cell UAT matrix](investigations/2026-11-28-v081-rc3-backlog-closure-and-100x-commissioning.md) (current) — `v0.8.1-rc3` (`e9ca040`): same-tab `/sync` single-flight joining + SHA-256 `409` reconciliation (`UAT-001`/`003`/`009`), cross-document `reconcileScene` `(partId, colorCode)` replacement + in-place `"rev-local-*"` promotion (`UAT-007`), native `<label htmlFor>` chooser (`UAT-013`), ceramic support-pillar harmonization (`UAT-005`), `100/100` `10×` commissioning (`5` scenarios × `2` engines), and `80`-cell matrix (`60 PASS`, `16 PENDING_REVIEW`, `4 NOT_RUN`, `0 FAIL`)
- [How Studio UAT v2 made every release claim traceable across a versioned scenario catalogue, byte-verified manifests, optimization-safe oracles, and 10x race commissioning](investigations/2026-11-27-uat-capability-and-evidence-hardening.md) (current) — `27 Nov Stages 1–4`: `scenarios.v1.json` (`23` variants across `pr`/`candidate`/`installed`/`deployed`/`moderated`), `0`-`assert` `AssertionRecorder`, byte-exact `artifact_manifest.json` + PNG `UATAttemptId` offline verifier (`verify_evidence.py`), read-only legacy corpus importer, paired good/bad oracles, and `pack_sha256`-bound blinded study rehearsal (`UNMEASURED`)
- [How v0.8.1 hardened saved-document integrity, pre-auth LDraw loading, orthogonal stock/media state, teapot relief fidelity, castle trace re-sealing, and 3D WebGL blinded study packs across Phases Z0-Z5](investigations/2026-11-26-v081-uat-signoff-remediation.md) (superseded) — `Phases Z0–Z5` + `v0.8.1-rc2` delta (`Phases R0–R5`), superseded by `2026-11-28-v081-rc3-backlog-closure-and-100x-commissioning.md`
- [How AI-LDRAW-MIXER v0.8.0 incorporated published topo_brick v5.4.1 with torch-free consumer API and MPD round-trip verification](investigations/2026-11-24-upstream-v541-cutover.md) (current) — verbatim 80-file `v5.4.1` sync, 45-symbol torch-free `topo_brick.api`, `build_relying_party_obligations` & `verify_exported_mpd_roundtrip`, `7/8` bit-identical golden fixtures (`solid_54_default` `19 Tan` on photo relief), and `140`-test qualification
- [How v0.8.0 unified intent interpretation, per-family visual provenance, v3.1 target replay, progressive 4-clock framing, and post-restart continuity across Phases Y0-Y5](investigations/2026-11-23-v080-intent-fidelity-and-document-continuity.md) (current) — pre-`Y1` `v5.2.1` golden parity (`Y0`), unified preflight/CLI/build `IntentInterpretation` (`Y1`), 4-family optional visual provenance (`Y2`), `3.1` `LDU` target replay & loose/ZIP re-export (`Y3`), `onAfterRender` 4-clock framing (`Y4`), and AST import guard + live `uvicorn` restart recovery (`Y5`)
- [How Phase X0 cut over to published topo_brick v5.2.1 and re-audited 16,089 LDraw .dat frames](investigations/2026-11-22-phase-x0-upstream-v521-cutover.md) (superseded) — earlier 61-file `v5.2.1` sync (`38` calibrated `TIER_A` molds, schema `1.1.1`), superseded by `v5.4.1` cutover
- [How v0.7.0 remediated airplane geometry, framing, megastructure budgets, and everyday Studio workflows across Phases X1-X5](investigations/2026-11-22-v070-airplane-and-everyday-studio-remediation.md) (current) — independent delivered-MPD `.dat`/joint verifier, 3D CSG color, brick-only NDC framing, `Build · Settings · Inspect` + `.mixer.zip` workflows, and `Gates X1-X5` (`human_recognition_status: "UNMEASURED"`)
- [How Phase E0 cut over to verbatim published topo_brick v5.2.0 with zero local shims](investigations/2026-11-21-phase-e0-upstream-v520-cutover.md) (superseded) — earlier `v5.2.0` 58-file cutover, superseded by `Phase X0` (`v5.2.1`)
- [How v0.6.0 closed A01-A09 and R01-R09 across five unified invariants](investigations/2026-11-21-v060-invariant-closure.md) (current) — verification evidence and reproducible gates (`Gates W1-W5`, isolated wheelhouse closure, and `MARC-4C` Rev 5) for `v0.6.0`
- [How v0.5.0 unified certification, transactions, LAN auth, and real-photo gates across N01-N12](investigations/2026-11-21-v050-seam-unification.md) (current) — verification evidence and reproducible gates (`Gates V1-V4` + `MARC-4C`) for `v0.5.0`
- [How v0.4.0 closed all 19 certification, concurrency, and packaging audit findings](investigations/2026-11-20-v040-fail-closed-audit-remediation.md) (current) — remediation evidence and reproducible verification commands for `F01`-`F19`
- [Which local VLM and vision backbones qualify for STRICT_PERMISSIVE_DEFAULT on Apple Silicon](investigations/2026-11-20-apple-silicon-provider-qualification.md) (current) — empirical M4 Pro latency, memory and transitive license audit (`Spike S1`)

## Templates

- [_templates/](_templates/INDEX.md) — skeletons for every document type,
  frontmatter spec and status lifecycle
