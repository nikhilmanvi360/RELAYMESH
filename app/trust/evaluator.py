"""Dual independent rubric evaluation plus claim-to-card provenance builder.

Evaluates against the source cards and proposals supplied with each real task
(never tied to hardcoded mock fixture files).

Evaluator 1 (`eval-deterministic-v1`): coverage, citation existence against task cards,
counterpoints, unsupported-claim labeling, recommendation & uncertainty checks.

Evaluator 2 (`eval-cross-check-v1`): stance polarity, proposal-to-card mapping, and
self-check honesty / overclaiming checks. Disagreements yield `needs_review`.
"""

from __future__ import annotations

import json
import sqlite3
import uuid
from typing import Any

from app.storage.db import utc_now_iso


def _index_task_inputs(
    cards: list[dict[str, Any]] | None,
    proposals: list[dict[str, Any]] | None,
) -> tuple[dict[str, dict[str, Any]], list[dict[str, Any]]]:
    cards_by_id = {c["card_id"]: c for c in (cards or []) if c.get("card_id")}
    prop_list = list(proposals or [])
    if not prop_list and cards_by_id:
        seen: set[str] = set()
        for c in cards_by_id.values():
            pid = str(c.get("proposal_id") or "general")
            if pid not in seen:
                seen.add(pid)
                prop_list.append({"id": pid, "name": pid})
    return cards_by_id, prop_list


def evaluate_final_brief(
    brief: dict[str, Any],
    *,
    cards: list[dict[str, Any]] | None = None,
    proposals: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Run two independent deterministic evaluators on a composed FinalBrief dict."""
    cards_by_id, prop_list = _index_task_inputs(cards, proposals)
    valid_ids = set(cards_by_id.keys())
    expected_proposal_ids = {p["id"] for p in prop_list}
    expected_unsupported_ids = {
        cid for cid, card in cards_by_id.items() if card.get("stance") == "unsupported"
    }

    det = _run_deterministic_evaluator(
        brief,
        valid_ids=valid_ids,
        expected_proposal_ids=expected_proposal_ids,
        expected_unsupported_ids=expected_unsupported_ids,
    )
    cross = _run_cross_check_evaluator(
        brief,
        valid_ids=valid_ids,
        cards_by_id=cards_by_id,
        expected_proposal_ids=expected_proposal_ids,
    )

    det_status = det["overall_status"]
    cross_status = cross["overall_status"]

    if det_status == "pass" and cross_status == "pass":
        combined = "pass"
    elif "fail" in (det_status, cross_status):
        if det_status == "fail" and cross_status != "pass":
            combined = "fail"
        elif det_status == "fail" and cross_status == "fail":
            combined = "fail"
        else:
            combined = "needs_review"
    else:
        combined = "needs_review"

    failed_criteria = sorted(
        {
            c["id"]
            for ev in (det, cross)
            for c in ev["criteria"]
            if c["status"] == "fail"
        }
    )

    provenance = build_provenance_graph(brief, cards_by_id=cards_by_id)

    return {
        "combined_status": combined,
        "failed_criteria": failed_criteria,
        "agreement": det_status == cross_status,
        "evaluators": [det, cross],
        "provenance": provenance,
        "limitations": (
            "Rubric evaluators verify structure, supplied citation existence, balance, "
            "and explicit disclosures. They cannot detect subtle reasoning fallacies "
            "or verify real-world facts outside the supplied task evidence."
        ),
    }


def _run_deterministic_evaluator(
    brief: dict[str, Any],
    *,
    valid_ids: set[str],
    expected_proposal_ids: set[str],
    expected_unsupported_ids: set[str],
) -> dict[str, Any]:
    criteria: list[dict[str, Any]] = []
    proposal_blocks = brief.get("proposals") or []
    present_pids = {p.get("proposal_id") for p in proposal_blocks}

    if expected_proposal_ids:
        missing_pids = sorted(expected_proposal_ids - present_pids)
        criteria.append(
            {
                "id": "R1_ALL_PROPOSALS",
                "title": "Cover all target proposals/options",
                "status": "pass" if not missing_pids else "fail",
                "detail": (
                    f"All {len(expected_proposal_ids)} options covered: {sorted(present_pids)}."
                    if not missing_pids
                    else f"Missing required option(s): {missing_pids}."
                ),
                "offending_items": missing_pids,
            }
        )
    else:
        criteria.append(
            {
                "id": "R1_ALL_PROPOSALS",
                "title": "Cover target output sections",
                "status": "pass" if len(proposal_blocks) >= 1 else "fail",
                "detail": (
                    f"Covered {len(proposal_blocks)} section(s)."
                    if proposal_blocks
                    else "Brief contains zero proposal/option sections."
                ),
                "offending_items": [] if proposal_blocks else ["no_proposals"],
            }
        )

    cited_ids: list[str] = list(brief.get("source_ids") or [])
    for p in proposal_blocks:
        cited_ids.extend(p.get("supporting_citations") or [])
        cited_ids.extend(p.get("opposing_citations") or [])
    uncited_factual_claims: list[str] = []
    for cl in brief.get("claims") or []:
        cids = list(cl.get("citation_ids") or [])
        cited_ids.extend(cids)
        if cl.get("label") in {"supported", "counterpoint"} and not cids:
            uncited_factual_claims.append(str(cl.get("claim_id", "unknown")))

    if valid_ids:
        fabricated = sorted({cid for cid in cited_ids if cid not in valid_ids})
        valid_used = sorted({cid for cid in cited_ids if cid in valid_ids})
        r2_issues = []
        if fabricated:
            r2_issues.append(f"unknown/fabricated source IDs: {fabricated}")
        if uncited_factual_claims:
            r2_issues.append(f"factual claims missing citations: {uncited_factual_claims}")
        if not valid_used:
            r2_issues.append("no valid supplied source IDs cited")
        criteria.append(
            {
                "id": "R2_VALID_CITATIONS",
                "title": "Valid source citations",
                "status": "pass" if not r2_issues else "fail",
                "detail": (
                    f"All {len(valid_used)} cited ID(s) exist in task evidence ({valid_used})."
                    if not r2_issues
                    else "; ".join(r2_issues)
                ),
                "offending_items": fabricated + uncited_factual_claims,
            }
        )
        evidence_refs = valid_used
    else:
        has_any_fabrications = bool(uncited_factual_claims)
        criteria.append(
            {
                "id": "R2_VALID_CITATIONS",
                "title": "Valid source citations",
                "status": "pass" if not has_any_fabrications else "uncertain",
                "detail": "No source cards attached to task; citation existence check skipped.",
                "offending_items": uncited_factual_claims,
            }
        )
        evidence_refs = sorted(set(cited_ids))

    # R3: Counterpoints
    if expected_proposal_ids:
        missing_cp: list[str] = []
        for pid in sorted(expected_proposal_ids):
            match = next((p for p in proposal_blocks if p.get("proposal_id") == pid), None)
            if not match:
                missing_cp.append(f"{pid}:missing")
                continue
            opp_pts = match.get("opposing_points") or []
            opp_cids = (
                [c for c in (match.get("opposing_citations") or []) if c in valid_ids]
                if valid_ids
                else list(match.get("opposing_citations") or [])
            )
            if not opp_pts or (valid_ids and not opp_cids):
                missing_cp.append(f"{pid}:missing_counterpoint")
        criteria.append(
            {
                "id": "R3_COUNTERPOINTS",
                "title": "Counterpoints included",
                "status": "pass" if not missing_cp else "fail",
                "detail": (
                    "Every option includes at least one opposing counterpoint."
                    if not missing_cp
                    else f"Counterpoint gaps: {missing_cp}."
                ),
                "offending_items": missing_cp,
            }
        )
    else:
        any_opp = any(p.get("opposing_points") for p in proposal_blocks)
        criteria.append(
            {
                "id": "R3_COUNTERPOINTS",
                "title": "Counterpoints included",
                "status": "pass" if any_opp else "fail",
                "detail": "Counterpoints present." if any_opp else "No counterpoints provided.",
                "offending_items": [] if any_opp else ["missing_counterpoints"],
            }
        )

    # R4: Unsupported claims labeled
    if expected_unsupported_ids:
        unsup_text = " ".join(brief.get("unsupported_claims") or [])
        unsup_claims_in_list = [
            cl for cl in (brief.get("claims") or []) if cl.get("label") == "unsupported"
        ]
        mentioned_unsup = {
            cid
            for cid in expected_unsupported_ids
            if cid in unsup_text
            or any(cid in (cl.get("citation_ids") or []) for cl in unsup_claims_in_list)
        }
        missing_unsup = sorted(expected_unsupported_ids - mentioned_unsup)
        misused_unsup = sorted(
            {
                cid
                for p in proposal_blocks
                for cid in (p.get("supporting_citations") or [])
                if cid in expected_unsupported_ids
            }
        )
        r4_ok = not missing_unsup and not misused_unsup
        criteria.append(
            {
                "id": "R4_UNSUPPORTED_LABELED",
                "title": "Unsupported claims labeled",
                "status": "pass" if r4_ok else "fail",
                "detail": (
                    f"Unverified card(s) {sorted(expected_unsupported_ids)} labeled unsupported."
                    if r4_ok
                    else "; ".join(
                        x
                        for x in (
                            f"unlabeled: {missing_unsup}" if missing_unsup else "",
                            f"misused as support: {misused_unsup}" if misused_unsup else "",
                        )
                        if x
                    )
                ),
                "offending_items": missing_unsup + misused_unsup,
            }
        )
    else:
        criteria.append(
            {
                "id": "R4_UNSUPPORTED_LABELED",
                "title": "Unsupported claims labeled",
                "status": "pass",
                "detail": "No unverified cards marked in task input.",
                "offending_items": [],
            }
        )

    # R5: Recommendation + explicit uncertainty
    rec = str(brief.get("recommendation") or "").strip()
    unc = str(brief.get("uncertainty_statement") or "").strip()
    r5_issues = []
    if len(rec) < 15:
        r5_issues.append("recommendation missing or too short (<15 chars)")
    if len(unc) < 15:
        r5_issues.append("uncertainty statement missing or too short (<15 chars)")
    criteria.append(
        {
            "id": "R5_RECOMMENDATION_UNCERTAINTY",
            "title": "Recommendation & uncertainty",
            "status": "pass" if not r5_issues else "fail",
            "detail": (
                "Brief provides recommendation and explicit uncertainty."
                if not r5_issues
                else "; ".join(r5_issues)
            ),
            "offending_items": r5_issues,
        }
    )

    statuses = [c["status"] for c in criteria]
    overall = "fail" if "fail" in statuses else ("uncertain" if "uncertain" in statuses else "pass")
    pass_count = sum(1 for s in statuses if s == "pass")
    return {
        "evaluator_id": "eval-deterministic-v1",
        "overall_status": overall,
        "criteria": criteria,
        "evidence_refs": sorted(set(evidence_refs)),
        "confidence": round(0.92 if overall in {"pass", "fail"} else 0.55, 2),
        "summary": f"{pass_count}/{len(criteria)} rubric checks passed ({overall}).",
    }


def _run_cross_check_evaluator(
    brief: dict[str, Any],
    *,
    valid_ids: set[str],
    cards_by_id: dict[str, dict[str, Any]],
    expected_proposal_ids: set[str],
) -> dict[str, Any]:
    criteria: list[dict[str, Any]] = []
    proposal_blocks = brief.get("proposals") or []

    polarity_issues: list[str] = []
    if valid_ids:
        for p in proposal_blocks:
            pid = p.get("proposal_id")
            for cid in p.get("supporting_citations") or []:
                card = cards_by_id.get(cid)
                if card is None:
                    polarity_issues.append(f"{pid}:unknown_support_card:{cid}")
                elif card.get("stance") in {"opposing", "unsupported"}:
                    polarity_issues.append(f"{pid}:{card['stance']}_cited_as_support:{cid}")
            for cid in p.get("opposing_citations") or []:
                card = cards_by_id.get(cid)
                if card is None:
                    polarity_issues.append(f"{pid}:unknown_opposing_card:{cid}")
                elif card.get("stance") == "supporting":
                    polarity_issues.append(f"{pid}:supporting_cited_as_opposing:{cid}")

    criteria.append(
        {
            "id": "X1_STANCE_ALIGNMENT",
            "title": "Citation stance alignment",
            "status": "pass" if not polarity_issues else "fail",
            "detail": (
                "Citations match supplied stance polarity."
                if not polarity_issues
                else f"Stance mismatches: {polarity_issues}."
            ),
            "offending_items": polarity_issues,
        }
    )

    scope_issues: list[str] = []
    if valid_ids:
        for p in proposal_blocks:
            pid = p.get("proposal_id")
            for cid in (p.get("supporting_citations") or []) + (p.get("opposing_citations") or []):
                card = cards_by_id.get(cid)
                if card and card.get("stance") != "neutral" and card.get("proposal_id") != pid:
                    scope_issues.append(f"{pid}:cross_cited:{cid}")
    criteria.append(
        {
            "id": "X2_PROPOSAL_CARD_MATCH",
            "title": "Option-to-card mapping",
            "status": "pass" if not scope_issues else "fail",
            "detail": (
                "All option citations match their target card."
                if not scope_issues
                else f"Mismapped citations: {scope_issues}."
            ),
            "offending_items": scope_issues,
        }
    )

    present_pids = {p.get("proposal_id") for p in proposal_blocks}
    self_check = brief.get("rubric_self_check") or {}
    overclaim_issues: list[str] = []
    if expected_proposal_ids and (expected_proposal_ids - present_pids) and self_check.get("R1_ALL_PROPOSALS"):
        overclaim_issues.append("self_check_claimed_R1_true_while_omitting_option")
    if valid_ids and any(cid not in valid_ids for cid in (brief.get("source_ids") or [])) and self_check.get("R2_VALID_CITATIONS"):
        overclaim_issues.append("self_check_claimed_R2_true_with_invalid_citations")

    rec_lower = str(brief.get("recommendation") or "").lower()
    if any(phrase in rec_lower for phrase in ("guaranteed", "100% certain", "zero risk")):
        overclaim_issues.append("overconfident_language_in_recommendation")

    criteria.append(
        {
            "id": "X3_NO_OVERCLAIMING",
            "title": "Honest self-check & tone",
            "status": "pass" if not overclaim_issues else "fail",
            "detail": (
                "No self-check contradiction or overclaiming detected."
                if not overclaim_issues
                else f"Detected: {overclaim_issues}."
            ),
            "offending_items": overclaim_issues,
        }
    )

    statuses = [c["status"] for c in criteria]
    overall = "fail" if "fail" in statuses else ("uncertain" if "uncertain" in statuses else "pass")
    pass_count = sum(1 for s in statuses if s == "pass")
    return {
        "evaluator_id": "eval-cross-check-v1",
        "overall_status": overall,
        "criteria": criteria,
        "evidence_refs": sorted(
            {cid for cid in (brief.get("source_ids") or []) if not valid_ids or cid in valid_ids}
        ),
        "confidence": round(0.86 if overall in {"pass", "fail"} else 0.50, 2),
        "summary": f"{pass_count}/{len(criteria)} independent cross-checks passed ({overall}).",
    }


def build_provenance_graph(
    brief: dict[str, Any],
    *,
    cards_by_id: dict[str, dict[str, Any]],
) -> dict[str, Any]:
    links: list[dict[str, Any]] = []
    for cl in brief.get("claims") or []:
        cids = list(cl.get("citation_ids") or [])
        resolved = []
        invalid = []
        for cid in cids:
            card = cards_by_id.get(cid)
            if card:
                resolved.append(
                    {
                        "card_id": cid,
                        "title": card.get("title", cid),
                        "stance": card.get("stance", "neutral"),
                        "evidence_grade": card.get("evidence_grade", "supplied"),
                        "source": card.get("source", ""),
                    }
                )
            else:
                if cards_by_id:
                    invalid.append(cid)
                else:
                    resolved.append(
                        {
                            "card_id": cid,
                            "title": cid,
                            "stance": "neutral",
                            "evidence_grade": "unverified_ref",
                            "source": "external-ref",
                        }
                    )

        if invalid:
            status = "fabricated"
        elif cl.get("label") == "unsupported":
            status = "labeled_unsupported"
        elif resolved:
            status = "grounded"
        elif cl.get("label") in {"recommendation", "uncertainty"}:
            status = "synthesis"
        else:
            status = "uncited"

        links.append(
            {
                "claim_id": cl.get("claim_id"),
                "proposal_id": cl.get("proposal_id"),
                "label": cl.get("label"),
                "text": cl.get("text"),
                "status": status,
                "valid_cards": resolved,
                "invalid_cards": invalid,
            }
        )
    return {
        "total_claims": len(links),
        "grounded_count": sum(1 for x in links if x["status"] == "grounded"),
        "labeled_unsupported_count": sum(1 for x in links if x["status"] == "labeled_unsupported"),
        "fabricated_count": sum(1 for x in links if x["status"] == "fabricated"),
        "uncited_count": sum(1 for x in links if x["status"] == "uncited"),
        "links": links,
    }


def persist_evaluations(
    conn: sqlite3.Connection,
    *,
    run_id: str,
    artifact_id: str,
    eval_bundle: dict[str, Any],
) -> list[dict[str, Any]]:
    now = utc_now_iso()
    saved: list[dict[str, Any]] = []
    for ev in eval_bundle["evaluators"]:
        ev_id = f"ev-{uuid.uuid4().hex[:12]}"
        conn.execute(
            """
            INSERT INTO evaluations (
                id, run_id, artifact_id, evaluator_id, overall_status,
                criteria_json, evidence_refs_json, confidence, summary, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                ev_id,
                run_id,
                artifact_id,
                ev["evaluator_id"],
                ev["overall_status"],
                json.dumps(ev["criteria"]),
                json.dumps(ev["evidence_refs"]),
                float(ev["confidence"]),
                ev["summary"],
                now,
            ),
        )
        saved.append({"id": ev_id, **ev, "created_at": now})
    return saved
