-- Initial schema for ai-chat
-- Applied automatically by the postgres container on first start.

CREATE EXTENSION IF NOT EXISTS "pgcrypto";  -- for gen_random_uuid()

-- ============================================================
-- conversations
-- ============================================================
CREATE TABLE IF NOT EXISTS conversations (
    id                 UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id            TEXT NOT NULL,
    title              TEXT,
    is_active          BOOLEAN NOT NULL DEFAULT TRUE,
    summary            TEXT,                       -- rolling summary of older turns
    summary_until_id   UUID,                       -- last message_id included in summary
    created_at         TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at         TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- ============================================================
-- messages
-- ============================================================
CREATE TABLE IF NOT EXISTS messages (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    conversation_id UUID NOT NULL REFERENCES conversations(id) ON DELETE CASCADE,
    role            TEXT NOT NULL,                       -- user | assistant | system
    content         TEXT NOT NULL,
    status          TEXT NOT NULL DEFAULT 'complete',    -- complete | cancelled
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- Hot path: load all messages for a conversation in order.
CREATE INDEX IF NOT EXISTS idx_messages_conv_created
    ON messages(conversation_id, created_at);

-- ============================================================
-- inference_logs
-- Write-heavy. Minimal indexes. No FKs to keep audit even if a
-- conversation/message is deleted.
-- ============================================================
CREATE TABLE IF NOT EXISTS inference_logs (
    id                  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    message_id          UUID NOT NULL UNIQUE,            -- idempotency key
    conversation_id     UUID,
    user_id             TEXT,

    model               TEXT NOT NULL,
    provider            TEXT NOT NULL,

    status              TEXT NOT NULL,                   -- success | error | cancelled
    error_type          TEXT,
    error_message       TEXT,

    latency_ms          INTEGER,
    ttft_ms             INTEGER,

    prompt_tokens       INTEGER,
    completion_tokens   INTEGER,
    total_tokens        INTEGER,

    metadata            JSONB NOT NULL DEFAULT '{}'::jsonb,

    request_started_at  TIMESTAMPTZ NOT NULL,
    created_at          TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_logs_created
    ON inference_logs(created_at DESC);
