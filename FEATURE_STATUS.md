# FEATURE STATUS REGISTRY — AI HARVEST

**Allowed States:** `PLANNED` | `IN_PROGRESS` | `IMPLEMENTED` | `TESTED` | `VERIFIED` | `BLOCKED`  
**Policy:** Every feature requires requirement definition, backend/frontend integration, validation, error handling, automated tests, docs, and verification evidence before advancing to `VERIFIED`.

---

## Phase 0 — Foundation & Assessment

| ID | Feature | Status | Evidence / Notes |
| --- | --- | --- | --- |
| P0-01 | Environment, hardware & dependency inspection | `VERIFIED` | Direct read-only shell checks on 2026-12-21; documented in `HARDWARE_ASSESSMENT.md` & `DEPENDENCY_REPORT.md` |
| P0-02 | Repository directory skeleton | `VERIFIED` | Created under `/home/rax07/.gemini/antigravity/scratch/ai-harvest` |
| P0-03 | System architecture & engine protocol design | `VERIFIED` | Approved by user; `ARCHITECTURE.md`, `SYSTEM_DESIGN.md`, `ENGINE_PROTOCOLS.md` |
| P0-04 | Database schema blueprint | `VERIFIED` | Blueprint in `database/schemas/001_initial_schema.sql`; M1 tables migrated via Alembic |
| P0-05 | Engineering docs suite | `VERIFIED` | All 10 required Phase 0 docs created and approved |

## Core Engines & Capabilities (Phases 1–15)

| ID | Phase | Engine / Feature | Status | Blocking / Prerequisite Notes |
| --- | --- | --- | --- | --- |
| P1-01 | 1 | Backend foundation (`uv` Python 3.12, FastAPI, config, logging) | `VERIFIED` | `uv run ruff check` clean; `uv run pytest -v` 9/9 passed; live `uvicorn` smoke passed |
| P1-02 | 1 | Dual-profile DB layer (SQLite WAL `lite` / PostgreSQL+pgvector `full`) | `TESTED` | SQLite WAL verified via Alembic `upgrade -> downgrade -> upgrade` + API tests. PostgreSQL live test pending PG install (`full` profile) |
| P1-03 | 1 | Auth (`argon2id` + JWT + revocation), workspace bootstrap, vault, audit log | `VERIFIED` | Unit + integration + live HTTP verified (401 unauth, register, login, logout revocation, cross-workspace 404, audit rows) |
| P1-04 | 1 | Health, readiness & live host resource telemetry API | `VERIFIED` | Live `/health`, `/health/ready`, `/system/resources` verified matching host specs |
| P1-05 | 1 | Next.js dark-first shell wired to live backend health API | `VERIFIED` | `tsc --noEmit` + `next build` exit `0`; live `next start` HTTP `200`; unbuilt modules clearly marked `PLANNED` |
| P2-01 | 2 | Intelligence Engine (A–H classifier, planner, synthesis) | `PLANNED` | Depends on P1 |
| P2-02 | 2 | Task Management Engine (state machine, checkpoints, recovery, cancel) | `PLANNED` | Depends on P1 |
| P2-03 | 2 | WebSocket `/ws/v1/events` live stream + replay | `PLANNED` | Depends on P1 |
| P3-01 | 3 | Normalized `ModelProvider` contract & registry | `PLANNED` | Depends on P1 |
| P3-02 | 3 | OpenAI adapter | `PLANNED` | Live test requires `OPENAI_API_KEY` |
| P3-03 | 3 | Google Gemini adapter | `PLANNED` | Live test requires `GEMINI_API_KEY` |
| P3-04 | 3 | Anthropic Claude adapter | `PLANNED` | Live test requires `ANTHROPIC_API_KEY` |
| P3-05 | 3 | DeepSeek adapter | `PLANNED` | Live test requires `DEEPSEEK_API_KEY` |
| P3-06 | 3 | Mistral adapter | `PLANNED` | Live test requires `MISTRAL_API_KEY` |
| P3-07 | 3 | Local Ollama adapter (`qwen3.5:0.8b` cached locally, RAM-guarded) | `PLANNED` | Ollama binary installed; daemon stopped |
| P3-08 | 3 | llama.cpp / vLLM / Custom OpenAI-compatible HTTP adapter | `PLANNED` | No local llama.cpp/vLLM installed; remote GPU needed for vLLM |
| P4-01 | 4 | Intelligent Model Router (7 modes, privacy firewall, fallback, explanations) | `PLANNED` | Depends on P2, P3 |
| P5-01 | 5 | Multi-Agent Orchestration Engine (13 agents, DAG, parallel/seq, conflicts) | `PLANNED` | Depends on P2, P4 |
| P6-01 | 6 | Browser Engine (Playwright Chromium, isolation, SSRF guard, idle TTL) | `PLANNED` | Depends on P2; reusable `~/.cache/ms-playwright` present |
| P7-01 | 7 | Terminal Execution Engine (workspace jail, risk classifier, approvals, processes) | `PLANNED` | Depends on P2 |
| P8-01 | 8 | Memory Engine (7 types, workspace isolation, hybrid vector/keyword search) | `PLANNED` | Depends on P1, P2 |
| P9-01 | 9 | Knowledge & Research Engine (web search, PDF/docs, citations, confidence) | `PLANNED` | Depends on P6, P8 |
| P10-01 | 10 | Software Development Engine (manifest, git, build/test/review/security loop) | `PLANNED` | Depends on P5, P6, P7 |
| P11-01 | 11 | Desktop Control Engine (Wayland/GNOME portal, `wl-copy`, gated `ydotool`) | `PLANNED` | `grim` incompatible with GNOME; requires portal consent |
| P12-01 | 12 | Custom & Open-Weight Model Engine (GGUF, fine-tuned, hosted Kaggle endpoints) | `PLANNED` | Depends on P3, P4 |
| P13-01 | 13 | Business Workspace Engine (orgs, teams, RBAC, usage/cost analytics, billing hooks) | `PLANNED` | Depends on P1, P8, P10 |
| P13-02 | 13 | Tool & Integration Engine (real GitHub/email/calendar/storage adapters) | `PLANNED` | Credentials required per connector |
| P14-01 | 14 | Independent Verification Engine & failure/security certification | `PLANNED` | Depends on P1–P13 |
| P15-01 | 15 | Production Docker Compose (`full` profile), Nginx, monitoring, runbooks | `PLANNED` | Docker not installed on current host |
