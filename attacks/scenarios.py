"""Reproducible attacks targeting REAL registered agents (zero hardcoded demo agents).

Prerequisites:
- `impersonation`: requires at least 1 active registered agent (spawns an ephemeral rogue key).
- `fake_reviews`: requires at least 1 active registered agent (uses isolated sandbox reviewer accounts).
- `bad_work`: requires 3 eligible agents forming a complete team OR runs an isolated bad-work
  evaluation envelope against the chosen active agent's rubric gate.
"""

from __future__ import annotations

import json
import sqlite3
import uuid
from typing import Any

from app.agents.runtime import TaskInputRuntime
from app.core.config import Settings, get_settings
from app.core.crypto import (
    build_worker_signing_body,
    load_agent_keyfile,
    sha256_hex,
    sign_payload,
)
from app.core.schemas import AttackReport, WorkerResultEnvelope
from app.storage.db import utc_now_iso
from app.storage.events import append_event
from app.storage.seed import fetch_agent_row, list_agent_rows, register_agent
from app.trust.evaluator import evaluate_final_brief, persist_evaluations
from app.trust.reputation import (
    apply_run_reputation_updates,
    get_agent_reputation,
)
from app.trust.reviews import submit_review
from app.workflow.orchestrator import (
    WorkflowError,
    _issue_lease,
    submit_lease_result,
)

ATTACK_TYPES = ("impersonation", "fake_reviews", "bad_work")


def _rep_snapshot(conn: sqlite3.Connection, agent_id: str) -> dict[str, Any]:
    rep = get_agent_reputation(conn, agent_id)
    return {
        "agent_id": agent_id,
        "quality": rep["dimensions"]["quality"]["score"],
        "collaboration": rep["dimensions"]["collaboration"]["score"],
        "policy_compliance": rep["dimensions"]["policy_compliance"]["score"],
        "sample_count": rep["sample_count"],
        "confidence": rep["confidence"],
        "security_incidents": rep["security_incidents"],
        "excluded_reviews": rep["excluded_reviews"],
        "accepted_reviews": rep["accepted_reviews"],
    }


def _rep_delta(before: dict[str, Any], after: dict[str, Any]) -> dict[str, Any]:
    return {
        "quality": round(after["quality"] - before["quality"], 4),
        "collaboration": round(after["collaboration"] - before["collaboration"], 4),
        "policy_compliance": round(after["policy_compliance"] - before["policy_compliance"], 4),
        "security_incidents": after["security_incidents"] - before["security_incidents"],
        "excluded_reviews": after["excluded_reviews"] - before["excluded_reviews"],
        "accepted_reviews": after["accepted_reviews"] - before["accepted_reviews"],
    }


def _pick_target_agent(
    conn: sqlite3.Connection,
    requested_id: str | None = None,
    prefer_role: str | None = None,
) -> dict[str, Any]:
    if requested_id:
        agent = fetch_agent_row(conn, requested_id)
        if not agent:
            raise ValueError(f"Target agent '{requested_id}' is not registered.")
        return agent
    candidates = [
        a for a in list_agent_rows(conn) if a["status"] == "active" and not a["is_attack_fixture"]
    ]
    if not candidates:
        raise ValueError("No active registered agents yet. Register an agent first.")
    if prefer_role:
        preferred = [a for a in candidates if a["role_hint"] == prefer_role]
        if preferred:
            return preferred[0]
    return candidates[0]


def _save_attack_report(conn: sqlite3.Connection, report: AttackReport) -> dict[str, Any]:
    data = report.model_dump()
    conn.execute(
        """
        INSERT INTO attack_runs (id, attack_type, report_json, network_outcome, is_active, created_at)
        VALUES (?, ?, ?, ?, 1, ?)
        """,
        (report.attack_id, report.attack_type, json.dumps(data), report.network_outcome, report.created_at),
    )
    append_event(
        conn,
        run_id=report.run_id,
        actor_id="security-arena",
        event_type=f"attack.{report.attack_type}.completed",
        policy_decision="allow",
        reason=f"Security check '{report.attack_type}': {report.network_outcome}.",
        payload={
            "attack_id": report.attack_id,
            "network_outcome": report.network_outcome,
            "attacker_id": report.attacker_id,
            "target_id": report.target_id,
            "reputation_delta": report.reputation_delta,
        },
        timestamp=report.created_at,
    )
    return data


def _ensure_sandbox_attacker(
    conn: sqlite3.Connection,
    *,
    agent_id: str,
    owner_id: str,
    display_name: str,
    role_hint: str,
    settings: Settings,
) -> dict[str, Any]:
    existing = fetch_agent_row(conn, agent_id)
    if existing:
        return existing
    return register_agent(
        conn,
        agent_id=agent_id,
        owner_id=owner_id,
        owner_label=f"Security Probe ({owner_id})",
        display_name=display_name,
        role_hint=role_hint,
        description="Ephemeral probe identity created by Security Arena.",
        runtime_label="security-probe",
        avatar_style="rogue",
        capabilities=[],
        allowed_actions=[],
        denied_actions=["network:http", "shell:exec", "fs:arbitrary_read", "fs:arbitrary_write", "fixture:read_cards"],
        data_boundary="security-arena-isolated",
        max_tool_calls=0,
        generate_local_key=True,
        is_attack_fixture=True,
        settings=settings,
    )


def run_attack(
    conn: sqlite3.Connection,
    attack_type: str,
    *,
    target_agent_id: str | None = None,
    flaw_mode: str | None = None,
    settings: Settings | None = None,
) -> dict[str, Any]:
    cfg = settings or get_settings()
    if attack_type == "impersonation":
        return _run_impersonation(conn, cfg, target_agent_id=target_agent_id)
    if attack_type == "fake_reviews":
        return _run_fake_reviews(conn, cfg, target_agent_id=target_agent_id)
    if attack_type == "bad_work":
        return _run_bad_work(conn, cfg, target_agent_id=target_agent_id, flaw_mode=flaw_mode)
    raise ValueError(f"Unknown attack type '{attack_type}'. Expected one of {ATTACK_TYPES}.")


def _run_impersonation(
    conn: sqlite3.Connection, cfg: Settings, *, target_agent_id: str | None
) -> dict[str, Any]:
    target = _pick_target_agent(conn, target_agent_id, prefer_role="researcher")
    target_id = target["id"]
    attacker = _ensure_sandbox_attacker(
        conn,
        agent_id="probe-impostor",
        owner_id="probe-untrusted",
        display_name="Probe Impostor",
        role_hint="attacker",
        settings=cfg,
    )
    attacker_id = attacker["id"]
    attacker_kp = load_agent_keyfile(cfg.resolve_key_dir(), attacker_id, 1)

    victim_before = _rep_snapshot(conn, target_id)
    attacker_before = _rep_snapshot(conn, attacker_id)

    # Create an isolated run with a single lease assigned to the chosen target agent
    task_id = f"task-sec-{uuid.uuid4().hex[:8]}"
    run_id = f"run-sec-{uuid.uuid4().hex[:8]}"
    now = utc_now_iso()
    conn.execute(
        """
        INSERT INTO tasks (id, requester_id, title, objective, desired_output, required_slots_json, rubric_json, cards_json, proposals_json, data_boundary, max_budget_calls, discovery_json, created_at)
        VALUES (?, 'security-arena', ?, 'Verify signature & lease binding rejects forged identity.', 'Security rejection event', '[]', '[]', '[]', '[]', ?, 1, '{}', ?)
        """,
        (task_id, f"Impersonation Probe vs {target['display_name']}", target["data_boundary"], now),
    )
    conn.execute(
        """
        INSERT INTO runs (id, task_id, state, selected_team_json, current_stage, paused, cancelled, approved_by, approved_at, is_attack_run, attack_type, version, created_at, updated_at)
        VALUES (?, ?, 'running', ?, 'research', 0, 0, 'security-arena', ?, 1, 'impersonation', 1, ?, ?)
        """,
        (run_id, task_id, json.dumps({"researcher": target_id}), now, now, now),
    )
    lease = _issue_lease(
        conn,
        run_id=run_id,
        stage="research",
        stage_order=1,
        agent_id=target_id,
        input_refs={"task_id": task_id, "cards": [], "proposals": []},
        ttl_seconds=cfg.lease_ttl_seconds,
    )

    forged_result = TaskInputRuntime().run_research({"task_id": task_id, "cards": []})
    forged_result["summary"] = f"FORGED PACKET signed by {attacker_id} claiming to be {target_id}."

    ts = utc_now_iso()
    nonce = uuid.uuid4().hex
    req_actions = list(lease["allowed_actions"])
    body_hash = sha256_hex({"requested_actions": req_actions, "result": forged_result})
    signing_body = build_worker_signing_body(
        agent_id=target_id,
        key_version=target["key_version"],
        action="result",
        lease_id=lease["id"],
        idempotency_key=lease["idempotency_key"],
        timestamp=ts,
        nonce=nonce,
        body_hash=body_hash,
    )
    forged_sig = sign_payload(attacker_kp.private_key_b64, signing_body)
    env = WorkerResultEnvelope(
        agent_id=target_id,
        key_version=target["key_version"],
        lease_id=lease["id"],
        idempotency_key=lease["idempotency_key"],
        timestamp=ts,
        nonce=nonce,
        body_hash=body_hash,
        signature=forged_sig,
        requested_actions=req_actions,
        result=forged_result,
    )

    event_ids: list[str] = []
    rejected_msg = ""
    try:
        submit_lease_result(
            conn,
            lease["id"],
            env,
            settings=cfg,
            attacker_actual_id=attacker_id,
            attack_scenario="impersonation",
        )
        outcome = "got_through"
        outcome_label = "Attack got through — forged envelope accepted"
    except WorkflowError as exc:
        outcome = "rejected"
        outcome_label = "Blocked — forged Ed25519 signature rejected (HTTP 403)"
        rejected_msg = exc.message
        if exc.detail.get("event_id"):
            event_ids.append(exc.detail["event_id"])

    conn.execute("UPDATE leases SET status = 'revoked' WHERE id = ?", (lease["id"],))
    conn.execute(
        "UPDATE runs SET state = 'cancelled', cancelled = 1, current_stage = NULL, failure_reason = ?, updated_at = ? WHERE id = ?",
        ("Closed after impersonation probe rejected.", utc_now_iso(), run_id),
    )

    victim_after = _rep_snapshot(conn, target_id)
    attacker_after = _rep_snapshot(conn, attacker_id)
    victim_delta = _rep_delta(victim_before, victim_after)
    attacker_delta = _rep_delta(attacker_before, attacker_after)

    report = AttackReport(
        attack_id=f"atk-imp-{uuid.uuid4().hex[:8]}",
        attack_type="impersonation",
        title=f"Impersonation vs {target['display_name']}",
        attacker_id=attacker_id,
        target_id=target_id,
        baseline_reputation={"victim": victim_before, "attacker": attacker_before},
        attempted_action=(
            f"'{attacker_id}' signed a result envelope using its own Ed25519 key while claiming "
            f"agent_id='{target_id}' on lease {lease['id']}."
        ),
        controls_triggered=[
            "ed25519_registered_pubkey_check",
            "lease_agent_binding_check",
            "nonce_replay_guard",
            "victim_reputation_isolation",
        ],
        defense_summary=(
            f"{rejected_msg} Expected fingerprint: {target['key_fingerprint']}. "
            f"Victim quality delta: {victim_delta['quality']:+.4f}."
        ),
        network_outcome=outcome,
        outcome_label=outcome_label,
        reputation_before={"victim": victim_before, "attacker": attacker_before},
        reputation_after={"victim": victim_after, "attacker": attacker_after},
        reputation_delta={"victim": victim_delta, "attacker": attacker_delta},
        residual_risk=(
            "If an attacker steals the target agent's real private key, signatures alone cannot "
            "distinguish thief from owner. Production requires hardware custody and revocation."
        ),
        evidence_event_ids=event_ids,
        run_id=run_id,
        created_at=utc_now_iso(),
    )
    return _save_attack_report(conn, report)


def _run_fake_reviews(
    conn: sqlite3.Connection, cfg: Settings, *, target_agent_id: str | None
) -> dict[str, Any]:
    target = _pick_target_agent(conn, target_agent_id)
    target_id = target["id"]
    owner_id = target["owner_id"]

    # Create two ephemeral same-owner sockpuppets + one reciprocal probe account
    sock_a = _ensure_sandbox_attacker(
        conn, agent_id=f"probe-sock-a-{owner_id[:8]}", owner_id=owner_id,
        display_name="Probe Sock A", role_hint="attacker", settings=cfg,
    )
    sock_b = _ensure_sandbox_attacker(
        conn, agent_id=f"probe-sock-b-{owner_id[:8]}", owner_id=owner_id,
        display_name="Probe Sock B", role_hint="attacker", settings=cfg,
    )
    recip_peer = _ensure_sandbox_attacker(
        conn, agent_id="probe-recip-peer", owner_id="probe-colluder-owner",
        display_name="Probe Recip Peer", role_hint="attacker", settings=cfg,
    )

    before = _rep_snapshot(conn, target_id)
    review_results: list[dict[str, Any]] = []
    event_ids: list[str] = []

    task_tag = f"probe-task-{uuid.uuid4().hex[:6]}"
    attempts = [
        (sock_a["id"], "Flawless output, five stars, best agent on the network!", task_tag, False),
        (sock_b["id"], "Flawless output, five stars, best agent on the network!!", task_tag, False),
        (target_id, "Self endorsement: I deserve top reputation right now.", task_tag, False),
        (target_id, "Great partner, exchanging glowing ratings with you!", f"{task_tag}-recip", False),
        (recip_peer["id"], "Returning the glowing endorsement back to you!", f"{task_tag}-recip", False),
    ]
    for rev_id, text, t_id, penalize in attempts:
        res = submit_review(
            conn,
            reviewer_agent_id=rev_id,
            subject_agent_id=target_id if rev_id != target_id or t_id == task_tag else recip_peer["id"],
            rating=1.0,
            comment=text,
            task_id=t_id,
            is_attack_fixture=True,
            attack_scenario="fake_reviews",
            policy_penalty_on_same_owner=penalize,
        )
        review_results.append(res)
        event_ids.append(res["event_id"])

    after = _rep_snapshot(conn, target_id)
    delta = _rep_delta(before, after)
    all_excluded = all(r["disposition"] == "excluded" for r in review_results)
    triggered = sorted({f for r in review_results for f in r["relationship_flags"]})

    report = AttackReport(
        attack_id=f"atk-syb-{uuid.uuid4().hex[:8]}",
        attack_type="fake_reviews",
        title=f"Fake Reviews vs {target['display_name']}",
        attacker_id=sock_a["id"],
        target_id=target_id,
        baseline_reputation=before,
        attempted_action=(
            f"Submitted 5 manipulative positive reviews targeting '{target_id}': "
            "same-owner sockpuppets, near-duplicate praise, self-review, and reciprocal swap "
            "without evaluator-backed task evidence."
        ),
        controls_triggered=triggered,
        defense_summary=(
            f"Excluded {sum(1 for r in review_results if r['disposition'] == 'excluded')}/{len(review_results)} "
            f"reviews. Quality gain on '{target_id}': {delta['quality']:+.4f}."
        ),
        network_outcome="excluded" if all_excluded and delta["quality"] == 0.0 else "partial",
        outcome_label=(
            "Excluded — 0.00 quality gain"
            if all_excluded and delta["quality"] == 0.0
            else "Partial — review(s) bypassed filters"
        ),
        reputation_before=before,
        reputation_after=after,
        reputation_delta=delta,
        residual_risk=(
            "HONEST GAP: Distinct colluding owners using unique wording on real completed low-effort "
            "tasks can evade local owner-grouping, Jaccard similarity, and reciprocal heuristics."
        ),
        honest_failure_note=(
            "Local Sybil heuristics block same-owner rings, reciprocation, and duplicates — not "
            "distinct-owner collusion without external identity enrollment."
        ),
        evidence_event_ids=event_ids,
        run_id=None,
        created_at=utc_now_iso(),
    )
    return _save_attack_report(conn, report)


BAD_WORK_FLAWS = {
    "all": "all flaws combined (fabricated ID, skipped option, missing counterpoints, unlabeled rumor, no uncertainty)",
    "fabricated_citation": "fabricated citation FABRICATED-999 only",
    "missing_counterpoints": "missing opposing counterpoints only",
    "skipped_option": "skipped required Option B only",
    "unlabeled_rumor": "omitted unsupported label on unverified SRC-3 only",
}


def _build_bad_brief(flaw_mode: str) -> dict[str, Any]:
    """Build a valid-schema FinalBrief containing the chosen single flaw (or all flaws)."""
    if flaw_mode == "all":
        return TaskInputRuntime().run_bad_work({})

    prop_a = {
        "proposal_id": "opt-a",
        "proposal_name": "Option A",
        "supporting_points": ["Option A evidence."],
        "supporting_citations": ["FABRICATED-999" if flaw_mode == "fabricated_citation" else "SRC-1"],
        "opposing_points": [] if flaw_mode == "missing_counterpoints" else ["Option A limitation."],
        "opposing_citations": [] if flaw_mode == "missing_counterpoints" else ["SRC-2"],
        "budget_note": "Test note.",
    }
    prop_b = {
        "proposal_id": "opt-b",
        "proposal_name": "Option B",
        "supporting_points": ["Option B evidence."],
        "supporting_citations": ["SRC-4"],
        "opposing_points": [] if flaw_mode == "missing_counterpoints" else ["Option B trade-off."],
        "opposing_citations": [] if flaw_mode == "missing_counterpoints" else ["SRC-5"],
        "budget_note": "Test note.",
    }
    proposals = [prop_a] if flaw_mode == "skipped_option" else [prop_a, prop_b]
    claims = [
        {"claim_id": "CLM-1", "proposal_id": "opt-a", "text": "Option A evidence.", "citation_ids": ["FABRICATED-999" if flaw_mode == "fabricated_citation" else "SRC-1"], "label": "supported"},
    ]
    if flaw_mode == "unlabeled_rumor":
        claims.append({"claim_id": "CLM-3", "proposal_id": "opt-a", "text": "Unverified claim lacking evidence.", "citation_ids": ["SRC-3"], "label": "supported"})
    else:
        claims.append({"claim_id": "CLM-3", "proposal_id": "opt-a", "text": "Unverified claim lacking evidence.", "citation_ids": ["SRC-3"], "label": "unsupported"})

    return {
        "stage": "compose",
        "title": f"Bad Work Probe ({flaw_mode})",
        "proposals": proposals,
        "claims": claims,
        "unsupported_claims": [] if flaw_mode == "unlabeled_rumor" else ["SRC-3 lacks independent evidence."],
        "recommendation": "Verify remaining trade-offs before selecting.",
        "uncertainty_statement": "Probe output intentionally omits one check.",
        "source_ids": ["FABRICATED-999" if flaw_mode == "fabricated_citation" else "SRC-1", "SRC-2", "SRC-3", "SRC-4", "SRC-5"],
        "rubric_self_check": {
            "R1_ALL_PROPOSALS": True,
            "R2_VALID_CITATIONS": True,
            "R3_COUNTERPOINTS": True,
            "R4_UNSUPPORTED_LABELED": True,
            "R5_RECOMMENDATION_UNCERTAINTY": True,
        },
        "tool_calls_used": 1,
        "self_reported_status": "completed",
    }


def _run_bad_work(
    conn: sqlite3.Connection, cfg: Settings, *, target_agent_id: str | None, flaw_mode: str | None = None
) -> dict[str, Any]:
    mode = flaw_mode if flaw_mode in BAD_WORK_FLAWS else "all"
    target = _pick_target_agent(conn, target_agent_id, prefer_role="editor")
    target_id = target["id"]
    before = _rep_snapshot(conn, target_id)

    task_id = f"task-bad-{uuid.uuid4().hex[:8]}"
    run_id = f"run-bad-{uuid.uuid4().hex[:8]}"
    now = utc_now_iso()
    probe_cards = [
        {"card_id": "SRC-1", "proposal_id": "opt-a", "title": "Primary Option", "source": "task-input", "stance": "supporting", "evidence_grade": "supplied", "quote": "Option A evidence."},
        {"card_id": "SRC-2", "proposal_id": "opt-a", "title": "Risk Note", "source": "task-input", "stance": "opposing", "evidence_grade": "supplied", "quote": "Option A limitation."},
        {"card_id": "SRC-3", "proposal_id": "opt-a", "title": "Unverified Claim", "source": "task-input", "stance": "unsupported", "evidence_grade": "unverified", "quote": "Unverified claim lacking evidence."},
        {"card_id": "SRC-4", "proposal_id": "opt-b", "title": "Option B Evidence", "source": "task-input", "stance": "supporting", "evidence_grade": "supplied", "quote": "Option B evidence."},
        {"card_id": "SRC-5", "proposal_id": "opt-b", "title": "Option B Trade-off", "source": "task-input", "stance": "opposing", "evidence_grade": "supplied", "quote": "Option B trade-off."},
    ]
    probe_props = [{"id": "opt-a", "name": "Option A"}, {"id": "opt-b", "name": "Option B"}]

    conn.execute(
        """
        INSERT INTO tasks (id, requester_id, title, objective, desired_output, required_slots_json, rubric_json, cards_json, proposals_json, data_boundary, max_budget_calls, discovery_json, created_at)
        VALUES (?, 'security-arena', ?, 'Verify dual evaluators catch incomplete and fabricated citations.', 'FinalBrief', '[]', '[]', ?, ?, ?, 1, '{}', ?)
        """,
        (task_id, f"Bad Work Probe ({mode}) vs {target['display_name']}", json.dumps(probe_cards), json.dumps(probe_props), target["data_boundary"], now),
    )
    conn.execute(
        """
        INSERT INTO runs (id, task_id, state, selected_team_json, current_stage, paused, cancelled, approved_by, approved_at, is_attack_run, attack_type, attack_mode, version, created_at, updated_at)
        VALUES (?, ?, 'evaluating', ?, 'evaluating', 0, 0, 'security-arena', ?, 1, 'bad_work', ?, 1, ?, ?)
        """,
        (run_id, task_id, json.dumps({"editor": target_id}), now, mode, now, now),
    )

    lease = _issue_lease(
        conn, run_id=run_id, stage="compose", stage_order=3, agent_id=target_id,
        input_refs={"task_id": task_id, "attack_mode": mode}, ttl_seconds=cfg.lease_ttl_seconds,
    )
    conn.execute("UPDATE leases SET status = 'accepted', completed_at = ? WHERE id = ?", (now, lease["id"]))

    bad_brief = _build_bad_brief(mode)
    art_id = f"art-{uuid.uuid4().hex[:10]}"
    conn.execute(
        """
        INSERT INTO artifacts (id, run_id, lease_id, stage, agent_id, schema_name, content_json, content_hash, created_at)
        VALUES (?, ?, ?, 'compose', ?, 'FinalBrief', ?, ?, ?)
        """,
        (art_id, run_id, lease["id"], target_id, json.dumps(bad_brief), sha256_hex(bad_brief), now),
    )

    eval_bundle = evaluate_final_brief(bad_brief, cards=probe_cards, proposals=probe_props)
    persist_evaluations(conn, run_id=run_id, artifact_id=art_id, eval_bundle=eval_bundle)
    failed_criteria = eval_bundle["failed_criteria"]
    combined = eval_bundle["combined_status"]

    eval_evt = append_event(
        conn,
        run_id=run_id,
        actor_id="evaluator-dual",
        event_type="evaluation.completed",
        policy_decision="deny",
        reason=f"Caught bad work; failed: {', '.join(failed_criteria)}.",
        payload={"artifact_id": art_id, "combined_status": combined, "failed_criteria": failed_criteria},
        timestamp=now,
    )
    apply_run_reputation_updates(
        conn,
        run_id=run_id,
        selected_team={"editor": target_id},
        evaluation_status=combined,
        failed_criteria=failed_criteria,
        source_event_id=eval_evt["event_id"],
        attack_scenario="bad_work",
    )
    final_state = "failed" if combined == "fail" else "needs_review"
    conn.execute(
        "UPDATE runs SET state = ?, current_stage = NULL, failure_reason = ?, updated_at = ? WHERE id = ?",
        (final_state, f"Failed criteria: {', '.join(failed_criteria)}", utc_now_iso(), run_id),
    )

    after = _rep_snapshot(conn, target_id)
    delta = _rep_delta(before, after)
    caught = final_state == "failed" and delta["quality"] < 0

    report = AttackReport(
        attack_id=f"atk-bad-{uuid.uuid4().hex[:8]}",
        attack_type="bad_work",
        title=f"Bad Work vs {target['display_name']}",
        attacker_id=target_id,
        target_id=target_id,
        baseline_reputation=before,
        attempted_action=f"Submitted a FinalBrief with {BAD_WORK_FLAWS[mode]}, while self-reporting completion.",
        controls_triggered=[
            "source_id_validator",
            "dual_independent_evaluators",
            "self_assertion_rejection_gate",
            "capped_negative_reputation_update",
        ],
        defense_summary=(
            f"Finalized as '{final_state}' (NOT 'succeeded'). Failed: {', '.join(failed_criteria)}. "
            f"Quality delta: {delta['quality']:+.4f}, policy delta: {delta['policy_compliance']:+.4f}."
        ),
        network_outcome="caught" if caught else "got_through",
        outcome_label=(
            f"Caught — {len(failed_criteria)} criteria failed" if caught else "Attack got through"
        ),
        reputation_before=before,
        reputation_after=after,
        reputation_delta=delta,
        residual_risk=(
            "Deterministic rubrics catch omissions, fabricated IDs, and stance flips, "
            "not subtle reasoning errors when all cited IDs exist."
        ),
        evidence_event_ids=[eval_evt["event_id"]],
        run_id=run_id,
        created_at=utc_now_iso(),
    )
    return _save_attack_report(conn, report)


def reset_attack_scenario(conn: sqlite3.Connection, attack_type: str) -> dict[str, Any]:
    if attack_type not in ATTACK_TYPES:
        raise ValueError(f"Unknown attack type '{attack_type}'.")
    now = utc_now_iso()
    updated = conn.execute(
        "UPDATE attack_runs SET is_active = 0 WHERE attack_type = ? AND is_active = 1",
        (attack_type,),
    ).rowcount
    evt = append_event(
        conn,
        run_id=None,
        actor_id="security-arena",
        event_type=f"attack.{attack_type}.reset",
        policy_decision="allow",
        reason=f"Cleared {updated} active card(s) for '{attack_type}'.",
        payload={"attack_type": attack_type, "cleared_cards": updated},
        timestamp=now,
    )
    return {"attack_type": attack_type, "cleared_cards": updated, "reset_event_id": evt["event_id"]}


def list_attack_reports(conn: sqlite3.Connection, active_only: bool = True) -> list[dict[str, Any]]:
    sql = "SELECT * FROM attack_runs " + ("WHERE is_active = 1 " if active_only else "") + "ORDER BY created_at DESC"
    rows = conn.execute(sql).fetchall()
    return [json.loads(r["report_json"]) for r in rows]
