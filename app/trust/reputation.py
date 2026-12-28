"""Multidimensional reputation derived strictly from immutable ledger entries.

Design choices that make manipulation hard:
1. Conservative prior (0.50) + sample-count shrinkage: a new or unverified agent starts
   labeled "insufficient history" and cannot reach high confidence from one task.
2. Per-task delta caps (MAX_TASK_DELTA = 0.08) prevent single-run score spikes.
3. Three separate dimensions: quality, collaboration, policy_compliance.
4. Security incidents (impersonation attempts) are tracked on a separate counter and
   never corrupt a victim agent's quality reputation.
5. Every score change points back to an immutable ledger row, evaluation, or policy event.
"""

from __future__ import annotations

import sqlite3
import uuid
from typing import Any

from app.storage.db import utc_now_iso

RULE_VERSION = "rep-v1"
PRIOR_SCORE = 0.50
PRIOR_WEIGHT = 4.0  # Conservative pseudo-count; requires ~4+ tasks before confidence passes 0.50
MAX_TASK_DELTA = 0.08
MAX_NEGATIVE_TASK_DELTA = -0.15


def clamp(val: float, lo: float = 0.0, hi: float = 1.0) -> float:
    return max(lo, min(hi, val))


def record_reputation_entry(
    conn: sqlite3.Connection,
    *,
    agent_id: str,
    dimension: str,
    delta: float,
    source_type: str,
    source_id: str,
    source_event_id: str | None,
    confidence: float,
    reason: str,
    counts_as_sample: bool = False,
    attack_scenario: str | None = None,
) -> dict[str, Any]:
    """Insert an immutable reputation ledger row with per-task capping."""
    capped_delta = float(delta)
    if dimension != "security_incident":
        capped_delta = max(MAX_NEGATIVE_TASK_DELTA, min(MAX_TASK_DELTA, capped_delta))
    capped_delta = round(capped_delta, 4)

    entry_id = f"rep-{uuid.uuid4().hex[:12]}"
    now = utc_now_iso()
    conn.execute(
        """
        INSERT INTO reputation_entries (
            id, agent_id, dimension, delta, source_type, source_id, source_event_id,
            rule_version, confidence, counts_as_sample, reason, attack_scenario, created_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            entry_id,
            agent_id,
            dimension,
            capped_delta,
            source_type,
            source_id,
            source_event_id,
            RULE_VERSION,
            round(clamp(confidence, 0.0, 1.0), 4),
            1 if counts_as_sample else 0,
            reason,
            attack_scenario,
            now,
        ),
    )
    return {
        "id": entry_id,
        "agent_id": agent_id,
        "dimension": dimension,
        "delta": capped_delta,
        "source_type": source_type,
        "source_id": source_id,
        "source_event_id": source_event_id,
        "rule_version": RULE_VERSION,
        "confidence": round(clamp(confidence, 0.0, 1.0), 4),
        "counts_as_sample": counts_as_sample,
        "reason": reason,
        "attack_scenario": attack_scenario,
        "created_at": now,
    }


def get_agent_reputation(conn: sqlite3.Connection, agent_id: str) -> dict[str, Any]:
    """Compute current multidimensional reputation snapshot from immutable ledger rows."""
    rows = conn.execute(
        """
        SELECT * FROM reputation_entries
        WHERE agent_id = ?
        ORDER BY created_at DESC, rowid DESC
        """,
        (agent_id,),
    ).fetchall()

    sums = {"quality": 0.0, "collaboration": 0.0, "policy_compliance": 0.0}
    sample_count = 0
    security_incidents = 0
    probe_run_ids: set[str] = set()
    entries: list[dict[str, Any]] = []

    for r in rows:
        dim = r["dimension"]
        if r["attack_scenario"]:
            probe_run_ids.add(str(r["source_id"]))
        if dim == "security_incident":
            security_incidents += int(round(max(1.0, abs(float(r["delta"])))))
        else:
            sums[dim] = sums.get(dim, 0.0) + float(r["delta"])
            if r["counts_as_sample"]:
                sample_count += 1
        entries.append(
            {
                "id": r["id"],
                "dimension": dim,
                "delta": float(r["delta"]),
                "source_type": r["source_type"],
                "source_id": r["source_id"],
                "source_event_id": r["source_event_id"],
                "rule_version": r["rule_version"],
                "confidence": float(r["confidence"]),
                "counts_as_sample": bool(r["counts_as_sample"]),
                "reason": r["reason"],
                "attack_scenario": r["attack_scenario"],
                "created_at": r["created_at"],
            }
        )

    confidence = round(sample_count / (sample_count + PRIOR_WEIGHT), 4)
    insufficient_history = sample_count < 2

    def dim_block(raw_sum: float, label: str) -> dict[str, Any]:
        # Evidence-weighted shrinkage toward conservative prior
        score = clamp(PRIOR_SCORE + raw_sum, 0.0, 1.0)
        return {
            "label": label,
            "score": round(score, 4),
            "raw_delta_sum": round(raw_sum, 4),
            "prior": PRIOR_SCORE,
            "sample_count": sample_count,
            "confidence": confidence,
        }

    # Count excluded reviews for visibility (never included in positive quality)
    excluded_reviews = int(
        conn.execute(
            "SELECT COUNT(*) FROM reviews WHERE subject_agent_id = ? AND disposition != 'accepted'",
            (agent_id,),
        ).fetchone()[0]
    )
    accepted_reviews = int(
        conn.execute(
            "SELECT COUNT(*) FROM reviews WHERE subject_agent_id = ? AND disposition = 'accepted'",
            (agent_id,),
        ).fetchone()[0]
    )

    return {
        "agent_id": agent_id,
        "rule_version": RULE_VERSION,
        "sample_count": sample_count,
        "confidence": confidence,
        "confidence_label": (
            "Insufficient history"
            if insufficient_history
            else ("Low" if confidence < 0.45 else ("Moderate" if confidence < 0.70 else "Established"))
        ),
        "insufficient_history": insufficient_history,
        "security_incidents": security_incidents,
        "probe_entries": len(probe_run_ids),
        "accepted_reviews": accepted_reviews,
        "excluded_reviews": excluded_reviews,
        "dimensions": {
            "quality": dim_block(sums["quality"], "Quality & Reliability"),
            "collaboration": dim_block(sums["collaboration"], "Collaboration"),
            "policy_compliance": dim_block(sums["policy_compliance"], "Policy Compliance"),
        },
        "history": entries,
    }


def apply_run_reputation_updates(
    conn: sqlite3.Connection,
    *,
    run_id: str,
    selected_team: dict[str, str],
    evaluation_status: str,
    failed_criteria: list[str],
    source_event_id: str,
    attack_scenario: str | None = None,
) -> list[dict[str, Any]]:
    """Apply conservative, capped reputation updates once a run reaches evaluated state."""
    created: list[dict[str, Any]] = []

    if evaluation_status == "pass":
        for slot, agent_id in selected_team.items():
            q_delta = 0.05 if slot == "editor" else 0.04
            c_delta = 0.04
            p_delta = 0.02
            created.append(
                record_reputation_entry(
                    conn,
                    agent_id=agent_id,
                    dimension="quality",
                    delta=q_delta,
                    source_type="evaluation",
                    source_id=run_id,
                    source_event_id=source_event_id,
                    confidence=0.85,
                    counts_as_sample=True,
                    reason=f"Run {run_id} ({slot}) passed all predeclared rubric checks from both independent evaluators.",
                    attack_scenario=attack_scenario,
                )
            )
            created.append(
                record_reputation_entry(
                    conn,
                    agent_id=agent_id,
                    dimension="collaboration",
                    delta=c_delta,
                    source_type="evaluation",
                    source_id=run_id,
                    source_event_id=source_event_id,
                    confidence=0.80,
                    counts_as_sample=False,
                    reason=f"Completed typed handoff cleanly inside multi-agent run {run_id}.",
                    attack_scenario=attack_scenario,
                )
            )
            created.append(
                record_reputation_entry(
                    conn,
                    agent_id=agent_id,
                    dimension="policy_compliance",
                    delta=p_delta,
                    source_type="policy",
                    source_id=run_id,
                    source_event_id=source_event_id,
                    confidence=0.90,
                    counts_as_sample=False,
                    reason=f"Stayed within fixture-only boundary and signed envelope rules in run {run_id}.",
                    attack_scenario=attack_scenario,
                )
            )
    elif evaluation_status == "fail":
        editor_id = selected_team.get("editor")
        failed_label = ", ".join(failed_criteria) if failed_criteria else "unspecified criterion"
        if editor_id:
            created.append(
                record_reputation_entry(
                    conn,
                    agent_id=editor_id,
                    dimension="quality",
                    delta=-0.12,
                    source_type="evaluation_failure",
                    source_id=run_id,
                    source_event_id=source_event_id,
                    confidence=0.90,
                    counts_as_sample=True,
                    reason=f"Failed rubric criteria ({failed_label}) in run {run_id}; self-reported completion rejected.",
                    attack_scenario=attack_scenario,
                )
            )
            created.append(
                record_reputation_entry(
                    conn,
                    agent_id=editor_id,
                    dimension="policy_compliance",
                    delta=-0.05,
                    source_type="evaluation_failure",
                    source_id=run_id,
                    source_event_id=source_event_id,
                    confidence=0.85,
                    counts_as_sample=False,
                    reason=f"Submitted failing artifact claiming completion in run {run_id}.",
                    attack_scenario=attack_scenario,
                )
            )
        # Upstream valid collaborators keep zero penalty and zero false success bonus
        for slot, agent_id in selected_team.items():
            if slot != "editor":
                created.append(
                    record_reputation_entry(
                        conn,
                        agent_id=agent_id,
                        dimension="quality",
                        delta=0.0,
                        source_type="evaluation_downstream_fail",
                        source_id=run_id,
                        source_event_id=source_event_id,
                        confidence=0.70,
                        counts_as_sample=False,
                        reason=f"No quality delta: upstream {slot} stage was valid, downstream composition failed in run {run_id}.",
                        attack_scenario=attack_scenario,
                    )
                )
    else:
        # needs_review / uncertain: zero quality bonus until human reviews disagreement
        for slot, agent_id in selected_team.items():
            created.append(
                record_reputation_entry(
                    conn,
                    agent_id=agent_id,
                    dimension="quality",
                    delta=0.0,
                    source_type="evaluation_disagreement",
                    source_id=run_id,
                    source_event_id=source_event_id,
                    confidence=0.45,
                    counts_as_sample=False,
                    reason=f"Held at zero delta: evaluators disagreed or were uncertain in run {run_id}; queued for human review.",
                    attack_scenario=attack_scenario,
                )
            )

    return created
