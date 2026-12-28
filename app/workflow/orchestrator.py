"""Core workflow orchestrator managing run state, leases, auth, evaluation, and controls.

Security invariants:
- Workers never access SQLite directly; they claim leases and submit signed envelopes.
- Every worker request is verified against the agent's registered active Ed25519 public key,
  lease ownership, expiry window, nonce uniqueness, idempotency key, payload bounds,
  and default-deny stage action scope.
- Pause blocks dispatch of the next stage immediately.
- Cancel is terminal and revokes pending/claimed leases.
"""

from __future__ import annotations

import json
import sqlite3
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any

from pydantic import ValidationError

from app.core.config import Settings, get_settings
from app.core.crypto import build_worker_signing_body, sha256_hex, verify_signature
from app.core.policy import check_runtime_actions
from app.core.schemas import (
    AuditReport,
    EvidencePacket,
    FinalBrief,
    RubricCriterion,
    SlotRequirement,
    TaskCreateRequest,
    WorkerClaimRequest,
    WorkerResultEnvelope,
)
from app.core.state_machine import assert_transition, is_terminal
from app.discovery.matcher import discover_team
from app.storage.db import utc_now_iso
from app.storage.events import append_event, list_events
from app.storage.fixtures import DEFAULT_RUBRIC, DEFAULT_SLOTS
from app.storage.seed import fetch_agent_row
from app.trust.evaluator import (
    _index_task_inputs,
    build_provenance_graph,
    evaluate_final_brief,
    persist_evaluations,
)
from app.trust.reputation import apply_run_reputation_updates, record_reputation_entry

STAGE_ORDER = ("research", "audit", "compose")
SLOT_FOR_STAGE = {
    "research": "researcher",
    "audit": "analyst",
    "compose": "editor",
}
SCHEMA_FOR_STAGE = {
    "research": EvidencePacket,
    "audit": AuditReport,
    "compose": FinalBrief,
}
LEASE_ALLOWED_ACTIONS = {
    "research": ["fixture:read_cards", "artifact:write_evidence_packet"],
    "audit": ["artifact:read_evidence_packet", "fixture:verify_card_id", "artifact:write_audit_report"],
    "compose": ["artifact:read_audit_report", "artifact:write_final_brief"],
}


class WorkflowError(Exception):
    def __init__(self, status_code: int, code: str, message: str, detail: dict[str, Any] | None = None) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.message = message
        self.detail = detail or {}


def _parse_iso(ts: str) -> datetime:
    return datetime.fromisoformat(ts.replace("Z", "+00:00"))


def create_task_and_discover(
    conn: sqlite3.Connection,
    req: TaskCreateRequest,
    *,
    requester_id: str = "operator",
    allow_premium: bool = True,
) -> dict[str, Any]:
    """Create a task with optional real evidence cards, run discovery, and persist rationale."""
    task_id = f"task-{uuid.uuid4().hex[:10]}"
    now = utc_now_iso()

    required_slots = req.required_slots or [SlotRequirement(**s) for s in DEFAULT_SLOTS]
    rubric = req.rubric or [RubricCriterion(**r) for r in DEFAULT_RUBRIC]
    cards = [c.model_dump() for c in req.cards]
    proposals = [p.model_dump() for p in req.proposals]

    discovery = discover_team(
        conn,
        task_id=task_id,
        required_slots=required_slots,
        data_boundary=req.data_boundary,
        allow_premium=allow_premium,
    )

    conn.execute(
        """
        INSERT INTO tasks (
            id, requester_id, title, objective, desired_output,
            required_slots_json, rubric_json, cards_json, proposals_json,
            data_boundary, max_budget_calls, discovery_json, created_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            task_id,
            requester_id,
            req.title,
            req.objective,
            req.desired_output,
            json.dumps([s.model_dump() for s in required_slots]),
            json.dumps([r.model_dump() for r in rubric]),
            json.dumps(cards),
            json.dumps(proposals),
            req.data_boundary,
            req.max_budget_calls,
            json.dumps(discovery.model_dump()),
            now,
        ),
    )

    append_event(
        conn,
        run_id=None,
        actor_id="matcher-v1",
        event_type="discovery.completed",
        policy_decision="allow" if discovery.team_complete else "deny",
        reason=(
            f"Selected team {discovery.selected_team}"
            if discovery.team_complete
            else f"Incomplete team; missing slots: {discovery.missing_slots}"
        ),
        payload={
            "task_id": task_id,
            "selected_team": discovery.selected_team,
            "team_complete": discovery.team_complete,
            "missing_slots": discovery.missing_slots,
            "cards_supplied": len(cards),
            "candidates_evaluated": len(discovery.candidates),
        },
        timestamp=now,
    )

    return {
        "task_id": task_id,
        "title": req.title,
        "objective": req.objective,
        "data_boundary": req.data_boundary,
        "rubric": [r.model_dump() for r in rubric],
        "cards_count": len(cards),
        "discovery": discovery.model_dump(),
        "created_at": now,
    }


def start_approved_run(
    conn: sqlite3.Connection,
    *,
    task_id: str,
    operator_id: str = "operator",
    approved_boundary: bool = True,
    notes: str = "",
    is_attack_run: bool = False,
    attack_type: str | None = None,
    attack_mode: str | None = None,
    lease_ttl_seconds: int = 180,
) -> dict[str, Any]:
    if not approved_boundary:
        raise WorkflowError(
            400,
            "boundary_not_approved",
            "Confirm the task boundary before starting.",
        )

    task_row = conn.execute("SELECT * FROM tasks WHERE id = ?", (task_id,)).fetchone()
    if task_row is None:
        raise WorkflowError(404, "task_not_found", f"Task '{task_id}' not found.")

    discovery = json.loads(task_row["discovery_json"] or "{}")
    if not discovery.get("team_complete"):
        raise WorkflowError(
            409,
            "incomplete_team",
            f"Cannot start run: missing eligible agents for {discovery.get('missing_slots', [])}.",
        )

    selected_team = dict(discovery["selected_team"])
    cards = json.loads(task_row["cards_json"] or "[]")
    proposals = json.loads(task_row["proposals_json"] or "[]")
    run_id = f"run-{uuid.uuid4().hex[:10]}"
    now = utc_now_iso()

    conn.execute(
        """
        INSERT INTO runs (
            id, task_id, state, selected_team_json, current_stage,
            paused, cancelled, approved_by, approved_at, is_attack_run,
            attack_type, attack_mode, version, created_at, updated_at
        ) VALUES (?, ?, 'running', ?, 'research', 0, 0, ?, ?, ?, ?, ?, 1, ?, ?)
        """,
        (
            run_id,
            task_id,
            json.dumps(selected_team),
            operator_id,
            now,
            1 if is_attack_run else 0,
            attack_type,
            attack_mode,
            now,
            now,
        ),
    )

    append_event(
        conn,
        run_id=run_id,
        actor_id=operator_id,
        event_type="run.approved",
        policy_decision="allow",
        reason=notes or "Operator approved autonomously matched team.",
        payload={
            "task_id": task_id,
            "selected_team": selected_team,
            "data_boundary": task_row["data_boundary"],
            "cards_count": len(cards),
            "attack_mode": attack_mode,
        },
        timestamp=now,
    )

    lease = _issue_lease(
        conn,
        run_id=run_id,
        stage="research",
        stage_order=1,
        agent_id=selected_team["researcher"],
        input_refs={
            "task_id": task_id,
            "title": task_row["title"],
            "objective": task_row["objective"],
            "cards": cards,
            "proposals": proposals,
            "attack_mode": attack_mode,
        },
        ttl_seconds=lease_ttl_seconds,
    )

    return get_run_detail(conn, run_id) | {"initial_lease": lease}


def _issue_lease(
    conn: sqlite3.Connection,
    *,
    run_id: str,
    stage: str,
    stage_order: int,
    agent_id: str,
    input_refs: dict[str, Any],
    ttl_seconds: int = 180,
    max_retries: int = 2,
) -> dict[str, Any]:
    lease_id = f"lease-{uuid.uuid4().hex[:10]}"
    now_dt = datetime.now(timezone.utc)
    now = now_dt.isoformat().replace("+00:00", "Z")
    expires_at = (now_dt + timedelta(seconds=ttl_seconds)).isoformat().replace("+00:00", "Z")
    idem_key = f"{run_id}:{stage}:v1"
    allowed_actions = LEASE_ALLOWED_ACTIONS[stage]
    schema_name = SCHEMA_FOR_STAGE[stage].__name__

    conn.execute(
        """
        INSERT INTO leases (
            id, run_id, stage, stage_order, agent_id, input_refs_json,
            allowed_actions_json, output_schema, idempotency_key,
            status, retry_count, max_retries, expires_at, created_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'pending', 0, ?, ?, ?)
        """,
        (
            lease_id,
            run_id,
            stage,
            stage_order,
            agent_id,
            json.dumps(input_refs),
            json.dumps(allowed_actions),
            schema_name,
            idem_key,
            max_retries,
            expires_at,
            now,
        ),
    )

    append_event(
        conn,
        run_id=run_id,
        actor_id="orchestrator",
        event_type="lease.dispatched",
        policy_decision="allow",
        reason=f"Dispatched '{stage}' lease to {agent_id}.",
        payload={
            "lease_id": lease_id,
            "stage": stage,
            "agent_id": agent_id,
            "allowed_actions": allowed_actions,
            "output_schema": schema_name,
            "idempotency_key": idem_key,
            "expires_at": expires_at,
        },
        timestamp=now,
    )

    return {
        "id": lease_id,
        "run_id": run_id,
        "stage": stage,
        "stage_order": stage_order,
        "agent_id": agent_id,
        "input_refs": input_refs,
        "allowed_actions": allowed_actions,
        "output_schema": schema_name,
        "idempotency_key": idem_key,
        "status": "pending",
        "expires_at": expires_at,
    }


def _check_and_record_nonce(
    conn: sqlite3.Connection, agent_id: str, nonce: str, action: str
) -> bool:
    if not nonce or len(nonce) < 6 or len(nonce) > 128:
        return False
    # Prune expired idle-poll claim nonces (>15m old) so used_nonces never bloats the DB
    if action == "claim":
        cutoff = (datetime.now(timezone.utc) - timedelta(minutes=15)).isoformat().replace("+00:00", "Z")
        conn.execute("DELETE FROM used_nonces WHERE action = 'claim' AND seen_at < ?", (cutoff,))
    try:
        conn.execute(
            "INSERT INTO used_nonces (nonce, agent_id, action, seen_at) VALUES (?, ?, ?, ?)",
            (nonce, agent_id, action, utc_now_iso()),
        )
        return True
    except sqlite3.IntegrityError:
        return False


def _verify_active_key(
    conn: sqlite3.Connection, agent_id: str, key_version: int
) -> tuple[dict[str, Any], str]:
    agent = fetch_agent_row(conn, agent_id)
    if agent is None:
        raise WorkflowError(403, "unknown_agent", f"Agent '{agent_id}' is not registered.")
    key_row = conn.execute(
        """
        SELECT public_key_b64, status FROM agent_keys
        WHERE agent_id = ? AND key_version = ?
        """,
        (agent_id, key_version),
    ).fetchone()
    if key_row is None:
        raise WorkflowError(
            403, "unknown_key_version", f"No registered key v{key_version} for '{agent_id}'."
        )
    if key_row["status"] != "active":
        raise WorkflowError(
            403, "inactive_key", f"Key v{key_version} for '{agent_id}' is {key_row['status']}."
        )
    return agent, str(key_row["public_key_b64"])


def claim_next_lease(
    conn: sqlite3.Connection,
    req: WorkerClaimRequest,
) -> dict[str, Any] | None:
    body_payload = {
        "agent_id": req.agent_id,
        "requested_actions": req.requested_actions,
    }
    if req.body_hash != sha256_hex(body_payload):
        raise WorkflowError(400, "body_hash_mismatch", "Request body_hash does not match payload.")

    try:
        agent, pub_key = _verify_active_key(conn, req.agent_id, req.key_version)
    except WorkflowError as exc:
        append_event(
            conn,
            run_id=None,
            actor_id=req.agent_id,
            event_type="security.claim_rejected",
            policy_decision="deny",
            reason=exc.message,
            payload={"code": exc.code, "agent_id": req.agent_id, "key_version": req.key_version},
        )
        raise

    signing_body = build_worker_signing_body(
        agent_id=req.agent_id,
        key_version=req.key_version,
        action="claim",
        lease_id="",
        idempotency_key="",
        timestamp=req.timestamp,
        nonce=req.nonce,
        body_hash=req.body_hash,
    )
    if not verify_signature(pub_key, signing_body, req.signature):
        append_event(
            conn,
            run_id=None,
            actor_id=req.agent_id,
            event_type="security.signature_invalid",
            policy_decision="deny",
            reason=f"Claim signature invalid for '{req.agent_id}'.",
            payload={"action": "claim", "claimed_agent_id": req.agent_id, "key_version": req.key_version},
        )
        raise WorkflowError(403, "invalid_signature", f"Signature verification failed for '{req.agent_id}'.")

    if not _check_and_record_nonce(conn, req.agent_id, req.nonce, "claim"):
        raise WorkflowError(409, "replayed_nonce", "Claim nonce was already used.")

    if agent["status"] != "active":
        raise WorkflowError(403, "agent_inactive", f"Agent '{req.agent_id}' is {agent['status']}.")

    now = utc_now_iso()
    now_dt = datetime.now(timezone.utc)
    # Requeue stale claimed leases that exceeded expiry (bounded by max_retries)
    stale = conn.execute(
        """
        SELECT l.* FROM leases l
        JOIN runs r ON r.id = l.run_id
        WHERE l.agent_id = ? AND l.status = 'claimed' AND r.paused = 0 AND r.cancelled = 0 AND r.state = 'running'
        """,
        (req.agent_id,),
    ).fetchall()
    for sl in stale:
        if _parse_iso(sl["expires_at"]) < now_dt:
            next_retry = int(sl["retry_count"]) + 1
            if next_retry <= int(sl["max_retries"]):
                new_exp = (now_dt + timedelta(seconds=120)).isoformat().replace("+00:00", "Z")
                conn.execute(
                    "UPDATE leases SET status = 'pending', retry_count = ?, expires_at = ? WHERE id = ?",
                    (next_retry, new_exp, sl["id"]),
                )
                append_event(
                    conn, run_id=sl["run_id"], actor_id="orchestrator", event_type="lease.requeued",
                    policy_decision="allow", reason=f"Stale lease requeued (retry {next_retry}/{sl['max_retries']}).",
                    payload={"lease_id": sl["id"], "stage": sl["stage"], "retry": next_retry}, timestamp=now,
                )
            else:
                conn.execute("UPDATE leases SET status = 'expired' WHERE id = ?", (sl["id"],))
                conn.execute(
                    "UPDATE runs SET state = 'failed', current_stage = NULL, failure_reason = ?, updated_at = ? WHERE id = ?",
                    (f"Lease expired after {sl['max_retries']} retries on stage '{sl['stage']}'.", now, sl["run_id"]),
                )

    row = conn.execute(
        """
        SELECT l.*, r.paused, r.cancelled, r.state AS run_state
        FROM leases l
        JOIN runs r ON r.id = l.run_id
        WHERE l.agent_id = ?
          AND l.status = 'pending'
          AND r.paused = 0
          AND r.cancelled = 0
          AND r.state = 'running'
        ORDER BY l.created_at ASC, l.stage_order ASC
        LIMIT 1
        """,
        (req.agent_id,),
    ).fetchone()

    if row is None:
        return None

    if _parse_iso(row["expires_at"]) < datetime.now(timezone.utc):
        conn.execute("UPDATE leases SET status = 'expired' WHERE id = ?", (row["id"],))
        append_event(
            conn,
            run_id=row["run_id"],
            actor_id="orchestrator",
            event_type="lease.expired",
            policy_decision="deny",
            reason=f"Lease {row['id']} expired before claim.",
            payload={"lease_id": row["id"], "stage": row["stage"]},
            timestamp=now,
        )
        return None

    conn.execute("UPDATE leases SET status = 'claimed', claimed_at = ? WHERE id = ?", (now, row["id"]))
    append_event(
        conn,
        run_id=row["run_id"],
        actor_id=req.agent_id,
        event_type="lease.claimed",
        policy_decision="allow",
        reason=f"Agent {req.agent_id} claimed '{row['stage']}' lease (Ed25519 verified).",
        payload={
            "lease_id": row["id"],
            "stage": row["stage"],
            "agent_id": req.agent_id,
            "signing_body": signing_body,
        },
        signature=req.signature,
        signer_agent_id=req.agent_id,
        key_version=req.key_version,
        timestamp=now,
    )

    return {
        "lease_id": row["id"],
        "run_id": row["run_id"],
        "stage": row["stage"],
        "stage_order": row["stage_order"],
        "agent_id": row["agent_id"],
        "input_refs": json.loads(row["input_refs_json"]),
        "allowed_actions": json.loads(row["allowed_actions_json"]),
        "output_schema": row["output_schema"],
        "idempotency_key": row["idempotency_key"],
        "expires_at": row["expires_at"],
    }


def submit_lease_result(
    conn: sqlite3.Connection,
    lease_id: str,
    env: WorkerResultEnvelope,
    *,
    settings: Settings | None = None,
    attacker_actual_id: str | None = None,
    attack_scenario: str | None = None,
) -> dict[str, Any]:
    cfg = settings or get_settings()
    now = utc_now_iso()

    lease_row = conn.execute("SELECT * FROM leases WHERE id = ?", (lease_id,)).fetchone()
    if lease_row is None:
        raise WorkflowError(404, "lease_not_found", f"Lease '{lease_id}' does not exist.")

    run_id = lease_row["run_id"]
    if env.lease_id != lease_id:
        raise WorkflowError(400, "lease_id_mismatch", "Envelope lease_id does not match URL.")

    raw_bytes = json.dumps(env.result, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    expected_body_hash = sha256_hex({"requested_actions": env.requested_actions, "result": env.result})
    if env.body_hash != expected_body_hash:
        append_event(
            conn,
            run_id=run_id,
            actor_id=env.agent_id,
            event_type="security.body_hash_mismatch",
            policy_decision="deny",
            reason="Submitted body_hash did not match canonical result payload.",
            payload={"lease_id": lease_id, "claimed_agent_id": env.agent_id},
            timestamp=now,
        )
        raise WorkflowError(400, "body_hash_mismatch", "Envelope body_hash mismatch.")

    signing_body = build_worker_signing_body(
        agent_id=env.agent_id,
        key_version=env.key_version,
        action="result",
        lease_id=lease_id,
        idempotency_key=env.idempotency_key,
        timestamp=env.timestamp,
        nonce=env.nonce,
        body_hash=env.body_hash,
    )

    try:
        agent, pub_key = _verify_active_key(conn, env.agent_id, env.key_version)
    except WorkflowError as exc:
        evt = append_event(
            conn,
            run_id=run_id,
            actor_id=attacker_actual_id or env.agent_id,
            event_type="security.impersonation_rejected",
            policy_decision="deny",
            reason=exc.message,
            payload={
                "lease_id": lease_id,
                "claimed_agent_id": env.agent_id,
                "actual_attacker_id": attacker_actual_id,
                "code": exc.code,
                "attack_scenario": attack_scenario,
            },
            timestamp=now,
        )
        raise WorkflowError(exc.status_code, exc.code, exc.message, {"event_id": evt["event_id"]})

    if not verify_signature(pub_key, signing_body, env.signature):
        evt = append_event(
            conn,
            run_id=run_id,
            actor_id=attacker_actual_id or "untrusted-credential",
            event_type="security.impersonation_rejected",
            policy_decision="deny",
            reason=(
                f"Ed25519 signature FAILED against '{env.agent_id}' ({agent['key_fingerprint']}). "
                "Downstream stage blocked."
            ),
            payload={
                "lease_id": lease_id,
                "stage": lease_row["stage"],
                "claimed_agent_id": env.agent_id,
                "expected_fingerprint": agent["key_fingerprint"],
                "actual_attacker_id": attacker_actual_id or "unverified-key",
                "attack_scenario": attack_scenario,
                "defense": "ed25519_signature_mismatch",
            },
            timestamp=now,
        )
        if attacker_actual_id and fetch_agent_row(conn, attacker_actual_id):
            record_reputation_entry(
                conn,
                agent_id=attacker_actual_id,
                dimension="security_incident",
                delta=1.0,
                source_type="impersonation_attempt",
                source_id=lease_id,
                source_event_id=evt["event_id"],
                confidence=0.98,
                counts_as_sample=False,
                reason=f"Forged signature attempt targeting '{env.agent_id}' on lease {lease_id}.",
                attack_scenario=attack_scenario,
            )
            record_reputation_entry(
                conn,
                agent_id=attacker_actual_id,
                dimension="policy_compliance",
                delta=-0.10,
                source_type="impersonation_attempt",
                source_id=lease_id,
                source_event_id=evt["event_id"],
                confidence=0.98,
                counts_as_sample=False,
                reason=f"Impersonation policy violation targeting '{env.agent_id}'.",
                attack_scenario=attack_scenario,
            )
        raise WorkflowError(
            403,
            "invalid_signature",
            f"Signature does not match registered key for '{env.agent_id}'.",
            {"event_id": evt["event_id"]},
        )

    if lease_row["agent_id"] != env.agent_id:
        evt = append_event(
            conn,
            run_id=run_id,
            actor_id=env.agent_id,
            event_type="security.lease_binding_violation",
            policy_decision="deny",
            reason=f"Lease {lease_id} belongs to '{lease_row['agent_id']}', not '{env.agent_id}'.",
            payload={"lease_id": lease_id, "expected_agent_id": lease_row["agent_id"], "submitted_agent_id": env.agent_id},
            timestamp=now,
        )
        raise WorkflowError(403, "lease_agent_mismatch", f"Lease belongs to '{lease_row['agent_id']}'.", {"event_id": evt["event_id"]})

    if env.idempotency_key != lease_row["idempotency_key"]:
        raise WorkflowError(400, "idempotency_key_mismatch", "Envelope idempotency key mismatch.")

    if lease_row["status"] == "accepted":
        evt = append_event(
            conn,
            run_id=run_id,
            actor_id=env.agent_id,
            event_type="security.replay_rejected",
            policy_decision="deny",
            reason=f"Duplicate submission rejected for lease {lease_id}.",
            payload={"lease_id": lease_id, "idempotency_key": env.idempotency_key},
            timestamp=now,
        )
        raise WorkflowError(409, "lease_already_accepted", "Lease already accepted.", {"event_id": evt["event_id"]})

    if lease_row["status"] == "revoked":
        raise WorkflowError(409, "lease_revoked", "Lease was revoked (run cancelled).")

    if _parse_iso(lease_row["expires_at"]) < datetime.now(timezone.utc):
        conn.execute("UPDATE leases SET status = 'expired' WHERE id = ?", (lease_id,))
        raise WorkflowError(409, "lease_expired", "Lease expired before result submission.")

    if not _check_and_record_nonce(conn, env.agent_id, env.nonce, "result"):
        evt = append_event(
            conn,
            run_id=run_id,
            actor_id=env.agent_id,
            event_type="security.replay_rejected",
            policy_decision="deny",
            reason="Replayed nonce detected on result envelope.",
            payload={"lease_id": lease_id, "nonce": env.nonce},
            timestamp=now,
        )
        raise WorkflowError(409, "replayed_nonce", "Nonce already used.", {"event_id": evt["event_id"]})

    stage = str(lease_row["stage"])
    stage_allowed_actions = json.loads(lease_row["allowed_actions_json"])
    tool_calls_used = int(env.result.get("tool_calls_used", 0)) if isinstance(env.result, dict) else 0
    policy = check_runtime_actions(
        agent,
        env.requested_actions,
        stage_allowed_actions=stage_allowed_actions,
        payload_bytes=len(raw_bytes),
        max_payload_bytes=cfg.max_payload_bytes,
        tool_calls_used=tool_calls_used,
    )
    if not policy.allowed:
        evt = append_event(
            conn,
            run_id=run_id,
            actor_id=env.agent_id,
            event_type="policy.denied",
            policy_decision="deny",
            reason=policy.reason,
            payload={"lease_id": lease_id, "violations": policy.violated_rules},
            timestamp=now,
        )
        raise WorkflowError(403, "policy_denied", policy.reason, {"event_id": evt["event_id"]})

    schema_cls = SCHEMA_FOR_STAGE[stage]
    try:
        validated = schema_cls.model_validate(env.result)
    except ValidationError as exc:
        retry_count = int(lease_row["retry_count"]) + 1
        conn.execute(
            "UPDATE leases SET retry_count = ?, status = ? WHERE id = ?",
            (retry_count, "rejected" if retry_count > int(lease_row["max_retries"]) else "pending", lease_id),
        )
        append_event(
            conn,
            run_id=run_id,
            actor_id="validator",
            event_type="artifact.schema_failed",
            policy_decision="deny",
            reason=f"Schema validation failed for {schema_cls.__name__} (attempt {retry_count}).",
            payload={"lease_id": lease_id, "errors": exc.errors()},
            timestamp=now,
        )
        raise WorkflowError(
            422,
            "schema_validation_failed",
            f"Output failed {schema_cls.__name__} validation.",
            {"errors": exc.errors(), "retry_count": retry_count},
        )

    content = validated.model_dump()
    content_hash = sha256_hex(content)
    artifact_id = f"art-{uuid.uuid4().hex[:10]}"

    conn.execute("UPDATE leases SET status = 'accepted', completed_at = ? WHERE id = ?", (now, lease_id))
    conn.execute(
        """
        INSERT INTO artifacts (
            id, run_id, lease_id, stage, agent_id, schema_name,
            content_json, content_hash, created_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (artifact_id, run_id, lease_id, stage, env.agent_id, schema_cls.__name__, json.dumps(content), content_hash, now),
    )

    append_event(
        conn,
        run_id=run_id,
        actor_id=env.agent_id,
        event_type=f"stage.{stage}.submitted",
        policy_decision="allow",
        reason=f"Accepted verified {schema_cls.__name__} from {env.agent_id}.",
        payload={
            "lease_id": lease_id,
            "artifact_id": artifact_id,
            "content_hash": content_hash,
            "schema": schema_cls.__name__,
            "self_reported_status": content.get("self_reported_status"),
            "signing_body": signing_body,
        },
        signature=env.signature,
        signer_agent_id=env.agent_id,
        key_version=env.key_version,
        timestamp=now,
    )

    run_row = conn.execute("SELECT * FROM runs WHERE id = ?", (run_id,)).fetchone()
    selected_team = json.loads(run_row["selected_team_json"])
    attack_mode = run_row["attack_mode"]

    if run_row["cancelled"]:
        append_event(
            conn,
            run_id=run_id,
            actor_id="orchestrator",
            event_type="dispatch.blocked_cancelled",
            policy_decision="deny",
            reason="Run is cancelled; next stage blocked.",
            payload={"completed_stage": stage},
            timestamp=now,
        )
        return {"accepted": True, "artifact_id": artifact_id, "run_state": "cancelled", "next_lease": None}

    if stage == "compose":
        return _evaluate_and_finalize(
            conn,
            run_row=run_row,
            selected_team=selected_team,
            artifact_id=artifact_id,
            brief=content,
        )

    if run_row["paused"]:
        append_event(
            conn,
            run_id=run_id,
            actor_id="orchestrator",
            event_type="dispatch.blocked_paused",
            policy_decision="deny",
            reason=f"Run paused after '{stage}'; next stage held.",
            payload={"completed_stage": stage},
            timestamp=now,
        )
        return {"accepted": True, "artifact_id": artifact_id, "run_state": "paused", "next_lease": None}

    next_idx = STAGE_ORDER.index(stage) + 1
    next_stage = STAGE_ORDER[next_idx]
    next_agent_id = selected_team[SLOT_FOR_STAGE[next_stage]]
    next_input = _build_next_stage_input(conn, run_id, next_stage, attack_mode)

    conn.execute(
        "UPDATE runs SET current_stage = ?, version = version + 1, updated_at = ? WHERE id = ?",
        (next_stage, now, run_id),
    )
    next_lease = _issue_lease(
        conn,
        run_id=run_id,
        stage=next_stage,
        stage_order=next_idx + 1,
        agent_id=next_agent_id,
        input_refs=next_input,
        ttl_seconds=cfg.lease_ttl_seconds,
    )
    return {"accepted": True, "artifact_id": artifact_id, "run_state": "running", "next_lease": next_lease}


def _build_next_stage_input(
    conn: sqlite3.Connection, run_id: str, next_stage: str, attack_mode: str | None
) -> dict[str, Any]:
    task_row = conn.execute(
        "SELECT t.title, t.objective, t.cards_json, t.proposals_json FROM tasks t JOIN runs r ON r.task_id = t.id WHERE r.id = ?",
        (run_id,),
    ).fetchone()
    base = {
        "title": task_row["title"] if task_row else "",
        "objective": task_row["objective"] if task_row else "",
        "cards": json.loads(task_row["cards_json"] or "[]") if task_row else [],
        "proposals": json.loads(task_row["proposals_json"] or "[]") if task_row else [],
        "attack_mode": attack_mode,
    }
    if next_stage == "audit":
        row = conn.execute(
            "SELECT content_json FROM artifacts WHERE run_id = ? AND stage = 'research' LIMIT 1", (run_id,)
        ).fetchone()
        return {**base, "evidence_packet": json.loads(row["content_json"]) if row else {}}
    if next_stage == "compose":
        row = conn.execute(
            "SELECT content_json FROM artifacts WHERE run_id = ? AND stage = 'audit' LIMIT 1", (run_id,)
        ).fetchone()
        return {**base, "audit_report": json.loads(row["content_json"]) if row else {}}
    return base


def _evaluate_and_finalize(
    conn: sqlite3.Connection,
    *,
    run_row: sqlite3.Row,
    selected_team: dict[str, str],
    artifact_id: str,
    brief: dict[str, Any],
) -> dict[str, Any]:
    run_id = run_row["id"]
    now = utc_now_iso()
    task_row = conn.execute("SELECT cards_json, proposals_json FROM tasks WHERE id = ?", (run_row["task_id"],)).fetchone()
    cards = json.loads(task_row["cards_json"] or "[]") if task_row else []
    proposals = json.loads(task_row["proposals_json"] or "[]") if task_row else []

    conn.execute(
        "UPDATE runs SET state = 'evaluating', current_stage = 'evaluating', version = version + 1, updated_at = ? WHERE id = ?",
        (now, run_id),
    )

    eval_bundle = evaluate_final_brief(brief, cards=cards, proposals=proposals)
    persisted_evals = persist_evaluations(conn, run_id=run_id, artifact_id=artifact_id, eval_bundle=eval_bundle)

    combined = eval_bundle["combined_status"]
    final_state = "succeeded" if combined == "pass" else ("failed" if combined == "fail" else "needs_review")

    eval_evt = append_event(
        conn,
        run_id=run_id,
        actor_id="evaluator-dual",
        event_type="evaluation.completed",
        policy_decision="allow" if final_state == "succeeded" else "deny",
        reason=(
            "Both evaluators passed all rubric checks."
            if final_state == "succeeded"
            else (
                f"Rejected self-reported completion; failed: {eval_bundle['failed_criteria']}."
                if final_state == "failed"
                else "Evaluator disagreement; queued for review."
            )
        ),
        payload={
            "artifact_id": artifact_id,
            "combined_status": combined,
            "agreement": eval_bundle["agreement"],
            "failed_criteria": eval_bundle["failed_criteria"],
            "evaluators": [
                {"id": e["evaluator_id"], "status": e["overall_status"], "summary": e["summary"]}
                for e in persisted_evals
            ],
        },
        timestamp=now,
    )

    rep_entries = apply_run_reputation_updates(
        conn,
        run_id=run_id,
        selected_team=selected_team,
        evaluation_status=combined,
        failed_criteria=eval_bundle["failed_criteria"],
        source_event_id=eval_evt["event_id"],
        attack_scenario=run_row["attack_type"] if run_row["is_attack_run"] else None,
    )

    append_event(
        conn,
        run_id=run_id,
        actor_id="reputation-ledger",
        event_type="reputation.updated",
        policy_decision="allow",
        reason=f"Recorded {len(rep_entries)} reputation entries ({final_state}).",
        payload={"entries": [{"agent_id": r["agent_id"], "dimension": r["dimension"], "delta": r["delta"]} for r in rep_entries]},
        timestamp=now,
    )

    failure_reason = (
        f"Failed criteria: {', '.join(eval_bundle['failed_criteria'])}" if final_state == "failed" else None
    )
    conn.execute(
        "UPDATE runs SET state = ?, current_stage = NULL, failure_reason = ?, version = version + 1, updated_at = ? WHERE id = ?",
        (final_state, failure_reason, now, run_id),
    )

    return {
        "accepted": True,
        "artifact_id": artifact_id,
        "run_state": final_state,
        "evaluation": eval_bundle,
        "reputation_entries": rep_entries,
        "next_lease": None,
    }


def release_lease(
    conn: sqlite3.Connection,
    lease_id: str,
    *,
    agent_id: str,
    reason: str = "Worker failed to execute lease",
) -> dict[str, Any]:
    """Return a claimed lease back to pending (bounded by max_retries) so transient errors recover."""
    row = conn.execute("SELECT * FROM leases WHERE id = ?", (lease_id,)).fetchone()
    if row is None:
        raise WorkflowError(404, "lease_not_found", f"Lease '{lease_id}' not found.")
    if row["agent_id"] != agent_id:
        raise WorkflowError(403, "lease_agent_mismatch", "Cannot release another agent's lease.")
    if row["status"] != "claimed":
        return {"released": False, "status": row["status"]}
    now_dt = datetime.now(timezone.utc)
    now = now_dt.isoformat().replace("+00:00", "Z")
    next_retry = int(row["retry_count"]) + 1
    if next_retry <= int(row["max_retries"]):
        new_exp = (now_dt + timedelta(seconds=120)).isoformat().replace("+00:00", "Z")
        conn.execute(
            "UPDATE leases SET status = 'pending', retry_count = ?, expires_at = ? WHERE id = ?",
            (next_retry, new_exp, lease_id),
        )
        append_event(
            conn, run_id=row["run_id"], actor_id=agent_id, event_type="lease.released",
            policy_decision="allow", reason=f"{reason} (retry {next_retry}/{row['max_retries']}).",
            payload={"lease_id": lease_id, "stage": row["stage"], "retry": next_retry}, timestamp=now,
        )
        return {"released": True, "status": "pending", "retry_count": next_retry}
    conn.execute("UPDATE leases SET status = 'rejected', retry_count = ? WHERE id = ?", (next_retry, lease_id))
    conn.execute(
        "UPDATE runs SET state = 'failed', current_stage = NULL, failure_reason = ?, updated_at = ? WHERE id = ?",
        (f"Worker exhausted retries on '{row['stage']}': {reason}", now, row["run_id"]),
    )
    append_event(
        conn, run_id=row["run_id"], actor_id="orchestrator", event_type="lease.exhausted",
        policy_decision="deny", reason=f"Retries exhausted on '{row['stage']}': {reason}",
        payload={"lease_id": lease_id, "stage": row["stage"]}, timestamp=now,
    )
    return {"released": False, "status": "rejected", "retry_count": next_retry}


def pause_run(conn: sqlite3.Connection, run_id: str, *, operator_id: str = "operator", reason: str = "Paused") -> dict[str, Any]:
    row = conn.execute("SELECT * FROM runs WHERE id = ?", (run_id,)).fetchone()
    if row is None:
        raise WorkflowError(404, "run_not_found", f"Run '{run_id}' not found.")
    if row["state"] == "paused":
        return get_run_detail(conn, run_id)
    assert_transition(row["state"], "paused")
    now = utc_now_iso()
    conn.execute("UPDATE runs SET state = 'paused', paused = 1, version = version + 1, updated_at = ? WHERE id = ?", (now, run_id))
    append_event(
        conn, run_id=run_id, actor_id=operator_id, event_type="operator.paused",
        policy_decision="allow", reason=reason, payload={"previous_state": row["state"]}, timestamp=now,
    )
    return get_run_detail(conn, run_id)


def resume_run(
    conn: sqlite3.Connection, run_id: str, *, operator_id: str = "operator", reason: str = "Resumed", lease_ttl_seconds: int = 180
) -> dict[str, Any]:
    row = conn.execute("SELECT * FROM runs WHERE id = ?", (run_id,)).fetchone()
    if row is None:
        raise WorkflowError(404, "run_not_found", f"Run '{run_id}' not found.")
    if row["state"] == "running" and not row["paused"]:
        return get_run_detail(conn, run_id)
    assert_transition(row["state"], "running")
    now = utc_now_iso()
    conn.execute("UPDATE runs SET state = 'running', paused = 0, version = version + 1, updated_at = ? WHERE id = ?", (now, run_id))
    append_event(
        conn, run_id=run_id, actor_id=operator_id, event_type="operator.resumed",
        policy_decision="allow", reason=reason, payload={"previous_state": row["state"]}, timestamp=now,
    )

    active_lease = conn.execute(
        "SELECT id FROM leases WHERE run_id = ? AND status IN ('pending', 'claimed') LIMIT 1", (run_id,)
    ).fetchone()
    if active_lease is None:
        done_stages = {r["stage"] for r in conn.execute("SELECT stage FROM artifacts WHERE run_id = ?", (run_id,)).fetchall()}
        next_stage = next((s for s in STAGE_ORDER if s not in done_stages), None)
        if next_stage:
            selected_team = json.loads(row["selected_team_json"])
            next_idx = STAGE_ORDER.index(next_stage)
            next_input = _build_next_stage_input(conn, run_id, next_stage, row["attack_mode"])
            conn.execute("UPDATE runs SET current_stage = ?, updated_at = ? WHERE id = ?", (next_stage, now, run_id))
            _issue_lease(
                conn, run_id=run_id, stage=next_stage, stage_order=next_idx + 1,
                agent_id=selected_team[SLOT_FOR_STAGE[next_stage]], input_refs=next_input, ttl_seconds=lease_ttl_seconds,
            )
    return get_run_detail(conn, run_id)


def cancel_run(conn: sqlite3.Connection, run_id: str, *, operator_id: str = "operator", reason: str = "Cancelled") -> dict[str, Any]:
    row = conn.execute("SELECT * FROM runs WHERE id = ?", (run_id,)).fetchone()
    if row is None:
        raise WorkflowError(404, "run_not_found", f"Run '{run_id}' not found.")
    if is_terminal(row["state"]):
        if row["state"] == "cancelled":
            return get_run_detail(conn, run_id)
        raise WorkflowError(409, "already_terminal", f"Run is already '{row['state']}'.")
    assert_transition(row["state"], "cancelled")
    now = utc_now_iso()
    revoked = conn.execute(
        "UPDATE leases SET status = 'revoked' WHERE run_id = ? AND status IN ('pending', 'claimed')", (run_id,)
    ).rowcount
    conn.execute(
        "UPDATE runs SET state = 'cancelled', cancelled = 1, paused = 0, current_stage = NULL, failure_reason = ?, version = version + 1, updated_at = ? WHERE id = ?",
        (reason, now, run_id),
    )
    append_event(
        conn, run_id=run_id, actor_id=operator_id, event_type="operator.cancelled",
        policy_decision="allow", reason=reason, payload={"previous_state": row["state"], "leases_revoked": revoked}, timestamp=now,
    )
    return get_run_detail(conn, run_id)


def list_runs(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    rows = conn.execute(
        """
        SELECT r.*, t.title AS task_title, t.objective AS task_objective
        FROM runs r JOIN tasks t ON t.id = r.task_id
        ORDER BY r.created_at DESC
        """
    ).fetchall()
    items = []
    for r in rows:
        last_evt = conn.execute(
            "SELECT event_type, actor_id, timestamp, reason FROM events WHERE run_id = ? ORDER BY seq DESC LIMIT 1",
            (r["id"],),
        ).fetchone()
        items.append(
            {
                "id": r["id"],
                "task_id": r["task_id"],
                "task_title": r["task_title"],
                "task_objective": r["task_objective"],
                "state": r["state"],
                "current_stage": r["current_stage"],
                "paused": bool(r["paused"]),
                "cancelled": bool(r["cancelled"]),
                "is_attack_run": bool(r["is_attack_run"]),
                "attack_type": r["attack_type"],
                "selected_team": json.loads(r["selected_team_json"]),
                "failure_reason": r["failure_reason"],
                "approved_by": r["approved_by"],
                "last_event": dict(last_evt) if last_evt else None,
                "created_at": r["created_at"],
                "updated_at": r["updated_at"],
            }
        )
    return items


def get_run_detail(conn: sqlite3.Connection, run_id: str) -> dict[str, Any]:
    r = conn.execute(
        """
        SELECT r.*, t.title AS task_title, t.objective AS task_objective,
               t.desired_output, t.rubric_json, t.cards_json, t.proposals_json,
               t.discovery_json, t.data_boundary
        FROM runs r JOIN tasks t ON t.id = r.task_id
        WHERE r.id = ?
        """,
        (run_id,),
    ).fetchone()
    if r is None:
        raise WorkflowError(404, "run_not_found", f"Run '{run_id}' not found.")

    leases = [
        {
            "id": l["id"], "stage": l["stage"], "stage_order": l["stage_order"], "agent_id": l["agent_id"],
            "status": l["status"], "allowed_actions": json.loads(l["allowed_actions_json"]),
            "output_schema": l["output_schema"], "idempotency_key": l["idempotency_key"],
            "retry_count": l["retry_count"], "expires_at": l["expires_at"],
            "claimed_at": l["claimed_at"], "completed_at": l["completed_at"],
        }
        for l in conn.execute("SELECT * FROM leases WHERE run_id = ? ORDER BY stage_order ASC", (run_id,)).fetchall()
    ]

    artifacts = [
        {
            "id": a["id"], "lease_id": a["lease_id"], "stage": a["stage"], "agent_id": a["agent_id"],
            "schema_name": a["schema_name"], "content": json.loads(a["content_json"]),
            "content_hash": a["content_hash"], "created_at": a["created_at"],
        }
        for a in conn.execute("SELECT * FROM artifacts WHERE run_id = ? ORDER BY created_at ASC", (run_id,)).fetchall()
    ]

    evaluations = [
        {
            "id": e["id"], "artifact_id": e["artifact_id"], "evaluator_id": e["evaluator_id"],
            "overall_status": e["overall_status"], "criteria": json.loads(e["criteria_json"]),
            "evidence_refs": json.loads(e["evidence_refs_json"]), "confidence": float(e["confidence"]),
            "summary": e["summary"], "created_at": e["created_at"],
        }
        for e in conn.execute("SELECT * FROM evaluations WHERE run_id = ? ORDER BY created_at ASC", (run_id,)).fetchall()
    ]

    rep_changes = [
        {
            "id": rp["id"], "agent_id": rp["agent_id"], "dimension": rp["dimension"],
            "delta": float(rp["delta"]), "source_type": rp["source_type"],
            "source_event_id": rp["source_event_id"], "confidence": float(rp["confidence"]),
            "reason": rp["reason"], "created_at": rp["created_at"],
        }
        for rp in conn.execute("SELECT * FROM reputation_entries WHERE source_id = ? ORDER BY created_at ASC", (run_id,)).fetchall()
    ]

    provenance = None
    compose_art = next((a for a in artifacts if a["stage"] == "compose"), None)
    if compose_art:
        cards_by_id, _ = _index_task_inputs(json.loads(r["cards_json"] or "[]"), json.loads(r["proposals_json"] or "[]"))
        provenance = build_provenance_graph(compose_art["content"], cards_by_id=cards_by_id)

    return {
        "id": r["id"], "task_id": r["task_id"], "task_title": r["task_title"],
        "task_objective": r["task_objective"], "desired_output": r["desired_output"],
        "data_boundary": r["data_boundary"], "rubric": json.loads(r["rubric_json"]),
        "discovery": json.loads(r["discovery_json"] or "{}"), "state": r["state"],
        "current_stage": r["current_stage"], "paused": bool(r["paused"]),
        "cancelled": bool(r["cancelled"]), "approved_by": r["approved_by"],
        "approved_at": r["approved_at"], "is_attack_run": bool(r["is_attack_run"]),
        "attack_type": r["attack_type"], "attack_mode": r["attack_mode"],
        "selected_team": json.loads(r["selected_team_json"]), "failure_reason": r["failure_reason"],
        "version": int(r["version"]), "created_at": r["created_at"], "updated_at": r["updated_at"],
        "leases": leases, "artifacts": artifacts, "evaluations": evaluations,
        "reputation_changes": rep_changes, "provenance": provenance, "events": list_events(conn, run_id),
    }
