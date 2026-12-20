# TESTING STRATEGY — AI HARVEST

**Core Rule:** No feature moves to `TESTED` or `VERIFIED` without executed, reproducible test evidence. Code generation, mock responses, or agent self-reports are **never** accepted as verification.

---

## 1. Testing Pyramid

| Layer | Location | Scope | Runs Without Cloud Keys? |
| --- | --- | --- | --- |
| **Unit** | `tests/unit/` | Schemas, router scoring, privacy enforcement, command classifier, state machine, redaction, circuit breaker | **YES** |
| **Integration** | `tests/integration/` | FastAPI endpoints, SQLite/PostgreSQL repositories, task persistence & crash recovery, WebSocket replay, real local subprocess execution | **YES** |
| **System** | `tests/system/` | Multi-engine flows (intelligence → router → task → terminal/browser → verification), live Ollama `qwen3.5:0.8b` probe (when RAM permits) | Mostly (provider-gated tests explicitly marked) |
| **Security** | `tests/security/` | Prompt-injection boundaries, cross-workspace isolation, path traversal (`../`), SSRF/internal IP blocking, secret redaction, command approval bypass attempts | **YES** |
| **End-to-End** | `tests/end_to_end/` | Next.js UI + FastAPI + WebSocket real backend state via Playwright | **YES** (live cloud tests opt-in via env flag) |

---

## 2. Independent Verification Evidence Matrix

| Action Claimed | Required Verification Probe (Verification Engine) |
| --- | --- |
| File created / modified | Confirm path exists, expected byte size/SHA-256, parse validity where applicable |
| Package installed | Run import / version check exit code `0` |
| Application build | Capture real build exit code `0` and verify build artifacts exist |
| Server started | HTTP `GET /health` returns `200` with expected payload |
| Browser workflow | Verify final URL, expected DOM/text assertion, screenshot artifact exists |
| Database write | Independent read query confirms persisted row & workspace scope |
| Research claim | Verify source URLs recorded, provenance attached, conflicts/uncertainty explicitly labeled |
| Model integration | Execute actual inference request against live provider/endpoint & verify non-empty response + latency |
| Agent workflow | Check task completion criteria independently against persisted artifacts/exit codes |

---

## 3. Failure Simulation Tests (Mandatory)

1. **Provider Timeout / 429 / 5xx:** Confirm exponential backoff, circuit breaker opening, and capability-verified fallback.
2. **All Cloud Providers Down:** Confirm platform stays responsive, reports unavailability clearly, and continues local execution/local model routing if compatible.
3. **Incompatible Fallback Attempt:** Confirm a `vision` request does **not** fall back to a text-only model, and `local_only` never falls back to cloud.
4. **Mid-Task Backend Restart:** Confirm `RUNNING` task becomes `INTERRUPTED`; `read_only` step recovers; `non_idempotent` step waits for human confirmation.
5. **Memory Pressure Guard:** Simulate low available RAM and confirm lazy Ollama/Chromium launch fails gracefully with `RESOURCE_EXHAUSTED` instead of OOM-killing processes.
6. **Unauthorized Command / Cross-Workspace Access:** Confirm hard rejection + audit record.

---

## 4. Reporting Policy

- Every test run must record exact command, timestamp, passed/failed/skipped counts, and **explicitly list skipped live-credential tests** (never count skipped tests as passed).
- Any test requiring an external key/service not configured on the host is marked `SKIPPED (requires <ENV_VAR>)` and its corresponding feature cannot be marked `VERIFIED` for live integration until actually run.
