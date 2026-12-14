-- ACB reference schema v1; SQLite. Production hosts must add authorization,
-- migrations, search projections, artifact storage, durable scheduler and quotas.
PRAGMA foreign_keys = ON;
CREATE TABLE IF NOT EXISTS memory (
    id TEXT PRIMARY KEY,
    owner_id TEXT NOT NULL, project_id TEXT NOT NULL, group_id TEXT NOT NULL,
    category TEXT NOT NULL, title TEXT NOT NULL, summary TEXT NOT NULL,
    content TEXT NOT NULL, kind TEXT NOT NULL CHECK(kind IN ('fact','constraint','decision','preference','experience','hypothesis')),
    sources_json TEXT NOT NULL DEFAULT '[]', tags_json TEXT NOT NULL DEFAULT '[]',
    status TEXT NOT NULL DEFAULT 'active' CHECK(status IN ('active','superseded','deleted')),
    version INTEGER NOT NULL CHECK(version >= 1), user_locked INTEGER NOT NULL DEFAULT 0 CHECK(user_locked IN (0,1)),
    created_by TEXT NOT NULL, created_at TEXT NOT NULL, updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS memory_scope ON memory(owner_id,project_id,group_id,status,category);
CREATE TABLE IF NOT EXISTS memory_version (
    memory_id TEXT NOT NULL REFERENCES memory(id) ON DELETE CASCADE,
    version INTEGER NOT NULL, snapshot_json TEXT NOT NULL, actor TEXT NOT NULL,
    reason TEXT NOT NULL, created_at TEXT NOT NULL,
    PRIMARY KEY(memory_id,version)
);
CREATE TABLE IF NOT EXISTS memory_link (
    from_id TEXT NOT NULL REFERENCES memory(id) ON DELETE CASCADE,
    to_id TEXT NOT NULL REFERENCES memory(id) ON DELETE CASCADE,
    relation TEXT NOT NULL, PRIMARY KEY(from_id,to_id,relation)
);
CREATE TABLE IF NOT EXISTS public_event (
    owner_id TEXT NOT NULL, project_id TEXT NOT NULL, group_id TEXT NOT NULL,
    seq INTEGER NOT NULL CHECK(seq >= 1), event_id TEXT NOT NULL UNIQUE,
    actor TEXT NOT NULL, type TEXT NOT NULL, payload_json TEXT NOT NULL,
    round_id TEXT, idempotency_key TEXT NOT NULL, created_at TEXT NOT NULL,
    schema_version INTEGER NOT NULL DEFAULT 1,
    PRIMARY KEY(owner_id,project_id,group_id,seq),
    UNIQUE(owner_id,project_id,group_id,actor,idempotency_key)
);
CREATE TABLE IF NOT EXISTS public_snapshot (
    owner_id TEXT NOT NULL, project_id TEXT NOT NULL, group_id TEXT NOT NULL,
    through_seq INTEGER NOT NULL, projection_json TEXT NOT NULL,
    PRIMARY KEY(owner_id,project_id,group_id,through_seq)
);
CREATE TABLE IF NOT EXISTS session (
    id TEXT PRIMARY KEY, owner_id TEXT NOT NULL, project_id TEXT NOT NULL, group_id TEXT NOT NULL,
    model_config_ref TEXT, private_context_ref TEXT, last_seen_seq INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS fork (
    id TEXT PRIMARY KEY, parent_id TEXT NOT NULL REFERENCES session(id),
    goal TEXT NOT NULL, snapshot_json TEXT NOT NULL, limits_json TEXT NOT NULL,
    status TEXT NOT NULL CHECK(status IN ('queued','running','succeeded','failed','cancelled','closed')),
    result_json TEXT, result_version INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL, closed_at TEXT
);
CREATE INDEX IF NOT EXISTS fork_parent ON fork(parent_id,status);
CREATE TABLE IF NOT EXISTS collaboration_round (
    id TEXT PRIMARY KEY, owner_id TEXT NOT NULL, project_id TEXT NOT NULL, group_id TEXT NOT NULL,
    phase TEXT NOT NULL, version INTEGER NOT NULL DEFAULT 1, input_seq INTEGER NOT NULL,
    plan_json TEXT NOT NULL, budget_json TEXT NOT NULL, deadline TEXT
);
CREATE TABLE IF NOT EXISTS collaboration_task (
    id TEXT PRIMARY KEY, round_id TEXT NOT NULL REFERENCES collaboration_round(id),
    assignee TEXT REFERENCES session(id), phase TEXT NOT NULL, status TEXT NOT NULL,
    version INTEGER NOT NULL DEFAULT 1, spec_json TEXT NOT NULL,
    result_json TEXT, lease_until TEXT, fencing_token INTEGER NOT NULL DEFAULT 0
);
