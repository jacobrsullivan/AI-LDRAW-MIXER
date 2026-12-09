# Security Policy (`AI-LDRAW-MIXER`)

## Supported Versions

| Version | Supported |
| :--- | :--- |
| `0.8.x` | Yes |
| `< 0.8.0` | No |

## Deployment Threat Model & Intended Scope

`AI-LDRAW-MIXER` (`ai-ldraw-mixer serve`) is designed as a **single-user / trusted-LAN local workstation studio**, not a multi-tenant public internet service:

- **Default Loopback Binding (`127.0.0.1:8765`):** Enforces exact parsed-hostname `Origin` checks (`127.0.0.1`, `localhost`, `::1`) on both HTTP and WebSocket handshakes (`src/mixer_studio_server/security.py`) to block cross-site request forgery and DNS-rebinding lookalike domains (`localhost.evil.example`).
- **Authenticated LAN Mode (`--allow-lan --auth-token <token>` / `MIXER_STUDIO_TOKEN`):** Refuses to bind non-loopback interfaces unless both `--allow-lan` and a secret token are supplied. Browser sessions exchange the token at `POST /api/auth/session` (protected by per-IP failed-login rate limiting) for an HMAC-SHA256 signed `HttpOnly; SameSite=Strict` cookie (`Secure` over HTTPS / `X-Forwarded-Proto: https`). Use a high-entropy token (`>= 32` random hex characters) and TLS termination (e.g., Caddy, nginx, or Tailscale Serve) whenever exposing the Studio outside `127.0.0.1`.
- **Untrusted Input Guards:**
  - Direct filesystem paths (`image_path`, `mesh_path`) are rejected over HTTP (`HTTP 422`); uploads use opaque server-managed `upload_id` tokens capped at `25 MiB` decoded (`36 MiB` streamed ASGI body limit).
  - `.mixer.zip` and `bootstrap-ldraw` archives stream-count actual decompressed bytes, cap member counts, reject symlinks and `..` path traversal, and re-verify every SHA-256 digest and static-equilibrium certificate fail-closed on the server.
  - BrickLink XML parsing uses `defusedxml`.
  - Model loading under `STRICT_PERMISSIVE_DEFAULT` verifies pinned Hugging Face commit SHAs and `config.json` SHA-256 digests from [`model-provenance-lock.json`](model-provenance-lock.json).

## Reporting a Vulnerability

Please **do not** open a public GitHub issue for security vulnerabilities.

Instead, report suspected vulnerabilities privately via **[GitHub Private Vulnerability Reporting](https://github.com/jacobrsullivan/AI-LDRAW-MIXER/security/advisories/new)** on this repository. Include:

1. Affected version / commit SHA and deployment flags (`loopback` vs `--allow-lan`).
2. Minimal reproduction steps or proof-of-concept payload.
3. Expected vs. observed security boundary behavior.

We aim to acknowledge reports within **72 hours** and coordinate disclosure once a fix and regression test are published.
