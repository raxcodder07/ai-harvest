# DEPENDENCY REPORT

**Inspection Date:** 2026-12-21  
**Policy:** No packages have been installed, upgraded, or removed during Phase 0. All versions below are verified directly from the host.

---

## 1. Installed Host Tooling

| Tool | Path | Verified Version | Status / Notes |
| --- | --- | --- | --- |
| `python3` | `/usr/bin/python3` | `3.14.4` | System Python (`python3-venv` & `pip 25.1.1` available). **Do not use for project venv if wheels lag 3.14** |
| `uv` | `/home/rax07/.local/bin/uv` | `0.13.8` | Recommended Python & venv manager |
| `uv` managed Python | `~/.local/share/uv/python/` | `3.12.16`, `3.13.18`, `3.14.10` | **Recommend `3.12.16` (or `3.13.18`) for backend venv** — broad wheel support |
| `node` | `~/.nvm/versions/node/v20.20.2/bin/node` | `v20.20.2` | LTS compatible with Next.js 15/16 |
| `npm` / `npx` | `~/.nvm/...` | `10.8.2` | Ready |
| `bun` | `/home/rax07/.bun/bin/bun` | `1.4.5` | Optional; standardize on `npm` for predictable Next.js lockfiles |
| `rustc` / `cargo` | `/home/rax07/.cargo/bin/` | `1.100.1` | Available if native Python wheels or future Tauri desktop shell needed |
| `gcc` / `g++` | `/usr/bin/` | `15.2.0` | Available for C extensions if required |
| `git` | `/usr/bin/git` | `2.53.0` | Ready (`user.name=raxcodder`) |
| `curl` | `/usr/bin/curl` | `8.18.0` | Ready |
| `jq` | `/usr/bin/jq` | `1.8.1` | Ready |
| `ffmpeg` | `/usr/bin/ffmpeg` | `8.0.1` | Ready |
| `chromium` (snap) | `/snap/bin/chromium` | `158.0.8127.36` | Snap sandboxed; **prefer Playwright's cached Chromium** over snap for automation reliability |
| Playwright cache | `~/.cache/ms-playwright/` | `988 MB` (`chromium-1260`, `chromium_headless_shell-1260`, `1243`, `ffmpeg-1011/1013`) | Reusable by matching Playwright version |
| `ollama` | `/home/rax07/.local/bin/ollama` | Binary installed; daemon stopped | 1 local model cached: `qwen3.5:0.8b` (`1.3 GB`) |
| `python3 sqlite3` | stdlib | `3.46.1` | Built in (no `sqlite3` CLI installed) |
| Desktop tools | `/usr/bin/` | `ydotool`, `wl-copy`, `grim`, `gdbus` | Note: `grim` typically fails on GNOME/Mutter Wayland |

---

## 2. Missing / Unavailable Tools & Services

| Tool / Service | Current State | Impact | Mitigation / Action Required |
| --- | --- | --- | --- |
| `docker` / `docker-compose` / `podman` | **NOT installed** | Cannot run `docker-compose.yml` locally yet | Optional install later; Phase 1–7 work natively via `uv` + `npm` |
| `postgresql` (`psql`) + `pgvector` | **NOT installed** | Production DB engine unavailable locally | Use SQLAlchemy/Alembic repository abstraction supporting SQLite WAL (`lite`) and PostgreSQL+pgvector (`full`) |
| `redis-server` | **NOT installed** | Redis/Celery broker unavailable locally | Use persistent DB-backed asyncio worker in `lite`; Redis+Celery in `full` |
| `nginx` | **NOT installed** | Reverse proxy not present locally | Not needed for localhost dev; documented for production deployment |
| `llama-server` / `llama-cli` / `vllm` | **NOT installed** | No direct llama.cpp/vLLM binary locally | Adapters remain implemented via OpenAI-compatible HTTP endpoints; no local vLLM possible without GPU |
| `nvidia-smi` / `rocm-smi` | **NOT installed** | No GPU acceleration | CPU-only local fallback + cloud-first routing |
| `xdotool` / `wtype` / `wmctrl` / `slurp` / `gnome-screenshot` / `xclip` | **NOT installed** | Limited legacy X11/wlroots desktop tooling | Use `xdg-desktop-portal` (`gdbus`/D-Bus) and `ydotool` where permitted; report denials cleanly |
| `pnpm` / `yarn` / `poetry` / `conda` | **NOT installed** | None | Use `uv` (Python) and `npm` (Node.js) |
| `sqlite3` CLI | **NOT installed** | Minor convenience only | Python `sqlite3` module works natively |
| AI Provider API Keys | **None in shell env** (only checked key names) | Cloud providers cannot execute live calls until configured | Encrypted workspace credential store + `.env` setup in Milestone 3 |

---

## 3. Existing Network & Service State

- **DNS & HTTPS:** `pypi.org` and `registry.npmjs.org` reachable (`HTTP/2 200`).
- **Listening Ports:** None of `5432`, `6379`, `11434`, `8000`, `8080`, `3000`, `5173`, `7860`, `8888` are currently listening.
- **Systemd Services:** `docker`, `postgresql`, `redis-server`, `redis`, `ollama` are inactive / not enabled.

---

## 4. Planned Application Dependency Stack (To Be Installed After Approval)

> Exact compatible versions will be pinned and locked (`uv.lock` and `package-lock.json`) during Milestone 1 implementation.

### Backend (`Python 3.12` via `uv`)
- **Core API:** `fastapi`, `uvicorn[standard]`, `pydantic`, `pydantic-settings`, `websockets`, `python-multipart`
- **Database & Migrations:** `sqlalchemy[asyncio]`, `alembic`, `aiosqlite` (`lite`), `asyncpg` + `pgvector` (`full` optional extra)
- **HTTP & Resilience:** `httpx`, `tenacity`
- **Security & Auth:** `cryptography` (Fernet/AES-GCM envelope encryption), `argon2-cffi` (password hashing), `pyjwt`
- **System Telemetry:** `psutil` (RAM/CPU guard for lazy Ollama/Chromium loading)
- **Testing & Quality:** `pytest`, `pytest-asyncio`, `ruff`, `mypy`
- **Phase-Gated Extras (install only in their milestone):**
  - Providers (Milestone 3): `openai`, `google-genai`, `anthropic` (or raw `httpx` normalized adapters where cleaner; DeepSeek/Mistral/local via OpenAI-compatible HTTP)
  - Browser (Milestone 6): `playwright` (reusing existing `~/.cache/ms-playwright` binaries where version-compatible)
  - Knowledge/Docs (Milestone 9): `pypdf`, `beautifulsoup4`, `trafilatura`
  - Memory Embeddings (Milestone 8): pluggable remote/local embedding adapter (avoid pulling heavy PyTorch on this 6.2 GiB RAM CPU-only laptop!)
  - Full Worker Extra: `celery`, `redis`

### Frontend (`Node.js 20.20.2` via `npm`)
- `next` (App Router), `react`, `react-dom`, `typescript`
- `tailwindcss`, `framer-motion` (restrained animations)
- `lucide-react` (crisp icons)
- `zod` (runtime API payload validation)

---

## 5. Compatibility Risks

1. **Python 3.14 Wheel Lag:** Ubuntu 26.04 defaults to Python `3.14.4`. Using `uv` to pin `.venv` to **`3.12.16`** prevents build failures for binary packages (`asyncpg`, `cryptography`, `playwright`).
2. **Playwright Cache Alignment:** The cached Chromium (`1260`) is paired with a specific Playwright release; installing a mismatched Playwright version may try to download another ~250–400 MB browser binary. Pin/check before download.
3. **PyTorch / Heavy ML Avoidance:** Do **not** install `torch`, `transformers`, or `sentence-transformers` into the core backend environment on this laptop—disk/RAM cost is excessive without a GPU. Use HTTP embedding endpoints or tiny ONNX/Ollama embeddings lazily.
4. **Snap Chromium Permissions:** `/snap/bin/chromium` has strict confinement; Playwright automation should use Playwright's own Chromium binary under `~/.cache/ms-playwright`.
