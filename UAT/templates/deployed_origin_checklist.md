# Deployed Hosted-Origin Qualification Checklist (`deployed.disposable-hosted-smoke`)

Use this checklist for the `deployed` execution profile against an identified disposable hosted Studio session. Run destructive-to-session fault controls ONLY on a disposable instance owned by the test. Keep bearer/session tokens out of URLs, logs, screenshots, and notes (`UAT_STUDIO_TOKEN` via secret manager only).

## Deployment & Build Reconciliation

Query `<DEPLOYED_ORIGIN>/api/health` and `<DEPLOYED_ORIGIN>/api/parts/status` before testing:

- **Attempt ID**:
- **Deployment Operator Code**:
- **UTC Date & Time**:
- **Hosted Origin URL (scheme + host, no credentials)**:
- **Disposable Session / Instance Identifier**:
- **Expected Candidate Digest**:
- **Observed `/api/health` `version`**:
- **Observed `/api/health` `kernel_version`**:
- **Observed `/api/health` `candidate_digest`**:
- **Observed `/api/health` `static_ui_index_sha256`**:
- **Observed `/api/health` `static_ui_bundle_sha256`**:
- **Identity Reconciled (`PASS` / `UNVERIFIED` -> `BLOCKED`)**:
- **Observed `/api/parts/status` (`ldraw_library_available`)**:
- **Active Providers in Inspect (`badge-active-providers`)**:
- **Client OS, Browser Build, Viewport, and Input Device (pointer / touch / AT)**:

## Hosted Journey Checks

1. **Authentication Boundary (`--auth-token` / session cookie)**:
   - Network DevTools shows `0` `/api/parts/*` or `/api/session/*` requests prior to `POST /api/auth/session` `200 OK`:
   - `HttpOnly; SameSite=Strict; Secure` cookie issued on HTTPS origin:
   - Starter `5/5` renders immediately after unlock without page reload:
2. **Open Pinned 87-Piece Model & Inspect Clocks**:
   - `Loaded 87 of 87` drawable count, `first_drawable_ms`, `complete_frame_ms`, `0` failed instances:
3. **Hosted Build, Verified Bundle Download & Fresh-Session Reopen**:
   - Submitted prompt & active settings:
   - Admitted `job_id` & terminal status:
   - Downloaded `.mixer.zip` SHA-256 & standalone `ai-ldraw-mixer verify` status:
   - Fresh browser context reopen shows `Verified` and matching brick arrangement:

## Close Attempt

```sh
.venv/bin/python UAT/scripts/record.py finish "$attempt" PASS --reviewer <ID> \
  --note "Deployed origin health digest reconciled; auth, build, download, and fresh reopen verified." \
  --role worksheet="$attempt/worksheet.md" \
  --role screenshot=/path/to/hosted_reopened.png \
  --role saved_bundle_zip=/path/to/downloaded.mixer.zip
```
