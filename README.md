# AI HARVEST

**Mission:** One Platform. Multiple Intelligences. Unified Execution.

AI HARVEST is a modular, multi-model autonomous AI operating environment designed to unify cloud AI providers, local open-weight models, autonomous agent orchestration, browser automation, terminal execution, persistent memory, research, software development, and business workspace isolation inside one independently launchable platform.

> **Current Phase:** **Phase 0 — Initial Assessment, Architecture Design & Repository Preparation**  
> **Status:** Awaiting explicit user approval before Milestone 1 implementation begins. No application runtime code has been written yet.

---

## Core Architectural Principles

1. **Provider & Model Independence:** No single AI provider or model is ever required to operate the platform. All engines communicate through normalized capability-aware interfaces.
2. **Real Execution Only:** No mock provider integrations, fake progress indicators, or unverified completion claims.
3. **Hardware-Aware Operation:** Designed to run reliably under a lightweight laptop profile (`lite`) as well as a full production profile (`full`).
4. **Security by Construction:** Permission checks, workspace isolation, encrypted credentials, command approval, and prompt-injection boundaries sit outside model control.
5. **Independent Runtime:** Antigravity is the development environment only—AI HARVEST has zero runtime dependency on it.

---

## Repository Layout

```text
ai-harvest/
├── apps/
│   ├── frontend/          # Next.js + TypeScript + Tailwind CSS + Framer Motion
│   └── desktop/           # Optional desktop shell / Wayland companion
├── backend/
│   ├── api/               # Versioned FastAPI REST + WebSocket edge (/api/v1, /ws/v1)
│   ├── core/
│   │   ├── intelligence/  # Intent parsing, planning, clarification, synthesis
│   │   ├── orchestration/ # Multi-agent execution graph & handoff coordinator
│   │   ├── model_router/  # Capability-, cost-, privacy-, latency-aware router
│   │   ├── task_manager/  # Persistent task state machine, checkpoints, recovery
│   │   └── verification/  # Independent evidence-based verification engine
│   ├── providers/
│   │   ├── openai/        # OpenAI adapter
│   │   ├── gemini/        # Google Gemini adapter
│   │   ├── anthropic/     # Anthropic Claude adapter
│   │   ├── deepseek/      # DeepSeek adapter
│   │   ├── mistral/       # Mistral adapter
│   │   └── local/         # Ollama, llama.cpp, vLLM, custom OpenAI-compatible
│   ├── agents/            # 13 specialized agent definitions & runners
│   ├── tools/             # Unified tool & external integration adapters
│   ├── browser/           # Chromium + Playwright isolated automation engine
│   ├── terminal/          # Sandboxed Ubuntu terminal & process engine
│   ├── desktop/           # Wayland/GNOME-aware desktop control engine
│   ├── memory/            # Persistent semantic & structured memory engine
│   ├── knowledge/         # Web research, PDF/doc ingestion, citations
│   ├── development/       # End-to-end software development workflow engine
│   ├── business/          # Multi-tenant orgs, workspaces, RBAC, billing hooks
│   ├── security/          # Auth, vault, policy engine, approvals, audit logs
│   └── monitoring/        # Structured logging, metrics, health, error tracking
├── database/
│   ├── migrations/        # Versioned migration scripts (Alembic planned)
│   └── schemas/           # SQL schema blueprint (001_initial_schema.sql)
├── tests/
│   ├── unit/
│   ├── integration/
│   ├── system/
│   ├── security/
│   └── end_to_end/
├── infrastructure/
│   ├── docker/            # Dockerfiles (future / full profile)
│   └── deployment/        # Deployment guides & systemd/reverse-proxy templates
├── docs/
│   ├── architecture/      # Engine communication protocols & ADRs
│   ├── api/               # OpenAPI / WebSocket reference notes
│   ├── development/       # Local setup notes
│   └── operations/        # Runbooks & resource tuning
└── scripts/               # Dev & verification helper scripts (planned)
```

---

## Documentation Index

| Document | Purpose |
| --- | --- |
| [ARCHITECTURE.md](ARCHITECTURE.md) | 17-engine architecture, service boundaries, independence guarantees |
| [SYSTEM_DESIGN.md](SYSTEM_DESIGN.md) | Detailed runtime profiles (`lite` vs `full`), data flow, recovery, concurrency |
| [HARDWARE_ASSESSMENT.md](HARDWARE_ASSESSMENT.md) | Actual measured Ubuntu laptop specs & operational ceilings |
| [DEPENDENCY_REPORT.md](DEPENDENCY_REPORT.md) | Installed vs missing tools, Python/Node compatibility, risks |
| [API_SPECIFICATION.md](API_SPECIFICATION.md) | Versioned REST (`/api/v1`) and WebSocket (`/ws/v1`) contract |
| [SECURITY_DESIGN.md](SECURITY_DESIGN.md) | Threat model, permission gates, credential vault, Wayland & browser isolation |
| [TESTING_STRATEGY.md](TESTING_STRATEGY.md) | Verification pyramid, evidence requirements, no-false-completion rules |
| [DEVELOPMENT_ROADMAP.md](DEVELOPMENT_ROADMAP.md) | Phases 0–15 roadmap with dependencies & acceptance criteria |
| [FEATURE_STATUS.md](FEATURE_STATUS.md) | Canonical feature registry (`PLANNED` → `VERIFIED` / `BLOCKED`) |
| [DEVELOPMENT_RULES.md](DEVELOPMENT_RULES.md) | Mandatory engineering discipline & change-control rules |
| [CHANGELOG.md](CHANGELOG.md) | Project change history |
| [docs/architecture/ENGINE_PROTOCOLS.md](docs/architecture/ENGINE_PROTOCOLS.md) | Internal message envelopes, event bus, error taxonomy, capability schema |
| [database/schemas/001_initial_schema.sql](database/schemas/001_initial_schema.sql) | Initial PostgreSQL + pgvector relational blueprint |

---

## Next Step

Review the Phase 0 architecture and assessment documents, confirm the open design decisions (runtime profile, Python version pin, database setup, and provider credentials), and approve **Milestone 1** before implementation begins.
