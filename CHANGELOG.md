# CHANGELOG

All notable changes to AI HARVEST are documented in this file.

## [0.1.0-milestone1] - 2026-12-21

### Added
- Python `3.12.16` `uv` backend environment (`pyproject.toml`, `uv.lock`) with FastAPI, SQLAlchemy async, Alembic, `aiosqlite`, `argon2-cffi`, `pyjwt`, `cryptography`, `psutil`, `pytest`, and `ruff`.
- Centralized `pydantic-settings` config (`backend/config.py`) supporting `lite`/`full` profiles and failing hard in production if secrets are missing.
- Structured JSON logger with automated secret/token redaction (`backend/monitoring/logging.py`) and real host CPU/RAM/swap/disk/GPU telemetry & RAM guardrails (`backend/monitoring/resources.py`).
- Dual-profile async DB manager (`backend/db.py`), portable ORM models (`backend/models.py`), and Alembic baseline migration (`database/migrations/versions/0001_initial_foundation.py`).
- Security baseline: `argon2id` password hashing, JWT issuance/verification with DB-backed revocation (`backend/security/auth.py`), Fernet `SecretVault` (`backend/security/vault.py`), and append-only redacted audit logger (`backend/security/audit.py`).
- Versioned `/api/v1` FastAPI app (`backend/api/`): `/health`, `/health/ready`, `/system/resources`, `/auth/{register,login,logout,me}`, `/workspaces`, `/workspaces/{id}/policy`, `/workspaces/{id}/audit-logs`.
- Dark-first Next.js 15 + TypeScript + Tailwind CSS shell (`apps/frontend`) with 13-item navigation, real live telemetry dashboard, auth/workspace/policy/audit views, and honest `PLANNED` markers on unbuilt engines.
- Unit, integration, and security test suites (`tests/unit/test_foundation_unit.py`, `tests/integration/test_api_foundation.py`).

### Verified
- `uv run ruff check backend tests database/migrations` — passed with 0 errors.
- Alembic `upgrade head -> downgrade base -> upgrade head` on SQLite — passed.
- `uv run pytest -v` — 9 passed, 0 failed.
- Live `uvicorn` HTTP smoke test (`/health`, `/health/ready`, `/system/resources`, unauth `401`, register → `/me` → logout → revoked `401`) — passed.
- `apps/frontend`: `npm run typecheck` and `npm run build` exited `0`; live `next start` returned HTTP `200`.

### Notes
- PostgreSQL (`full` profile) remains untested live until PostgreSQL is installed; `P1-02` is therefore marked `TESTED` (SQLite verified, PG pending).
- Cloud/local model provider integrations begin in Milestone 3.

## [0.1.0-phase0] - 2026-12-21

### Added
- Completed read-only Ubuntu hardware, software, tool, desktop, and network inspection (`HARDWARE_ASSESSMENT.md`, `DEPENDENCY_REPORT.md`).
- Designed modular 17-engine architecture with dual runtime profiles (`lite` and `full`) and non-negotiable model independence (`ARCHITECTURE.md`, `SYSTEM_DESIGN.md`).
- Created full engineering specification suite: `README.md`, `API_SPECIFICATION.md`, `SECURITY_DESIGN.md`, `TESTING_STRATEGY.md`, `DEVELOPMENT_ROADMAP.md`, `DEVELOPMENT_RULES.md`, `FEATURE_STATUS.md`.
- Created internal engine communication protocol specification (`docs/architecture/ENGINE_PROTOCOLS.md`).
- Created initial PostgreSQL + pgvector relational schema blueprint (`database/schemas/001_initial_schema.sql`).
- Created repository directory layout matching Part 20 specification, plus `.env.example`, `.gitignore`, and `docker-compose.yml` (`full`-profile template).

### Notes
- Zero application runtime code implemented yet (strictly following Phase 0 stop-for-approval protocol).
- No system packages installed or modified; no existing files in `scratch/` altered.
