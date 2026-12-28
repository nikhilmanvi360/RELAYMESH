"""Capability matcher that filters by hard policy rules before ranking candidates.

Matching heuristic formula (labeled clearly in API and UI, NOT an objective probability):
    fit = 0.55 * capability + 0.25 * quality_estimate + 0.10 * collaboration + 0.10 * confidence_adjustment

Hard permission checks, status checks, and data boundaries are never weighted:
a failing agent is excluded unconditionally regardless of reputation score.
"""

from __future__ import annotations

import sqlite3

from app.core.policy import check_agent_slot_eligibility
from app.core.schemas import CandidateEvaluation, DiscoveryResult, SlotRequirement
from app.storage.seed import list_agent_rows
from app.trust.reputation import get_agent_reputation


def is_premium_agent(agent: dict[str, Any]) -> bool:
    """Return True for owner-hosted LLM bridge agents reserved for the unlocked owner."""
    if agent.get("owner_id") == "multi-llm-hub" or agent.get("runtime_label") == "multi-llm-hub":
        return True
    ep = str(agent.get("endpoint_url") or "").lower()
    return ":9001" in ep or "127.0.0.1:9001" in ep or "localhost:9001" in ep


def discover_team(
    conn: sqlite3.Connection,
    *,
    task_id: str,
    required_slots: list[SlotRequirement],
    data_boundary: str,
    allow_premium: bool = True,
) -> DiscoveryResult:
    """Evaluate all registered agents for each required role slot and pick distinct winners."""
    agents = list_agent_rows(conn)
    rep_cache = {a["id"]: get_agent_reputation(conn, a["id"]) for a in agents}

    all_candidates: list[CandidateEvaluation] = []
    selected_team: dict[str, str] = {}
    used_agent_ids: set[str] = set()
    missing_slots: list[str] = []
    warnings: list[str] = []

    for slot_req in required_slots:
        slot_evals: list[CandidateEvaluation] = []
        req_caps = set(slot_req.required_capabilities)
        pref_caps = set(slot_req.preferred_capabilities)

        for agent in agents:
            rep = rep_cache[agent["id"]]
            policy = check_agent_slot_eligibility(
                agent,
                required_actions=slot_req.required_actions,
                forbidden_actions=slot_req.forbidden_actions,
                required_boundary=data_boundary,
            )

            agent_caps = set(agent["capabilities"])
            missing_caps = sorted(req_caps - agent_caps)

            exclusions: list[str] = []
            if not allow_premium and is_premium_agent(agent):
                exclusions.append("premium_owner_only_bring_your_own_agent")
            if agent.get("runtime_label") == "local-demo-inventory" and not agent.get("endpoint_url"):
                exclusions.append("offline_demo_inventory_no_worker")
            if not policy.allowed:
                exclusions.extend(policy.violated_rules)
            if missing_caps:
                exclusions.append(f"missing_required_capabilities:{','.join(missing_caps)}")
            if agent["id"] in used_agent_ids:
                exclusions.append("already_assigned_to_another_role_slot")

            if exclusions:
                slot_evals.append(
                    CandidateEvaluation(
                        slot=slot_req.slot,
                        agent_id=agent["id"],
                        display_name=agent["display_name"],
                        owner_id=agent["owner_id"],
                        eligible=False,
                        exclusion_reasons=exclusions,
                        sample_count=int(rep["sample_count"]),
                        rationale=f"Excluded before scoring: {'; '.join(exclusions)}",
                    )
                )
                continue

            # Capability score: 0.70 weight on required coverage (always 1.0 if eligible), 0.30 on preferred
            req_cov = 1.0 if req_caps else 1.0
            pref_cov = len(pref_caps & agent_caps) / len(pref_caps) if pref_caps else 1.0
            cap_score = round(0.70 * req_cov + 0.30 * pref_cov, 4)

            qual_est = float(rep["dimensions"]["quality"]["score"])
            collab_est = float(rep["dimensions"]["collaboration"]["score"])
            conf = float(rep["confidence"])

            fit = round(
                0.55 * cap_score
                + 0.25 * qual_est
                + 0.10 * collab_est
                + 0.10 * conf,
                4,
            )

            pref_matched = sorted(pref_caps & agent_caps)
            rationale_parts = [
                f"Matches {len(req_caps)}/{len(req_caps)} required capabilities",
            ]
            if pref_caps:
                rationale_parts.append(
                    f"{len(pref_matched)}/{len(pref_caps)} preferred ({', '.join(pref_matched) or 'none'})"
                )
            rationale_parts.append(
                f"evidence samples={rep['sample_count']} (conf {conf:.2f})"
            )
            if agent.get("role_hint") == slot_req.slot:
                rationale_parts.append("role profile aligned")

            slot_evals.append(
                CandidateEvaluation(
                    slot=slot_req.slot,
                    agent_id=agent["id"],
                    display_name=agent["display_name"],
                    owner_id=agent["owner_id"],
                    eligible=True,
                    exclusion_reasons=[],
                    capability_score=cap_score,
                    quality_estimate=qual_est,
                    collaboration_estimate=collab_est,
                    confidence_adjustment=conf,
                    sample_count=int(rep["sample_count"]),
                    fit_score=fit,
                    selected=False,
                    rationale="; ".join(rationale_parts),
                )
            )

        # Deterministic ranking: highest fit_score, then capability_score, then sample_count, then agent_id asc
        eligible = [c for c in slot_evals if c.eligible]
        eligible.sort(
            key=lambda c: (-c.fit_score, -c.capability_score, -c.sample_count, c.agent_id)
        )

        if eligible:
            winner = eligible[0]
            winner.selected = True
            winner.rationale = f"Selected (rank #1 for {slot_req.slot}). " + winner.rationale
            selected_team[slot_req.slot] = winner.agent_id
            used_agent_ids.add(winner.agent_id)
        else:
            missing_slots.append(slot_req.slot)
            warnings.append(
                f"No eligible agent satisfied hard policy and capability rules for slot '{slot_req.slot}'."
            )

        # Store eligible ranked first, then excluded deterministically
        excluded = sorted(
            [c for c in slot_evals if not c.eligible], key=lambda c: c.agent_id
        )
        all_candidates.extend(eligible + excluded)

    return DiscoveryResult(
        task_id=task_id,
        selected_team=selected_team,
        team_complete=len(missing_slots) == 0,
        missing_slots=missing_slots,
        candidates=all_candidates,
        warnings=warnings,
    )
