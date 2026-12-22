# FEATURE STATUS REGISTRY — AI HARVEST

**Allowed States:** `PLANNED` | `IN_PROGRESS` | `IMPLEMENTED` | `TESTED` | `VERIFIED` | `BLOCKED`  
**Policy:** Live verification requires real executed evidence. Features lacking external keys, installed daemons, or OS permissions are **never** falsely labeled `VERIFIED`.

---

| ID | Feature / Engine | Status | Evidence / Honest Limits |
| --- | --- | --- | --- |
| P0-01 | Environment, hardware & dependency inspection | `VERIFIED` | Direct read-only checks (`HARDWARE_ASSESSMENT.md`, `DEPENDENCY_REPORT.md`) |
| P0-02 | Modular repository structure | `VERIFIED` | Matches Part 20 layout |
| P0-03 | Architecture & engine communication protocols | `VERIFIED` | `ARCHITECTURE.md`, `SYSTEM_DESIGN.md`, `ENGINE_PROTOCOLS.md` |
| P0-04 | Dual-profile DB schema & Alembic migrations (`0001`, `0002`) | `VERIFIED` (SQLite) | `data/ai_harvest.db` migrated (`312K`); `PostgreSQL 18.7` service active on `:5432` + `asyncpg`/`pgvector` installed (`lite` default; `full` DB role not yet configured) |
| P1-01 | Backend foundation (`uv` Python 3.12, FastAPI, config, redacting JSON logger) | `VERIFIED` | `ruff` clean; `pytest` 30/30 passed; production secret check verified |
| P1-03 | Auth (`argon2id` + JWT + DB revocation), Fernet Vault, append-only Audit Log | `VERIFIED` | Live HTTP + integration verified; `nvapi-` key never returned or committed |
| P1-04 | Live health, readiness & host resource telemetry + RAM guards | `VERIFIED` | Live `/health`, `/health/ready`, `/system/resources` verified |
| P1-05 | Dark-first Next.js 15 shell (all 13 navigation views) | `VERIFIED` | `tsc --noEmit` & `next build` exit `0` (0 warnings); all 13 views wired to live APIs; live HTTP `200` verified |
| P2-01 | Intelligence Engine (A–H classifier, complexity, planning) | `VERIFIED` | Unit + integration verified (distinguishes Q&A vs tools/dev/research/terminal) |
| P2-02 | Task Management Engine (state machine, checkpoints, idempotency, cancel, restart recovery) | `VERIFIED` | Tested & verified including simulated `RUNNING -> INTERRUPTED` restart recovery |
| P2-03 | Event Bus + authenticated WebSocket `/ws/v1/events` with replay | `TESTED` | Implemented with DB-backed replay; unit/integration HTTP paths verified |
| P3-01 | Normalized `ModelProvider` interface & encrypted provider CRUD API | `VERIFIED` | Full live Vault -> test -> discover -> routed chat verified |
| P3-02 | NVIDIA NIM / OpenAI-compatible HTTP adapter | `VERIFIED` | Live connected (33 models) + real inference (`nvidia/nemotron-3.5-lightning-30b-a3b`, 1,321 ms) |
| P3-03 | OpenAI, DeepSeek, Mistral adapters (via `OpenAICompatibleProvider`) | `IMPLEMENTED` | Code complete; awaiting respective API keys for live test |
| P3-04 | Google Gemini native adapter | `IMPLEMENTED` | Code complete; awaiting `GEMINI_API_KEY` for live test |
| P3-05 | Anthropic Claude native adapter | `IMPLEMENTED` | Code complete; awaiting `ANTHROPIC_API_KEY` for live test |
| P3-06 | Local Ollama adapter (`qwen3.5:0.8b` cached, RAM-guarded, unload hook) | `TESTED` | Live `/api/tags` verified `qwen3.5:0.8b` (`1.32 GB`); daemon stopped cleanly afterward to preserve RAM |
| P3-07 | llama.cpp / vLLM / Custom OpenAI-compatible & Kaggle-exported endpoints | `IMPLEMENTED` | Code complete; no local vLLM/llama-server installed (remote GPU host required) |
| P4-01 | Intelligent Model Router (7 modes, privacy firewall, circuit breakers, fallback) | `VERIFIED` | Unit tests verify privacy hard-block, vision mismatch reject, RAM guard, fallback, circuit breaker |
| P5-01 | Multi-Agent Orchestration Engine (13 agents, bounded DAG, failure isolation) | `VERIFIED` | All 13 agents registered; live API DAG execution tested and completed |
| P6-01 | Browser Engine (Playwright + cached Chromium, RAM guard, SSRF guard, screenshots) | `VERIFIED` | `playwright 1.66.1` installed; live headless Chromium reused `chromium-1260`, loaded `https://example.com/` (HTTP `200`, title `Example Domain`, saved PNG screenshot) |
| P7-01 | Sandboxed Ubuntu Terminal Execution Engine | `VERIFIED` | Real subprocess exec, exit-zero verifier, workspace jail (`..` blocked), critical command approval gate, timeout SIGTERM/SIGKILL verified |
| P8-01 | Persistent Memory Engine (7 types, workspace-scoped, hybrid retrieval) | `VERIFIED` | Cross-workspace isolation & lexical/importance/token-budget search verified |
| P9-01 | Knowledge & Research Engine (SSRF guard, HTML extraction, citations, untrusted wrapping) | `VERIFIED` | Blocks `file://`, loopback, RFC1918, metadata IPs; script tags stripped; citations verified |
| P10-01 | Software Development Engine (repo inspect, manifests, backup checkpoints) | `VERIFIED` | Path jail, backup creation on overwrite, SHA-256 hash verified |
| P11-01 | Desktop Control Engine (GNOME/Wayland capability probe, `wl-copy`, `wl-paste`) | `TESTED` | Real probe verified `wl_copy=True`, `wl_paste=True`, `ydotool=True`, `gdbus=True`; GNOME blocks `wlr-screencopy` (`xdg-desktop-portal` consent needed for screenshots) |
| P12-01 | Custom / Open-Weight Model Registry (permission-decoupled) | `VERIFIED` | Custom endpoints registered via Vault/API; `PolicyEngine` never escalates permissions for custom/uncensored models |
| P13-01 | Business Workspaces (orgs, members, invites, RBAC) & SQL Analytics | `VERIFIED` | Live SQL analytics (`llm_calls_total`, tokens, latency, audit count) & hashed invites verified |
| P13-02 | Integration Engine (real GitHub probe + vault creds; honest `not_configured`) | `VERIFIED` (honest unconfigured) | Never fakes connected status; live GitHub probe awaiting user token |
| P14-01 | Independent Verification Engine & Security Policy Engine | `VERIFIED` | File/hash, exit-code, HTTP, citation, DB probes + non-overridable approval gates verified |
| P15-01 | Standalone launcher (`scripts/dev.sh`), Deployment Guide, Docker & host services | `TESTED` | `Docker 29.1.3`, `Compose 2.40.3`, `PostgreSQL 18.7`, `Redis 8.0.5` installed & active; non-root `docker` group & PG app database role remain optional setup |
