# INTERNAL ENGINE COMMUNICATION PROTOCOLS

**Version:** `1.0.0-design`  
**Scope:** Versioned internal contracts governing communication among all 17 AI HARVEST engines.

---

## 1. Design Goals

- Strict Pydantic v2 typed envelopes across every engine boundary.
- Zero cross-engine private DB access or provider lock-in.
- Full correlation tracing (`trace_id`, `task_id`, `step_id`, `workspace_id`).
- Explicit capability, privacy, and permission propagation on every hop.

---

## 2. Internal Message Envelope (`EngineMessage`)

```json
{
  "protocol_version": "1.0",
  "message_id": "msg_01J...",
  "trace_id": "trc_01J...",
  "timestamp": "2026-12-21T00:00:00Z",
  "source_engine": "orchestration",
  "target_engine": "model_router",
  "workspace_id": "ws_01J...",
  "actor": {
    "type": "agent",
    "id": "developer",
    "user_id": "usr_01J..."
  },
  "task_context": {
    "task_id": "tsk_01J...",
    "step_id": "stp_01J...",
    "attempt": 1,
    "idempotency_key": "idem_..."
  },
  "message_type": "route.request",
  "payload": {}
}
```

---

## 3. Normalized Model Provider Contract

### `ModelCapability` Descriptor
```json
{
  "provider_id": "prv_01J...",
  "provider_type": "ollama",
  "model_id": "qwen3.5:0.8b",
  "locality": "local",
  "privacy_tier": "private_local",
  "context_window": 32768,
  "max_output_tokens": 4096,
  "modalities_in": ["text"],
  "modalities_out": ["text"],
  "supports_tools": false,
  "supports_streaming": true,
  "supports_structured_output": false,
  "cost_input_per_1m": 0.0,
  "cost_output_per_1m": 0.0,
  "estimated_ram_mib": 1100,
  "health_status": "healthy"
}
```

### `RoutingRequirements`
```json
{
  "task_class": "D",
  "routing_mode": "auto",
  "required_modalities": ["text"],
  "requires_tools": true,
  "min_context_tokens": 16000,
  "privacy_constraint": "cloud_allowed",
  "max_cost_usd": 0.25,
  "max_latency_ms": 30000,
  "preferred_model_id": null
}
```

### `RoutingDecision` (Always Logged & Exposed to UI)
```json
{
  "selected_provider_id": "prv_...",
  "selected_model_id": "...",
  "reason": "Matched requires_tools=true and context>=16000 under auto mode.",
  "fallback_candidates": ["..."],
  "rejected_candidates": [
    { "model_id": "qwen3.5:0.8b", "reason": "Missing supports_tools; below RAM/context preference" }
  ],
  "is_fallback": false
}
```

---

## 4. Permission Gate Contract (`PolicyCheckRequest` / `Decision`)

Before **any** side-effecting tool, file write, browser navigation, terminal command, desktop action, or outbound cloud call:

- Request: `{ workspace_id, actor_id, action, resource, risk_level, side_effect_class, redacted_summary }`
- Decision: `{ outcome: "allow" | "deny" | "require_approval", policy_rule, approval_id, reason }`

No engine may execute a guarded action without receiving `outcome == "allow"` (or a resolved `approved` token for `approval_id`).

---

## 5. Verification Contract (`VerificationRequest` / `Result`)

- Request: `{ task_id, step_id, check_type, target, expected_criteria }`
- Result: `{ passed: bool, check_type, evidence: [{ kind, value, observed_at }], failure_reason }`

Supported `check_type` values: `file_exists`, `file_hash`, `command_exit_zero`, `http_health_200`, `db_row_exists`, `browser_assertion`, `source_citation_check`, `live_model_probe`, `package_version`.

---

## 6. Event Bus & WebSocket Envelope (`RealtimeEvent`)

```json
{
  "seq": 42,
  "event_id": "evt_01J...",
  "event_type": "task.state_changed",
  "workspace_id": "ws_01J...",
  "task_id": "tsk_01J...",
  "timestamp": "2026-12-21T00:00:00Z",
  "data": { "from": "PLANNING", "to": "RUNNING" }
}
```

- **Transport:** In-process async fan-out (`lite`) or Redis Pub/Sub (`full`).
- **Replay:** Persisted ring/table of recent workspace events so WebSocket reconnects with `last_event_seq` never miss transitions.

---

## 7. Standard Internal Error Taxonomy

| Code | Retryable | Meaning |
| --- | --- | --- |
| `AUTH_REQUIRED` / `PERMISSION_DENIED` | No | Missing/invalid auth or policy denial |
| `APPROVAL_REQUIRED` | No | Action paused awaiting explicit human decision |
| `PROVIDER_UNAVAILABLE` | Yes | Network/5xx/offline provider |
| `PROVIDER_AUTH_FAILED` | No | Invalid/expired API key |
| `PROVIDER_RATE_LIMITED` | Yes | HTTP 429; apply exponential backoff + fallback |
| `CAPABILITY_MISMATCH` | No | No available model satisfies mandatory capability/privacy |
| `CONTEXT_EXCEEDED` | No | Input exceeds model context window |
| `RESOURCE_EXHAUSTED` | Conditional | Host RAM/concurrency guard refused launch |
| `TIMEOUT` | Conditional | Exceeded configured timeout |
| `BROWSER_ERROR` | Conditional | Playwright navigation/DOM failure |
| `TERMINAL_ERROR` | No | Non-zero command exit (details captured) |
| `DESKTOP_PERMISSION_DENIED` | No | Wayland/portal denied capture or input |
| `VERIFICATION_FAILED` | No | Independent check failed; do not mark task complete |
| `TASK_CANCELLED` | No | User/system cancelled execution |
