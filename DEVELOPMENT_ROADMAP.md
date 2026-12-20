# DEVELOPMENT ROADMAP — AI HARVEST

Development follows controlled, verified phases (0–15). No phase begins before its prerequisite dependencies are satisfied and prior milestone acceptance criteria are met.

---

| Phase | Milestone | Key Deliverables | Primary Dependencies | Status |
| --- | --- | --- | --- | --- |
| **0** | **Inspection, Architecture & Repo Setup** | Environment/hardware/dependency reports, architecture, API/security/testing specs, repo tree, schema blueprint, protocol spec | None | **VERIFIED** |
| **1** | **Project Foundation** | `uv` Python 3.12 env, FastAPI skeleton, SQLite WAL (`lite`) + Alembic migration base (PG-ready), config/env loader, structured logging with secret redaction, `/api/v1/health` & `/health/ready`, `/system/resources`, Next.js dark-first shell connecting to live backend, baseline pytest + ruff | Phase 0 approval | **VERIFIED (lite profile)** |
| **2** | **Intelligence Core & Task Planning** | Intent classifier (`A–H`), execution plan builder, persistent task state machine, checkpoints, cancellation, basic approval queue, WebSocket `/ws/v1/events` live updates, UI workspace wired to real backend tasks | Phase 1 | PLANNED |
| **3** | **Cloud & Local Provider Integrations** | `ModelProvider` contract, encrypted secret vault, OpenAI, Gemini, Anthropic, DeepSeek, Mistral, and Local (`Ollama` w/ `qwen3.5:0.8b`, `llama.cpp`, `vLLM`/OpenAI-compatible) adapters, live connection test, discovery, streaming, usage/latency tracking, RAM guard | Phase 1 | PLANNED |
| **4** | **Intelligent Model Router** | Capability matching, 7 routing modes (`auto`, `manual`, `cost`, `performance`, `privacy`, `local`, `collab`), privacy firewall, circuit breakers, capability-verified fallback, transparent routing explanations | Phases 2, 3 | PLANNED |
| **5** | **Multi-Agent Orchestration** | 13 specialized agent definitions, sequential & parallel DAG execution, structured handoffs, conflict detection, evidence-weighted collaboration, cancellation & failure isolation | Phases 2, 4 | PLANNED |
| **6** | **Browser Engine** | Isolated Playwright/Chromium manager (lazy, 1 context in `lite`, idle TTL), nav/click/type/forms/uploads/downloads/screenshots/extraction, SSRF/`file://` guards, untrusted input framing, UI Browser view | Phases 2, 5 | PLANNED |
| **7** | **Terminal Execution Engine** | Workspace-jailed shell/Python/JS/TS/Git execution, stdout/stderr/exit capture, timeout & process-group kill, background process registry, static command risk classifier, approval gate, UI Terminal view | Phase 2 | PLANNED |
| **8** | **Persistent Memory** | 7 memory types, workspace/project scoping, provenance, hybrid vector + keyword retrieval (SQLite blob / PG `pgvector`), token-budgeted injection, CRUD/purge API & UI | Phases 1, 2 | PLANNED |
| **9** | **Knowledge & Research Engine** | Web search adapter, PDF/document ingestion, source comparison, fact verification, citation tracking, confidence/uncertainty reporting (including business premise research workflow) | Phases 6, 8 | PLANNED |
| **10** | **Software Development Engine** | Repo inspection, project manifests, file change tracking, checkpoints/backups, git integration, build/test/review/security/browser verification pipeline | Phases 5, 6, 7 | PLANNED |
| **11** | **Desktop Control Engine** | Ubuntu GNOME/Wayland capability probe, app launcher, clipboard (`wl-copy`), `xdg-desktop-portal` screen capture / remote desktop where permitted, `ydotool` gated adapter, honest denial handling | Phase 7 | PLANNED |
| **12** | **Custom & Open-Weight Model Engine** | Full registry for GGUF/quantized/fine-tuned/abliterated/custom endpoints (including externally hosted Kaggle-exported endpoints), strict permission decoupling, lazy load/unload verification | Phases 3, 4 | PLANNED |
| **13** | **Business Workspaces & Integrations** | Multi-tenant orgs, teams, invitations, RBAC, usage/cost analytics, billing hooks, real integration adapter framework (GitHub first, then email/calendar/storage as credentials exist) | Phases 1, 8, 10 | PLANNED |
| **14** | **Security, Verification & Recovery** | Full verification suite, failure simulation tests, prompt-injection & cross-tenant penetration tests, crash-recovery certification, audit log export | Phases 1–13 | PLANNED |
| **15** | **Production Deployment & Monitoring** | `full` profile Docker Compose (PostgreSQL+pgvector, Redis, Celery, Nginx), deployment runbooks, metrics/error tracking, backup/restore verification | Phase 14 | PLANNED |

---

## Milestone 1 — Proposed First Implementation Scope & Acceptance Criteria

Once approved, **Milestone 1 (Project Foundation)** will implement **only**:
1. Backend Python `3.12` environment via `uv` (`pyproject.toml`, `uv.lock`).
2. Core config (`pydantic-settings`), structured JSON logger with secret redaction, and `lite`/`full` profile switch.
3. Database foundation: SQLAlchemy async engine + Alembic migrations targeting SQLite WAL (`lite`) with schema compatibility verified against the PostgreSQL+pgvector blueprint.
4. Security baseline: local user bootstrap auth (`argon2id` + JWT), workspace creation, encrypted vault stub using master key, append-only audit log table.
5. API edge: `/api/v1/health`, `/api/v1/health/ready`, `/api/v1/system/resources`, `/api/v1/auth/*`, `/api/v1/workspaces`.
6. Minimal dark-first Next.js frontend shell with real navigation sidebar and live health/resource status fetched from FastAPI (zero fake metrics, unimplemented modules clearly labeled `PLANNED`).
7. Automated tests (`tests/unit`, `tests/integration`) + `ruff` lint passing.

### Milestone 1 Acceptance Criteria
- [x] `uv run pytest` passes with `0` failures and real output recorded (9/9 passed).
- [x] `uvicorn` starts cleanly, `GET /api/v1/health` and `GET /api/v1/health/ready` return HTTP `200` with real DB & RAM checks.
- [x] Auth flow (register → login → `/me` → unauthenticated rejection `401` → logout revocation `401`) verified end-to-end.
- [x] `GET /api/v1/system/resources` reports real host RAM/CPU/disk matching OS tools.
- [x] Next.js app builds (`npm run build` exit `0`) and renders real backend health status.
- [x] No secrets committed; `.gitignore` and `.env.example` intact; `FEATURE_STATUS.md` and `CHANGELOG.md` updated.
- [x] Git commit created for stable Milestone 1 baseline.
