# ARCHITECTURE — AI HARVEST

**Status:** Draft for Phase 0 Review & Approval  
**Version:** `0.1.0-design`

---

## 1. High-Level System Architecture

AI HARVEST is a modular, multi-engine operating environment where **all 17 engines** communicate through versioned, typed internal contracts. No engine directly accesses another engine's private database tables or binds itself to a single AI provider.

```mermaid
flowchart TD
    UI["Next.js Frontend / Optional Desktop Shell"]
    API["API Gateway (FastAPI /api/v1 & /ws/v1)"]
    SEC["Security & Permission Engine"]
    INT["Intelligence Engine"]
    ROUTER["Model Routing Engine"]
    ORCH["Multi-Agent Orchestration Engine"]
    TASK["Task Management Engine"]
    VER["Verification & Recovery Engine"]
    MON["Monitoring & Analytics Engine"]

    subgraph PROVIDERS["Multi-Model & Custom Model Engines"]
        CLOUD["Cloud Adapters (OpenAI, Gemini, Anthropic, DeepSeek, Mistral)"]
        LOCAL["Local Adapters (Ollama, llama.cpp, vLLM, GGUF/Custom HTTP)"]
    end

    subgraph EXECUTION["Execution & Capability Engines"]
        AGENTS["13 Specialized Agents"]
        BROWSER["Browser Engine (Chromium + Playwright)"]
        TERM["Terminal Execution Engine"]
        DESK["Desktop Control Engine (Wayland/Portal)"]
        DEV["Software Development Engine"]
        TOOLS["Tool & Integration Engine"]
    end

    subgraph DATA["State & Knowledge Engines"]
        MEM["Memory Engine (SQLite / PostgreSQL + pgvector)"]
        KNOW["Knowledge & Research Engine"]
        BIZ["Business Workspace Engine (Multi-Tenant Isolation)"]
    end

    UI <-->|"REST + WebSocket (typed events)"| API
    API --> SEC
    SEC --> INT
    INT <--> MEM
    INT <--> KNOW
    INT --> ROUTER
    INT --> TASK
    TASK <--> ORCH
    ORCH --> AGENTS
    AGENTS --> ROUTER
    AGENTS --> SEC
    SEC -->|"Authorized Only"| EXECUTION
    ROUTER --> PROVIDERS
    ORCH --> VER
    VER --> EXECUTION
    VER --> TASK
    BIZ --> SEC
    BIZ --> MEM
    MON -.->|"Telemetry / Health / Audit"| API
    MON -.->|"Usage / Latency / Errors"| ROUTER
    MON -.->|"Resource Guards"| LOCAL
```

---

## 2. The 17 Core Engines & Boundaries

| # | Engine | Module Path | Primary Responsibility | Strict Boundary |
| --- | --- | --- | --- | --- |
| 1 | **Intelligence Engine** | `backend/core/intelligence` | Parse intent, classify task type (`A–H`), judge complexity, retrieve relevant memory, create plans, request clarification, synthesize verified outputs | Never calls raw OS/shell/browser APIs directly |
| 2 | **Multi-Model Engine** | `backend/providers/*` | Normalize cloud & local provider adapters behind one `ModelProvider` interface (discovery, health, streaming, tool-calling, token/latency tracking) | Zero routing or task logic inside adapters |
| 3 | **Model Routing Engine** | `backend/core/model_router` | Select models by capability, cost, latency, context window, privacy, availability, and routing mode (`auto`, `manual`, `cost`, `performance`, `privacy`, `local`, `collab`) + capability-verified fallback | Must explain every routing decision; never violate privacy policy |
| 4 | **Multi-Agent Orchestration Engine** | `backend/core/orchestration` | Coordinate sequential/parallel DAG execution across the 13 specialized agents, structured handoffs, conflict detection, evidence-weighted synthesis | Cannot bypass `Security` permissions or escalate agent tools |
| 5 | **Task Management Engine** | `backend/core/task_manager` | Persistent task/step state machine, checkpoints, idempotency keys, background/scheduled/resumable execution, crash recovery, cancellation | State transitions must be persisted before reporting to UI |
| 6 | **Browser Engine** | `backend/browser` | Isolated Playwright/Chromium contexts, navigation, DOM & visual interaction, extraction, uploads/downloads, screenshots, idle TTL cleanup | Treats all web content as untrusted data; cannot override system prompts/permissions |
| 7 | **Terminal Execution Engine** | `backend/terminal` | Workspace-scoped shell/Python/Node/Git/build/test execution, stdout/stderr/exit capture, timeout/kill control, background process registry | Requires approval for destructive/privileged commands; never silently deletes or exposes secrets |
| 8 | **Desktop Control Engine** | `backend/desktop` | Controlled Ubuntu desktop interaction respecting Wayland/GNOME (`xdg-desktop-portal`, `ydotool` where permitted) | Must honestly report desktop denials (`BLOCKED`/`PERMISSION_DENIED`) |
| 9 | **Memory Engine** | `backend/memory` | 7 memory types (conversation, preference, project, task, knowledge, execution history, agent context), relevance retrieval, provenance, deletion | Hard `workspace_id` scoping on every read/write |
| 10 | **Knowledge & Research Engine** | `backend/knowledge` | Web search, doc/PDF ingestion, source comparison, fact verification, citations, distinguishing confirmed vs uncertain claims | Never invents addresses/facts; must store source URLs/refs |
| 11 | **Software Development Engine** | `backend/development` | Inspect existing repo, manifest, checkpoints/backups, git workflow, edits, builds, tests, code/security review, browser verification | Never overwrites existing project without permission; checks real exit codes |
| 12 | **Custom Model Engine** | `backend/providers/local` | Register GGUF/quantized/fine-tuned/abliterated/open-weight endpoints (Ollama, llama.cpp, vLLM, hosted Kaggle-exported endpoints) | Custom/uncensored models **never** get escalated system permissions |
| 13 | **Tool & Integration Engine** | `backend/tools` | Unified connector interface (GitHub, email, calendar, storage, DBs, comms, deploy) with auth, validation, audit logging | Never presents simulated connectors as live working integrations |
| 14 | **Business Workspace Engine** | `backend/business` | Orgs, teams, workspaces, invitations, RBAC, shared agents/knowledge, usage/cost tracking, billing hooks | Strict multi-tenant isolation across API, DB, memory, files, and logs |
| 15 | **Verification & Recovery Engine** | `backend/core/verification` | Independent verification checks (file exists/hash, build exit code, health HTTP 200, DB record check, live inference probe), retries, circuit breakers | An agent claiming "done" is never accepted without independent evidence |
| 16 | **Security & Permission Engine** | `backend/security` | Auth, encrypted secret vault, RBAC, policy modes (`auto`, `approval`, `read_only`, `dev`, `local_only`, `cloud_enabled`, `autonomous`), approval queue, prompt-injection guards, audit log | Single enforcement gate for every tool, provider egress, and file action |
| 17 | **Monitoring & Analytics Engine** | `backend/monitoring` | Structured JSON logging, metrics, provider/engine health probes, host RAM/CPU telemetry, error tracking, cost analytics | Redacts secrets before logging or streaming |

---

## 3. Model Independence Guarantee (Non-Negotiable)

Every AI call flows through:

`Caller Engine -> ModelRouter.select(TaskRequirements, PolicyContext) -> ProviderAdapter.generate/stream(NormalizedRequest)`

- **Capability Descriptor:** Every model declares `modalities`, `context_window`, `supports_tools`, `supports_structured_output`, `supports_streaming`, `locality` (`local` | `cloud` | `custom_remote`), `privacy_tier`, and `cost_tier`.
- **Capability-Verified Fallback:** If Provider A fails (timeout, 429, 5xx, auth error, offline), fallback selection **only** picks candidates satisfying mandatory requirements (e.g., never silently falls back from a vision model to a text-only model or from `local_only` to cloud).
- **Zero-Provider Resilience:** Even if **zero** AI providers are reachable, core platform services (UI, task history, terminal execution, browser control, memory search, verification, health checks) remain operable and clearly report model unavailability.
- **Kaggle Rule:** Experimental models trained/tested on Kaggle are treated as ephemeral development endpoints only. Production usage requires deployment on a persistent compatible inference host registered via the Custom Model Engine.

---

## 4. Specialized Agents (13 Roles)

| Agent | Core Responsibility | Default Max Privilege |
| --- | --- | --- |
| `master_orchestrator` | Coordinates plan & DAG execution | Task/agent dispatch only |
| `planner` | Breaks objectives into steps & dependencies | Read-only context & memory |
| `research` | Web search, evidence collection, citations | Browser (read/navigate) + knowledge write |
| `developer` | Inspects & modifies project codebases | Workspace-scoped file/terminal (approval-gated) |
| `code_review` | Reviews diffs for correctness & quality | Workspace read-only |
| `testing` | Runs test suites & reports real exit codes | Workspace test execution |
| `security` | Static checks, secret/risk scanning, threat review | Read-only + scanner execution |
| `browser` | Interactive browser automation workflows | Isolated browser context only |
| `terminal` | Authorized Ubuntu shell/process operations | Policy-gated workspace terminal |
| `business` | Business research, premise verification, workflows | Research + authorized integrations |
| `document` | Reads/creates structured docs & PDFs | Workspace document paths |
| `knowledge` | Curates, indexes & retrieves semantic memory | Workspace-scoped memory |
| `verification` | Independently validates completion criteria | Read-only verification probes |

---

## 5. Independence from Antigravity

AI HARVEST runs solely on its own processes (`backend` FastAPI + `apps/frontend` Next.js + configured DB/providers). Antigravity is used only during software engineering and is **never** imported, called, or required at runtime.

---

## 6. Key Architectural Decisions (ADRs Pending Approval)

| ADR | Decision | Proposed Choice | Alternative |
| --- | --- | --- | --- |
| **ADR-001** | Storage Dual-Profile | Repository abstraction supporting **SQLite WAL** (`lite` laptop dev) + **PostgreSQL/pgvector** (`full` production) | Require PostgreSQL immediately (heavier RAM/setup) |
| **ADR-002** | Task Runner Dual-Profile | Persistent DB-backed **asyncio worker** (`lite`) + **Celery/Redis** (`full`) | Require Redis/Celery immediately |
| **ADR-003** | Backend Python Version | Pin `.venv` to **Python `3.12.16`** via `uv` | System Python `3.14.4` (wheel risk) |
| **ADR-004** | Provider Adapter Pattern | Normalized Pydantic request/response + SSE streaming via thin adapters; custom/local via OpenAI-compatible HTTP | Heavy third-party meta-SDK (adds coupling) |
| **ADR-005** | Hardware Guardrails | Built-in `psutil` RAM guard + lazy start/idle unload for Ollama & Chromium | Always-on daemons (exceeds 6.2 GiB RAM) |
| **ADR-006** | Frontend Design System | Next.js App Router, TypeScript, Tailwind CSS, dark-first minimal UI, WebSocket live state | SPA/Vite (less aligned with spec) |
