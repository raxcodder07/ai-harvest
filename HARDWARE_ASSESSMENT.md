# HARDWARE ASSESSMENT

**Inspection Date:** 2026-12-21  
**Host:** `rax07-Lenovo-V145-15AST`  
**Collection Method:** Direct read-only inspection (`uname`, `lscpu`, `free`, `df`, `lsblk`, `lspci`, `/dev/dri`, `ps`). No secrets or sensitive files were read.

---

## 1. Measured Hardware Specifications

| Component | Measured Value | Engineering Implication |
| --- | --- | --- |
| **OS** | Ubuntu 26.04.1 LTS (Resolute Raccoon) | Very recent release; verify wheel & package compatibility |
| **Kernel** | `7.0.0-44-generic` (`x86_64`) | Modern kernel; `cgroups`/Wayland standard features available |
| **Desktop / Display** | `ubuntu:GNOME` on Wayland (`wayland-0`), XWayland `DISPLAY=:0` | GNOME/Mutter blocks `wlr-screencopy`; use `xdg-desktop-portal` for screen capture |
| **CPU** | AMD A6-9225 RADEON R4 (2 cores / 2 threads, max 2.6 GHz, `AMD-V`) | **Severe concurrency ceiling.** Avoid heavy parallel builds, multi-browser fan-outs, or CPU LLM inference >1–2B |
| **RAM** | **6.2 GiB total** (`4.5 GiB` used, **`1.7 GiB` available** during inspection) | **Primary bottleneck.** Running Antigravity + Chrome already consumes most free RAM |
| **Swap** | **4.0 GiB total** (`1.2 GiB` used, `2.8 GiB` free) | Swap is actively in use; memory pressure must be managed aggressively |
| **GPU** | Integrated AMD Stoney `[Radeon R2/R3/R4/R5 Graphics]` | **No NVIDIA GPU, no CUDA, no ROCm.** Integrated GPU shares system RAM |
| **Storage (physical)** | `PWX25S-G3` SSD, `476.9 GiB` (non-rotational) | Fast I/O; ~512 GB decimal marketing capacity |
| **Storage (Linux `/` partition)** | `/dev/sdb5`: `362 GiB` total, `191 GiB` used, **`154 GiB` free** (56%) | Adequate for code, DB, browser cache, and small quantized models; avoid storing large model weights |
| **Top RAM consumers at inspection** | `chrome` (~2.0+ GiB across processes), `antigravity` (~640+ MiB), `language_server` (~399 MiB) | Expect only 1.5–2.5 GiB headroom during active IDE + browser development |

---

## 2. Capability Matrix on This Laptop

| Workload | Feasible Locally? | Notes / Safe Limits |
| --- | --- | --- |
| **FastAPI Backend (`uvicorn` single worker)** | **YES** | ~60–150 MiB RSS; fast startup; ideal |
| **Next.js Frontend Dev Server** | **YES (tight)** | Dev mode (`next dev`) can use 400–900 MiB RAM; avoid running simultaneously with Ollama + Chromium |
| **Next.js Production Build (`next build`)** | **YES (caution)** | Slow on 2 cores; close extra browser tabs before building |
| **Cloud AI Provider Calls (REST/SSE)** | **YES** | Negligible local CPU/RAM overhead; recommended primary inference path |
| **Local Model Inference — Tiny (`qwen3.5:0.8b`, already cached)** | **YES (slow CPU)** | `1.3 GB` on disk; usable for local routing tests, offline smoke tests, and tiny summaries when RAM permits |
| **Local Model Inference — 3B–4B Q4** | **MARGINAL / RISKY** | Requires ~2.5–3.5 GiB RAM; will heavily swap if Chrome/IDE/Next.js are open |
| **Local Model Inference — 7B+ / vLLM** | **NO** | Exceeds physical RAM and lacks CUDA/ROCm; must run on remote/cloud GPU endpoint |
| **Playwright / Chromium Automation** | **YES (1 context)** | Reuse existing `~/.cache/ms-playwright` (988 MB). Limit to **1 active browser context** at a time |
| **Terminal Execution Engine** | **YES** | Enforce strict timeouts, memory caps, and max concurrent subprocess count (default: `2`) |
| **PostgreSQL + pgvector (native/Docker)** | **MARGINAL** | Possible if tuned (`shared_buffers=128MB`), but adds ~200–400 MiB + daemon overhead. SQLite WAL recommended for `lite` dev profile |
| **Redis + Celery Worker** | **MARGINAL** | Adds daemon + worker overhead (~150–300 MiB). In-process persistent asyncio task queue recommended for `lite` dev profile; Redis+Celery for `full` profile |
| **Docker Compose Full Stack (DB+Redis+API+UI+Worker)** | **NO (during active IDE)** | Total stack overhead (~2–3.5 GiB) + Chrome + IDE exceeds 6.2 GiB RAM |
| **GNOME Wayland Desktop Control** | **PARTIAL** | Requires user portal consent (`xdg-desktop-portal`) and/or `/dev/uinput` permissions for `ydotool`; must report denials honestly |

---

## 3. Recommended Resource Budget (`lite` Profile for This Laptop)

Keep total AI HARVEST runtime memory under **~1.2 GiB RSS** during active development:

| Component | Target RSS Budget | Strategy |
| --- | --- | --- |
| FastAPI + Orchestrator + In-Process Task Queue | 120–220 MiB | Single Uvicorn worker, async I/O, lazy engine imports |
| Storage (`lite`: SQLite WAL + vector blob / optional pgvector) | 20–60 MiB | Zero separate daemon in `lite`; PostgreSQL+pgvector in `full` |
| Next.js Frontend (when running) | 300–650 MiB | On-demand or prebuilt `next start` (~100–200 MiB) |
| Playwright Chromium (lazy, on-demand) | 250–450 MiB | Max 1 browser context; auto-close after idle TTL (default 120s) |
| Ollama (`qwen3.5:0.8b`, lazy, mutually exclusive with Chromium) | 900–1,400 MiB | Start/load only when local inference requested; unload immediately after idle TTL (default 60s) |

---

## 4. Key Recommendations

1. **Adopt Two Runtime Profiles (`lite` and `full`):**
   - `lite` (laptop default): FastAPI + SQLite WAL (behind the same repository interface as PostgreSQL+pgvector) + persistent asyncio task runner + cloud-first routing + lazy Ollama/Playwright.
   - `full` (server/workstation/Docker): FastAPI + PostgreSQL 16/17 with `pgvector` + Redis + Celery + multi-worker scaling + remote vLLM/GPU inference.
2. **Default Routing Policy on This Machine:** Cloud-first for complex coding/reasoning/vision, with `qwen3.5:0.8b` reserved for offline smoke tests, lightweight local classification, and explicit `Local First` testing.
3. **Never Pre-Load Local Models or Browser at Boot:** Enforce lazy initialization, idle unloading, and a live RAM guard (`psutil` check before starting Ollama or Chromium; refuse safely with a clear error if available RAM < threshold).
4. **Hardware Upgrade Note (Optional Future):** Upgrading RAM to 16 GiB would substantially improve local dev comfort and allow 3B–7B quantized CPU models; remote GPU hosting (NOT permanent Kaggle sessions) is still required for fast large-model inference.
