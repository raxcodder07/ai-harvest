<div align="center">

<img src="apps/desktop/ai-harvest.svg" width="96" height="96" alt="AI HARVEST Logo" />

# AI HARVEST

**One Platform. Multiple Intelligences. Unified Execution.**

A modular, multi-model autonomous AI operating environment uniting cloud LLMs, local open-weight models, 13 specialized agents, a live visual Playwright browser, an interactive Ubuntu PTY terminal, persistent memory, research, software development, and multi-tenant workspace security.

[![License: MIT](https://img.shields.io/badge/License-MIT-34d399.svg)](LICENSE)
[![Python 3.12+](https://img.shields.io/badge/Python-3.12%2B-38bdf8.svg)](https://www.python.org/)
[![Next.js 15](https://img.shields.io/badge/Next.js-15-000000.svg)](https://nextjs.org/)
[![FastAPI](https://img.shields.io/badge/FastAPI-async-009688.svg)](https://fastapi.tiangolo.com/)
[![Tests](https://img.shields.io/badge/pytest-33%20passed-34d399.svg)](TESTING_STRATEGY.md)

</div>

---

## Screenshots

> All screenshots below are captured directly from the running AI HARVEST application (zero mockups).

### Dashboard — Live Telemetry, Readiness Probes & Host Capabilities
![AI HARVEST Home Dashboard](docs/images/01-home-dashboard.png)

### Unified AI Workspace — Multi-Model Chat, Tools & Synthesis
![AI HARVEST Unified AI Workspace](docs/images/02-ai-workspace.png)

### Integrated Visual Browser — Live Chromium Viewport, Inspector & Console
![AI HARVEST Integrated Browser](docs/images/03-integrated-browser.png)

### Agents & Shared Tool Registry — 13 Roles, Independent Sessions & CLI Backends
![AI HARVEST Agents & Tools](docs/images/04-agents-and-tools.png)

---

## Core Capabilities

| Capability | Highlights |
| --- | --- |
| **Multi-Model Engine** | Normalized adapters for **OpenAI**, **NVIDIA NIM**, **Google Gemini**, **Anthropic Claude**, **DeepSeek**, **Mistral**, **Ollama**, **llama.cpp**, **vLLM**, and custom OpenAI-compatible HTTP endpoints |
| **Intelligent Model Router** | 7 modes (`auto`, `manual`, `cost_optimised`, `performance_optimised`, `privacy_first`, `local_first`, `multi_model_collaboration`), hard privacy firewall, circuit breakers, 404 cooldowns, and capability-verified fallback |
| **Multi-Model Collaboration** | Parallel execution, sequential independent review (`primary → reviewer`), and automatic **Unified Synthesis** combining outputs across multiple models |
| **13 Specialized Agents** | `master_orchestrator`, `planner`, `research`, `developer`, `code_review`, `testing`, `security`, `browser`, `terminal`, `business`, `document`, `knowledge`, `verification` + independent side-by-side persistent agent sessions |
| **Shared 10-Tool Runtime** | `terminal.exec`, `fs.list`, `fs.read`, `fs.write` (auto-backup), `git.status`, `git.diff`, `browser.navigate` (inline PNG screenshots), `knowledge.fetch`, `memory.search`, `memory.store` |
| **Integrated Visual Browser** | Persistent headless Playwright/Chromium viewport with URL bar, Back/Reload/Scroll, bookmarks, Download PNG, clickable DOM inspector, fill + Enter, extracted text, **real console & JS error logs**, and SSRF guards |
| **Real Interactive Terminal** | Live WebSocket bash PTY (`/ws/v1/terminal`) + policy-gated command execution, workspace path jail, secret env scrubbing, timeout process-group kill, and human approval queue |
| **Memory & Research** | 7 memory types scoped strictly per workspace, hybrid lexical/vector retrieval, SSRF-protected URL & `pypdf` PDF ingestion, citation provenance, and `<untrusted_data>` prompt-injection framing |
| **Software Dev & Diff Viewer** | Workspace-isolated project manifests, file explorer, editor with automatic timestamped backups, and real unified diff viewer |
| **Desktop & CLI Backends** | Honest GNOME/Wayland capability probe (`wl-copy`/`wl-paste`, portal screenshot probe) + safe read-only detection and policy-gated launching of installed CLIs (`claude`, `opencode`, `codex`, `gemini`, `aider`) |
| **Security & Multi-Tenancy** | `argon2id` passwords, 30-day sliding JWTs with DB-backed logout revocation, Fernet encrypted credential vault, global `Mode` / `Route` / `Privacy` selectors, immutable audit logs, and RBAC workspaces |

---

## Architecture

```mermaid
flowchart TD
    UI["Next.js 15 Dark-First UI (13 Views)"]
    API["FastAPI (/api/v1, /ws/v1/events, /ws/v1/terminal)"]
    SEC["Security & Policy Engine (Auth, Vault, Approvals, Audit)"]
    INT["Intelligence Engine (A–H Classifier & Planner)"]
    ROUTER["Model Router (7 Modes, Privacy Firewall, Circuit Breakers)"]
    ORCH["Multi-Agent DAG Orchestrator & Tool Loop"]
    PROVIDERS["Cloud / Local / Custom Model Adapters"]
    TOOLS["Shared Tools: Terminal PTY · Chromium Browser · FS/Git · Memory · Knowledge"]
    DB["Dual-Profile DB: SQLite WAL (lite) / PostgreSQL + pgvector (full)"]

    UI <-->|"REST + WebSocket"| API
    API --> SEC
    SEC --> INT
    INT --> ROUTER
    INT --> ORCH
    ROUTER --> PROVIDERS
    ORCH --> TOOLS
    ORCH --> DB
    SEC --> DB
```

See [ARCHITECTURE.md](ARCHITECTURE.md), [SYSTEM_DESIGN.md](SYSTEM_DESIGN.md), [API_SPECIFICATION.md](API_SPECIFICATION.md), [SECURITY_DESIGN.md](SECURITY_DESIGN.md), and [docs/architecture/PART32_DESIGN.md](docs/architecture/PART32_DESIGN.md) for full engineering details.

---

## Quick Start (`lite` Profile — Zero Heavy Daemons)

### Prerequisites
- Linux (Ubuntu recommended), Python **3.12+**, [`uv`](https://docs.astral.sh/uv/), Node.js **20+**
- Optional: Chromium / Playwright cache for visual browser, Ollama for local models, Docker + PostgreSQL + Redis for the `full` production profile

### 1. Clone & Configure
```bash
git clone https://github.com/raxcodder07/ai-harvest.git
cd ai-harvest
cp .env.example .env
chmod 600 .env
# Edit .env and set strong random AI_HARVEST_MASTER_KEY and AI_HARVEST_JWT_SECRET
# (optional) Add NVIDIA_API_KEY, OPENAI_API_KEY, GEMINI_API_KEY, ANTHROPIC_API_KEY, etc.
```

### 2. Install Dependencies & Migrate DB
```bash
# Backend (core + dev; optionally add --extra browser --extra documents --extra postgres)
uv sync --extra dev --extra browser --extra documents
uv run alembic upgrade head

# Frontend
cd apps/frontend
npm install
npm run build
cd ../..
```

### 3. Run
```bash
./scripts/dev.sh
```
- **UI:** `http://127.0.0.1:3000`
- **API Docs (OpenAPI):** `http://127.0.0.1:8000/docs`

### Optional: Ubuntu Application Menu Icon
```bash
cp apps/desktop/ai-harvest.svg ~/.local/share/icons/hicolor/scalable/apps/
cp apps/desktop/ai-harvest.desktop ~/.local/share/applications/
update-desktop-database ~/.local/share/applications
```

---

## Security & Privacy Model

- **Enforced Outside Models:** No model (cloud, local, or custom/uncensored) can bypass `PolicyEngine`.
- **Hard Privacy Firewall:** Setting `Privacy` to `local_only` or `strict_no_external` blocks all outbound cloud AI requests.
- **Credential Vault:** API keys are Fernet-encrypted at rest and never returned to the frontend (masked hints only) or written to logs.
- **Sandbox Boundaries:** Terminal & project tools enforce strict workspace directory jails, secret-scrubbed environments, SSRF blocking, and `<untrusted_data>` framing.
- **Always Approval-Gated:** Destructive deletions, privileged commands (`sudo`, `systemctl`, etc.), and external CLI runs pause for explicit human approval even in `autonomous` mode.

---

## Honest Limitations

Track exact live verification status in [FEATURE_STATUS.md](FEATURE_STATUS.md):
- Cloud providers other than NVIDIA NIM (`OpenAI`, `Gemini`, `Anthropic`, `DeepSeek`, `Mistral`) and GitHub integration are implemented and await your own API keys for live probes.
- GNOME Wayland blocks silent desktop screenshots (`org.gnome.Shell.Screenshot`); interactive `xdg-desktop-portal` ScreenCast consent is required.
- Running large local models (`7B+` / `vLLM`) requires a dedicated GPU host (not a low-RAM laptop).
- `full` profile (`PostgreSQL + pgvector`, `Redis + Celery`, `Docker Compose`) templates are included in `docker-compose.yml` and `docs/operations/DEPLOYMENT.md`; daily local development defaults to `lite` (`SQLite WAL`).

---

## Repository Structure

```text
ai-harvest/
├── apps/
│   ├── frontend/          # Next.js 15 + TypeScript + Tailwind CSS (13 views)
│   └── desktop/           # Ubuntu app menu icon & .desktop entry
├── backend/
│   ├── api/               # Versioned FastAPI REST + WebSocket edge
│   ├── core/              # Intelligence, Model Router, Orchestrator, Tasks, Verification
│   ├── providers/         # OpenAI-compat, Gemini, Anthropic, Ollama adapters
│   ├── agents/            # 13 specialized agent definitions
│   ├── tools/             # Shared 10-tool registry & execution layer
│   ├── browser/           # Playwright/Chromium visual session engine
│   ├── terminal/          # Sandboxed Ubuntu terminal + PTY engine
│   ├── desktop/           # GNOME/Wayland capability & clipboard engine
│   ├── memory/            # 7-type workspace-scoped memory engine
│   ├── knowledge/         # SSRF-safe web & PDF ingestion engine
│   ├── development/       # Project manifests, checkpoints & backups
│   ├── security/          # Auth, Vault, PolicyEngine & Audit logs
│   └── monitoring/        # Redacting JSON logger & live resource guards
├── database/              # Alembic migrations & PostgreSQL+pgvector blueprint
├── docs/                  # Architecture, protocols, deployment & screenshots
├── scripts/               # Standalone dev / launch / stop scripts
└── tests/                 # Unit & integration test suites
```

---

## Contributing & License

Contributions are welcome — see [CONTRIBUTING.md](CONTRIBUTING.md) and our [Security Policy](SECURITY.md).

Licensed under the [MIT License](LICENSE) © 2026 **raxcodder07**.
