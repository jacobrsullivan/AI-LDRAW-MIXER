"""
Capability-Typed Provider Registry & Transitive Asset License Auditor (`NFR-1` & `NFR-2`).

Audits the **entire transitive dependency graph** (backbones, image encoders such as DINOv3,
background segmenters, and `trust_remote_code` flags) declared in `model-provenance-lock.json`:
  - `STRICT_PERMISSIVE_DEFAULT` rejects any provider with a non-allowlisted transitive checkpoint
    (e.g., `facebook/dinov3-vitl16-pretrain-lvd1689m` under `Meta-DINOv3-Custom`, or `Marigold-IID`
    under `CreativeML-Open-RAIL++-M`).
  - `OFFLINE` blocks network/remote providers and sets `HF_HUB_OFFLINE=1` to forbid silent downloads.
  - `LOCAL_ONLY` blocks remote worker / cloud egress (`ALLOW_REMOTE` providers).
"""

from __future__ import annotations

from dataclasses import dataclass
import hashlib
import importlib.abc
import importlib.machinery
import json
import os
from pathlib import Path
import platform
import subprocess
import sys
import threading
from typing import Any, Dict, List, Optional, Sequence, Tuple

from mixer_architect.contracts import (
    CatalogLicensePolicy,
    LocalityPolicy,
    ModelLicensePolicy,
)



_MLX_USABLE_CACHE: Optional[bool] = None
_TORCH_MPS_USABLE_CACHE: Optional[bool] = None
_TORCH_PERCEPTION_USABLE_CACHE: Optional[bool] = None
_PROBE_LOCK = threading.RLock()
_GUARD_INSTALLED = False


def is_mlx_metal_usable() -> bool:
    """
    Safely determine whether Apple Silicon MLX Metal execution is usable without risking a native
    C++ `SIGABRT` (`exit 134`) in Metal-restricted sandboxes (§6.1, `A09`, `R07`):
      - If `mlx_vlm` is explicitly mocked in `sys.modules` (unit tests), returns `True`.
      - If `MIXER_DISABLE_MLX=1` or non-`Darwin`/`arm64`, returns `False`.
      - Otherwise runs a one-time isolated child-process probe before importing `mlx` in-process.
    """
    global _MLX_USABLE_CACHE
    if "mlx_vlm" in sys.modules and not hasattr(sys.modules["mlx_vlm"], "__file__"):
        return True
    if os.environ.get("MIXER_DISABLE_MLX", "").strip() in ("1", "true", "TRUE", "yes"):
        return False
    if platform.system() != "Darwin" or platform.machine() != "arm64":
        return False
    with _PROBE_LOCK:
        if _MLX_USABLE_CACHE is not None:
            return _MLX_USABLE_CACHE
        try:
            env = dict(os.environ)
            env.pop("MIXER_DISABLE_MLX", None)
            probe = subprocess.run(
                [sys.executable, "-c", "import mlx.core as mx; a = mx.array([1.0]); mx.eval(a)"],
                capture_output=True,
                text=True,
                env=env,
                timeout=8.0,
            )
            _MLX_USABLE_CACHE = probe.returncode == 0
        except Exception:
            _MLX_USABLE_CACHE = False
        return _MLX_USABLE_CACHE


class _BlockedMLXLoader(importlib.abc.Loader):
    def create_module(self, spec: importlib.machinery.ModuleSpec) -> None:
        return None

    def exec_module(self, module: Any) -> None:
        raise ImportError(
            f"Import of {getattr(module, '__name__', 'mlx')!r} blocked because MLX is disabled "
            "or Apple Metal GPU access is unavailable in this environment."
        )


class _BlockedMLXMetaPathFinder(importlib.abc.MetaPathFinder):
    """
    Prevents `"mlx"` from ever entering `sys.modules` when `MIXER_DISABLE_MLX=1` or Metal is
    unavailable (`W3.3`, `A09`, `R07`). Python's `_load_unlocked` cleans up `sys.modules` on
    `ImportError`, keeping `"mlx" in sys.modules == False` so `einops._backends.get_backend()`
    never invokes `MLXBackend()` on `torch.Tensor` inputs.
    """

    def find_spec(
        self,
        fullname: str,
        path: Optional[Sequence[str]],
        target: Optional[Any] = None,
    ) -> Optional[importlib.machinery.ModuleSpec]:
        _ = (path, target)
        if fullname == "mlx" or fullname.startswith("mlx."):
            if not is_mlx_metal_usable():
                return importlib.machinery.ModuleSpec(
                    fullname, _BlockedMLXLoader(), is_package=(fullname == "mlx")
                )
        return None


def install_disabled_mlx_import_guard() -> None:
    """Idempotently register `_BlockedMLXMetaPathFinder` at the front of `sys.meta_path`."""
    global _GUARD_INSTALLED
    with _PROBE_LOCK:
        if _GUARD_INSTALLED or any(isinstance(f, _BlockedMLXMetaPathFinder) for f in sys.meta_path):
            _GUARD_INSTALLED = True
            return
        sys.meta_path.insert(0, _BlockedMLXMetaPathFinder())
        _GUARD_INSTALLED = True


install_disabled_mlx_import_guard()


def select_safe_torch_device() -> str:
    """
    Select `"mps"` iff Apple Metal MPS tensor execution succeeds inside an isolated child probe;
    otherwise return `"cpu"` (`W3.3` — prevents native MPS shader/device `SIGABRT` in sandboxes).
    """
    global _TORCH_MPS_USABLE_CACHE
    if os.environ.get("MIXER_DISABLE_MPS", "").strip() in ("1", "true", "TRUE", "yes"):
        return "cpu"
    if platform.system() != "Darwin" or platform.machine() != "arm64":
        return "cpu"
    # If Metal itself failed the isolated probe (and isn't merely disabled via MIXER_DISABLE_MLX),
    # still probe Torch MPS in an isolated child process before touching MPS in-process.
    with _PROBE_LOCK:
        if _TORCH_MPS_USABLE_CACHE is None:
            try:
                probe = subprocess.run(
                    [
                        sys.executable,
                        "-c",
                        "import torch; assert torch.backends.mps.is_available(); "
                        "x = torch.ones((2, 2), device='mps') * 2.0; assert float(x.cpu().sum()) == 8.0",
                    ],
                    capture_output=True,
                    text=True,
                    timeout=10.0,
                )
                _TORCH_MPS_USABLE_CACHE = probe.returncode == 0
            except Exception:
                _TORCH_MPS_USABLE_CACHE = False
        return "mps" if _TORCH_MPS_USABLE_CACHE else "cpu"


def is_torch_perception_usable() -> bool:
    """
    Qualify `torch` + `einops.rearrange` coexistence in an isolated subprocess under the active
    environment/MLX policy (`W3.3`, `R07`).
    """
    global _TORCH_PERCEPTION_USABLE_CACHE
    if os.environ.get("MIXER_DISABLE_TORCH_VISION", "").strip() in ("1", "true", "TRUE", "yes"):
        return False
    with _PROBE_LOCK:
        if _TORCH_PERCEPTION_USABLE_CACHE is not None:
            return _TORCH_PERCEPTION_USABLE_CACHE
        dev = select_safe_torch_device()
        try:
            probe = subprocess.run(
                [
                    sys.executable,
                    "-c",
                    "import sys; from mixer_architect.runtime.provider_registry import install_disabled_mlx_import_guard; "
                    "install_disabled_mlx_import_guard(); import torch, einops; "
                    f"t = torch.zeros((1, 2, 4, 4), device={dev!r}); "
                    "y = einops.rearrange(t, 'b c h w -> b h w c'); "
                    "assert tuple(y.shape) == (1, 4, 4, 2)",
                ],
                capture_output=True,
                text=True,
                timeout=12.0,
            )
            _TORCH_PERCEPTION_USABLE_CACHE = probe.returncode == 0
        except Exception:
            _TORCH_PERCEPTION_USABLE_CACHE = False
        return _TORCH_PERCEPTION_USABLE_CACHE


def _default_lockfile_path() -> Path:
    repo_root = Path(__file__).resolve().parents[3] / "model-provenance-lock.json"
    if repo_root.is_file():
        return repo_root
    asset_copy = Path(__file__).resolve().parents[1] / "assets" / "model-provenance-lock.json"
    return asset_copy


@dataclass(frozen=True, slots=True)
class TransitiveAssetRecord:
    asset_id: str
    kind: str
    revision: str
    license: str
    config_sha256: Optional[str] = None


@dataclass(frozen=True, slots=True)
class ProviderCapabilityDescriptor:
    provider_id: str
    role: str
    locality: LocalityPolicy
    device: str
    est_memory_mb: int
    trust_remote_code: bool
    supports_cancellation: bool
    material_channels: Tuple[str, ...]
    transitive_assets: Tuple[TransitiveAssetRecord, ...]

    @property
    def primary_pinned_revision(self) -> Optional[str]:
        for asset in self.transitive_assets:
            if "/" in asset.asset_id and len(asset.revision) == 40:
                return asset.revision
        return None

    @property
    def primary_config_sha256(self) -> Optional[str]:
        for asset in self.transitive_assets:
            if "/" in asset.asset_id and asset.config_sha256:
                return asset.config_sha256
        return None

    def get_asset_pin(self, repo_id: str) -> Tuple[Optional[str], Optional[str]]:
        for asset in self.transitive_assets:
            if asset.asset_id == repo_id:
                rev = asset.revision if len(asset.revision) == 40 else None
                return rev, asset.config_sha256
        return self.primary_pinned_revision, self.primary_config_sha256


class PolicyViolationError(RuntimeError):
    """Raised when a requested provider or catalog item violates active license or locality policy."""


class ProviderRegistry:
    """Loads `model-provenance-lock.json` and enforces transitive license & locality policies."""

    def __init__(self, lockfile_path: Optional[str | Path] = None) -> None:
        path = Path(lockfile_path) if lockfile_path is not None else _default_lockfile_path()
        raw_bytes = path.read_bytes()
        self.lockfile_sha256: str = hashlib.sha256(raw_bytes).hexdigest()
        data = json.loads(raw_bytes.decode("utf-8"))
        self.allowlist: Tuple[str, ...] = tuple(str(x) for x in data["strict_permissive_allowlist"])
        self.catalog_artifacts: Dict[str, Dict[str, Any]] = dict(data.get("catalog_artifacts", {}))

        providers: Dict[str, ProviderCapabilityDescriptor] = {}
        for pid, pspec in data.get("providers", {}).items():
            assets = tuple(
                TransitiveAssetRecord(
                    asset_id=str(a["asset_id"]),
                    kind=str(a["kind"]),
                    revision=str(a["revision"]),
                    license=str(a["license"]),
                    config_sha256=str(a["config_sha256"]) if a.get("config_sha256") else None,
                )
                for a in pspec.get("transitive_assets", ())
            )
            providers[pid] = ProviderCapabilityDescriptor(
                provider_id=pid,
                role=str(pspec["role"]),
                locality=LocalityPolicy(str(pspec["locality"])),
                device=str(pspec["device"]),
                est_memory_mb=int(pspec["est_memory_mb"]),
                trust_remote_code=bool(pspec.get("trust_remote_code", False)),
                supports_cancellation=bool(pspec.get("supports_cancellation", True)),
                material_channels=tuple(str(c) for c in pspec.get("material_channels", ())),
                transitive_assets=assets,
            )
        self.providers: Dict[str, ProviderCapabilityDescriptor] = providers

    def check_provider_allowed(
        self,
        provider_id: str,
        model_policy: ModelLicensePolicy,
        locality_policy: LocalityPolicy,
        required_channels: Sequence[str] = (),
    ) -> Tuple[bool, Optional[str]]:
        desc = self.providers.get(provider_id)
        if desc is None:
            return False, f"Unknown provider_id {provider_id!r} (not registered in model-provenance-lock.json)."

        # 1. Locality check (prevent silent cloud fallback or implicit downloads in OFFLINE mode)
        if locality_policy == LocalityPolicy.OFFLINE and desc.locality != LocalityPolicy.OFFLINE:
            return (
                False,
                f"Provider {provider_id!r} requires {desc.locality.value}, violating OFFLINE policy.",
            )
        if (
            locality_policy == LocalityPolicy.LOCAL_ONLY
            and desc.locality == LocalityPolicy.ALLOW_REMOTE
        ):
            return (
                False,
                f"Provider {provider_id!r} transmits data to a remote endpoint, violating LOCAL_ONLY policy.",
            )

        # 2. Transitive license graph check
        if model_policy == ModelLicensePolicy.STRICT_PERMISSIVE_DEFAULT:
            violations: List[str] = []
            for asset in desc.transitive_assets:
                if asset.license not in self.allowlist:
                    violations.append(f"{asset.asset_id} ({asset.kind}: {asset.license})")
            if violations:
                return (
                    False,
                    f"Provider {provider_id!r} blocked by STRICT_PERMISSIVE_DEFAULT due to non-allowlisted "
                    f"transitive dependencies: {', '.join(violations)}. Enable OPT_IN_EXTENDED_WEIGHTS explicitly to use it.",
                )

        # 3. Required material channel contract check
        missing_ch = [ch for ch in required_channels if ch not in desc.material_channels]
        if missing_ch:
            return (
                False,
                f"Provider {provider_id!r} lacks required material channels: {missing_ch}.",
            )

        return True, None

    def require_provider(
        self,
        provider_id: str,
        model_policy: ModelLicensePolicy,
        locality_policy: LocalityPolicy,
        required_channels: Sequence[str] = (),
    ) -> ProviderCapabilityDescriptor:
        if locality_policy == LocalityPolicy.OFFLINE:
            os.environ["HF_HUB_OFFLINE"] = "1"
            os.environ["TRANSFORMERS_OFFLINE"] = "1"
        ok, err = self.check_provider_allowed(
            provider_id=provider_id,
            model_policy=model_policy,
            locality_policy=locality_policy,
            required_channels=required_channels,
        )
        if not ok:
            raise PolicyViolationError(err or f"Provider {provider_id!r} disallowed.")
        return self.providers[provider_id]

    def resolve_verified_hf_snapshot(
        self,
        provider_id: str,
        model_policy: ModelLicensePolicy,
        locality_policy: LocalityPolicy,
        repo_id: Optional[str] = None,
    ) -> Optional[Path]:
        """
        Enforce `require_provider(...)` AND resolve the exact SHA-pinned + `config_sha256`-verified
        local Hugging Face snapshot directory (`F17`).
        """
        from mixer_architect.contracts import resolve_local_hf_snapshot

        desc = self.require_provider(provider_id, model_policy, locality_policy)
        target_repo = repo_id
        if target_repo is None:
            for a in desc.transitive_assets:
                if "/" in a.asset_id:
                    target_repo = a.asset_id
                    break
        if target_repo is None:
            return None
        pin_rev, cfg_sha = desc.get_asset_pin(target_repo)
        return resolve_local_hf_snapshot(
            target_repo,
            required_revision=pin_rev,
            expected_config_sha256=cfg_sha,
        )

    def allowed_catalog_tiers(self, policy: CatalogLicensePolicy) -> Tuple[str, ...]:
        if policy == CatalogLicensePolicy.ATTRIBUTION_ONLY_CATALOG:
            return ("TIER_A_PARAMETRIC", "TIER_C_LDRAW_GEOMETRY")
        return ("TIER_A_PARAMETRIC", "TIER_B_LDCAD_SHADOW", "TIER_C_LDRAW_GEOMETRY")

    @staticmethod
    def topo_brick_license_filter_arg(policy: CatalogLicensePolicy) -> str:
        """Map `CatalogLicensePolicy` to `topo_brick`'s `license_filter` argument."""
        if policy == CatalogLicensePolicy.ATTRIBUTION_ONLY_CATALOG:
            return "cc_by_4_0_only"
        return "all"


_MLX_MODEL_CACHE: Dict[str, Tuple[Any, Any]] = {}


def get_cached_mlx_vlm(
    repo_id: str = "mlx-community/Qwen3-VL-8B-Instruct-4bit",
    required_revision: Optional[str] = None,
    expected_config_sha256: Optional[str] = None,
) -> Tuple[Any, Any, bool]:
    """Load `repo_id` from local HF cache via `mlx_vlm`, returning `(model, processor, was_cold_load)`."""
    from mixer_architect.contracts import default_mixer_data_dir, resolve_local_hf_snapshot

    if not is_mlx_metal_usable():
        raise RuntimeError("MLX Metal accelerator is disabled or unavailable in this environment.")
    cache_key = f"{repo_id}@{required_revision or 'default'}@{expected_config_sha256 or 'any'}"
    if cache_key in _MLX_MODEL_CACHE:
        m, p = _MLX_MODEL_CACHE[cache_key]
        return m, p, False

    os.environ.setdefault("HF_HOME", str(default_mixer_data_dir() / "models"))
    from mlx_vlm import load

    snap = resolve_local_hf_snapshot(
        repo_id,
        required_revision=required_revision,
        expected_config_sha256=expected_config_sha256,
    )
    target_path = str(snap) if snap is not None else repo_id
    model, processor = load(target_path)
    _MLX_MODEL_CACHE[cache_key] = (model, processor)
    return model, processor, True


def unload_mlx_vlm_cache() -> None:
    _MLX_MODEL_CACHE.clear()
    from mixer_architect.runtime.scheduler import release_accelerator_caches

    release_accelerator_caches()
