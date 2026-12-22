# Security Policy

## Supported Versions

| Version | Supported |
| --- | --- |
| `0.4.x` (`main`) | Yes |
| `< 0.4.0` | No (upgrade to `main`) |

## Reporting a Vulnerability

Please **do not** open a public GitHub issue for suspected security vulnerabilities.

Instead, report vulnerabilities privately using **GitHub Private Vulnerability Reporting** (`Security` tab → `Report a vulnerability`), or contact the repository maintainer directly.

Please include:
- A clear description of the vulnerability and potential impact.
- Exact steps to reproduce (or a minimal proof of concept).
- Affected component/file path (for example `backend/terminal/engine.py`, `backend/browser/engine.py`, `backend/security/policy.py`, or `apps/frontend`).

You can expect an initial acknowledgement within **72 hours** and a remediation plan or status update as soon as the issue is triaged.

## Security Model Summary

AI HARVEST enforces security boundaries **outside** the LLM layer:
- **PolicyEngine (`backend/security/policy.py`):** No cloud, local, or custom/uncensored model can bypass tool permission checks or approval gates for destructive/privileged operations.
- **Hard Privacy Firewall:** `local_only` and `strict_no_external` workspace policies block outbound cloud model requests.
- **Credential Vault (`backend/security/vault.py`):** Provider and integration keys are Fernet-encrypted at rest, never returned raw to the frontend, and scrubbed from structured logs and terminal subprocess environments.
- **Authentication & Rate Limiting:** `argon2id` password hashing, signed JWTs with DB-backed revocation, sliding-window rate limiting on `/api/v1/auth/{login,register}`, and `Cache-Control: no-store` on auth responses.
- **SSRF & Sandbox Protections:** Browser and knowledge fetchers block `file://`, loopback, RFC1918, and link-local metadata endpoints; untrusted web/document content is wrapped in `<untrusted_data>` framing; terminal and project tools enforce workspace directory jails.
- **HTTP Hardening:** `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy`, `Permissions-Policy`, sanitized `X-Request-ID`, and OpenAPI/docs disabled when `AI_HARVEST_ENV=production`.

## Safe Deployment Checklist

Before exposing AI HARVEST beyond `127.0.0.1`:
1. Set `AI_HARVEST_ENV=production` and generate strong unique values for `AI_HARVEST_MASTER_KEY` and `AI_HARVEST_JWT_SECRET`.
2. Terminate TLS behind a reverse proxy (Caddy/Nginx/Traefik) and restrict `FRONTEND_ORIGIN` / `EXTRA_CORS_ORIGINS`.
3. Never commit `.env`, `data/`, `logs/`, or SQLite databases.
4. Use the `full` profile (`PostgreSQL + pgvector`, `Redis`) and run containers/processes as a non-root user.
