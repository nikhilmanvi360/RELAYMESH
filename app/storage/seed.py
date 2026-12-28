"""Clean database bootstrap and real agent/owner registry (zero demo data)."""

from __future__ import annotations

import base64
import json
import sqlite3
from typing import Any

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

from app.core.config import Settings, get_settings
from app.core.crypto import ensure_agent_keyfile, public_key_fingerprint
from app.storage.db import db_session, init_db, reset_db_file, utc_now_iso
from app.storage.events import append_event


def validate_ed25519_public_key(public_key_b64: str) -> str:
    """Validate raw base64-encoded 32-byte Ed25519 public key and return its fingerprint."""
    try:
        raw = base64.b64decode(public_key_b64.strip().encode("ascii"), validate=True)
        if len(raw) != 32:
            raise ValueError("Ed25519 public key must decode to exactly 32 raw bytes.")
        Ed25519PublicKey.from_public_bytes(raw)
        return public_key_fingerprint(public_key_b64.strip())
    except Exception as exc:
        raise ValueError(f"Invalid Ed25519 public_key_b64: {exc}") from exc


def seed_database(
    settings: Settings | None = None,
    *,
    reset: bool = False,
) -> dict[str, Any]:
    """Initialize an empty SQLite database ready for real agent registration.

    No demo owners, fake agents, or fabricated calibration scores are inserted.
    """
    cfg = settings or get_settings()
    db_path = cfg.resolve_db_path()
    key_dir = cfg.resolve_key_dir()
    key_dir.mkdir(parents=True, exist_ok=True)

    if reset:
        reset_db_file(db_path)
    else:
        init_db(db_path)

    with db_session(db_path) as conn:
        agent_count = int(conn.execute("SELECT COUNT(*) FROM agents").fetchone()[0])
        if reset:
            append_event(
                conn,
                run_id=None,
                actor_id="system",
                event_type="system.initialized",
                policy_decision="allow",
                reason="Clean empty network initialized; ready for real agent registration.",
                payload={"agents": 0, "demo_data": False, "external_side_effects": "disabled"},
                timestamp=utc_now_iso(),
            )
    return {
        "status": "reset" if reset else "ready",
        "db_path": str(db_path),
        "key_dir": str(key_dir),
        "agents_count": agent_count,
    }


def register_owner(
    conn: sqlite3.Connection,
    *,
    owner_id: str,
    display_label: str,
    notes: str = "",
    is_demo: bool = False,
) -> dict[str, Any]:
    now = utc_now_iso()
    conn.execute(
        """
        INSERT INTO owners (id, display_label, is_demo, notes, created_at)
        VALUES (?, ?, ?, ?, ?)
        ON CONFLICT(id) DO UPDATE SET
            display_label = excluded.display_label,
            notes = excluded.notes
        """,
        (owner_id, display_label, 1 if is_demo else 0, notes, now),
    )
    row = conn.execute("SELECT * FROM owners WHERE id = ?", (owner_id,)).fetchone()
    return {
        "id": row["id"],
        "display_label": row["display_label"],
        "is_demo": bool(row["is_demo"]),
        "notes": row["notes"],
        "created_at": row["created_at"],
    }


def list_owners(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    rows = conn.execute("SELECT * FROM owners ORDER BY created_at ASC").fetchall()
    return [
        {
            "id": r["id"],
            "display_label": r["display_label"],
            "is_demo": bool(r["is_demo"]),
            "notes": r["notes"],
            "created_at": r["created_at"],
        }
        for r in rows
    ]


def register_agent(
    conn: sqlite3.Connection,
    *,
    agent_id: str,
    owner_id: str,
    owner_label: str | None = None,
    display_name: str,
    role_hint: str = "general",
    description: str = "",
    runtime_label: str = "external-http-worker",
    endpoint_url: str = "",
    avatar_style: str = "scout",
    capabilities: list[str],
    allowed_actions: list[str],
    denied_actions: list[str],
    data_boundary: str = "sandboxed-task-inputs",
    max_payload_bytes: int = 65536,
    max_tool_calls: int = 12,
    public_key_b64: str | None = None,
    generate_local_key: bool = False,
    is_attack_fixture: bool = False,
    settings: Settings | None = None,
) -> dict[str, Any]:
    """Register a real agent with either a caller-supplied Ed25519 public key or a local keyfile."""
    cfg = settings or get_settings()

    existing = conn.execute("SELECT id FROM agents WHERE id = ?", (agent_id,)).fetchone()
    if existing is not None:
        raise ValueError(f"Agent '{agent_id}' is already registered.")

    # Auto-create owner row if not already registered
    owner_row = conn.execute("SELECT id FROM owners WHERE id = ?", (owner_id,)).fetchone()
    if owner_row is None:
        register_owner(
            conn,
            owner_id=owner_id,
            display_label=owner_label or owner_id,
            is_demo=is_attack_fixture,
        )

    key_file_path: str | None = None
    if public_key_b64:
        pub_b64 = public_key_b64.strip()
        fingerprint = validate_ed25519_public_key(pub_b64)
    elif generate_local_key:
        kp = ensure_agent_keyfile(cfg.resolve_key_dir(), agent_id, 1)
        pub_b64 = kp.public_key_b64
        fingerprint = kp.fingerprint
        key_file_path = str(cfg.resolve_key_dir() / f"{agent_id}.v1.json")
    else:
        raise ValueError(
            "Provide public_key_b64 (recommended BYO Ed25519 key) or set generate_local_key=True."
        )

    now = utc_now_iso()
    conn.execute(
        """
        INSERT INTO agents (
            id, owner_id, display_name, role_hint, description, runtime_label,
            endpoint_url, avatar_style, capabilities_json, allowed_actions_json,
            denied_actions_json, data_boundary, max_payload_bytes, max_tool_calls,
            status, is_attack_fixture, public_key_b64, key_fingerprint, key_version, created_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'active', ?, ?, ?, 1, ?)
        """,
        (
            agent_id,
            owner_id,
            display_name,
            role_hint,
            description,
            runtime_label,
            endpoint_url,
            avatar_style,
            json.dumps(sorted(set(capabilities))),
            json.dumps(sorted(set(allowed_actions))),
            json.dumps(sorted(set(denied_actions))),
            data_boundary,
            int(max_payload_bytes),
            int(max_tool_calls),
            1 if is_attack_fixture else 0,
            pub_b64,
            fingerprint,
            now,
        ),
    )
    conn.execute(
        """
        INSERT INTO agent_keys (
            agent_id, key_version, public_key_b64, key_fingerprint, status, created_at
        ) VALUES (?, 1, ?, ?, 'active', ?)
        """,
        (agent_id, pub_b64, fingerprint, now),
    )

    append_event(
        conn,
        run_id=None,
        actor_id=owner_id,
        event_type="agent.registered",
        policy_decision="allow",
        reason=f"Registered agent '{agent_id}' ({display_name}) with Ed25519 key {fingerprint}.",
        payload={
            "agent_id": agent_id,
            "owner_id": owner_id,
            "role_hint": role_hint,
            "capabilities": sorted(set(capabilities)),
            "allowed_actions": sorted(set(allowed_actions)),
            "data_boundary": data_boundary,
            "key_fingerprint": fingerprint,
            "key_mode": "byo_pubkey" if public_key_b64 else "local_keyfile",
            "is_attack_fixture": is_attack_fixture,
        },
        timestamp=now,
    )

    agent = fetch_agent_row(conn, agent_id)
    assert agent is not None
    if key_file_path:
        agent["local_key_file"] = key_file_path
    return agent


def update_agent_status(
    conn: sqlite3.Connection,
    *,
    agent_id: str,
    status: str,
    reason: str = "Operator status update",
    actor_id: str = "operator",
) -> dict[str, Any]:
    if status not in {"active", "suspended", "revoked"}:
        raise ValueError("status must be active, suspended, or revoked.")
    agent = fetch_agent_row(conn, agent_id)
    if agent is None:
        raise LookupError(f"Agent '{agent_id}' not found.")
    conn.execute("UPDATE agents SET status = ? WHERE id = ?", (status, agent_id))
    if status == "revoked":
        conn.execute(
            "UPDATE agent_keys SET status = 'revoked', retired_at = ? WHERE agent_id = ? AND status = 'active'",
            (utc_now_iso(), agent_id),
        )
    append_event(
        conn,
        run_id=None,
        actor_id=actor_id,
        event_type=f"agent.{status}",
        policy_decision="allow",
        reason=reason,
        payload={"agent_id": agent_id, "previous_status": agent["status"], "new_status": status},
        timestamp=utc_now_iso(),
    )
    return fetch_agent_row(conn, agent_id)  # type: ignore[return-value]


def rotate_agent_key(
    conn: sqlite3.Connection,
    *,
    agent_id: str,
    public_key_b64: str | None = None,
    generate_local_key: bool = False,
    reason: str = "Key rotation",
    settings: Settings | None = None,
) -> dict[str, Any]:
    cfg = settings or get_settings()
    agent = fetch_agent_row(conn, agent_id)
    if agent is None:
        raise LookupError(f"Agent '{agent_id}' not found.")

    next_ver = int(agent["key_version"]) + 1
    key_file_path: str | None = None
    if public_key_b64:
        pub_b64 = public_key_b64.strip()
        fingerprint = validate_ed25519_public_key(pub_b64)
    elif generate_local_key:
        kp = ensure_agent_keyfile(cfg.resolve_key_dir(), agent_id, next_ver)
        pub_b64 = kp.public_key_b64
        fingerprint = kp.fingerprint
        key_file_path = str(cfg.resolve_key_dir() / f"{agent_id}.v{next_ver}.json")
    else:
        raise ValueError("Provide public_key_b64 or set generate_local_key=True.")

    now = utc_now_iso()
    conn.execute(
        "UPDATE agent_keys SET status = 'retired', retired_at = ? WHERE agent_id = ? AND status = 'active'",
        (now, agent_id),
    )
    conn.execute(
        """
        INSERT INTO agent_keys (
            agent_id, key_version, public_key_b64, key_fingerprint, status, created_at
        ) VALUES (?, ?, ?, ?, 'active', ?)
        """,
        (agent_id, next_ver, pub_b64, fingerprint, now),
    )
    conn.execute(
        "UPDATE agents SET public_key_b64 = ?, key_fingerprint = ?, key_version = ? WHERE id = ?",
        (pub_b64, fingerprint, next_ver, agent_id),
    )
    append_event(
        conn,
        run_id=None,
        actor_id=agent["owner_id"],
        event_type="agent.key_rotated",
        policy_decision="allow",
        reason=f"Rotated '{agent_id}' key to v{next_ver} ({fingerprint}). Prior key retired.",
        payload={
            "agent_id": agent_id,
            "previous_version": agent["key_version"],
            "new_version": next_ver,
            "new_fingerprint": fingerprint,
            "reason": reason,
        },
        timestamp=now,
    )
    updated = fetch_agent_row(conn, agent_id)
    assert updated is not None
    if key_file_path:
        updated["local_key_file"] = key_file_path
    return updated


def fetch_agent_row(conn: sqlite3.Connection, agent_id: str) -> dict[str, Any] | None:
    row = conn.execute(
        """
        SELECT a.*, o.display_label AS owner_label
        FROM agents a
        JOIN owners o ON o.id = a.owner_id
        WHERE a.id = ?
        """,
        (agent_id,),
    ).fetchone()
    if row is None:
        return None
    return _deserialize_agent(row)


def list_agent_rows(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    rows = conn.execute(
        """
        SELECT a.*, o.display_label AS owner_label
        FROM agents a
        JOIN owners o ON o.id = a.owner_id
        ORDER BY a.is_attack_fixture ASC, a.created_at ASC, a.display_name ASC
        """
    ).fetchall()
    return [_deserialize_agent(r) for r in rows]


def _deserialize_agent(row: sqlite3.Row) -> dict[str, Any]:
    return {
        "id": row["id"],
        "owner_id": row["owner_id"],
        "owner_label": row["owner_label"],
        "display_name": row["display_name"],
        "role_hint": row["role_hint"],
        "description": row["description"],
        "runtime_label": row["runtime_label"],
        "endpoint_url": row["endpoint_url"],
        "avatar_style": row["avatar_style"],
        "capabilities": json.loads(row["capabilities_json"]),
        "allowed_actions": json.loads(row["allowed_actions_json"]),
        "denied_actions": json.loads(row["denied_actions_json"]),
        "data_boundary": row["data_boundary"],
        "max_payload_bytes": int(row["max_payload_bytes"]),
        "max_tool_calls": int(row["max_tool_calls"]),
        "status": row["status"],
        "is_attack_fixture": bool(row["is_attack_fixture"]),
        "public_key_b64": row["public_key_b64"],
        "key_fingerprint": row["key_fingerprint"],
        "key_version": int(row["key_version"]),
        "created_at": row["created_at"],
    }
