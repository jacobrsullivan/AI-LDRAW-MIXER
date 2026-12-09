# Vendored Kernel Index (`vendor/`)

This directory vendors the authoritative published **`topo_brick` (`v5.4.1`, tag `v5.4.1` -> `079733a8e337cbb75f45b4f7f3999752cf7bf2ba`)** 3D brick synthesis, port kinematics, catalog retrieval, and 6-DoF static equilibrium kernel from [`jacobrsullivan/topographical-tensors`](https://github.com/jacobrsullivan/topographical-tensors) verbatim (`0` local shims or edits) so `ai-ldraw-mixer` installs cleanly as a single self-contained Python wheel while keeping the upstream `topographical-tensors` repository untouched.

---

## Directory Structure

```text
vendor/
├── INDEX.md                           # This navigation guide
├── UPSTREAM_LOCK.json                 # Exact upstream tag, 40-char commit SHA & 80-file SHA-256 parity lock
└── topo_brick/                        # Verbatim upstream 3D brick construction & equilibrium kernel (v5.4.1)
    ├── api.py                         # Torch-free 45-symbol consumer API boundary (SUPPORTED_CONSUMER_EXPORTS)
    ├── interface/                     # Calibrated LDraw .dat SE(3) frames, finish-aware palette, 16,089-ID catalog & release provenance
    ├── representation/                # Topographical interface tensor fields
    ├── kernel/                        # TopoBrickKernel, realize_policy, workbench_frame, sculpted_stages & macro planner
    ├── models/                        # Motif diffusion, sparse port IPA & outcome heads
    ├── evaluation/                    # AST-isolated verify_certificate_independently() (schema 1.1.1), relying-party obligations & MPD round-trip
    └── training/                      # Corpus decomposers & benchmark utilities
```

---

## Integration & Licensing Notes

- **Zero-Shim Verbatim Parity (`Phase E0`, `Phase X0` & `v5.4.1`):** Every file inside `vendor/topo_brick/` is synced byte-for-byte from `src/topo_brick/` of `jacobrsullivan/topographical-tensors@v5.4.1` via [`../scripts/sync_upstream_topo_brick.py`](../scripts/sync_upstream_topo_brick.py) and continuously verified against [`UPSTREAM_LOCK.json`](UPSTREAM_LOCK.json) by [`../tests/architect/test_e0_upstream_kernel_parity.py`](../tests/architect/test_e0_upstream_kernel_parity.py) (`Gate E0` & `Gate X0`; interim `phase11_extensions.py` prototype permanently retired).
- **Clean Adapter Boundary:** First-party code in [`../src/mixer_architect/`](../src/INDEX.md) interacts with `topo_brick` through [`../src/mixer_architect/kernel_adapter.py`](../src/mixer_architect/kernel_adapter.py) and [`../src/mixer_architect/scene_reconstructor.py`](../src/mixer_architect/scene_reconstructor.py).
- **Catalog Data Licensing:** `topo_brick/interface/` ships compiled LDraw (`CC-BY-4.0`) and LDCad Shadow (`CC-BY-SA-4.0`) port metadata. Review [`../DATA_LICENSE.md`](../DATA_LICENSE.md) and use [`../scripts/build_attribution_only_wheel.py`](../scripts/INDEX.md) (`--catalog-policy ATTRIBUTION_ONLY_CATALOG`) when distributing commercial-safe attribution-only bundles.
