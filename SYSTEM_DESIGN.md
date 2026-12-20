# SYSTEM DESIGN — AI HARVEST

**Status:** Draft for Phase 0 Review & Approval  
**Companion Docs:** [ARCHITECTURE.md](ARCHITECTURE.md), [ENGINE_PROTOCOLS.md](docs/architecture/ENGINE_PROTOCOLS.md), [SECURITY_DESIGN.md](SECURITY_DESIGN.md)

---

## 1. Runtime Profiles

Because the host laptop has **2 CPU cores, 6.2 GiB RAM (~1.7 GiB free), and no dedicated GPU**, the platform supports two explicit profiles controlled by `AI_HARVEST_PROFILE`:

| Aspect | `lite` Profile (Laptop Default) | `full` Profile (Production / Workstation) |
| --- | --- | --- |
| Database | SQLite 3 (WAL mode, FK enforced) | PostgreSQL 16/17 + `pgvector` |
| Vector Search | Exact cosine similarity over stored float32 blobs (per workspace) | `pgvector` HNSW/IVFFlat index |
| Cache / PubSub | In-process async event bus | Redis |
| Background Jobs | Persistent DB-backed asyncio scheduler/worker | Celery + Redis worker pool |
| API Workers | 1 Uvicorn worker | Multiple Uvicorn workers behind Nginx |
| Max Concurrent Subtasks | `2` (configurable) | Configurable per CPU/GPU capacity |
| Max Browser Contexts | `1` (idle close: `120s`) | Configurable pool |
| Local Inference | Lazy Ollama (`qwen3.5:0.8b` max, idle unload `60s`) | Ollama / llama.cpp / vLLM on GPU host |
| RAM Guard | Refuse starting Ollama/Chromium if free RAM < `500 MiB` (configurable) | Configurable thresholds |

Both profiles share the **exact same business logic, API contracts, repository interfaces, and tests**.

---

## 2. End-to-End Request Execution Lifecycle

```mermaid
sequenceDiagram
    participant U as User / UI
    participant A as API Gateway
    participant S as Security Engine
    participant I as Intelligence Engine
    participant T as Task Manager
    participant O as Orchestrator
    participant R as Model Router
    participant P as Provider Adapter
    participant X as Tool / Browser / Terminal
    participant V as Verification Engine

    U->>A: POST /api/v1/conversations/{id}/messages
    A->>S: Auth + workspace scope + rate limit + prompt check
    S->>I: Normalized Instruction + Execution Mode
    I->>I: Classify (A–H) & judge complexity
    alt Simple Conversational Question (Class A)
        I->>R: Select model (no unnecessary tools)
        R->>P: Execute / stream
        P-->>U: WebSocket streamed response + routing metadata
    else Multi-Step / Tool / Agent Task (Class B–H)
        I->>T: Persist Task + ExecutionPlan (PENDING)
        T-->>U: WS task.created (plan preview)
        O->>T: Checkpoint step RUNNING
        O->>R: Select model for agent/step
        R->>P: Plan/generate action
        O->>S: Permission check (tool, path, domain, command)
        alt Approval Required
            S->>T: Pause step (WAITING_APPROVAL)
            S-->>U: WS approval.requested
            U->>A: POST /api/v1/approvals/{id}/decision
        end
        S->>X: Execute authorized tool/action
        X-->>O: Structured result + exit code + artifacts
        O->>V: Run independent verification checks
        V-->>T: Evidence bundle (VERIFIED / FAILED)
        O->>T: Finalize task (COMPLETED / FAILED / PARTIAL)
        T-->>U: WS task.completed + real deliverables
    end
```

### Task Classification (A–H)
- **A:** Direct question (answer only — no tool calls).
- **B:** Research request (web search, citations, fact check).
- **C:** File operation (workspace-scoped read/write/transform).
- **D:** Software development (inspect repo, plan, edit, build, test, review).
- **E:** Browser interaction (navigation, form, extraction, screenshot).
- **F:** Terminal execution (command, script, git, server, logs).
- **G:** Multi-agent workflow (parallel/sequential collaboration).
- **H:** External integration (GitHub, email, calendar, cloud APIs).

---

## 3. Task State Machine & Crash Recovery

```text
PENDING -> PLANNING -> PLANNED -> RUNNING
RUNNING -> WAITING_APPROVAL -> RUNNING | CANCELLED
RUNNING -> RETRYING -> RUNNING | FAILED
RUNNING -> VERIFYING -> COMPLETED | PARTIAL | FAILED
ANY_ACTIVE -> CANCELLED | INTERRUPTED
INTERRUPTED -> RESUMING -> RUNNING | FAILED
```

### Recovery Rules
1. **Checkpointing:** Every step records `input_snapshot`, `output_snapshot`, `idempotency_key`, `side_effect_class` (`read_only` | `idempotent_write` | `non_idempotent` | `destructive`), and `checkpoint_seq`.
2. **Restart Recovery:** On startup, tasks left in `RUNNING` or `VERIFYING` transition to `INTERRUPTED`.
   - `read_only` and `idempotent_write` steps may auto-resume when policy permits.
   - `non_idempotent` and `destructive` steps **never** auto-retry—they surface to the user for explicit confirmation.
3. **Cancellation:** Propagation uses per-task `asyncio.Event` + subprocess process-group `SIGTERM` -> grace period -> `SIGKILL` + Playwright context teardown.

---

## 4. Resilience Patterns (Error Handling)

| Pattern | Configuration | Behavior |
| --- | --- | --- |
| **Timeouts** | Connect `10s`, Cloud inference `60s`, Local inference `120s`, Terminal default `60s` (configurable) | Clean abort + structured timeout error |
| **Retries** | Max `2` transient retries (`429`, `502`, `503`, `504`, network reset) with exponential backoff + jitter | Never retries `401`/`403`/invalid-schema or non-idempotent side effects |
| **Circuit Breaker** | Per provider: opens after `3` consecutive transient failures; half-open probe after `60s` | Prevents cascading stalls; router skips open providers |
| **Fallback** | Capability-verified ordered fallback list honoring privacy mode | Logs exact reason for failover; notifies UI |
| **Resource Guard** | Checks available RAM (`psutil`) & active worker counts before launching heavy engines | Returns `RESOURCE_EXHAUSTED` with actionable suggestion instead of OOM-crashing |

---

## 5. Multi-Model Collaboration Protocol

Supports three execution patterns:
1. **Sequential Pipeline:** e.g., `Planner -> Research -> Architect -> Developer -> Code Review -> Testing -> Security -> Verification`.
2. **Parallel Fan-Out / Gather:** Independent subtasks (e.g., researching multiple sources or reviewing code across security & correctness angles) run concurrently within `MAX_CONCURRENT_SUBTASKS`.
3. **Cross-Check / Consensus (Evidence-Weighted):** Multiple models evaluate ambiguous claims or designs; disagreements are explicitly flagged as conflicts and resolved via **independent evidence** (actual tests, exit codes, primary sources)—never blind majority vote.

Cost & latency budgets (`max_cost_usd`, `max_latency_s`, `max_tokens`, `max_steps`) are enforced per workflow.

---

## 6. Memory Retrieval Strategy

Memory is scoped by `(organization_id, workspace_id, project_id)` and typed into 7 categories:
1. `conversation`
2. `user_preference`
3. `project`
4. `task`
5. `knowledge`
6. `execution_history`
7. `agent_context`

Retrieval combines:
- Strict workspace/project filter (hard SQL `WHERE` clause).
- Recency + importance weight + semantic vector similarity (when embedding backend is configured) or BM25/FTS fallback when no embedding provider is available.
- Strict token budget cap (e.g., top-K within `max_memory_tokens`) — **never** dumps full history into prompts.
- Provenance tracking (`source_type`, `source_ref`, `confidence`, `created_at`).

---

## 7. Real-Time UI Synchronization

The Next.js UI reflects **only real backend state**:
- Initial hydration via REST (`/api/v1/*`).
- Live incremental updates via authenticated WebSocket (`/ws/v1/events?workspace_id=...`).
- Reconnect with exponential backoff and `Last-Event-Seq` replay so missed events during brief disconnects are recovered without fake progress spinners.

Main navigation routes planned:
`Home`, `AI Workspace`, `Models`, `Agents`, `Tasks`, `Browser`, `Terminal`, `Projects`, `Knowledge`, `Integrations`, `Analytics`, `Settings`, `Administration`.

---

## 8. Wayland / GNOME Desktop Control Strategy

Because the host runs `ubuntu:GNOME` on Wayland:
1. **Window/App launching:** Direct validated `.desktop` / executable spawn (no shell injection).
2. **Clipboard:** `wl-copy` / `wl-paste` (user session).
3. **Screen capture:** `xdg-desktop-portal` (`org.freedesktop.portal.ScreenCast` via D-Bus / PipeWire) — requires explicit user consent dialog. Do **not** rely on `grim` under GNOME/Mutter.
4. **Input synthesis:** `xdg-desktop-portal` `RemoteDesktop` interface or `ydotool` (only if `/dev/uinput` is authorized).
5. **Honest Failure Reporting:** If the portal or compositor denies an action, return `DESKTOP_PERMISSION_DENIED` / `BLOCKED` and never simulate success.
