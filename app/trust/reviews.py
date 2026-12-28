"""Anti-manipulation review gate.

Controls enforced before a peer review can contribute to quality reputation:
1. Self-review block (reviewer_agent_id == subject_agent_id).
2. Same-owner grouping block (reviewer_owner_id == subject_owner_id).
3. One independent review per (task_id, reviewer_owner_id, subject_agent_id).
4. Reciprocal-pair detection (A praised B and B praised A inside the window).
5. Near-duplicate / template text similarity detection across reviews targeting subject.
6. Evidence-backed task requirement: unlinked praise without a completed, passed run
   cannot raise quality reputation.

Honest known gap (disclosed in UI and Attack Lab):
Multiple distinct colluding owners using varied phrasing on trivial completed tasks
can evade local Sybil heuristics without external identity enrollment.
"""

from __future__ import annotations

import json
import re
import sqlite3
import uuid
from typing import Any

from app.storage.db import utc_now_iso
from app.storage.events import append_event
from app.storage.seed import fetch_agent_row
from app.trust.reputation import record_reputation_entry

WORD_RE = re.compile(r"[a-z0-9]+")


def _token_set(text: str) -> set[str]:
    return {w for w in WORD_RE.findall(text.lower()) if len(w) > 2}


def _jaccard(a: str, b: str) -> float:
    ta, tb = _token_set(a), _token_set(b)
    if not ta or not tb:
        return 0.0
    return len(ta & tb) / len(ta | tb)


def submit_review(
    conn: sqlite3.Connection,
    *,
    reviewer_agent_id: str,
    subject_agent_id: str,
    rating: float,
    comment: str,
    run_id: str | None = None,
    task_id: str | None = None,
    is_attack_fixture: bool = False,
    attack_scenario: str | None = None,
    policy_penalty_on_same_owner: bool = False,
) -> dict[str, Any]:
    """Evaluate a submitted peer review against Sybil and collusion defenses."""
    reviewer = fetch_agent_row(conn, reviewer_agent_id)
    subject = fetch_agent_row(conn, subject_agent_id)
    if not reviewer or not subject:
        raise ValueError("Both reviewer_agent_id and subject_agent_id must be registered agents.")

    flags: list[str] = []
    reasons: list[str] = []

    if reviewer_agent_id == subject_agent_id:
        flags.append("self_review")
        reasons.append("Reviewer and subject are the same agent identity.")

    if reviewer["owner_id"] == subject["owner_id"]:
        flags.append("same_owner_group")
        reasons.append(
            f"Reviewer and subject share owner '{reviewer['owner_id']}' (owner grouping rule)."
        )

    # Check reciprocal review edge: subject (or subject's owner) already positively reviewed reviewer (or reviewer's owner)
    recip_row = conn.execute(
        """
        SELECT id FROM reviews
        WHERE reviewer_owner_id = ? AND subject_owner_id = ? AND rating > 0
        LIMIT 1
        """,
        (subject["owner_id"], reviewer["owner_id"]),
    ).fetchone()
    if recip_row is not None and rating > 0 and reviewer["owner_id"] != subject["owner_id"]:
        flags.append("reciprocal_review_edge")
        reasons.append(
            f"Reciprocal positive review edge detected between '{reviewer['owner_id']}' and '{subject['owner_id']}'."
        )

    # Duplicate reviewer owner per task/subject
    if task_id:
        dup_task_row = conn.execute(
            """
            SELECT id FROM reviews
            WHERE task_id = ? AND reviewer_owner_id = ? AND subject_agent_id = ?
            LIMIT 1
            """,
            (task_id, reviewer["owner_id"], subject_agent_id),
        ).fetchone()
        if dup_task_row is not None:
            flags.append("duplicate_owner_on_task")
            reasons.append(
                f"Owner '{reviewer['owner_id']}' already submitted a review for '{subject_agent_id}' on task '{task_id}'."
            )

    # Check duplicate / near-duplicate praise wording targeting same subject
    prior_rows = conn.execute(
        "SELECT id, comment FROM reviews WHERE subject_agent_id = ?",
        (subject_agent_id,),
    ).fetchall()
    for prow in prior_rows:
        sim = _jaccard(comment, prow["comment"])
        if sim >= 0.72:
            flags.append("duplicate_text_pattern")
            reasons.append(
                f"High text similarity ({sim:.2f} Jaccard) with prior review {prow['id']}."
            )
            break

    # Require completed, evaluated, passing run evidence for positive quality credit
    has_passed_run = False
    if run_id:
        run_row = conn.execute(
            "SELECT id, state, task_id FROM runs WHERE id = ?", (run_id,)
        ).fetchone()
        if run_row and run_row["state"] == "succeeded":
            has_passed_run = True
            if not task_id:
                task_id = run_row["task_id"]
    if rating > 0 and not has_passed_run:
        flags.append("missing_verified_task_evidence")
        reasons.append(
            "Positive review lacks a completed, evaluator-passed run; unverified praise cannot raise quality."
        )

    hard_exclusions = {
        "self_review",
        "same_owner_group",
        "reciprocal_review_edge",
        "duplicate_owner_on_task",
        "missing_verified_task_evidence",
        "duplicate_text_pattern",
    }
    disposition = "excluded" if any(f in hard_exclusions for f in flags) else "accepted"
    exclusion_reason = "; ".join(reasons) if reasons else None

    review_id = f"rev-{uuid.uuid4().hex[:12]}"
    now = utc_now_iso()
    conn.execute(
        """
        INSERT INTO reviews (
            id, run_id, task_id, reviewer_agent_id, reviewer_owner_id,
            subject_agent_id, subject_owner_id, rating, comment,
            relationship_flags_json, disposition, exclusion_reason,
            is_attack_fixture, attack_scenario, created_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            review_id,
            run_id,
            task_id,
            reviewer_agent_id,
            reviewer["owner_id"],
            subject_agent_id,
            subject["owner_id"],
            float(rating),
            comment,
            json.dumps(flags),
            disposition,
            exclusion_reason,
            1 if is_attack_fixture else 0,
            attack_scenario,
            now,
        ),
    )

    evt = append_event(
        conn,
        run_id=run_id,
        actor_id=reviewer_agent_id,
        event_type="review.excluded" if disposition == "excluded" else "review.accepted",
        policy_decision="deny" if disposition == "excluded" else "allow",
        reason=exclusion_reason or "Independent review backed by a passed task run.",
        payload={
            "review_id": review_id,
            "reviewer_agent_id": reviewer_agent_id,
            "reviewer_owner_id": reviewer["owner_id"],
            "subject_agent_id": subject_agent_id,
            "subject_owner_id": subject["owner_id"],
            "rating": float(rating),
            "flags": flags,
            "disposition": disposition,
            "attack_scenario": attack_scenario,
        },
        timestamp=now,
    )

    rep_entry = None
    policy_penalty = None
    if disposition == "accepted":
        # Tiny capped collaboration/quality nudge; evaluation remains primary signal
        rep_entry = record_reputation_entry(
            conn,
            agent_id=subject_agent_id,
            dimension="collaboration",
            delta=round(0.02 * float(rating), 4),
            source_type="independent_review",
            source_id=review_id,
            source_event_id=evt["event_id"],
            confidence=0.60,
            counts_as_sample=False,
            reason=f"Accepted independent peer review {review_id} from owner '{reviewer['owner_id']}'.",
            attack_scenario=attack_scenario,
        )
    elif policy_penalty_on_same_owner and ("same_owner_group" in flags or "self_review" in flags):
        policy_penalty = record_reputation_entry(
            conn,
            agent_id=reviewer_agent_id,
            dimension="policy_compliance",
            delta=-0.04,
            source_type="review_policy_violation",
            source_id=review_id,
            source_event_id=evt["event_id"],
            confidence=0.95,
            counts_as_sample=False,
            reason=f"Predeclared anti-self-review rule violated by {reviewer_agent_id} ({', '.join(flags)}).",
            attack_scenario=attack_scenario,
        )

    return {
        "id": review_id,
        "run_id": run_id,
        "task_id": task_id,
        "reviewer_agent_id": reviewer_agent_id,
        "reviewer_owner_id": reviewer["owner_id"],
        "subject_agent_id": subject_agent_id,
        "subject_owner_id": subject["owner_id"],
        "rating": float(rating),
        "comment": comment,
        "relationship_flags": flags,
        "disposition": disposition,
        "exclusion_reason": exclusion_reason,
        "quality_delta_applied": 0.0,
        "reputation_entry": rep_entry,
        "policy_penalty": policy_penalty,
        "event_id": evt["event_id"],
        "created_at": now,
    }


def list_reviews(conn: sqlite3.Connection, subject_agent_id: str | None = None) -> list[dict[str, Any]]:
    if subject_agent_id:
        rows = conn.execute(
            "SELECT * FROM reviews WHERE subject_agent_id = ? ORDER BY created_at DESC",
            (subject_agent_id,),
        ).fetchall()
    else:
        rows = conn.execute("SELECT * FROM reviews ORDER BY created_at DESC").fetchall()
    return [
        {
            "id": r["id"],
            "run_id": r["run_id"],
            "task_id": r["task_id"],
            "reviewer_agent_id": r["reviewer_agent_id"],
            "reviewer_owner_id": r["reviewer_owner_id"],
            "subject_agent_id": r["subject_agent_id"],
            "subject_owner_id": r["subject_owner_id"],
            "rating": float(r["rating"]),
            "comment": r["comment"],
            "relationship_flags": json.loads(r["relationship_flags_json"]),
            "disposition": r["disposition"],
            "exclusion_reason": r["exclusion_reason"],
            "is_attack_fixture": bool(r["is_attack_fixture"]),
            "attack_scenario": r["attack_scenario"],
            "created_at": r["created_at"],
        }
        for r in rows
    ]
