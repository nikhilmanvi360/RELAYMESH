"""SQLite connection management, schema initialization, and safe reset helpers."""

from __future__ import annotations

import sqlite3
import threading
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterator

_SCHEMA_LOCK = threading.Lock()


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


SCHEMA_SQL = """
PRAGMA foreign_keys = ON;
PRAGMA journal_mode = WAL;
PRAGMA busy_timeout = 5000;

CREATE TABLE IF NOT EXISTS owners (
    id TEXT PRIMARY KEY,
    display_label TEXT NOT NULL,
    is_demo INTEGER NOT NULL DEFAULT 1,
    notes TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS agents (
    id TEXT PRIMARY KEY,
    owner_id TEXT NOT NULL,
    display_name TEXT NOT NULL,
    role_hint TEXT NOT NULL,
    description TEXT NOT NULL,
    runtime_label TEXT NOT NULL,
    endpoint_url TEXT NOT NULL DEFAULT '',
    avatar_style TEXT NOT NULL DEFAULT 'scout',
    capabilities_json TEXT NOT NULL,
    allowed_actions_json TEXT NOT NULL,
    denied_actions_json TEXT NOT NULL,
    data_boundary TEXT NOT NULL,
    max_payload_bytes INTEGER NOT NULL DEFAULT 65536,
    max_tool_calls INTEGER NOT NULL DEFAULT 10,
    status TEXT NOT NULL CHECK (status IN ('active', 'suspended', 'revoked')),
    is_attack_fixture INTEGER NOT NULL DEFAULT 0,
    public_key_b64 TEXT NOT NULL,
    key_fingerprint TEXT NOT NULL,
    key_version INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL,
    FOREIGN KEY (owner_id) REFERENCES owners(id)
);

CREATE TABLE IF NOT EXISTS agent_keys (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    agent_id TEXT NOT NULL,
    key_version INTEGER NOT NULL,
    public_key_b64 TEXT NOT NULL,
    key_fingerprint TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('active', 'retired', 'revoked')),
    created_at TEXT NOT NULL,
    retired_at TEXT,
    UNIQUE(agent_id, key_version),
    FOREIGN KEY (agent_id) REFERENCES agents(id)
);

CREATE TABLE IF NOT EXISTS tasks (
    id TEXT PRIMARY KEY,
    requester_id TEXT NOT NULL,
    title TEXT NOT NULL,
    objective TEXT NOT NULL,
    desired_output TEXT NOT NULL,
    required_slots_json TEXT NOT NULL,
    rubric_json TEXT NOT NULL,
    cards_json TEXT NOT NULL DEFAULT '[]',
    proposals_json TEXT NOT NULL DEFAULT '[]',
    data_boundary TEXT NOT NULL,
    max_budget_calls INTEGER NOT NULL DEFAULT 26,
    discovery_json TEXT,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS runs (
    id TEXT PRIMARY KEY,
    task_id TEXT NOT NULL,
    state TEXT NOT NULL,
    selected_team_json TEXT NOT NULL,
    current_stage TEXT,
    paused INTEGER NOT NULL DEFAULT 0,
    cancelled INTEGER NOT NULL DEFAULT 0,
    approved_by TEXT,
    approved_at TEXT,
    is_attack_run INTEGER NOT NULL DEFAULT 0,
    attack_type TEXT,
    attack_mode TEXT,
    version INTEGER NOT NULL DEFAULT 1,
    failure_reason TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    FOREIGN KEY (task_id) REFERENCES tasks(id)
);

CREATE TABLE IF NOT EXISTS leases (
    id TEXT PRIMARY KEY,
    run_id TEXT NOT NULL,
    stage TEXT NOT NULL CHECK (stage IN ('research', 'audit', 'compose')),
    stage_order INTEGER NOT NULL,
    agent_id TEXT NOT NULL,
    input_refs_json TEXT NOT NULL,
    allowed_actions_json TEXT NOT NULL,
    output_schema TEXT NOT NULL,
    idempotency_key TEXT NOT NULL UNIQUE,
    status TEXT NOT NULL CHECK (status IN ('pending', 'claimed', 'accepted', 'rejected', 'expired', 'revoked')),
    retry_count INTEGER NOT NULL DEFAULT 0,
    max_retries INTEGER NOT NULL DEFAULT 2,
    expires_at TEXT NOT NULL,
    claimed_at TEXT,
    completed_at TEXT,
    created_at TEXT NOT NULL,
    FOREIGN KEY (run_id) REFERENCES runs(id),
    FOREIGN KEY (agent_id) REFERENCES agents(id)
);

CREATE TABLE IF NOT EXISTS artifacts (
    id TEXT PRIMARY KEY,
    run_id TEXT NOT NULL,
    lease_id TEXT NOT NULL UNIQUE,
    stage TEXT NOT NULL,
    agent_id TEXT NOT NULL,
    schema_name TEXT NOT NULL,
    content_json TEXT NOT NULL,
    content_hash TEXT NOT NULL,
    created_at TEXT NOT NULL,
    FOREIGN KEY (run_id) REFERENCES runs(id),
    FOREIGN KEY (lease_id) REFERENCES leases(id),
    FOREIGN KEY (agent_id) REFERENCES agents(id)
);

CREATE TABLE IF NOT EXISTS events (
    seq INTEGER PRIMARY KEY AUTOINCREMENT,
    event_id TEXT NOT NULL UNIQUE,
    run_id TEXT,
    actor_id TEXT NOT NULL,
    event_type TEXT NOT NULL,
    policy_decision TEXT,
    reason TEXT NOT NULL DEFAULT '',
    payload_json TEXT NOT NULL,
    payload_hash TEXT NOT NULL,
    prev_hash TEXT NOT NULL,
    event_hash TEXT NOT NULL UNIQUE,
    signature TEXT,
    key_version INTEGER,
    signer_agent_id TEXT,
    timestamp TEXT NOT NULL
);

CREATE TRIGGER IF NOT EXISTS events_no_update
BEFORE UPDATE ON events
BEGIN
    SELECT RAISE(ABORT, 'events table is append-only; updates are forbidden');
END;

CREATE TRIGGER IF NOT EXISTS events_no_delete
BEFORE DELETE ON events
BEGIN
    SELECT RAISE(ABORT, 'events table is append-only; deletes are forbidden');
END;

CREATE TABLE IF NOT EXISTS used_nonces (
    nonce TEXT NOT NULL,
    agent_id TEXT NOT NULL,
    action TEXT NOT NULL,
    seen_at TEXT NOT NULL,
    PRIMARY KEY (agent_id, nonce)
);

CREATE TABLE IF NOT EXISTS evaluations (
    id TEXT PRIMARY KEY,
    run_id TEXT NOT NULL,
    artifact_id TEXT NOT NULL,
    evaluator_id TEXT NOT NULL,
    overall_status TEXT NOT NULL CHECK (overall_status IN ('pass', 'fail', 'uncertain', 'needs_review')),
    criteria_json TEXT NOT NULL,
    evidence_refs_json TEXT NOT NULL,
    confidence REAL NOT NULL,
    summary TEXT NOT NULL,
    created_at TEXT NOT NULL,
    FOREIGN KEY (run_id) REFERENCES runs(id),
    FOREIGN KEY (artifact_id) REFERENCES artifacts(id)
);

CREATE TABLE IF NOT EXISTS reviews (
    id TEXT PRIMARY KEY,
    run_id TEXT,
    task_id TEXT,
    reviewer_agent_id TEXT NOT NULL,
    reviewer_owner_id TEXT NOT NULL,
    subject_agent_id TEXT NOT NULL,
    subject_owner_id TEXT NOT NULL,
    rating REAL NOT NULL,
    comment TEXT NOT NULL,
    relationship_flags_json TEXT NOT NULL,
    disposition TEXT NOT NULL CHECK (disposition IN ('accepted', 'excluded', 'flagged')),
    exclusion_reason TEXT,
    is_attack_fixture INTEGER NOT NULL DEFAULT 0,
    attack_scenario TEXT,
    created_at TEXT NOT NULL,
    FOREIGN KEY (reviewer_agent_id) REFERENCES agents(id),
    FOREIGN KEY (subject_agent_id) REFERENCES agents(id)
);

CREATE TABLE IF NOT EXISTS reputation_entries (
    id TEXT PRIMARY KEY,
    agent_id TEXT NOT NULL,
    dimension TEXT NOT NULL CHECK (dimension IN ('quality', 'collaboration', 'policy_compliance', 'security_incident')),
    delta REAL NOT NULL,
    source_type TEXT NOT NULL,
    source_id TEXT NOT NULL,
    source_event_id TEXT,
    rule_version TEXT NOT NULL,
    confidence REAL NOT NULL,
    counts_as_sample INTEGER NOT NULL DEFAULT 0,
    reason TEXT NOT NULL,
    attack_scenario TEXT,
    created_at TEXT NOT NULL,
    FOREIGN KEY (agent_id) REFERENCES agents(id)
);

CREATE TRIGGER IF NOT EXISTS reputation_no_update
BEFORE UPDATE ON reputation_entries
BEGIN
    SELECT RAISE(ABORT, 'reputation_entries table is append-only; updates are forbidden');
END;

CREATE TRIGGER IF NOT EXISTS reputation_no_delete
BEFORE DELETE ON reputation_entries
BEGIN
    SELECT RAISE(ABORT, 'reputation_entries table is append-only; deletes are forbidden');
END;

CREATE TABLE IF NOT EXISTS attack_runs (
    id TEXT PRIMARY KEY,
    attack_type TEXT NOT NULL CHECK (attack_type IN ('impersonation', 'fake_reviews', 'bad_work')),
    report_json TEXT NOT NULL,
    network_outcome TEXT NOT NULL,
    is_active INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_events_run_id ON events(run_id, seq);
CREATE INDEX IF NOT EXISTS idx_leases_run_id ON leases(run_id, stage_order);
CREATE INDEX IF NOT EXISTS idx_leases_status_agent ON leases(status, agent_id);
CREATE INDEX IF NOT EXISTS idx_rep_agent_dim ON reputation_entries(agent_id, dimension);
CREATE INDEX IF NOT EXISTS idx_reviews_subject ON reviews(subject_agent_id);
"""


def connect(db_path: Path) -> sqlite3.Connection:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path), timeout=15.0, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    conn.execute("PRAGMA busy_timeout = 5000;")
    return conn


def init_db(db_path: Path) -> None:
    with _SCHEMA_LOCK:
        conn = connect(db_path)
        try:
            conn.executescript(SCHEMA_SQL)
            conn.commit()
        finally:
            conn.close()


def reset_db_file(db_path: Path) -> None:
    """Remove local disposable SQLite database files and recreate an empty schema."""
    with _SCHEMA_LOCK:
        for suffix in ("", "-wal", "-shm"):
            p = Path(f"{db_path}{suffix}")
            if p.exists():
                p.unlink()
    init_db(db_path)


@contextmanager
def db_session(db_path: Path) -> Iterator[sqlite3.Connection]:
    """Yield a transactional SQLite connection with foreign keys enabled."""
    conn = connect(db_path)
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()
