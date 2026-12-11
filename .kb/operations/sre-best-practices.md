---
title: SRE best practices
type: operations
status: current
created: 2026-11-21
last-verified: 2026-12-11
verified-against: v0.8.1 (a4c1442)
---

# SRE best practices

`AI-LDRAW-MIXER` (`v0.8.1`) runs as a single-authority local workstation daemon—launched either in one command (`uvx ai-ldraw-mixer` or `ai-ldraw-mixer`, which auto-downloads official LDraw `complete.zip` on first launch and opens the browser) or headlessly (`ai-ldraw-mixer serve --workers 1` on `127.0.0.1:8765`; multi-worker `--workers > 1` or `WEB_CONCURRENCY > 1` launches fail closed with `SINGLE_AUTHORITY_VIOLATION`)—or standalone CLI (`ai-ldraw-mixer build|edit|verify`), with an opt-in authenticated LAN Studio mode (`--allow-lan --auth-token`).

## Deployment

- **End-User PyPI / `uvx` Install (`torch`-free `38`-wheel core):**
  ```bash
  uvx ai-ldraw-mixer          # Ephemeral 1-command Studio launch from PyPI
  pip install ai-ldraw-mixer  # Persistent environment install
  ```
- **Contributor Workstation / Venv Install:**
  ```bash
  uv sync --extra dev --extra e2e
  # Optional Apple Silicon MLX & local permissive vision backbones:
  uv sync --extra dev --extra e2e --extra mlx --extra vision-permissive
  ```
- **Standalone Python Wheel & Automated Release Pipeline (`.github/workflows/release.yml`):** `uv build --wheel` packages `mixer_architect`, `mixer_studio_server` (including prebuilt `static_ui/`), `topo_brick` (`v5.4.1`, torch-free `topo_brick.api`), `LICENSE`, `DATA_LICENSE.md`, and `THIRD_PARTY_NOTICES.md`. For commercial-safe distribution stripped of `CC-BY-SA-4.0` LDCad Shadow records, `scripts/build_attribution_only_wheel.py` emits a PEP 427 `0attribution_only` wheel (see [local-models-and-clean-wheel.md](local-models-and-clean-wheel.md)). Pushing a `v*` tag triggers `.github/workflows/release.yml` to verify wheelhouse closure, publish all 4 artifacts + `SHA256SUMS.txt` to GitHub Releases, and publish to PyPI via OIDC Trusted Publishing (`environment: pypi`).
- **Runtime Environment Variables:**
  - `AI_LDRAW_MIXER_DATA_DIR` / `MIXER_DATA_DIR` — Root directory for `ldraw/official/`, `jobs/`, `jobs/uploads/`, `models/hub/`, `renders/dat_mesh_cache/`, and `benchmarks/` (`AI_LDRAW_MIXER_DATA_DIR` takes precedence; defaults to `~/data/ai-ldraw-mixer` or `~/.cache/ai-ldraw-mixer`).
  - `LDRAW_DIR` — Path to official LDraw parts directory (`parts/`, `p/`, `LDConfig.ldr`); populated automatically into `<data_dir>/ldraw/official` on first `ai-ldraw-mixer` launch (or `ai-ldraw-mixer bootstrap-ldraw`).
  - `HF_HOME` / `HF_HUB_CACHE` — Optional HuggingFace snapshot cache override checked alongside `<data_dir>/models/hub/`.
  - `MIXER_STUDIO_TOKEN` — Required secret whenever `--allow-lan` / non-loopback `--host` is used (accepted via `Authorization: Bearer <token>` for APIs or exchanged at `POST /api/auth/session`—with per-IP `HTTP 429` failed-login throttling and `Secure` cookies under `https` / `X-Forwarded-Proto: https`—for an `HttpOnly; SameSite=Strict` browser session cookie; Studio withholds all protected `/api/parts/*` and `/api/session/*` calls until authenticated).
  - `MIXER_DISABLE_MLX=1` — Forces deterministic/non-MLX execution on headless, Linux, or Metal-sandboxed hosts.
  - `OMP_NUM_THREADS=1` — Recommended on Apple Silicon / multi-core hosts to avoid BLAS thread contention.

## Health and monitoring

- **HTTP Readiness, Digest & Auth Probes:**
  - `GET http://127.0.0.1:8765/api/health` — Reports server `version` (`"0.8.1"`), `kernel_version` (`"5.4.1"`), `candidate_digest`, `backend_sha256`, `static_ui_index_sha256`, `static_ui_bundle_sha256`, `frontend_built`, `static_source`, `ldraw_library_available`, and `auth_required`.
  - `GET http://127.0.0.1:8765/api/auth/status` — Reports `auth_required` and whether the caller's Bearer header or `mixer_studio_session` cookie is authenticated.
  - `GET http://127.0.0.1:8765/api/parts/status` — Reports `LDRAW_DIR` `.dat` mount status and `16,089`-part catalog readiness.
  - `GET http://127.0.0.1:8765/api/architect/examples` — Returns calibrated built-in LDraw `.mpd`/`.ldr` starter examples.
  - `POST http://127.0.0.1:8765/api/architect/preflight` — Exercises router + `IntentInterpretation` + `EnvelopeSizer` + inventory parser (`p95 < 80 ms`).
- **CLI Model & UAT Evidence Checks:**
  - `.venv/bin/ai-ldraw-mixer models status` — Verifies cached HuggingFace snapshots against pinned revision SHAs and `config.json` SHA-256 digests in `model-provenance-lock.json`.
  - `.venv/bin/python -O UAT/scripts/verify_evidence.py --run-dir UAT/evidence/2026-11-27-v0.8.1-rc3` — Re-verifies candidate `planned_ledger.json`, raw/canonical artifact SHA-256 manifests, and PNG `UATAttemptId` provenance offline (see [UAT/README.md](../../UAT/README.md)).

## Logs

- **Server Logs:** `ai-ldraw-mixer serve` streams Uvicorn structured access and exception logs to `stdout`/`stderr`.
- **Per-Job Audit & Event Logs:** Stored under `<data_dir>/jobs/job-<id>/` (`request_meta.json`, `status.json`, `result.json`, `events.jsonl`, and optional `detached_bundle/`). SSE clients reconnecting with `Last-Event-ID` replay missed frames directly from `events.jsonl`.

## Data safety

- **Self-Contained Design Bundles (`.mixer.zip` & `v3.1` `.bundle.json`):** Exported `<stem>.mixer.zip` archives (and companion `<stem>.mpd`, `<stem>.cert.json`, `<stem>.sidecar.json`, `<stem>.bundle.json` sets) carry full SHA-256 provenance digests, `intent_interpretation`, `target_fidelity`, `inventory_input_snapshot`, and `imported_edit_evidence`, and verify offline via `ai-ldraw-mixer verify <stem>.mpd` or `POST /api/architect/verify-bundle`.
- **Crash-Safe Atomic Persistence & Process-Group Reaping:** Job state files write via `.tmp + os.fsync + os.replace()`. Timed-out or cancelled jobs terminate their entire child process group (`os.killpg` verified to `ESRCH`). Completed jobs evict at finalization when exceeding `max_retained_jobs` (`200`), and `UploadMediaStore` reconciles unexpired `upl_*` files across restarts.

## Failure modes

| Symptom | Root Cause | First Move |
| :--- | :--- | :--- |
| `HTTP 403` Cross-origin blocked or `WS 1008` | Spoofed or non-loopback `Origin` header (`security.py::is_allowed_origin`). | Access via `http://127.0.0.1:8765` / `http://localhost:8765`, or launch with `--allow-lan --auth-token <secret>` and unlock via the Studio token modal. |
| `HTTP 401` Authentication required | `--auth-token` / `MIXER_STUDIO_TOKEN` enabled without valid cookie or Bearer header. | Enter the token in the Studio unlock prompt (`POST /api/auth/session`) or pass `Authorization: Bearer <token>`. |
| `HTTP 413` Payload exceeds byte limit | Upload or chunked HTTP stream exceeded `36 MiB` raw / `25 MiB` decoded limit. | Simplify/decimate large `.stl`/`.glb` meshes before uploading. |
| `STATUS_DISCONNECTED` banner during build | Transient poll or network outage while job continues running on server. | Restore connectivity and click **Retry status check** in the Studio banner (reconnects to the same `jobId`, clears transient failed `.dat` cache epochs, and renders `100%` of pieces). |
| `NO_CERTIFIED_RESULT_WITHIN_BUDGET` | `WALL_CLOCK_TIMEOUT` (`90 s` limit) or `CANDIDATE_BUDGET_EXHAUSTED` on `MEGASTRUCTURE` / constrained kit. | Click the conservative budget-retry action (`MEGASTRUCTURE -> CALIBRATED -> MINI` down the 5-rung acyclic ladder) or **Edit prompt to simplify** at the bottom rung; the prior scene stays intact. |
| `STALE_REVISION_CONFLICT` (`detached_artifact_available`) or `CONFLICT` banner | User edited the active scene mid-job, or an external competing writer updated `SceneRevisionStore`. | Keep the local edit and click **Save generated MPD copy** (`/api/architect/jobs/{id}/detached-bundle`) or use **Save local copy As…** / **Load server version** on the competing-writer banner (same-tab post-open `/sync` and post-restart absent scenes reconcile automatically via SHA-256 provenance). |
| `SINGLE_AUTHORITY_VIOLATION` on server startup | Launched `ai-ldraw-mixer serve` or `uvicorn` with `--workers > 1` or `WEB_CONCURRENCY > 1`. | Run with `--workers 1` (`SceneRevisionStore` CAS and warm physics sessions require single-process authority). |
| `0 of N pieces loaded` / `Loaded K of N` banner | `LDRAW_DIR` missing/unmounted or unknown custom `.dat` subpart (`missingPartIds` / `stalledPartIds` in `Inspect`). | Verify `GET /api/parts/status` and `LDRAW_DIR`, then click **Retry display** or **Save MPD** directly from the viewport controls. |
