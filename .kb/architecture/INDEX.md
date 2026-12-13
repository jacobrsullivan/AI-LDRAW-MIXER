# architecture/ index

- [System design](system-design.md) (current) — components, boundaries, invariants and key flows of AI-LDRAW-MIXER (`v0.8.1`, `topo_brick` `v5.4.1`, `UAT v2`)
- [Data model](data-model.md) (current) — 6-stage contracts, `IntentInterpretation`, `TargetFidelityRecord`, 5-bucket inventory ledgers, `documentEpoch` tab/save envelopes, schema `1.1.1` `.cert.json` / `v3.1` `.mixer.zip` bundles, UAT v2 manifests, storage and lifecycles
- [Engineering best practices](engineering-best-practices.md) (current) — toolchain, `.github/workflows/{ci,release}.yml` (GitHub Release + PyPI OIDC Trusted Publishing), `176`-test `pytest` + `50`-test `Vitest` gates, UAT v2 `100/100` `10×` commissioning & `0`-`assert` offline verifier rules, AST import-direction & LOC ceilings, fail-closed conventions, and change checklist
