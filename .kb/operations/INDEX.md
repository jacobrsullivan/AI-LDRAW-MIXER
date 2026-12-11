# operations/ index

- [SRE best practices](sre-best-practices.md) (current) — 1-command `uvx ai-ldraw-mixer` / PyPI launch & headless `serve`, single-authority worker guard (`workers == 1`), workstation/LAN deployment, `/api/health` `candidate_digest` probes, `.mixer.zip` safety, and Studio recovery runbook (`v0.8.1`, `topo_brick` `v5.4.1`)
- [Provision local models and build attribution-only wheels](local-models-and-clean-wheel.md) (current) — runnable steps for SHA-pinned weight setup, `0 CC-BY-SA` wheel packaging (`0attribution_only`, `S8` provenance), PyPI OIDC Trusted Publishing (`release.yml`), and `COMPLETE_V3_1_BUNDLE` wheelhouse verification
