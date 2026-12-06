CREATE TABLE IF NOT EXISTS bridges (
    tenant TEXT PRIMARY KEY
);
CREATE TABLE IF NOT EXISTS target (
    tenant TEXT NOT NULL,
    identity TEXT NOT NULL,
    document TEXT NOT NULL,
    version TEXT NOT NULL,
    PRIMARY KEY (tenant, identity)
);
CREATE TABLE IF NOT EXISTS migration (
    tenant TEXT NOT NULL,
    id TEXT NOT NULL,
    state TEXT NOT NULL,
    plan TEXT NOT NULL,
    approved_by TEXT,
    review TEXT,
    rollback_result TEXT,
    PRIMARY KEY (tenant, id)
);
CREATE TABLE IF NOT EXISTS journal (
    tenant TEXT NOT NULL,
    run_id TEXT NOT NULL,
    identity TEXT NOT NULL,
    prior_document TEXT,
    new_version TEXT NOT NULL,
    PRIMARY KEY (tenant, run_id, identity)
);
CREATE TABLE IF NOT EXISTS activity (
    tenant TEXT NOT NULL,
    id TEXT NOT NULL,
    run_id TEXT NOT NULL,
    code TEXT NOT NULL,
    at TEXT NOT NULL,
    PRIMARY KEY (tenant, id)
);
CREATE TABLE IF NOT EXISTS outbox (
    tenant TEXT NOT NULL,
    id TEXT NOT NULL,
    run_id TEXT NOT NULL,
    kind TEXT NOT NULL,
    state TEXT NOT NULL,
    PRIMARY KEY (tenant, id)
);
CREATE TABLE IF NOT EXISTS webhook_inbox (
    tenant TEXT NOT NULL,
    delivery TEXT NOT NULL,
    digest TEXT NOT NULL,
    document TEXT NOT NULL,
    received_at TEXT NOT NULL DEFAULT '',
    PRIMARY KEY (tenant, delivery)
);
CREATE TABLE IF NOT EXISTS identity_resolution (
    tenant TEXT NOT NULL,
    source_run TEXT NOT NULL,
    source_id TEXT NOT NULL,
    target_id TEXT NOT NULL,
    resolution_run TEXT NOT NULL,
    PRIMARY KEY (tenant, source_run)
);
