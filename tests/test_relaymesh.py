"""End-to-end tests verifying clean empty world, REAL agent onboarding, signing, controls, and attacks."""

from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.agents.runtime import TaskInputRuntime
from app.api.main import create_app
from app.core.config import Settings
from app.core.crypto import (
    build_worker_signing_body,
    generate_keypair,
    load_agent_keyfile,
    sha256_hex,
    sign_payload,
)
from app.core.schemas import EvidenceCardInput, ProposalInput, TaskCreateRequest
from app.storage.db import db_session, utc_now_iso
from app.storage.events import verify_ledger_integrity
from app.storage.seed import register_agent, seed_database, update_agent_status
from app.trust.reputation import get_agent_reputation
from app.workflow.orchestrator import (
    create_task_and_discover,
    pause_run,
    start_approved_run,
)
from attacks.scenarios import reset_attack_scenario, run_attack
from workers.runner import AgentWorker, run_team_until_idle


@pytest.fixture()
def clean_settings(tmp_path: Path) -> Settings:
    settings = Settings(
        db_path=tmp_path / "relaymesh_clean.db",
        key_dir=tmp_path / "keys",
        runs_dir=tmp_path / "runs",
    )
    seed_database(settings, reset=True)
    return settings


def _register_real_trio(settings: Settings) -> dict[str, dict]:
    with db_session(settings.resolve_db_path()) as conn:
        r1 = register_agent(
            conn, agent_id="real-scout", owner_id="org-alpha", display_name="Atlas",
            role_hint="researcher", capabilities=["evidence_retrieval", "source_normalization", "quote_extraction"],
            allowed_actions=["fixture:read_cards", "artifact:write_evidence_packet"],
            denied_actions=["network:http", "shell:exec"], generate_local_key=True, settings=settings,
        )
        r2 = register_agent(
            conn, agent_id="real-auditor", owner_id="org-alpha", display_name="Veda",
            role_hint="analyst", capabilities=["claim_verification", "counterpoint_analysis", "unsupported_claim_detection"],
            allowed_actions=["artifact:read_evidence_packet", "fixture:verify_card_id", "artifact:write_audit_report"],
            denied_actions=["network:http", "shell:exec"], generate_local_key=True, settings=settings,
        )
        r3 = register_agent(
            conn, agent_id="real-editor", owner_id="org-alpha", display_name="Nova",
            role_hint="editor", capabilities=["brief_synthesis", "rubric_self_check", "recommendation_drafting"],
            allowed_actions=["artifact:read_audit_report", "artifact:write_final_brief"],
            denied_actions=["network:http", "shell:exec"], generate_local_key=True, settings=settings,
        )
        return {"scout": r1, "auditor": r2, "editor": r3}


def _sample_real_task() -> TaskCreateRequest:
    return TaskCreateRequest(
        title="Compare Two Real Options",
        objective="Produce a cited decision brief comparing Option A and Option B with counterpoints and uncertainty.",
        data_boundary="sandboxed-task-inputs",
        proposals=[ProposalInput(id="opt-a", name="Option A"), ProposalInput(id="opt-b", name="Option B")],
        cards=[
            EvidenceCardInput(card_id="C1", proposal_id="opt-a", title="A Pro", source="doc-1", stance="supporting", quote="Option A cuts cost 20%."),
            EvidenceCardInput(card_id="C2", proposal_id="opt-a", title="A Con", source="doc-2", stance="opposing", quote="Option A needs 6 weeks setup."),
            EvidenceCardInput(card_id="C3", proposal_id="opt-b", title="B Pro", source="doc-3", stance="supporting", quote="Option B deploys in 2 days."),
            EvidenceCardInput(card_id="C4", proposal_id="opt-b", title="B Con", source="doc-4", stance="opposing", quote="Option B has higher monthly fees."),
            EvidenceCardInput(card_id="C5", proposal_id="opt-a", title="A Unverified", source="rumor", stance="unsupported", quote="Claims 10x speed with zero proof."),
        ],
    )


def test_clean_startup_has_zero_demo_data(clean_settings: Settings) -> None:
    app = create_app(settings=clean_settings, enable_embedded_workers=False)
    with TestClient(app) as client:
        ws = client.get("/api/world/state").json()
        assert ws["agents"] == []
        assert ws["owners"] == []
        assert ws["runs"] == []
        assert ws["reviews"] == []
        assert ws["ledger"]["valid"] is True


def test_byo_ed25519_registration_and_key_rotation(clean_settings: Settings) -> None:
    app = create_app(settings=clean_settings, enable_embedded_workers=False)
    kp1 = generate_keypair()
    kp2 = generate_keypair()
    with TestClient(app) as client:
        r = client.post("/api/agents/register", json={
            "id": "ext-bot", "owner_id": "team-x", "display_name": "ExtBot",
            "role_hint": "researcher", "capabilities": ["evidence_retrieval"],
            "allowed_actions": ["fixture:read_cards", "artifact:write_evidence_packet"],
            "public_key_b64": kp1.public_key_b64,
        })
        assert r.status_code == 200
        assert r.json()["agent"]["key_fingerprint"] == kp1.fingerprint
        assert r.json()["agent"]["key_version"] == 1

        rot = client.post("/api/agents/ext-bot/keys/rotate", json={"public_key_b64": kp2.public_key_b64})
        assert rot.status_code == 200
        assert rot.json()["agent"]["key_version"] == 2
        assert rot.json()["agent"]["key_fingerprint"] == kp2.fingerprint

        # Old key v1 must now be rejected when claiming
        ts = utc_now_iso()
        bh = sha256_hex({"agent_id": "ext-bot", "requested_actions": []})
        sb = build_worker_signing_body(agent_id="ext-bot", key_version=1, action="claim", lease_id="", idempotency_key="", timestamp=ts, nonce="nonce-old-key", body_hash=bh)
        bad_claim = client.post("/api/worker/claim", json={
            "agent_id": "ext-bot", "key_version": 1, "timestamp": ts, "nonce": "nonce-old-key",
            "requested_actions": [], "body_hash": bh, "signature": sign_payload(kp1.private_key_b64, sb),
        })
        assert bad_claim.status_code == 403


def test_real_trio_discovery_excludes_unsafe_and_suspended(clean_settings: Settings) -> None:
    _register_real_trio(clean_settings)
    with db_session(clean_settings.resolve_db_path()) as conn:
        # Unsafe agent requesting network:http
        register_agent(
            conn, agent_id="unsafe-net", owner_id="org-alpha", display_name="Unsafe",
            role_hint="researcher", capabilities=["evidence_retrieval", "source_normalization", "quote_extraction"],
            allowed_actions=["fixture:read_cards", "network:http", "artifact:write_evidence_packet"],
            denied_actions=[], generate_local_key=True, settings=clean_settings,
        )
        # Suspended agent
        register_agent(
            conn, agent_id="paused-bot", owner_id="org-alpha", display_name="Paused",
            role_hint="analyst", capabilities=["claim_verification"],
            allowed_actions=["artifact:read_evidence_packet", "artifact:write_audit_report"],
            denied_actions=["network:http"], generate_local_key=True, settings=clean_settings,
        )
        update_agent_status(conn, agent_id="paused-bot", status="suspended")

        disc = create_task_and_discover(conn, _sample_real_task())["discovery"]
        assert disc["team_complete"] is True
        assert disc["selected_team"] == {"researcher": "real-scout", "analyst": "real-auditor", "editor": "real-editor"}
        unsafe = [c for c in disc["candidates"] if c["agent_id"] == "unsafe-net" and c["slot"] == "researcher"][0]
        assert unsafe["eligible"] is False
        paused = [c for c in disc["candidates"] if c["agent_id"] == "paused-bot" and c["slot"] == "analyst"][0]
        assert paused["eligible"] is False


def test_real_trio_collaboration_and_ledger_integrity(clean_settings: Settings) -> None:
    _register_real_trio(clean_settings)
    app = create_app(settings=clean_settings, enable_embedded_workers=False)
    with db_session(clean_settings.resolve_db_path()) as conn:
        before = get_agent_reputation(conn, "real-scout")["dimensions"]["quality"]["score"]
        task = create_task_and_discover(conn, _sample_real_task())
        run_id = start_approved_run(conn, task_id=task["task_id"], approved_boundary=True)["id"]

    with TestClient(app) as client:
        logs = run_team_until_idle(
            control_url="http://testserver",
            key_dir=clean_settings.resolve_key_dir(),
            agent_ids=("real-scout", "real-auditor", "real-editor"),
            http_client=client,
        )
        assert len(logs) == 3
        detail = client.get(f"/api/runs/{run_id}").json()
        assert detail["state"] == "succeeded"
        assert detail["provenance"]["fabricated_count"] == 0
        assert detail["provenance"]["labeled_unsupported_count"] == 1
        assert client.get("/api/ledger/verify").json()["valid"] is True

    with db_session(clean_settings.resolve_db_path()) as conn:
        after = get_agent_reputation(conn, "real-scout")["dimensions"]["quality"]["score"]
        assert after > before


def test_pause_cancel_and_replay_protection(clean_settings: Settings) -> None:
    _register_real_trio(clean_settings)
    app = create_app(settings=clean_settings, enable_embedded_workers=False)
    with db_session(clean_settings.resolve_db_path()) as conn:
        task = create_task_and_discover(conn, _sample_real_task())
        run = start_approved_run(conn, task_id=task["task_id"], approved_boundary=True)
        run_id = run["id"]
        lease = run["initial_lease"]
        pause_run(conn, run_id)

    with TestClient(app) as client:
        scout = AgentWorker(agent_id="real-scout", control_url="http://testserver", key_dir=clean_settings.resolve_key_dir(), http_client=client)
        assert scout.step_once() is None
        client.post(f"/api/runs/{run_id}/cancel", json={"reason": "Stop"})

        # Cancelled lease cannot accept result
        kp = load_agent_keyfile(clean_settings.resolve_key_dir(), "real-scout", 1)
        result = TaskInputRuntime().run_research({"task_id": task["task_id"], "cards": []})
        ts = utc_now_iso()
        bh = sha256_hex({"requested_actions": lease["allowed_actions"], "result": result})
        sb = build_worker_signing_body(agent_id="real-scout", key_version=1, action="result", lease_id=lease["id"], idempotency_key=lease["idempotency_key"], timestamp=ts, nonce="nonce-cancel-1", body_hash=bh)
        r = client.post(f"/api/worker/{lease['id']}/result", json={
            "agent_id": "real-scout", "key_version": 1, "lease_id": lease["id"], "idempotency_key": lease["idempotency_key"],
            "timestamp": ts, "nonce": "nonce-cancel-1", "body_hash": bh, "signature": sign_payload(kp.private_key_b64, sb),
            "requested_actions": lease["allowed_actions"], "result": result,
        })
        assert r.status_code == 409


def test_events_append_only_and_attacks_on_real_agents(clean_settings: Settings) -> None:
    _register_real_trio(clean_settings)
    with db_session(clean_settings.resolve_db_path()) as conn:
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute("UPDATE events SET reason = 'hack' WHERE seq = 1")
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute("DELETE FROM events WHERE seq = 1")

        imp = run_attack(conn, "impersonation", target_agent_id="real-scout", settings=clean_settings)
        assert imp["network_outcome"] == "rejected"
        assert imp["reputation_delta"]["victim"]["quality"] == 0.0
        assert imp["reputation_delta"]["attacker"]["security_incidents"] == 1

        syb = run_attack(conn, "fake_reviews", target_agent_id="real-scout", settings=clean_settings)
        assert syb["network_outcome"] == "excluded"
        assert syb["reputation_delta"]["quality"] == 0.0

        bad = run_attack(conn, "bad_work", target_agent_id="real-editor", settings=clean_settings)
        assert bad["network_outcome"] == "caught"
        assert bad["reputation_delta"]["quality"] < 0
        assert reset_attack_scenario(conn, "bad_work")["cleared_cards"] == 1
        assert verify_ledger_integrity(conn)["valid"] is True


def test_attacks_require_real_agent_when_empty(clean_settings: Settings) -> None:
    app = create_app(settings=clean_settings, enable_embedded_workers=False)
    with TestClient(app) as client:
        assert client.post("/api/attacks/impersonation/run").status_code == 400


def test_world_ui_serves_with_csp_headers(clean_settings: Settings) -> None:
    app = create_app(settings=clean_settings, enable_embedded_workers=False)
    with TestClient(app) as client:
        r = client.get("/")
        assert r.status_code == 200
        assert "world-canvas" in r.text
        assert "Content-Security-Policy" in r.headers
        assert client.get("/static/world.js").status_code == 200
        assert client.get("/static/app.js").status_code == 200
        assert client.get("/static/styles.css").status_code == 200


def test_case_studies_workspace_and_path_traversal(clean_settings: Settings) -> None:
    from app.storage.workspace import verify_expense_claims

    _register_real_trio(clean_settings)
    app = create_app(settings=clean_settings, enable_embedded_workers=False)
    with TestClient(app) as client:
        cs_resp = client.get("/api/case-studies")
        assert cs_resp.status_code == 200
        studies = {c["id"]: c for c in cs_resp.json()["case_studies"]}
        assert {"bay-harbor-cold-case", "library-hours"} <= set(studies.keys())

        bh = studies["bay-harbor-cold-case"]
        disc = client.post(
            "/api/tasks/discover",
            json={
                "title": bh["title"],
                "objective": bh["objective"],
                "data_boundary": bh["data_boundary"],
                "max_budget_calls": bh["max_budget_calls"],
                "cards": bh["cards"],
                "proposals": bh["proposals"],
            },
        )
        assert disc.status_code == 200
        run = client.post("/api/runs", json={"task_id": disc.json()["task_id"], "approved_boundary": True})
        assert run.status_code == 200
        run_id = run.json()["id"]

        ws = client.get(f"/api/runs/{run_id}/workspace")
        assert ws.status_code == 200
        paths = {f["path"] for f in ws.json()["files"]}
        assert {"input/cards.json", "output/report.md", "output/verdict.json", "log.jsonl"} <= paths

        # Path traversal must be rejected
        bad = client.get(f"/api/runs/{run_id}/workspace/file", params={"path": "../../.env"})
        assert bad.status_code in (400, 404)

    # Confirm plain-code expense verifier computes dynamically (not hardcoded)
    sample = verify_expense_claims([
        {"card_id": "EXP-01", "quote": "1. Asha, 1 Dec: cab to district office, ₹1,200, bill attached."},
        {"card_id": "EXP-02", "quote": "2. Ravi, 2 Dec: team lunch ₹850, receipt given."},
        {"card_id": "EXP-03", "quote": "3. Ravi here, lunch on 2nd Dec, 850 rupees, bill attached."},
        {"card_id": "EXP-04", "quote": "4. Meena, 3 Dec: train and taxi Rs 6,500, receipts yes."},
        {"card_id": "EXP-05", "quote": "5. Imran, 4 Dec: printer cartridges 2300, lost the bill."},
        {"card_id": "EXP-06", "quote": "6. Asha, 5 Dec: snacks ₹400, no receipt."},
    ])
    assert sample is not None
    assert sample["total"] == 12100
    assert sample["flagged_lines"] == [3, 4, 5]
    assert sample["flagged_total"] == 9650

    alt = verify_expense_claims([
        {"card_id": "EXP-01", "quote": "1. Maya, 6 Dec: cab, ₹600, no receipt."},
        {"card_id": "EXP-02", "quote": "2. Maya, 6 Dec: cab, ₹600, bill attached."},
    ])
    assert alt is not None
    assert alt["total"] == 1200
    assert alt["flagged_lines"] == [1, 2]
    assert alt["flagged_total"] == 1200


def test_tamper_test_endpoint_never_mutates_ledger(clean_settings: Settings) -> None:
    _register_real_trio(clean_settings)
    app = create_app(settings=clean_settings, enable_embedded_workers=False)
    with TestClient(app) as client:
        t = client.get("/api/ledger/tamper-test")
        assert t.status_code == 200
        td = t.json()
        assert td["simulated"] is True
        assert td["real_ledger_untouched"] is True
        assert td["valid"] is False
        assert td["tampered_seq"] >= 1
        assert client.get("/api/ledger/verify").json()["valid"] is True


def test_bad_work_flaw_modes_and_nonce_pruning(clean_settings: Settings) -> None:
    from app.workflow.orchestrator import _check_and_record_nonce

    _register_real_trio(clean_settings)
    with db_session(clean_settings.resolve_db_path()) as conn:
        # Individual selectable flaw modes must each be caught specifically
        fab = run_attack(conn, "bad_work", target_agent_id="real-editor", flaw_mode="fabricated_citation", settings=clean_settings)
        assert fab["network_outcome"] == "caught"
        assert "R2_VALID_CITATIONS" in fab["defense_summary"]

        skip = run_attack(conn, "bad_work", target_agent_id="real-editor", flaw_mode="skipped_option", settings=clean_settings)
        assert skip["network_outcome"] == "caught"
        assert "R1_ALL_PROPOSALS" in skip["defense_summary"]

        rep = get_agent_reputation(conn, "real-editor")
        assert rep["probe_entries"] == 2

        # Expired claim nonce (>15m old) gets auto-pruned on the next claim
        conn.execute(
            "INSERT INTO used_nonces (nonce, agent_id, action, seen_at) VALUES (?, ?, ?, ?)",
            ("old-nonce-123456", "real-scout", "claim", "2020-01-01T00:00:00Z"),
        )
        assert _check_and_record_nonce(conn, "real-scout", "new-nonce-123456", "claim") is True
        remaining = {r[0] for r in conn.execute("SELECT nonce FROM used_nonces").fetchall()}
        assert "old-nonce-123456" not in remaining
        assert "new-nonce-123456" in remaining


def test_premium_owner_wall_and_guest_byo(tmp_path: Path) -> None:
    cfg = Settings(
        db_path=tmp_path / "wall.db",
        key_dir=tmp_path / "keys",
        runs_dir=tmp_path / "runs",
        operator_token="owner-secret-123",
    )
    app = create_app(cfg)
    with TestClient(app) as client:
        owner_hdr = {"X-RelayMesh-Operator-Token": "owner-secret-123"}

        # Owner registers 3 premium multi-llm-hub agents
        for aid, role, caps, acts in [
            ("nvidia-scout", "researcher", ["evidence_retrieval"], ["fixture:read_cards", "artifact:write_evidence_packet"]),
            ("groq-auditor", "analyst", ["claim_verification"], ["artifact:read_evidence_packet", "fixture:verify_card_id", "artifact:write_audit_report"]),
            ("openrouter-composer", "editor", ["brief_synthesis"], ["artifact:read_audit_report", "artifact:write_final_brief"]),
        ]:
            r = client.post(
                "/api/agents/register",
                headers=owner_hdr,
                json={
                    "id": aid,
                    "owner_id": "multi-llm-hub",
                    "display_name": aid,
                    "role_hint": role,
                    "runtime_label": "multi-llm-hub",
                    "endpoint_url": "http://127.0.0.1:9001/agent/test",
                    "capabilities": caps,
                    "allowed_actions": acts,
                    "generate_local_key": True,
                },
            )
            assert r.status_code == 200

        # Guest world state sees premium_unlocked=False and locked premium agents
        ws_guest = client.get("/api/world/state").json()
        assert ws_guest["premium_unlocked"] is False
        assert ws_guest["requires_operator_token"] is True
        assert all(a["is_premium_locked"] is True for a in ws_guest["agents"])

        # Guest cannot generate local keys or target local :9001 bridge
        assert client.post(
            "/api/agents/register",
            json={
                "id": "guest-local",
                "owner_id": "guest-user",
                "display_name": "Guest",
                "generate_local_key": True,
            },
        ).status_code == 403

        # Guest CAN register their own BYO agent with a public key
        kp = generate_keypair()
        byo = client.post(
            "/api/agents/register",
            json={
                "id": "guest-byo-scout",
                "owner_id": "guest-user",
                "display_name": "Guest BYO Scout",
                "role_hint": "researcher",
                "endpoint_url": "https://guest-worker.example.com/run",
                "capabilities": ["evidence_retrieval"],
                "allowed_actions": ["fixture:read_cards", "artifact:write_evidence_packet"],
                "public_key_b64": kp.public_key_b64,
                "generate_local_key": False,
            },
        )
        assert byo.status_code == 200

        # Guest discovery excludes premium owner agents
        disc_guest = client.post(
            "/api/tasks/discover",
            json={"title": "Guest test", "objective": "Compare option A and option B safely."},
        ).json()["discovery"]
        assert disc_guest["team_complete"] is False
        assert any("premium_owner_only_bring_your_own_agent" in c["exclusion_reasons"] for c in disc_guest["candidates"])

        # Owner with token unlocks all 3 premium agents
        disc_owner = client.post(
            "/api/tasks/discover",
            headers=owner_hdr,
            json={"title": "Owner test", "objective": "Compare option A and option B safely."},
        ).json()["discovery"]
        assert disc_owner["team_complete"] is True

