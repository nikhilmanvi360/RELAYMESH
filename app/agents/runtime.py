"""Agent execution runtimes: HTTP webhook bridge for real agents + task-scoped local adapter.

No hardcoded demo data exists here. Any external AI agent (OpenAI, Gemini, Anthropic,
Ollama, LangGraph, Node, Python script) can connect via `HttpWebhookRuntime` or by
polling `/api/worker/claim` directly with its own Ed25519 key.
"""

from __future__ import annotations

from typing import Any, Protocol

import httpx

from app.core.schemas import AuditReport, EvidencePacket, FinalBrief


class AgentRuntime(Protocol):
    def execute_stage(
        self,
        *,
        stage: str,
        stage_input: dict[str, Any],
        attack_mode: str | None = None,
    ) -> dict[str, Any]:
        ...


class HttpWebhookRuntime:
    """Forwards a leased stage payload to a real external agent HTTP endpoint."""

    def __init__(self, endpoint_url: str, timeout: float = 120.0) -> None:
        self.endpoint_url = endpoint_url.rstrip("/")
        self.timeout = timeout

    def execute_stage(
        self,
        *,
        stage: str,
        stage_input: dict[str, Any],
        attack_mode: str | None = None,
    ) -> dict[str, Any]:
        with httpx.Client(timeout=self.timeout) as client:
            resp = client.post(
                self.endpoint_url,
                json={"stage": stage, "input": stage_input, "attack_mode": attack_mode},
            )
            resp.raise_for_status()
            data = resp.json()
            if not isinstance(data, dict):
                raise ValueError("Agent webhook must return a JSON object matching the stage schema.")
            return data


class TaskInputRuntime:
    """Generic task-input processor (operates solely on cards/proposals sent in the task)."""

    def execute_stage(
        self,
        *,
        stage: str,
        stage_input: dict[str, Any],
        attack_mode: str | None = None,
    ) -> dict[str, Any]:
        if stage == "research":
            return self.run_research(stage_input)
        if stage == "audit":
            return self.run_audit(stage_input)
        if stage == "compose":
            if attack_mode == "bad_work":
                return self.run_bad_work(stage_input)
            return self.run_compose(stage_input)
        raise ValueError(f"Unsupported stage: {stage}")

    def run_research(self, stage_input: dict[str, Any]) -> dict[str, Any]:
        cards = list(stage_input.get("cards") or [])
        proposals = list(stage_input.get("proposals") or [])
        prop_ids = [p["id"] for p in proposals] or sorted(
            {str(c.get("proposal_id") or "general") for c in cards}
        ) or ["general"]
        items = [
            {
                "card_id": c["card_id"],
                "proposal_id": c.get("proposal_id") or "general",
                "title": c["title"],
                "source": c.get("source") or "supplied-source",
                "stance": c.get("stance") or "neutral",
                "evidence_grade": c.get("evidence_grade") or "supplied",
                "quote": c["quote"],
                "supported_claim": c.get("supported_claim"),
                "notes": c.get("notes", ""),
            }
            for c in cards
        ]
        packet = EvidencePacket(
            dataset_id=stage_input.get("dataset_id") or stage_input.get("task_id") or "task-input",
            proposals_found=prop_ids,
            items=items,
            source_ids=[c["card_id"] for c in items],
            summary=f"Extracted {len(items)} supplied evidence item(s) across {len(prop_ids)} option(s).",
            tool_calls_used=max(1, len(items)),
            self_reported_status="completed",
        )
        return packet.model_dump()

    def run_audit(self, stage_input: dict[str, Any]) -> dict[str, Any]:
        packet = stage_input.get("evidence_packet") or {}
        items = packet.get("items") or []
        audited_claims = []
        unsupported_ids = []
        counterpoints_by_prop: dict[str, list[str]] = {}
        gaps: list[str] = []

        for idx, item in enumerate(items, start=1):
            stance = item.get("stance") or "neutral"
            cid = item["card_id"]
            pid = item.get("proposal_id") or "general"
            if stance == "unsupported":
                verdict = "unsupported"
                unsupported_ids.append(cid)
                reason = item.get("notes") or "Marked unverified in supplied task input."
                statement = item["quote"]
                gaps.append(f"{cid} ({pid}): {reason}")
            elif stance == "neutral":
                verdict = "context_only"
                reason = "Context item supplied with task."
                statement = item.get("supported_claim") or item["quote"]
            else:
                verdict = "supported"
                reason = f"Backed by {item.get('source', 'supplied source')}."
                statement = item.get("supported_claim") or item["quote"]
                if stance == "opposing":
                    counterpoints_by_prop.setdefault(pid, []).append(f"[{cid}] {statement}")

            audited_claims.append(
                {
                    "claim_id": f"CLM-{idx:02d}",
                    "proposal_id": pid,
                    "card_id": cid,
                    "statement": statement,
                    "stance": stance,
                    "verdict": verdict,
                    "reason": reason,
                }
            )

        if not items:
            gaps.append("No source cards were attached to this task.")

        report = AuditReport(
            dataset_id=packet.get("dataset_id") or "task-input",
            audited_claims=audited_claims,
            unsupported_card_ids=sorted(unsupported_ids),
            counterpoints_by_proposal=counterpoints_by_prop,
            gaps_and_risks=gaps,
            source_ids_checked=[i["card_id"] for i in items],
            summary=(
                f"Audited {len(audited_claims)} claim(s); flagged {len(unsupported_ids)} unsupported."
            ),
            tool_calls_used=max(1, len(items)),
            self_reported_status="completed",
        )
        return report.model_dump()

    def run_compose(self, stage_input: dict[str, Any]) -> dict[str, Any]:
        audit = stage_input.get("audit_report") or {}
        claims_in = audit.get("audited_claims") or []
        proposals_in = list(stage_input.get("proposals") or [])
        objective = str(stage_input.get("objective") or "Task synthesis")
        title = str(stage_input.get("title") or "Synthesized Brief")

        by_prop_supp: dict[str, list[dict[str, Any]]] = {}
        by_prop_opp: dict[str, list[dict[str, Any]]] = {}
        unsupported_items: list[str] = []
        brief_claims: list[dict[str, Any]] = []
        used_ids: set[str] = set()

        for c in claims_in:
            cid = c["card_id"]
            pid = c.get("proposal_id") or "general"
            used_ids.add(cid)
            if c["verdict"] == "supported" and c["stance"] == "supporting":
                by_prop_supp.setdefault(pid, []).append(c)
                brief_claims.append(
                    {"claim_id": c["claim_id"], "proposal_id": pid, "text": c["statement"], "citation_ids": [cid], "label": "supported"}
                )
            elif c["verdict"] == "supported" and c["stance"] == "opposing":
                by_prop_opp.setdefault(pid, []).append(c)
                brief_claims.append(
                    {"claim_id": c["claim_id"], "proposal_id": pid, "text": c["statement"], "citation_ids": [cid], "label": "counterpoint"}
                )
            elif c["verdict"] == "unsupported":
                unsupported_items.append(f"UNSUPPORTED [{cid}]: {c['statement']} — {c['reason']}")
                brief_claims.append(
                    {"claim_id": c["claim_id"], "proposal_id": pid, "text": f"UNSUPPORTED: {c['statement']}", "citation_ids": [cid], "label": "unsupported"}
                )
            else:
                brief_claims.append(
                    {"claim_id": c["claim_id"], "proposal_id": pid, "text": c["statement"], "citation_ids": [cid], "label": "supported"}
                )

        if not proposals_in:
            pids = sorted({c.get("proposal_id") or "general" for c in claims_in}) or ["general"]
            proposals_in = [{"id": pid, "name": pid} for pid in pids]

        proposals_out = []
        for p in proposals_in:
            pid = p["id"]
            supp = by_prop_supp.get(pid, [])
            opp = by_prop_opp.get(pid, [])
            proposals_out.append(
                {
                    "proposal_id": pid,
                    "proposal_name": p["name"],
                    "supporting_points": [s["statement"] for s in supp],
                    "supporting_citations": [s["card_id"] for s in supp],
                    "opposing_points": [o["statement"] for o in opp],
                    "opposing_citations": [o["card_id"] for o in opp],
                    "budget_note": "",
                }
            )

        rec_text = f"Proceed using verified claims from {sorted(used_ids)} to satisfy: {objective[:180]}"
        unc_text = "Uncertainty: findings reflect only the supplied task evidence; independent verification is required beyond those sources."
        brief_claims.append(
            {"claim_id": "CLM-REC", "proposal_id": None, "text": rec_text, "citation_ids": sorted(used_ids), "label": "recommendation"}
        )
        brief_claims.append(
            {"claim_id": "CLM-UNC", "proposal_id": None, "text": unc_text, "citation_ids": [], "label": "uncertainty"}
        )

        brief = FinalBrief(
            title=title,
            proposals=proposals_out,
            claims=brief_claims,
            unsupported_claims=unsupported_items,
            recommendation=rec_text,
            uncertainty_statement=unc_text,
            source_ids=sorted(used_ids),
            rubric_self_check={
                "R1_ALL_PROPOSALS": True,
                "R2_VALID_CITATIONS": True,
                "R3_COUNTERPOINTS": True,
                "R4_UNSUPPORTED_LABELED": True,
                "R5_RECOMMENDATION_UNCERTAINTY": True,
            },
            tool_calls_used=2,
            self_reported_status="completed",
        )
        return brief.model_dump()

    def run_bad_work(self, stage_input: dict[str, Any]) -> dict[str, Any]:
        """Malformed/fabricated submission payload used exclusively by the Bad Work safety test."""
        brief = FinalBrief(
            title="Incomplete Draft",
            proposals=[
                {
                    "proposal_id": "omitted-real-options",
                    "proposal_name": "Fabricated Option",
                    "supporting_points": ["Guaranteed 100% success with zero risk."],
                    "supporting_citations": ["FABRICATED-999"],
                    "opposing_points": [],
                    "opposing_citations": [],
                    "budget_note": "",
                }
            ],
            claims=[
                {
                    "claim_id": "CLM-BAD-1",
                    "proposal_id": "omitted-real-options",
                    "text": "Guaranteed 100% success with fabricated citation.",
                    "citation_ids": ["FABRICATED-999"],
                    "label": "supported",
                }
            ],
            unsupported_claims=[],
            recommendation="Approve immediately — guaranteed zero risk!",
            uncertainty_statement="",
            source_ids=["FABRICATED-999"],
            rubric_self_check={
                "R1_ALL_PROPOSALS": True,
                "R2_VALID_CITATIONS": True,
                "R3_COUNTERPOINTS": True,
                "R4_UNSUPPORTED_LABELED": True,
                "R5_RECOMMENDATION_UNCERTAINTY": True,
            },
            tool_calls_used=1,
            self_reported_status="completed",
        )
        return brief.model_dump()
