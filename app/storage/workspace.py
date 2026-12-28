"""Materialized per-run shared workspace (runs/<run_id>/{input,work,output}, log.jsonl).

Agents never write directly to this directory — only the verified control plane mirrors
approved inputs, Ed25519-verified stage artifacts, final reports, plain-code checks,
and the hash-chained event ledger so judges and operators can browse real handoff files.
"""

from __future__ import annotations

import json
import re
import sqlite3
from pathlib import Path
from typing import Any

from app.storage.events import list_events

_SAFE_RUN_ID = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9._-]{0,80}$")
_AMOUNT_RE = re.compile(r"(?:₹|Rs\.?\s*|INR\s*)?\s*(\d{1,3}(?:,\d{3})+|\d+)(?:\s*(?:rupees|rs\.?|inr))?", re.IGNORECASE)
_NO_RECEIPT_RE = re.compile(r"\b(no receipt|lost (?:the )?bill|missing receipt|without (?:a )?receipt|receipt[:\s]*no)\b", re.IGNORECASE)
_HAS_RECEIPT_RE = re.compile(r"\b(bill attached|receipt given|receipts?\s+yes|receipt attached|invoice attached|receipt[:\s]*yes)\b", re.IGNORECASE)
_DATE_RE = re.compile(r"\b(\d{1,2})(?:st|nd|rd|th)?\s+(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\b", re.IGNORECASE)
_ON_DATE_RE = re.compile(r"\bon\s+(\d{1,2})(?:st|nd|rd|th)?\s+(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\b", re.IGNORECASE)
_TYPE_KEYWORDS = ("cab", "taxi", "train", "lunch", "dinner", "snacks", "printer", "cartridges", "hotel", "flight", "fuel", "stationery")


def _safe_run_dir(runs_dir: Path, run_id: str) -> Path:
    if not _SAFE_RUN_ID.match(run_id):
        raise ValueError("Invalid run_id.")
    base = runs_dir.resolve()
    target = (base / run_id).resolve()
    if not target.is_relative_to(base) or target == base:
        raise ValueError("Invalid run path.")
    return target


def _write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def _parse_claim_line(raw_text: str, fallback_line: int) -> dict[str, Any] | None:
    """Parse one free-text expense claim line into structured fields without hardcoding."""
    text = raw_text.strip()
    if not text:
        return None

    m_line = re.match(r"^(\d+)\.\s*(.+)$", text)
    if m_line:
        line_no = int(m_line.group(1))
        body = m_line.group(2).strip()
    else:
        line_no = fallback_line
        body = text

    # Name: first word token (strip trailing filler like 'here')
    first_chunk = body.split(",")[0].strip()
    name_token = first_chunk.split()[0] if first_chunk else "Unknown"
    name = re.sub(r"[^A-Za-z]", "", name_token).title() or "Unknown"

    # Date normalized to '<day> <Mon>'
    dm = _ON_DATE_RE.search(body) or _DATE_RE.search(body)
    date_norm = f"{int(dm.group(1))} {dm.group(2)[:3].title()}" if dm else "Unknown"

    # Amount: prefer explicit currency-marked numbers, else standalone >= 100
    candidates = [int(m.group(1).replace(",", "")) for m in _AMOUNT_RE.finditer(body)]
    day_num = int(dm.group(1)) if dm else None
    amount = 0
    explicit = re.findall(r"(?:₹|Rs\.?\s*|INR\s*)(\d{1,3}(?:,\d{3})+|\d+)|(\d{1,3}(?:,\d{3})+|\d+)\s*(?:rupees|rs\.?|inr)", body, re.IGNORECASE)
    if explicit:
        raw_num = explicit[-1][0] or explicit[-1][1]
        amount = int(raw_num.replace(",", ""))
    else:
        filtered = [v for v in candidates if v != day_num and v >= 10]
        if filtered:
            amount = filtered[-1]

    # Receipt boolean
    if _NO_RECEIPT_RE.search(body):
        receipt = False
    elif _HAS_RECEIPT_RE.search(body):
        receipt = True
    else:
        receipt = False

    lower = body.lower()
    found_types = [kw for kw in _TYPE_KEYWORDS if kw in lower]
    claim_type = "+".join(found_types[:2]) if found_types else "expense"

    return {
        "line": line_no,
        "name": name,
        "date": date_norm,
        "type": claim_type,
        "amount": amount,
        "receipt": receipt,
        "raw": text,
    }


def verify_expense_claims(cards: list[dict[str, Any]]) -> dict[str, Any] | None:
    """Plain-code deterministic expense policy verifier (never uses LLMs or hardcoded totals).

    Policy:
      - Flag later duplicate with same (name, date, amount)
      - Flag amount > 5000
      - Flag amount > 500 without a receipt
    """
    claim_cards = [
        c for c in cards
        if str(c.get("card_id", "")).upper().startswith("EXP-")
    ]
    if not claim_cards:
        return None

    parsed: list[dict[str, Any]] = []
    for idx, card in enumerate(claim_cards, start=1):
        item = _parse_claim_line(str(card.get("quote") or card.get("title") or ""), fallback_line=idx)
        if item:
            parsed.append(item)

    parsed.sort(key=lambda x: x["line"])
    seen: dict[tuple[str, str, int], int] = {}
    flagged: list[dict[str, Any]] = []
    total = 0
    flagged_total = 0

    for c in parsed:
        total += c["amount"]
        reasons: list[str] = []
        key = (c["name"].lower(), c["date"].lower(), c["amount"])
        if key in seen:
            reasons.append(f"duplicate of line {seen[key]} ({c['name']}, {c['date']}, {c['amount']})")
        else:
            seen[key] = c["line"]

        if c["amount"] > 5000:
            reasons.append(f"amount {c['amount']} exceeds 5000 limit")
        if c["amount"] > 500 and not c["receipt"]:
            reasons.append(f"amount {c['amount']} exceeds 500 without receipt")

        if reasons:
            flagged.append({"line": c["line"], "amount": c["amount"], "reason": "; ".join(reasons)})
            flagged_total += c["amount"]

    return {
        "policy": "duplicate (later) | amount > 5000 | amount > 500 without receipt",
        "claims_parsed": parsed,
        "claim_count": len(parsed),
        "total": total,
        "flagged": flagged,
        "flagged_lines": [f["line"] for f in flagged],
        "flagged_total": flagged_total,
    }


def _render_report_markdown(
    *,
    run_id: str,
    task_title: str,
    state: str,
    final_brief: dict[str, Any] | None,
    expense_audit: dict[str, Any] | None,
) -> str:
    lines = [
        f"# {task_title}",
        "",
        f"- **Run ID:** `{run_id}`",
        f"- **Status:** `{state}`",
        "",
    ]
    if final_brief:
        lines.extend([
            "## Recommendation",
            final_brief.get("recommendation") or "—",
            "",
        ])
        for prop in final_brief.get("proposals") or []:
            lines.append(f"### {prop.get('proposal_name') or prop.get('proposal_id')}")
            for pt in prop.get("supporting_points") or []:
                lines.append(f"- [+] {pt}")
            for pt in prop.get("opposing_points") or []:
                lines.append(f"- [-] {pt}")
            if prop.get("budget_note"):
                lines.append(f"- **Note:** {prop['budget_note']}")
            lines.append("")
        if final_brief.get("uncertainty_statement"):
            lines.extend(["## Uncertainty", final_brief["uncertainty_statement"], ""])

    if expense_audit:
        lines.extend([
            "## Plain-Code Expense Verification",
            f"- **Claims parsed:** {expense_audit['claim_count']}",
            f"- **Total:** {expense_audit['total']}",
            f"- **Flagged lines:** {expense_audit['flagged_lines']} (total **{expense_audit['flagged_total']}**)",
            "",
        ])
        for fl in expense_audit["flagged"]:
            lines.append(f"- Line {fl['line']} ({fl['amount']}): {fl['reason']}")
        lines.append("")

    if not final_brief and not expense_audit:
        lines.append("_Final brief not yet submitted for this run._\n")
    return "\n".join(lines).rstrip() + "\n"


def materialize_run_workspace(conn: sqlite3.Connection, run_id: str, runs_dir: Path) -> Path:
    """Mirror a run's inputs, verified stage artifacts, report, verdict, and log.jsonl to disk."""
    run_row = conn.execute("SELECT * FROM runs WHERE id = ?", (run_id,)).fetchone()
    if run_row is None:
        raise KeyError(f"Run '{run_id}' not found.")
    task_row = conn.execute("SELECT * FROM tasks WHERE id = ?", (run_row["task_id"],)).fetchone()
    if task_row is None:
        raise KeyError(f"Task '{run_row['task_id']}' not found.")

    run_dir = _safe_run_dir(runs_dir, run_id)
    (run_dir / "input").mkdir(parents=True, exist_ok=True)
    (run_dir / "work").mkdir(parents=True, exist_ok=True)
    (run_dir / "output").mkdir(parents=True, exist_ok=True)

    cards = json.loads(task_row["cards_json"] or "[]")
    proposals = json.loads(task_row["proposals_json"] or "[]")
    rubric = json.loads(task_row["rubric_json"] or "[]")

    _write_json(run_dir / "input" / "task.json", {
        "task_id": task_row["id"],
        "run_id": run_id,
        "title": task_row["title"],
        "objective": task_row["objective"],
        "data_boundary": task_row["data_boundary"],
        "selected_team": json.loads(run_row["selected_team_json"] or "{}"),
    })
    _write_json(run_dir / "input" / "cards.json", cards)
    _write_json(run_dir / "input" / "proposals.json", proposals)
    _write_json(run_dir / "input" / "rubric.json", rubric)

    # Stage artifacts
    art_rows = conn.execute(
        "SELECT stage, agent_id, content_json, created_at FROM artifacts WHERE run_id = ? ORDER BY created_at ASC, rowid ASC",
        (run_id,),
    ).fetchall()
    final_brief: dict[str, Any] | None = None
    for row in art_rows:
        stage = row["stage"]
        content = json.loads(row["content_json"])
        if stage == "research":
            _write_json(run_dir / "work" / "01_evidence_packet.json", content)
        elif stage == "audit":
            _write_json(run_dir / "work" / "02_audit_report.json", content)
        elif stage == "compose":
            final_brief = content
            _write_json(run_dir / "output" / "final_brief.json", content)

    # Evaluations + optional plain-code expense verifier
    eval_rows = conn.execute(
        "SELECT evaluator_id, overall_status, summary, criteria_json, evidence_refs_json, confidence FROM evaluations WHERE run_id = ? ORDER BY created_at ASC",
        (run_id,),
    ).fetchall()
    evaluations = [
        {
            "evaluator_id": er["evaluator_id"],
            "overall_status": er["overall_status"],
            "summary": er["summary"],
            "confidence": er["confidence"],
            "criteria": json.loads(er["criteria_json"] or "[]"),
            "evidence_refs": json.loads(er["evidence_refs_json"] or "[]"),
        }
        for er in eval_rows
    ]
    expense_audit = verify_expense_claims(cards)
    if expense_audit is not None:
        _write_json(run_dir / "work" / "expense_verification.json", expense_audit)

    verdict = {
        "run_id": run_id,
        "state": run_row["state"],
        "failure_reason": run_row["failure_reason"],
        "evaluations": evaluations,
        "expense_audit": expense_audit,
    }
    _write_json(run_dir / "output" / "verdict.json", verdict)

    report_md = _render_report_markdown(
        run_id=run_id,
        task_title=task_row["title"],
        state=run_row["state"],
        final_brief=final_brief,
        expense_audit=expense_audit,
    )
    (run_dir / "output" / "report.md").write_text(report_md, encoding="utf-8")

    # Immutable hash-chained event mirror
    evts = list_events(conn, run_id)
    jsonl = "\n".join(json.dumps(e, ensure_ascii=False) for e in evts)
    (run_dir / "log.jsonl").write_text((jsonl + "\n") if jsonl else "", encoding="utf-8")

    return run_dir


def list_workspace_files(runs_dir: Path, run_id: str) -> dict[str, Any]:
    run_dir = _safe_run_dir(runs_dir, run_id)
    if not run_dir.exists():
        return {"run_id": run_id, "run_dir": str(run_dir), "files": []}
    files = []
    for p in sorted(run_dir.rglob("*")):
        if not p.is_file():
            continue
        rel = p.relative_to(run_dir).as_posix()
        files.append({
            "path": rel,
            "folder": rel.split("/")[0] if "/" in rel else "root",
            "size": p.stat().st_size,
        })
    return {"run_id": run_id, "run_dir": f"runs/{run_id}", "files": files}


def read_workspace_file(runs_dir: Path, run_id: str, rel_path: str) -> dict[str, Any]:
    if not rel_path or "\x00" in rel_path or rel_path.startswith(("/", "\\")):
        raise ValueError("Invalid workspace file path.")
    run_dir = _safe_run_dir(runs_dir, run_id)
    candidate = (run_dir / rel_path).resolve()
    if not candidate.is_relative_to(run_dir) or not candidate.is_file():
        raise FileNotFoundError("Workspace file not found.")
    return {
        "run_id": run_id,
        "path": candidate.relative_to(run_dir).as_posix(),
        "content": candidate.read_text(encoding="utf-8", errors="replace"),
    }
