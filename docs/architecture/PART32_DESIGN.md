# PART 32 — FEASIBILITY & UNIFIED AGENT OPERATING ENVIRONMENT DESIGN

**Date:** 2026-12-21  
**Host Profile:** Ubuntu 26.04.1 LTS (GNOME/Wayland), 2C/2T AMD A6-9225, 6.2 GiB RAM (~2.4 GiB free), No CUDA/ROCm.

---

## 1. Feasibility Assessment (Real Host Probes)

| Component | Feasibility | Notes |
| --- | --- | --- |
| **Model-Independent Agent Runtime** | **Ready** | Structured ReAct JSON tool loop works across all providers (no proprietary lock-in) |
| **Shared Tool Registry** | **Ready** | Terminal, FS (read/write/list w/ backups), Git (`status`/`diff`), Browser, Memory, Knowledge, Desktop |
| **Integrated Visual Browser** | **Ready (1 context max)** | Persistent headless Playwright Chromium reusing `~/.cache/ms-playwright/chromium-1260` + live PNG viewport & DOM interaction API |
| **Interactive Terminal** | **Ready** | Workspace-jailed subprocess execution, risk gates, approvals, timeout cleanup |
| **Desktop Control (Wayland/GNOME)** | **Partial** | `org.freedesktop.portal.Desktop` responds on D-Bus; `wl-copy`/`wl-paste` work; screen capture requires user portal consent |
| **Multi-Model Collaboration** | **Ready (Cloud)** | Parallel compare + sequential review across discovered models (e.g., NVIDIA NIM) |
| **Native External CLI Agents** | **Partial** | Detected **`claude` (Claude Code 2.1.353)** and **`opencode` (v2.4.4)**; `codex`, `gemini`, `aider` not directly installed |
| **Local Large Models / vLLM** | **Not Feasible Locally** | Needs remote GPU host; `qwen3.5:0.8b` via Ollama remains optional lightweight fallback |

---

## 2. Three-Layer Separation Rule

1. **Model Layer (`backend/providers/*` + `ModelRouter`):** Reasoning & generation only.
2. **Agent Runtime Layer (`backend/core/orchestration/*` + `backend/tools/registry.py`):** Planning, tool calling, handoffs, parallel/sequential collaboration, verification, error recovery.
3. **Execution Environment Layer (`terminal`, `browser`, `development`, `desktop`, `memory`, `knowledge`):** Real OS/web/file access strictly gated by `PolicyEngine`.

---

## 3. Security & Honesty Boundaries

- Tool permissions are **always** enforced by `PolicyEngine` outside the model.
- External CLI agent detection is **read-only** and never auto-starts background daemons or exposes credentials.
- Browser sessions remain strictly SSRF-guarded (`file://`, loopback, RFC1918, metadata IPs blocked by default) and frame webpage text as `<untrusted_data>`.
- Capped at **1 active browser context** and **idle cleanup** to protect the 6.2 GiB RAM host.
