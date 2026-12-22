# CHANGELOG

All notable changes to AI HARVEST are documented in this file.

## [0.4.0-browser-workspace-github] - 2026-12-22

### Added
- **Upgraded AI Workspace (`apps/frontend/src/components/WorkspacePanel.tsx`)**: conversation sidebar (list, switch, New Chat, `DELETE /api/v1/conversations/{id}`), safe code-block renderer with Copy buttons (zero `dangerouslySetInnerHTML`), quick prompt chips, model selector, multi-model collaboration (`Parallel + Synthesis` / `Sequential Review`), Tools toggle, `Enter` to send / `Shift+Enter` newline, optimistic send + elapsed timer, inline privacy warning & error banner, and rich terminal/browser tool cards with inline screenshots & tab jumps.
- **Upgraded Integrated Browser (`apps/frontend/src/components/BrowserPanel.tsx`, `backend/browser/engine.py`, `backend/api/routes_part32.py`)**: sleek Chromium chrome toolbar (Back, Reload, Address Bar, Scroll ↑/↓, Screenshot, Download PNG, Open External, Close Session), quick bookmarks, smart URL scheme normalization (`example.com` → `https://example.com`), live spinner overlay, `press_enter` action, and 4 inspector tabs (`Interactive Elements`, `Extracted Text`, `Console & Errors`, `Desktop & Diagnostics`).
- **Open-Source Release Docs**: `LICENSE` (MIT © 2026 `raxcodder07`), `CONTRIBUTING.md`, showcase `README.md` with Mermaid architecture diagram, honest limitations, and real captured screenshots under `docs/images/`.

### Verified
- `uv run ruff check backend tests` — 0 errors; `uv run pytest -q` — **30 passed, 0 failed**.
- `apps/frontend`: `npm run typecheck` and `npm run build` exited `0` (0 warnings).
- Live services & real Playwright screenshots captured from isolated demo database (zero mockups, zero personal data exposed).

## [0.3.0-part32-unified-env] - 2026-12-21

### Added
- **Shared Tool Registry (`backend/tools/registry.py`)**: 10 standardized tools (`terminal.exec`, `fs.list`, `fs.read`, `fs.write`, `git.status`, `git.diff`, `browser.navigate`, `knowledge.fetch`, `memory.search`, `memory.store`) exposed at `GET /api/v1/tools`.
- **Expanded Agent Runtime (`backend/tools/agent_tools.py`, `agent_loop.py`)**: all 10 tools wired into the policy-gated ReAct loop across AI Workspace & Task DAG execution.
- **Persistent Live Visual Browser (`backend/browser/engine.py`, `routes_part32.py`)**: `POST /api/v1/browser/session/{open,action,close}` returning real PNG base64 viewports, DOM elements, navigation/click/fill/scroll/reload/back, capped at 1 context for 6.2 GiB RAM safety.
- **Multi-Model Collaboration (`POST /api/v1/collab/compare`)**: parallel compare & sequential independent review across multiple configured models.
- **External CLI Agent Detection (`GET /api/v1/cli-agents`)**: read-only detection of `claude` (Claude Code 2.1.353), `opencode` (v2.4.4), `codex`, `gemini`, `aider`.
- **File Diff Viewer (`GET /api/v1/projects/{id}/diff`)**: real unified diff comparing latest backup vs current file.
- **Unified Workbench UI**: AI Workspace model selector + multi-model compare mode; Browser live PNG viewport + clickable DOM elements; Models **Delete** provider button; Agents CLI backends & shared tool catalog; Projects **Diff** viewer; `/icon.svg` favicon.
- **Design Doc:** `docs/architecture/PART32_DESIGN.md`.

### Verified
- `uv run ruff check` — 0 errors; `uv run pytest -q` — **29 passed, 0 failed**.
- Live Part 32 checks: `10` shared tools, `claude`/`opencode` detected, visual Chromium open/reload/close with real PNG data URL, and live 2-model parallel collaboration (`nemotron-3.5-lightning-30b-a3b` `1,443ms` + `qwen4-35b-a3b` `1,556ms`).
- `apps/frontend`: `npm run typecheck` and `npm run build` exited `0` (includes `/icon.svg`).

## [0.2.3-system-services-verified] - 2026-12-21

### Verified
- Host system services installed and verified live by AI HARVEST telemetry & `DesktopEngine`:
  - `Docker 29.1.3` + `Docker Compose 2.40.3+ds1-0ubuntu1` (active & enabled; non-sudo access requires `docker` group).
  - `PostgreSQL 18.7` (active & enabled; `/var/run/postgresql:5432 - accepting connections`).
  - `Redis 8.0.5` (active & enabled; `redis-cli ping` → `PONG`).
  - `wl-clipboard 2.2.1` (`wl-copy=True`, `wl-paste=True`).
- Host RAM after enabling all three daemons: `2.0 GiB` available / `6.2 GiB` total (`152 GiB` free disk).
- Updated `DEPENDENCY_REPORT.md` and `FEATURE_STATUS.md`.

## [0.2.2-complete-wiring] - 2026-12-21

### Added
- `POST /api/v1/providers/import-env` to import configured `.env` provider keys into the encrypted Vault without ever exposing raw values.
- `POST /api/v1/knowledge/ingest-pdf` using `pypdf` (validates `%PDF-` header, extracts up to 50 pages, hashes content).
- `GET /api/v1/projects/{project_id}/files` (workspace-jailed read with SHA-256).
- Wired full interactive controls across the Next.js UI: **Import from .env**, **Routing Decision Preview**, local model **Unload**, **Agents** enable/disable toggle, live **Browser Navigate & Screenshot**, **Wayland Clipboard**, **Project Inspect / Load / Save w/ Backup**, **PDF Upload**, and live authenticated **WebSocket `/ws/v1/events`** badge.
- Added `tests/integration/test_complete_wiring.py`.

### Verified
- `uv run ruff check` — 0 errors; `uv run pytest -v` — **24 passed, 0 failed**.
- `apps/frontend`: `npm run typecheck` and `npm run build` exited `0` (0 warnings).

## [0.2.1-install-completion] - 2026-12-21

### Added
- Installed Python extras into `.venv` via `uv sync --extra dev --extra postgres --extra browser --extra documents`: `asyncpg 0.32.0`, `pgvector 0.5.1`, `playwright 1.66.1`, `pypdf 6.21.4` (zero PyTorch/heavy ML libs).
- Upgraded `backend/browser/engine.py` with live isolated Playwright/Chromium navigation, extraction, and optional PNG screenshots reusing cached `~/.cache/ms-playwright/chromium-1260` binary, guarded by RAM threshold and SSRF validation.
- Added `POST /api/v1/browser/navigate` route in `backend/api/routes_platform.py`.
- Initialized local SQLite WAL database `data/ai_harvest.db` via `alembic upgrade head`.

### Verified
- Live headless Chromium navigation to `https://example.com/` (HTTP `200`, title `Example Domain`, real PNG screenshot written & cleaned up).
- Live Ollama `/api/tags` probe confirmed `qwen3.5:0.8b` (`1,322,069,277` bytes) discoverable (daemon stopped cleanly afterward).
- `uv run ruff check` — 0 errors; `uv run pytest -q` — **23 passed, 0 failed**.

## [0.2.0-milestones-2-to-9] - 2026-12-21

### Added
- **M2 — Intelligence & Task Core:** A–H classifier & planner (`backend/core/intelligence/classifier.py`), persistent task state machine with checkpoints/idempotency/cancellation/restart recovery (`backend/core/task_manager/state_machine.py`), PolicyEngine with non-overridable approval gates (`backend/security/policy.py`), independent Verification Engine (`backend/core/verification/verifier.py`), persistent EventBus + authenticated WebSocket `/ws/v1/events` with replay (`backend/core/events.py`, `backend/api/routes_ws.py`), Alembic migration `0002_core_platform_tables.py`.
- **M3 & M4 — Multi-Model Engine & Intelligent Router:** Normalized `ModelProvider` contract, `OpenAICompatibleProvider` (OpenAI, NVIDIA NIM, DeepSeek, Mistral, llama.cpp, vLLM, custom HTTP), native `GeminiProvider`, `AnthropicProvider`, RAM-guarded `OllamaProvider` with unload hook, encrypted provider Vault CRUD + test/discover/preview/chat routes (`backend/api/routes_providers.py`), `ModelRouter` with 7 modes, hard privacy firewall, circuit breakers, exponential backoff, and capability-verified fallback.
- **M5 & M6 — 13-Agent DAG & Terminal Engine:** Full registry of all 13 specialized agents (`backend/agents/registry.py`), bounded-concurrency DAG `Orchestrator` with failure isolation (`backend/core/orchestration/orchestrator.py`), workspace-jailed Ubuntu `TerminalEngine` with static risk classifier, env-secret scrubbing, timeout process-group kill, and single-use approval overrides (`backend/terminal/engine.py`).
- **M7 & M8 — Memory, Knowledge, Browser, Desktop & Dev Engines:** 7-type workspace-scoped Memory Engine with hybrid lexical/vector retrieval, SSRF-protected Knowledge fetcher & untrusted-data framing, Playwright/Chromium readiness probe, GNOME/Wayland Desktop capability probe (`wl-copy` + honest portal constraint reporting), and checkpointed Software Development file/manifest engine.
- **M9 — Business, Integrations, Analytics, UI & Ops:** Workspace members/invites, honest integration registry with live GitHub probe hook, real SQL-aggregated analytics (`/api/v1/analytics/summary`), upgraded Next.js UI across all 13 navigation views (`EnginePanels.tsx`), standalone `scripts/dev.sh`, and `docs/operations/DEPLOYMENT.md`.
- Updated secret redactor to redact `nvapi-` keys alongside `sk-`, `AIza`, `gh*`, `ant-`, and Bearer tokens.

### Verified
- `uv run ruff check backend tests database/migrations` — passed (0 errors).
- `uv run pytest -q` — **23 passed, 0 failed**.
- Live Alembic `0001 -> 0002 -> 0001 -> 0002` migration roundtrip — passed.
- **Live E2E NVIDIA NIM verification** (key stored solely in gitignored `chmod 600 .env`, never committed or logged): Vault encryption (`nva...nZMI` hint only) -> live `/test` (**33 models discovered**) -> live `/discover` -> real routed chat turn (`nvidia/nemotron-3.5-lightning-30b-a3b`, `1,321 ms`, `50 in / 64 out`) -> live SQL Analytics (`llm_calls_total=1`).

## [0.1.0-milestone1] - 2026-12-21
- Project foundation, dual-profile DB, auth (`argon2id` + JWT + revocation), Fernet Vault, telemetry, and initial Next.js shell (`9/9` tests passed).

## [0.1.0-phase0] - 2026-12-21
- Environment/hardware inspection, 17-engine architecture, specs, schema blueprint, and repo structure.
