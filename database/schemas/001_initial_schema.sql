-- ============================================================================
-- AI HARVEST — Initial Relational Schema Blueprint (PostgreSQL 16+ / pgvector)
-- Status: DESIGN BLUEPRINT (Phase 0) — NOT yet applied to any database.
-- Dual-profile note:
--   SQLAlchemy + Alembic migrations in Milestone 1 will target both:
--     1. SQLite 3 (WAL) for `lite` laptop profile (vectors stored as BLOB)
--     2. PostgreSQL + pgvector for `full` production profile
-- ============================================================================

CREATE EXTENSION IF NOT EXISTS pgcrypto;
CREATE EXTENSION IF NOT EXISTS vector;

-- --- Organizations, Users & Multi-Tenant Workspaces ---

CREATE TABLE organizations (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    name            TEXT NOT NULL,
    slug            TEXT NOT NULL UNIQUE,
    plan_tier       TEXT NOT NULL DEFAULT 'personal',
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE users (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    email           TEXT NOT NULL UNIQUE,
    display_name    TEXT NOT NULL,
    password_hash   TEXT NOT NULL,               -- argon2id
    is_active       BOOLEAN NOT NULL DEFAULT TRUE,
    is_superadmin   BOOLEAN NOT NULL DEFAULT FALSE,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE workspaces (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id UUID NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
    name            TEXT NOT NULL,
    slug            TEXT NOT NULL,
    execution_mode  TEXT NOT NULL DEFAULT 'approval_required',
    routing_mode    TEXT NOT NULL DEFAULT 'auto',
    privacy_policy  TEXT NOT NULL DEFAULT 'cloud_allowed',
    settings_json   JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (organization_id, slug)
);

CREATE TABLE workspace_members (
    workspace_id    UUID NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
    user_id         UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    role            TEXT NOT NULL,               -- owner | admin | member | viewer
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (workspace_id, user_id)
);

-- --- Encrypted Credential Vault ---

CREATE TABLE secret_credentials (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    workspace_id    UUID NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
    name            TEXT NOT NULL,
    kind            TEXT NOT NULL,               -- provider_api_key | integration_token
    ciphertext      BYTEA NOT NULL,              -- AES-GCM/Fernet encrypted
    masked_hint     TEXT NOT NULL,               -- e.g. sk-...9f2a
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (workspace_id, name)
);

-- --- Multi-Model Providers & Model Catalog ---

CREATE TABLE providers (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    workspace_id    UUID NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
    name            TEXT NOT NULL,
    provider_type   TEXT NOT NULL,               -- openai|gemini|anthropic|deepseek|mistral|ollama|llama_cpp|vllm|custom_http
    locality        TEXT NOT NULL,               -- cloud | local | custom_remote
    base_url        TEXT,
    credential_id   UUID REFERENCES secret_credentials(id) ON DELETE SET NULL,
    is_enabled      BOOLEAN NOT NULL DEFAULT TRUE,
    health_status   TEXT NOT NULL DEFAULT 'unknown',
    last_checked_at TIMESTAMPTZ,
    config_json     JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE models (
    id                      UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    provider_id             UUID NOT NULL REFERENCES providers(id) ON DELETE CASCADE,
    model_key               TEXT NOT NULL,
    display_name            TEXT NOT NULL,
    privacy_tier            TEXT NOT NULL DEFAULT 'cloud_standard',
    context_window          INTEGER NOT NULL DEFAULT 8192,
    max_output_tokens       INTEGER NOT NULL DEFAULT 2048,
    modalities_in           JSONB NOT NULL DEFAULT '["text"]'::jsonb,
    modalities_out          JSONB NOT NULL DEFAULT '["text"]'::jsonb,
    supports_tools          BOOLEAN NOT NULL DEFAULT FALSE,
    supports_streaming      BOOLEAN NOT NULL DEFAULT TRUE,
    supports_structured     BOOLEAN NOT NULL DEFAULT FALSE,
    estimated_ram_mib       INTEGER,
    cost_input_per_1m       NUMERIC(12, 6) DEFAULT 0,
    cost_output_per_1m      NUMERIC(12, 6) DEFAULT 0,
    is_available            BOOLEAN NOT NULL DEFAULT TRUE,
    metadata_json           JSONB NOT NULL DEFAULT '{}'::jsonb,
    UNIQUE (provider_id, model_key)
);

-- --- Conversations, Messages & Routing Decisions ---

CREATE TABLE conversations (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    workspace_id    UUID NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
    created_by      UUID REFERENCES users(id) ON DELETE SET NULL,
    title           TEXT NOT NULL DEFAULT 'New Conversation',
    project_id      UUID,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE messages (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    conversation_id UUID NOT NULL REFERENCES conversations(id) ON DELETE CASCADE,
    workspace_id    UUID NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
    role            TEXT NOT NULL,               -- user | assistant | system | tool
    content         TEXT NOT NULL,
    task_class      TEXT,                        -- A..H
    provider_id     UUID REFERENCES providers(id) ON DELETE SET NULL,
    model_key       TEXT,
    routing_json    JSONB,
    input_tokens    INTEGER DEFAULT 0,
    output_tokens   INTEGER DEFAULT 0,
    latency_ms      INTEGER,
    estimated_cost  NUMERIC(12, 6) DEFAULT 0,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- --- Tasks, Checkpoints, Agents & Verification ---

CREATE TABLE tasks (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    workspace_id    UUID NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
    conversation_id UUID REFERENCES conversations(id) ON DELETE SET NULL,
    parent_task_id  UUID REFERENCES tasks(id) ON DELETE SET NULL,
    created_by      UUID REFERENCES users(id) ON DELETE SET NULL,
    title           TEXT NOT NULL,
    objective       TEXT NOT NULL,
    task_class      TEXT NOT NULL,
    state           TEXT NOT NULL DEFAULT 'PENDING',
    routing_mode    TEXT NOT NULL DEFAULT 'auto',
    execution_mode  TEXT NOT NULL DEFAULT 'approval_required',
    idempotency_key TEXT,
    plan_json       JSONB NOT NULL DEFAULT '{}'::jsonb,
    result_json     JSONB,
    error_json      JSONB,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (workspace_id, idempotency_key)
);

CREATE TABLE task_steps (
    id                  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    task_id             UUID NOT NULL REFERENCES tasks(id) ON DELETE CASCADE,
    workspace_id        UUID NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
    step_order          INTEGER NOT NULL,
    agent_role          TEXT NOT NULL,
    title               TEXT NOT NULL,
    state               TEXT NOT NULL DEFAULT 'PENDING',
    side_effect_class   TEXT NOT NULL DEFAULT 'read_only',
    depends_on_json     JSONB NOT NULL DEFAULT '[]'::jsonb,
    input_snapshot      JSONB,
    output_snapshot     JSONB,
    error_json          JSONB,
    attempt             INTEGER NOT NULL DEFAULT 0,
    checkpoint_seq      BIGINT NOT NULL DEFAULT 0,
    started_at          TIMESTAMPTZ,
    completed_at        TIMESTAMPTZ
);

CREATE TABLE verification_records (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    workspace_id    UUID NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
    task_id         UUID NOT NULL REFERENCES tasks(id) ON DELETE CASCADE,
    step_id         UUID REFERENCES task_steps(id) ON DELETE CASCADE,
    check_type      TEXT NOT NULL,
    target          TEXT NOT NULL,
    passed          BOOLEAN NOT NULL,
    evidence_json   JSONB NOT NULL DEFAULT '[]'::jsonb,
    failure_reason  TEXT,
    verified_at     TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- --- Approvals & Append-Only Audit Log ---

CREATE TABLE approval_requests (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    workspace_id    UUID NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
    task_id         UUID REFERENCES tasks(id) ON DELETE CASCADE,
    step_id         UUID REFERENCES task_steps(id) ON DELETE CASCADE,
    requested_by    TEXT NOT NULL,
    action          TEXT NOT NULL,
    resource        TEXT NOT NULL,
    risk_level      TEXT NOT NULL,
    redacted_params JSONB NOT NULL DEFAULT '{}'::jsonb,
    status          TEXT NOT NULL DEFAULT 'pending', -- pending | approved | denied | expired
    decided_by      UUID REFERENCES users(id) ON DELETE SET NULL,
    decision_note   TEXT,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    decided_at      TIMESTAMPTZ
);

CREATE TABLE audit_logs (
    id              BIGSERIAL PRIMARY KEY,
    workspace_id    UUID NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
    actor_type      TEXT NOT NULL,               -- user | agent | system
    actor_id        TEXT NOT NULL,
    action          TEXT NOT NULL,
    resource        TEXT NOT NULL,
    decision        TEXT NOT NULL,
    risk_level      TEXT NOT NULL DEFAULT 'low',
    redacted_params JSONB NOT NULL DEFAULT '{}'::jsonb,
    result_status   TEXT NOT NULL,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- --- Persistent Memory & Knowledge Sources ---

CREATE TABLE memories (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    workspace_id    UUID NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
    project_id      UUID,
    memory_type     TEXT NOT NULL,               -- conversation|user_preference|project|task|knowledge|execution_history|agent_context
    content         TEXT NOT NULL,
    source_type     TEXT,
    source_ref      TEXT,
    confidence      REAL NOT NULL DEFAULT 1.0,
    importance      REAL NOT NULL DEFAULT 0.5,
    embedding       vector(1536),                -- nullable; backend-selectable dimension in migration
    metadata_json   JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE knowledge_sources (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    workspace_id    UUID NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
    project_id      UUID,
    title           TEXT NOT NULL,
    source_url      TEXT,
    source_kind     TEXT NOT NULL,               -- webpage | pdf | file | api
    content_hash    TEXT,
    confidence      REAL,
    metadata_json   JSONB NOT NULL DEFAULT '{}'::jsonb,
    indexed_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- --- Event Stream (WebSocket Replay) & Usage Metrics ---

CREATE TABLE realtime_events (
    seq             BIGSERIAL PRIMARY KEY,
    workspace_id    UUID NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
    task_id         UUID,
    event_type      TEXT NOT NULL,
    payload_json    JSONB NOT NULL,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE usage_records (
    id              BIGSERIAL PRIMARY KEY,
    workspace_id    UUID NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
    provider_id     UUID REFERENCES providers(id) ON DELETE SET NULL,
    model_key       TEXT,
    task_id         UUID REFERENCES tasks(id) ON DELETE SET NULL,
    input_tokens    INTEGER NOT NULL DEFAULT 0,
    output_tokens   INTEGER NOT NULL DEFAULT 0,
    latency_ms      INTEGER NOT NULL DEFAULT 0,
    estimated_cost  NUMERIC(12, 6) NOT NULL DEFAULT 0,
    succeeded       BOOLEAN NOT NULL,
    error_code      TEXT,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- --- Key Indexes ---
CREATE INDEX idx_tasks_workspace_state ON tasks (workspace_id, state, created_at DESC);
CREATE INDEX idx_task_steps_task ON task_steps (task_id, step_order);
CREATE INDEX idx_memories_workspace_type ON memories (workspace_id, memory_type);
CREATE INDEX idx_audit_workspace_time ON audit_logs (workspace_id, created_at DESC);
CREATE INDEX idx_events_workspace_seq ON realtime_events (workspace_id, seq);
CREATE INDEX idx_usage_workspace_time ON usage_records (workspace_id, created_at DESC);
