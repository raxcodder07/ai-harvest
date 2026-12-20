# DEPLOYMENT & OPERATIONS GUIDE — AI HARVEST

AI HARVEST is completely independent of Google Antigravity at runtime.

---

## 1. Local Laptop Profile (`lite` — Ubuntu 6.2 GiB RAM Default)

Uses SQLite 3 (WAL mode), in-process persistent `EventBus` + asyncio orchestration, strict RAM guards, and lazy model/browser loading.

```bash
cd /home/rax07/.gemini/antigravity/scratch/ai-harvest
cp .env.example .env  # set strong AI_HARVEST_MASTER_KEY & AI_HARVEST_JWT_SECRET
chmod 600 .env
uv sync --extra dev
uv run alembic upgrade head
(cd apps/frontend && npm install && npm run build)
./scripts/dev.sh
```

- **Backend API & OpenAPI Docs:** `http://127.0.0.1:8000/docs`
- **Frontend UI:** `http://127.0.0.1:3000`
- **WebSocket:** `ws://127.0.0.1:8000/ws/v1/events?workspace_id=...&token=...`

---

## 2. Production / Workstation Profile (`full`)

Requirements: Docker + Docker Compose, >=16 GiB RAM recommended, optional GPU host for vLLM/Ollama large models.

1. Set `AI_HARVEST_PROFILE=full`, `AI_HARVEST_ENV=production`, `POSTGRES_PASSWORD`, `DATABASE_URL=postgresql+asyncpg://...`, `REDIS_URL=redis://...`, and strong random `AI_HARVEST_MASTER_KEY` / `AI_HARVEST_JWT_SECRET`.
2. Start PostgreSQL (`pgvector/pgvector:pg16`) and Redis (`redis:7-alpine`) using `docker-compose.yml`.
3. Install optional PostgreSQL extras: `uv sync --extra postgres`.
4. Run `uv run alembic upgrade head`.
5. Serve behind Nginx with TLS termination and strict WebSocket upgrade headers (`Upgrade`, `Connection`).

---

## 3. Custom & Open-Weight Models (Including Kaggle)

- Local `ollama` (`qwen3.5:0.8b` cached on this laptop): start `ollama serve` only when RAM headroom >= `900 MiB`. Register provider type `ollama` pointing to `http://127.0.0.1:11434`.
- **Kaggle note:** Treat Kaggle GPU notebooks strictly as ephemeral development endpoints. Deploy models to a persistent OpenAI-compatible host (vLLM / llama.cpp server / cloud inference) and register as `vllm` or `custom_http` in the **Models** UI.
- Uncensored/abliterated models never receive escalated OS/tool permissions; all execution still passes through `PolicyEngine`.

---

## 4. Backup & Recovery

- **`lite`:** Back up `data/ai_harvest.db` (and preserve `AI_HARVEST_MASTER_KEY` separately — vaulted secrets cannot be decrypted without it!).
- **`full`:** Scheduled `pg_dump` + encrypted off-host backup.
- **Interrupted Tasks:** On restart, `TaskManager.recover_interrupted_on_startup()` marks any task left in `RUNNING`/`VERIFYING`/`RETRYING` as `INTERRUPTED` so non-idempotent side effects are never silently replayed.
