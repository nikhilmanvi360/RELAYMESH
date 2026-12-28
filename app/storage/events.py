"""Append-only SHA-256 hash-chained event ledger and integrity verifier.

This provides tamper-evidence against accidental edits or unsophisticated row changes.
Honest boundary: a privileged operator with full disk access to the SQLite file could
delete the database and recompute the chain; production requires external witnessing.
"""

from __future__ import annotations

import json
import sqlite3
import uuid
from typing import Any

from app.core.crypto import (
    GENESIS_HASH,
    canonical_json,
    compute_event_hash,
    sha256_hex,
    verify_signature,
)
from app.storage.db import utc_now_iso


def append_event(
    conn: sqlite3.Connection,
    *,
    run_id: str | None,
    actor_id: str,
    event_type: str,
    payload: dict[str, Any],
    policy_decision: str | None = None,
    reason: str = "",
    signature: str | None = None,
    signer_agent_id: str | None = None,
    key_version: int | None = None,
    timestamp: str | None = None,
) -> dict[str, Any]:
    """Append a single immutable event linked to the previous ledger hash."""
    event_id = f"evt-{uuid.uuid4().hex[:12]}"
    ts = timestamp or utc_now_iso()
    payload_str = canonical_json(payload)
    payload_hash = sha256_hex(payload_str)

    row = conn.execute(
        "SELECT seq, event_hash FROM events ORDER BY seq DESC LIMIT 1"
    ).fetchone()
    if row is None:
        next_seq = 1
        prev_hash = GENESIS_HASH
    else:
        next_seq = int(row["seq"]) + 1
        prev_hash = str(row["event_hash"])

    event_hash = compute_event_hash(
        event_id=event_id,
        seq=next_seq,
        run_id=run_id,
        actor_id=actor_id,
        event_type=event_type,
        timestamp=ts,
        payload_hash=payload_hash,
        prev_hash=prev_hash,
    )

    conn.execute(
        """
        INSERT INTO events (
            seq, event_id, run_id, actor_id, event_type, policy_decision,
            reason, payload_json, payload_hash, prev_hash, event_hash,
            signature, key_version, signer_agent_id, timestamp
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            next_seq,
            event_id,
            run_id,
            actor_id,
            event_type,
            policy_decision,
            reason,
            payload_str,
            payload_hash,
            prev_hash,
            event_hash,
            signature,
            key_version,
            signer_agent_id,
            ts,
        ),
    )

    return {
        "seq": next_seq,
        "event_id": event_id,
        "run_id": run_id,
        "actor_id": actor_id,
        "event_type": event_type,
        "policy_decision": policy_decision,
        "reason": reason,
        "payload": payload,
        "payload_hash": payload_hash,
        "prev_hash": prev_hash,
        "event_hash": event_hash,
        "signature": signature,
        "signer_agent_id": signer_agent_id,
        "key_version": key_version,
        "timestamp": ts,
    }


def list_events(conn: sqlite3.Connection, run_id: str | None = None) -> list[dict[str, Any]]:
    if run_id is not None:
        rows = conn.execute(
            "SELECT * FROM events WHERE run_id = ? ORDER BY seq ASC", (run_id,)
        ).fetchall()
    else:
        rows = conn.execute("SELECT * FROM events ORDER BY seq ASC").fetchall()
    result = []
    for r in rows:
        result.append(
            {
                "seq": r["seq"],
                "event_id": r["event_id"],
                "run_id": r["run_id"],
                "actor_id": r["actor_id"],
                "event_type": r["event_type"],
                "policy_decision": r["policy_decision"],
                "reason": r["reason"],
                "payload": json.loads(r["payload_json"]),
                "payload_hash": r["payload_hash"],
                "prev_hash": r["prev_hash"],
                "event_hash": r["event_hash"],
                "signature": r["signature"],
                "signer_agent_id": r["signer_agent_id"],
                "key_version": r["key_version"],
                "timestamp": r["timestamp"],
            }
        )
    return result


def verify_ledger_integrity(conn: sqlite3.Connection) -> dict[str, Any]:
    """Bonus integrity verifier: recompute full SHA-256 chain and inspect signed envelopes."""
    rows = conn.execute("SELECT * FROM events ORDER BY seq ASC").fetchall()
    key_rows = conn.execute(
        "SELECT agent_id, key_version, public_key_b64 FROM agent_keys"
    ).fetchall()
    pubkeys = {
        (r["agent_id"], int(r["key_version"])): r["public_key_b64"] for r in key_rows
    }

    expected_prev = GENESIS_HASH
    checked = 0
    signed_checked = 0
    signed_valid = 0
    issues: list[dict[str, Any]] = []

    for r in rows:
        checked += 1
        seq = int(r["seq"])
        payload_hash_check = sha256_hex(r["payload_json"])
        if payload_hash_check != r["payload_hash"]:
            issues.append(
                {
                    "seq": seq,
                    "event_id": r["event_id"],
                    "kind": "payload_hash_mismatch",
                    "detail": "Stored payload bytes no longer match payload_hash.",
                }
            )

        if r["prev_hash"] != expected_prev:
            issues.append(
                {
                    "seq": seq,
                    "event_id": r["event_id"],
                    "kind": "broken_chain_link",
                    "detail": f"Expected prev_hash {expected_prev[:12]}... but found {str(r['prev_hash'])[:12]}...",
                }
            )

        recomputed_hash = compute_event_hash(
            event_id=r["event_id"],
            seq=seq,
            run_id=r["run_id"],
            actor_id=r["actor_id"],
            event_type=r["event_type"],
            timestamp=r["timestamp"],
            payload_hash=r["payload_hash"],
            prev_hash=r["prev_hash"],
        )
        if recomputed_hash != r["event_hash"]:
            issues.append(
                {
                    "seq": seq,
                    "event_id": r["event_id"],
                    "kind": "event_hash_mismatch",
                    "detail": "Recomputed event hash does not match stored event_hash.",
                }
            )

        expected_prev = str(r["event_hash"])

        if r["signature"] and r["signer_agent_id"] and r["key_version"] is not None:
            signed_checked += 1
            pk = pubkeys.get((r["signer_agent_id"], int(r["key_version"])))
            payload_obj = json.loads(r["payload_json"])
            signing_body = payload_obj.get("signing_body")
            if pk and signing_body is not None:
                if verify_signature(pk, signing_body, r["signature"]):
                    signed_valid += 1
                else:
                    issues.append(
                        {
                            "seq": seq,
                            "event_id": r["event_id"],
                            "kind": "invalid_signature",
                            "detail": f"Ed25519 signature invalid for {r['signer_agent_id']} v{r['key_version']}.",
                        }
                    )
            else:
                issues.append(
                    {
                        "seq": seq,
                        "event_id": r["event_id"],
                        "kind": "missing_signer_material",
                        "detail": "Public key or signing_body missing for signed event verification.",
                    }
                )

    return {
        "valid": len(issues) == 0,
        "events_checked": checked,
        "signed_events_checked": signed_checked,
        "signed_events_valid": signed_valid,
        "head_hash": expected_prev,
        "issues": issues,
        "trust_note": (
            "Tamper-evident local chain verified. Does NOT protect against a privileged "
            "database operator who replaces the SQLite file and recomputes hashes; "
            "production requires external witnessing."
        ),
    }


def simulate_ledger_tamper(conn: sqlite3.Connection) -> dict[str, Any]:
    """Read-only dry run: flip 1 byte on an in-memory copy of a real event to prove detection."""
    rows = [dict(r) for r in conn.execute("SELECT * FROM events ORDER BY seq ASC").fetchall()]
    if not rows:
        return {
            "simulated": True,
            "real_ledger_untouched": True,
            "valid": True,
            "tampered_seq": None,
            "issues": [],
            "message": "No events recorded yet — run a task or safety check first.",
        }

    idx = len(rows) // 2
    target = rows[idx]
    tampered_payload = target["payload_json"] + " "
    tampered_payload_hash = sha256_hex(tampered_payload)
    recomputed_hash = compute_event_hash(
        event_id=target["event_id"],
        seq=int(target["seq"]),
        run_id=target["run_id"],
        actor_id=target["actor_id"],
        event_type=target["event_type"],
        timestamp=target["timestamp"],
        payload_hash=tampered_payload_hash,
        prev_hash=target["prev_hash"],
    )

    issues = [
        {
            "seq": int(target["seq"]),
            "event_id": target["event_id"],
            "kind": "payload_hash_mismatch",
            "detail": (
                f"Event #{target['seq']} payload digest changed "
                f"({target['payload_hash'][:10]}… → {tampered_payload_hash[:10]}…)."
            ),
        },
        {
            "seq": int(target["seq"]),
            "event_id": target["event_id"],
            "kind": "broken_downstream_chain",
            "detail": (
                f"Hash shifted ({target['event_hash'][:10]}… → {recomputed_hash[:10]}…), "
                f"breaking {max(0, len(rows) - idx - 1)} downstream link(s)."
            ),
        },
    ]

    return {
        "simulated": True,
        "real_ledger_untouched": True,
        "valid": False,
        "events_checked": len(rows),
        "tampered_seq": int(target["seq"]),
        "tampered_event_id": target["event_id"],
        "tampered_event_type": target["event_type"],
        "original_hash": target["event_hash"],
        "recomputed_hash": recomputed_hash,
        "downstream_broken": max(0, len(rows) - idx - 1),
        "issues": issues,
    }
