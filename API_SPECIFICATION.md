# API SPECIFICATION — AI HARVEST

**Version:** `v1` (Design Blueprint — Not Yet Implemented)  
**Base REST URL:** `/api/v1`  
**WebSocket URL:** `/ws/v1/events`  
**Format:** JSON (`application/json`), UTF-8, ISO-8601 UTC timestamps, UUIDv4 IDs.

---

## 1. Conventions

- **Authentication:** `Authorization: Bearer <jwt>` (or `HttpOnly`, `SameSite=Lax` session cookie). Local single-user bootstrap still issues authenticated sessions (no unauthenticated admin endpoints).
- **Tenant Scoping:** Every resource endpoint is scoped to the authenticated user's authorized `workspace_id`. Cross-workspace access returns `404` or `403`.
- **Standard Error Envelope:**
```json
{
  "error": {
    "code": "PROVIDER_UNAVAILABLE",
    "message": "No configured provider satisfies required capability: vision.",
    "retryable": false,
    "details": { "required_capabilities": ["vision"], "routing_mode": "local_first" },
    "request_id": "req_01J..."
  }
}
```
- **Pagination:** Cursor-based (`?limit=50&cursor=...`) returning `{ "items": [...], "next_cursor": null }`.
- **Idempotency:** Mutating task/action endpoints accept optional `Idempotency-Key` header.

---

## 2. REST Endpoint Groups

### Health & System Telemetry
| Method | Path | Purpose |
| --- | --- | --- |
| `GET` | `/api/v1/health` | Liveness check (`status`, `version`, `profile`) |
| `GET` | `/api/v1/health/ready` | Readiness check across DB, provider registry, task runner, resource guard |
| `GET` | `/api/v1/system/resources` | Live host RAM, swap, CPU, disk, GPU availability, active browser/model processes |

### Auth, Organizations & Workspaces
| Method | Path | Purpose |
| --- | --- | --- |
| `POST` | `/api/v1/auth/register` | Register account (single-user bootstrap / org signup) |
| `POST` | `/api/v1/auth/login` | Authenticate and issue session token |
| `POST` | `/api/v1/auth/logout` | Revoke current session |
| `GET` | `/api/v1/auth/me` | Current user profile & memberships |
| `GET/POST` | `/api/v1/workspaces` | List / create isolated workspaces |
| `GET/PATCH` | `/api/v1/workspaces/{id}/policy` | Manage execution mode, privacy policy, autonomy & approval rules |
| `GET/POST` | `/api/v1/workspaces/{id}/members` | Invite / manage RBAC members |

### Conversations & Intelligence Engine
| Method | Path | Purpose |
| --- | --- | --- |
| `GET/POST` | `/api/v1/conversations` | List / create conversations |
| `GET` | `/api/v1/conversations/{id}/messages` | Paginated message history |
| `POST` | `/api/v1/conversations/{id}/messages` | Submit instruction (`routing_mode`, `execution_mode`, `attachments`) |

### Providers, Models & Routing
| Method | Path | Purpose |
| --- | --- | --- |
| `GET/POST` | `/api/v1/providers` | List / register cloud, local, or custom OpenAI-compatible providers |
| `GET/PATCH/DELETE` | `/api/v1/providers/{id}` | Inspect, update, activate/deactivate, or remove provider |
| `POST` | `/api/v1/providers/{id}/test` | Execute real connection & health probe (never mocked) |
| `POST` | `/api/v1/providers/{id}/discover` | Discover available models from provider |
| `GET` | `/api/v1/models` | Catalog of models with capability, modality, context & locality metadata |
| `POST` | `/api/v1/models/route/preview` | Preview routing decision & explanation for a hypothetical task |
| `POST` | `/api/v1/models/{id}/unload` | Manually unload local model from memory |

### Tasks, Plans & Multi-Agent Orchestration
| Method | Path | Purpose |
| --- | --- | --- |
| `GET/POST` | `/api/v1/tasks` | List / create tasks |
| `GET` | `/api/v1/tasks/{id}` | Full task state, execution graph, steps, checkpoints, verification evidence |
| `POST` | `/api/v1/tasks/{id}/cancel` | Propagate cancellation to active agents/processes |
| `POST` | `/api/v1/tasks/{id}/resume` | Resume eligible interrupted task |
| `GET` | `/api/v1/agents` | List 13 specialized agents, capabilities, permissions, default model config |
| `PATCH` | `/api/v1/agents/{id}` | Update allowed model/policy overrides (within workspace bounds) |

### Approvals & Security Audit
| Method | Path | Purpose |
| --- | --- | --- |
| `GET` | `/api/v1/approvals` | List pending/historical approval requests |
| `POST` | `/api/v1/approvals/{id}/decision` | Approve or deny a gated operation (`approve_once`, `deny`) |
| `GET` | `/api/v1/audit-logs` | Immutable workspace audit log query |

### Browser Engine
| Method | Path | Purpose |
| --- | --- | --- |
| `POST` | `/api/v1/browser/sessions` | Create isolated browser context (subject to RAM guard & cap) |
| `DELETE` | `/api/v1/browser/sessions/{id}` | Close context & release memory |
| `POST` | `/api/v1/browser/sessions/{id}/actions` | Navigate, click, type, extract, screenshot (policy-checked) |
| `GET` | `/api/v1/browser/sessions/{id}/state` | Current URL, title, tabs, last screenshot reference |

### Terminal Execution Engine
| Method | Path | Purpose |
| --- | --- | --- |
| `POST` | `/api/v1/terminal/sessions` | Open workspace-scoped terminal session |
| `POST` | `/api/v1/terminal/exec` | Execute validated command (returns stdout, stderr, exit code, duration, or `approval_id`) |
| `GET` | `/api/v1/terminal/processes` | Active managed background processes |
| `POST` | `/api/v1/terminal/processes/{pid}/stop` | Stop managed process cleanly |

### Desktop, Memory, Knowledge, Projects, Integrations, Analytics
- `/api/v1/desktop/*` — status, portal capability check, screenshot/launch/input (policy-gated)
- `/api/v1/memory/*` — CRUD, semantic/hybrid search, provenance, workspace purge
- `/api/v1/knowledge/*` — sources, ingestion, research runs, citations, confidence reports
- `/api/v1/projects/*` — manifests, files (workspace-sandboxed), git status, checkpoints
- `/api/v1/integrations/*` — connector registry, OAuth/API-key config, live health test, execution
- `/api/v1/analytics/*` — token usage, latency, estimated cost, error rates, model utilization

---

## 3. WebSocket Protocol (`/ws/v1/events`)

Query parameters: `workspace_id`, optional `last_event_seq` for replay.  
Every frame uses the envelope defined in [ENGINE_PROTOCOLS.md](docs/architecture/ENGINE_PROTOCOLS.md):

| Event Type | Trigger |
| --- | --- |
| `message.delta` | Live streaming token from provider adapter |
| `message.completed` | Completed response with routing decision & token/latency stats |
| `routing.decided` | Model selected (including fallback reason if triggered) |
| `task.created` / `task.state_changed` | Real persisted task state transition |
| `step.started` / `step.completed` / `step.failed` | Step-level execution update |
| `agent.status` | Active agent transition |
| `tool.executed` | Completed tool/terminal/browser action summary (secrets redacted) |
| `approval.requested` / `approval.resolved` | Human-in-the-loop gate update |
| `verification.completed` | Independent verification pass/fail & evidence refs |
| `system.resources` | Periodic host RAM/CPU/disk snapshot |
| `error.occurred` | Structured non-fatal error notification |
