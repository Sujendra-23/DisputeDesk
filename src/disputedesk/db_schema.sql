-- Application tables; LangGraph owns its separate checkpoint migrations.
CREATE TABLE IF NOT EXISTS cases (
    case_id TEXT PRIMARY KEY,
    dispute_id TEXT NOT NULL,
    reason_code TEXT NOT NULL,
    amount NUMERIC(12, 2) NOT NULL CHECK (amount >= 0),
    status TEXT NOT NULL DEFAULT 'new',
    thread_id TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS run_events (
    id BIGSERIAL PRIMARY KEY,
    thread_id TEXT NOT NULL,
    ts TIMESTAMPTZ NOT NULL DEFAULT now(),
    type TEXT NOT NULL,
    payload JSONB NOT NULL
);
CREATE INDEX IF NOT EXISTS run_events_thread_id_id ON run_events(thread_id, id);

CREATE TABLE IF NOT EXISTS merchant_prefs (
    key TEXT PRIMARY KEY,
    value JSONB NOT NULL,
    source TEXT NOT NULL,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS customer_profiles (
    customer_key TEXT PRIMARY KEY,
    first_seen TIMESTAMPTZ NOT NULL DEFAULT now(),
    disputes_total INTEGER NOT NULL DEFAULT 0,
    disputes_lost_by_customer INTEGER NOT NULL DEFAULT 0,
    last_dispute_at TIMESTAMPTZ,
    source TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS case_outcomes (
    dispute_id TEXT PRIMARY KEY,
    reason_code TEXT NOT NULL,
    amount NUMERIC(12, 2) NOT NULL CHECK (amount >= 0),
    strategy TEXT NOT NULL,
    decision TEXT NOT NULL CHECK (decision IN ('fight', 'accept')),
    evidence_keys TEXT[] NOT NULL DEFAULT '{}',
    features JSONB NOT NULL DEFAULT '{}',
    outcome TEXT NOT NULL CHECK (outcome IN ('won', 'lost', 'accepted')),
    source TEXT NOT NULL,
    recorded_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS memory_audit (
    id BIGSERIAL PRIMARY KEY,
    ts TIMESTAMPTZ NOT NULL DEFAULT now(),
    table_name TEXT NOT NULL,
    key TEXT NOT NULL,
    source TEXT NOT NULL,
    accepted BOOLEAN NOT NULL,
    reason TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS used_approval_tokens (
    token_sha256 TEXT PRIMARY KEY,
    thread_id TEXT NOT NULL,
    used_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- Phase 5 (F4 memory): verified case features, joined later with the portal verdict.
ALTER TABLE cases ADD COLUMN IF NOT EXISTS customer_key TEXT;
ALTER TABLE cases ADD COLUMN IF NOT EXISTS strategy TEXT;
ALTER TABLE cases ADD COLUMN IF NOT EXISTS decision TEXT;
ALTER TABLE cases ADD COLUMN IF NOT EXISTS evidence_keys TEXT[];
ALTER TABLE cases ADD COLUMN IF NOT EXISTS features JSONB;
ALTER TABLE case_outcomes ADD COLUMN IF NOT EXISTS customer_key TEXT;
