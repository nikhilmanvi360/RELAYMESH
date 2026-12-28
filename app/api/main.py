"""FastAPI control plane for RelayMesh — 2D Agent World & Real Agent Onboarding.

Clean empty startup with zero demo data. Real agents register with Ed25519 public keys
(BYO key or local keyfile helper) and connect over HTTP polling or webhook adapters.
"""

from __future__ import annotations

import hmac
import json
import threading
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import Depends, FastAPI, Header, HTTPException, Request, Response
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from app.core.config import Settings, get_settings
from app.core.schemas import (
    AgentKeyRotateRequest,
    AgentRegisterRequest,
    AgentStatusUpdateRequest,
    AttackRunRequest,
    OperatorControlRequest,
    OwnerCreateRequest,
    ReviewSubmitRequest,
    RunApproveRequest,
    TaskCreateRequest,
    WorkerClaimRequest,
    WorkerResultEnvelope,
)
from app.core.state_machine import InvalidTransitionError
from app.discovery.matcher import is_premium_agent
from app.storage.db import db_session
from app.storage.events import list_events, simulate_ledger_tamper, verify_ledger_integrity
from app.storage.fixtures import get_default_task_template, list_case_studies
from app.storage.demo_inventory import seed_demo_inventory
from app.storage.workspace import (
    list_workspace_files,
    materialize_run_workspace,
    read_workspace_file,
)
from app.storage.seed import (
    fetch_agent_row,
    list_agent_rows,
    list_owners,
    register_agent,
    register_owner,
    rotate_agent_key,
    seed_database,
    update_agent_status,
)
from app.trust.reputation import get_agent_reputation
from app.trust.reviews import list_reviews, submit_review
from app.workflow.orchestrator import (
    WorkflowError,
    cancel_run,
    claim_next_lease,
    create_task_and_discover,
    get_run_detail,
    list_runs,
    pause_run,
    release_lease,
    resume_run,
    start_approved_run,
    submit_lease_result,
)
from attacks.scenarios import (
    ATTACK_TYPES,
    list_attack_reports,
    reset_attack_scenario,
    run_attack,
)
from workers.runner import start_background_worker_loop

UI_DIR = Path(__file__).resolve().parents[1] / "ui"


def _verify_worker_transport_token(
    request: Request,
    x_relaymesh_demo_token: str | None = Header(default=None),
) -> None:
    cfg: Settings = request.app.state.settings
    if cfg.demo_token:
        if not x_relaymesh_demo_token or not hmac.compare_digest(x_relaymesh_demo_token, cfg.demo_token):
            raise HTTPException(status_code=401, detail="Invalid X-RelayMesh-Demo-Token.")


def _is_operator_unlocked(request: Request) -> bool:
    cfg: Settings = request.app.state.settings
    if not cfg.operator_token:
        return True
    tok = request.headers.get("X-RelayMesh-Operator-Token")
    return bool(tok and hmac.compare_digest(tok, cfg.operator_token))


def _verify_operator_token(
    request: Request,
    x_relaymesh_operator_token: str | None = Header(default=None),
) -> None:
    cfg: Settings = request.app.state.settings
    if cfg.operator_token:
        if not x_relaymesh_operator_token or not hmac.compare_digest(x_relaymesh_operator_token, cfg.operator_token):
            raise HTTPException(status_code=401, detail="Invalid X-RelayMesh-Operator-Token.")


def create_app(
    settings: Settings | None = None,
    *,
    enable_embedded_workers: bool = False,
) -> FastAPI:
    cfg = settings or get_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        seed_database(app.state.settings, reset=False)
        stop_event = threading.Event()
        app.state.worker_stop = stop_event
        if app.state.enable_embedded_workers:
            control_url = f"http://127.0.0.1:{app.state.settings.port}"
            start_background_worker_loop(
                stop_event,
                control_url=control_url,
                key_dir=app.state.settings.resolve_key_dir(),
                demo_token=app.state.settings.demo_token,
            )
        try:
            yield
        finally:
            stop_event.set()

    app = FastAPI(
        title="RelayMesh Control Plane",
        version="0.2.0",
        description="2D gamified agent world with Ed25519 identity, autonomous discovery, and real agent onboarding.",
        lifespan=lifespan,
    )
    app.state.settings = cfg
    app.state.enable_embedded_workers = enable_embedded_workers

    static_dir = UI_DIR / "static"
    templates_dir = UI_DIR / "templates"
    static_dir.mkdir(parents=True, exist_ok=True)
    templates_dir.mkdir(parents=True, exist_ok=True)
    app.mount("/static", StaticFiles(directory=str(static_dir)), name="static")
    templates = Jinja2Templates(directory=str(templates_dir))

    @app.middleware("http")
    async def security_headers(request: Request, call_next):
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers[
            "Content-Security-Policy"
        ] = "default-src 'self'; img-src 'self' data:; style-src 'self'; script-src 'self'; frame-ancestors 'none'; base-uri 'self'"
        return response

    def db_path() -> Path:
        return app.state.settings.resolve_db_path()

    @app.exception_handler(WorkflowError)
    async def workflow_error_handler(_: Request, exc: WorkflowError) -> JSONResponse:
        return JSONResponse(status_code=exc.status_code, content={"error": exc.code, "message": exc.message, "detail": exc.detail})

    @app.exception_handler(InvalidTransitionError)
    async def transition_error_handler(_: Request, exc: InvalidTransitionError) -> JSONResponse:
        return JSONResponse(status_code=409, content={"error": "invalid_transition", "message": str(exc)})

    # ---------------- HTML World UI ----------------

    @app.get("/", response_class=HTMLResponse)
    async def index(request: Request) -> HTMLResponse:
        return templates.TemplateResponse(
            request,
            "index.html",
            {
                "lan_mode": app.state.settings.lan_mode,
                "runtime_mode": app.state.settings.runtime_mode,
                "requires_operator_token": bool(app.state.settings.operator_token),
            },
        )

    # ---------------- Health, Reset, World State ----------------

    @app.get("/api/health")
    def health() -> dict[str, Any]:
        return {
            "status": "ok",
            "lan_mode": app.state.settings.lan_mode,
            "runtime_mode": app.state.settings.runtime_mode,
            "external_side_effects": "disabled",
        }

    @app.post("/api/system/reset", dependencies=[Depends(_verify_operator_token)])
    def system_reset() -> dict[str, Any]:
        return {"status": "reset", "detail": seed_database(app.state.settings, reset=True)}

    @app.get("/api/task-template")
    def task_template() -> dict[str, Any]:
        return get_default_task_template()

    @app.get("/api/case-studies")
    def case_studies() -> dict[str, Any]:
        return {"case_studies": list_case_studies()}

    @app.post("/api/demo/inventory", dependencies=[Depends(_verify_operator_token)])
    def load_demo_inventory() -> dict[str, int]:
        with db_session(db_path()) as conn:
            return seed_demo_inventory(conn, app.state.settings)

    @app.get("/api/ledger/verify")
    def ledger_verify() -> dict[str, Any]:
        with db_session(db_path()) as conn:
            return verify_ledger_integrity(conn)

    @app.get("/api/ledger/tamper-test")
    def ledger_tamper_test() -> dict[str, Any]:
        with db_session(db_path()) as conn:
            return simulate_ledger_tamper(conn)

    @app.get("/api/events")
    def all_events(limit: int = 80) -> dict[str, Any]:
        with db_session(db_path()) as conn:
            evts = list_events(conn)
            return {"events": evts[-max(1, min(300, limit)):], "total": len(evts)}

    @app.get("/api/world/state")
    def world_state(request: Request) -> dict[str, Any]:
        """Single fast snapshot powering the 2D gamified canvas world."""
        premium_unlocked = _is_operator_unlocked(request)
        with db_session(db_path()) as conn:
            agents_raw = list_agent_rows(conn)
            runs = list_runs(conn)
            active_leases = [
                dict(r)
                for r in conn.execute(
                    "SELECT id, run_id, stage, agent_id, status, expires_at FROM leases WHERE status IN ('pending', 'claimed')"
                ).fetchall()
            ]
            lease_by_agent = {l["agent_id"]: l for l in active_leases}

            # Build real derived social relationships strictly from succeeded non-attack runs
            completed_runs_rows = conn.execute(
                """
                SELECT r.id, r.state, r.selected_team_json, r.created_at, t.title AS task_title
                FROM runs r JOIN tasks t ON t.id = r.task_id
                WHERE r.is_attack_run = 0 AND r.state = 'succeeded'
                ORDER BY r.created_at DESC
                """
            ).fetchall()
            edge_map: dict[tuple[str, str], list[dict[str, Any]]] = {}
            agent_collab_count: dict[str, int] = {}
            agent_teammates: dict[str, dict[str, int]] = {}
            name_by_id = {a["id"]: a["display_name"] for a in agents_raw}

            for cr in completed_runs_rows:
                team = json.loads(cr["selected_team_json"] or "{}")
                members = sorted({aid for aid in team.values() if aid})
                for m in members:
                    agent_collab_count[m] = agent_collab_count.get(m, 0) + 1
                mission_ref = {
                    "id": cr["id"],
                    "title": cr["task_title"],
                    "state": cr["state"],
                    "created_at": cr["created_at"],
                }
                for i in range(len(members)):
                    for j in range(i + 1, len(members)):
                        a_id, b_id = members[i], members[j]
                        edge_map.setdefault((a_id, b_id), []).append(mission_ref)
                        agent_teammates.setdefault(a_id, {})[b_id] = agent_teammates.setdefault(a_id, {}).get(b_id, 0) + 1
                        agent_teammates.setdefault(b_id, {})[a_id] = agent_teammates.setdefault(b_id, {}).get(a_id, 0) + 1

            relationships = [
                {
                    "source": a_id,
                    "target": b_id,
                    "weight": len(missions),
                    "missions": missions,
                }
                for (a_id, b_id), missions in sorted(edge_map.items())
            ]

            agents = []
            for a in agents_raw:
                rep = get_agent_reputation(conn, a["id"])
                active_lease = lease_by_agent.get(a["id"])
                if a["is_attack_fixture"]:
                    station = "arena"
                    activity = "probe"
                    ui_status = "probe"
                elif a["status"] != "active":
                    station = "bench"
                    activity = a["status"]
                    ui_status = "paused"
                elif "network:http" in a["allowed_actions"] or "shell:exec" in a["allowed_actions"]:
                    station = "gate"
                    activity = "blocked"
                    ui_status = "paused"
                elif active_lease:
                    stage = active_lease["stage"]
                    station = "archive" if stage == "research" else ("audit" if stage == "audit" else "studio")
                    activity = f"{stage}:{active_lease['status']}"
                    ui_status = "busy"
                else:
                    station = "commons"
                    activity = "idle"
                    ui_status = "available"

                teammates = [
                    {"id": tid, "display_name": name_by_id.get(tid, tid), "shared_missions": cnt}
                    for tid, cnt in sorted(agent_teammates.get(a["id"], {}).items(), key=lambda x: (-x[1], x[0]))
                ]
                latest_rep = rep["history"][0] if rep.get("history") else None

                agents.append(
                    {
                        **a,
                        "station": station,
                        "activity": activity,
                        "ui_status": ui_status,
                        "active_lease": active_lease,
                        "is_premium": is_premium_agent(a),
                        "is_premium_locked": is_premium_agent(a) and not premium_unlocked,
                        "completed_collaborations": agent_collab_count.get(a["id"], 0),
                        "previous_teammates": teammates,
                        "last_reputation_reason": latest_rep["reason"] if latest_rep else None,
                        "last_reputation_delta": latest_rep["delta"] if latest_rep else None,
                        "reputation": {
                            "sample_count": rep["sample_count"],
                            "confidence": rep["confidence"],
                            "confidence_label": rep["confidence_label"],
                            "insufficient_history": rep["insufficient_history"],
                            "security_incidents": rep["security_incidents"],
                            "probe_entries": rep["probe_entries"],
                            "excluded_reviews": rep["excluded_reviews"],
                            "accepted_reviews": rep["accepted_reviews"],
                            "dimensions": rep["dimensions"],
                        },
                    }
                )

            # Reconstruct current mission with real discovery evaluations on page refresh
            current_mission = None
            non_attack_runs = [r for r in runs if not r.get("is_attack_run")]
            active_first = [r for r in non_attack_runs if r["state"] in ("running", "paused", "evaluating", "needs_review")]
            chosen_run = active_first[0] if active_first else (non_attack_runs[0] if non_attack_runs else None)
            if chosen_run:
                t_row = conn.execute(
                    "SELECT discovery_json, objective, title FROM tasks WHERE id = ?",
                    (chosen_run["task_id"],),
                ).fetchone()
                disc = json.loads(t_row["discovery_json"]) if (t_row and t_row["discovery_json"]) else {}
                current_mission = {
                    **chosen_run,
                    "discovery": disc if isinstance(disc, dict) else {},
                }

            reports = list_attack_reports(conn, active_only=True)
            latest_attacks: dict[str, Any] = {}
            for rep_row in reports:
                latest_attacks.setdefault(rep_row["attack_type"], rep_row)

            return {
                "owners": list_owners(conn),
                "agents": agents,
                "relationships": relationships,
                "current_mission": current_mission,
                "premium_unlocked": premium_unlocked,
                "requires_operator_token": bool(app.state.settings.operator_token),
                "runs": runs[:25],
                "active_leases": active_leases,
                "reviews": list_reviews(conn)[:50],
                "attacks": {"attack_types": list(ATTACK_TYPES), "latest": latest_attacks, "reports": reports},
                "events": list_events(conn)[-30:],
                "ledger": verify_ledger_integrity(conn),
            }

    # ---------------- Owners ----------------

    @app.get("/api/owners")
    def owners_list() -> dict[str, Any]:
        with db_session(db_path()) as conn:
            return {"owners": list_owners(conn)}

    @app.post("/api/owners", dependencies=[Depends(_verify_operator_token)])
    def owners_create(req: OwnerCreateRequest) -> dict[str, Any]:
        with db_session(db_path()) as conn:
            return register_owner(conn, owner_id=req.id, display_label=req.display_label, notes=req.notes)

    # ---------------- Agents (Real Onboarding) ----------------

    @app.get("/api/agents")
    def list_agents(
        capability: str | None = None,
        status: str | None = None,
        min_samples: int = 0,
        include_attack_fixtures: bool = True,
    ) -> dict[str, Any]:
        with db_session(db_path()) as conn:
            agents = list_agent_rows(conn)
            out = []
            for a in agents:
                if not include_attack_fixtures and a["is_attack_fixture"]:
                    continue
                if status and a["status"] != status:
                    continue
                if capability and capability not in a["capabilities"]:
                    continue
                rep = get_agent_reputation(conn, a["id"])
                if rep["sample_count"] < min_samples:
                    continue
                out.append(
                    {
                        **a,
                        "reputation": {
                            "sample_count": rep["sample_count"],
                            "confidence": rep["confidence"],
                            "confidence_label": rep["confidence_label"],
                            "insufficient_history": rep["insufficient_history"],
                            "security_incidents": rep["security_incidents"],
                            "probe_entries": rep["probe_entries"],
                            "excluded_reviews": rep["excluded_reviews"],
                            "accepted_reviews": rep["accepted_reviews"],
                            "dimensions": rep["dimensions"],
                        },
                    }
                )
            return {"agents": out}

    @app.post("/api/agents/register")
    def agent_register(req: AgentRegisterRequest, request: Request) -> dict[str, Any]:
        unlocked = _is_operator_unlocked(request)
        if not unlocked:
            if req.generate_local_key:
                raise HTTPException(status_code=403, detail="Guest mode requires a BYO Ed25519 public key (local key generation is owner-only).")
            if not req.public_key_b64:
                raise HTTPException(status_code=400, detail="Guest mode requires public_key_b64.")
            if req.owner_id == "multi-llm-hub" or req.runtime_label == "multi-llm-hub":
                raise HTTPException(status_code=403, detail="Owner namespace 'multi-llm-hub' is reserved.")
            ep = (req.endpoint_url or "").lower()
            if "127.0.0.1" in ep or "localhost" in ep or ":9001" in ep:
                raise HTTPException(status_code=403, detail="Guest agents cannot target local bridge endpoints.")
        with db_session(db_path()) as conn:
            try:
                agent = register_agent(
                    conn,
                    agent_id=req.id,
                    owner_id=req.owner_id,
                    owner_label=req.owner_label,
                    display_name=req.display_name,
                    role_hint=req.role_hint,
                    description=req.description,
                    runtime_label=req.runtime_label,
                    endpoint_url=req.endpoint_url,
                    avatar_style=req.avatar_style,
                    capabilities=req.capabilities,
                    allowed_actions=req.allowed_actions,
                    denied_actions=req.denied_actions,
                    data_boundary=req.data_boundary,
                    max_payload_bytes=req.max_payload_bytes,
                    max_tool_calls=req.max_tool_calls,
                    public_key_b64=req.public_key_b64,
                    generate_local_key=req.generate_local_key,
                    is_attack_fixture=req.is_attack_fixture,
                    settings=app.state.settings,
                )
            except ValueError as exc:
                raise HTTPException(status_code=400, detail=str(exc))
            return {
                "agent": agent,
                "worker_command": f"python -m workers.runner --control-url {app.state.settings.control_url} --agents {agent['id']}",
            }

    @app.get("/api/agents/{agent_id}")
    def get_agent(agent_id: str) -> dict[str, Any]:
        with db_session(db_path()) as conn:
            agent = fetch_agent_row(conn, agent_id)
            if agent is None:
                raise HTTPException(status_code=404, detail=f"Agent '{agent_id}' not found.")
            rep = get_agent_reputation(conn, agent_id)
            keys = [
                dict(r)
                for r in conn.execute(
                    "SELECT key_version, key_fingerprint, status, created_at, retired_at FROM agent_keys WHERE agent_id = ? ORDER BY key_version DESC",
                    (agent_id,),
                ).fetchall()
            ]
            return {
                "agent": agent,
                "reputation": rep,
                "key_history": keys,
                "reviews": list_reviews(conn, subject_agent_id=agent_id),
            }

    @app.patch("/api/agents/{agent_id}/status", dependencies=[Depends(_verify_operator_token)])
    def agent_status(agent_id: str, req: AgentStatusUpdateRequest) -> dict[str, Any]:
        with db_session(db_path()) as conn:
            try:
                return {"agent": update_agent_status(conn, agent_id=agent_id, status=req.status, reason=req.reason)}
            except LookupError as exc:
                raise HTTPException(status_code=404, detail=str(exc))
            except ValueError as exc:
                raise HTTPException(status_code=400, detail=str(exc))

    @app.post("/api/agents/{agent_id}/keys/rotate", dependencies=[Depends(_verify_operator_token)])
    def agent_rotate_key(agent_id: str, req: AgentKeyRotateRequest) -> dict[str, Any]:
        with db_session(db_path()) as conn:
            try:
                return {
                    "agent": rotate_agent_key(
                        conn,
                        agent_id=agent_id,
                        public_key_b64=req.public_key_b64,
                        generate_local_key=req.generate_local_key,
                        reason=req.reason,
                        settings=app.state.settings,
                    )
                }
            except LookupError as exc:
                raise HTTPException(status_code=404, detail=str(exc))
            except ValueError as exc:
                raise HTTPException(status_code=400, detail=str(exc))

    @app.get("/api/agents/{agent_id}/reputation")
    def get_reputation(agent_id: str) -> dict[str, Any]:
        with db_session(db_path()) as conn:
            if fetch_agent_row(conn, agent_id) is None:
                raise HTTPException(status_code=404, detail=f"Agent '{agent_id}' not found.")
            return get_agent_reputation(conn, agent_id)

    # ---------------- Discovery & Tasks ----------------

    @app.post("/api/tasks/discover")
    def discover(req: TaskCreateRequest, request: Request) -> dict[str, Any]:
        unlocked = _is_operator_unlocked(request)
        with db_session(db_path()) as conn:
            return create_task_and_discover(conn, req, allow_premium=unlocked)

    # ---------------- Runs & Controls ----------------

    @app.get("/api/runs")
    def runs_list() -> dict[str, Any]:
        with db_session(db_path()) as conn:
            return {"runs": list_runs(conn)}

    @app.post("/api/runs")
    def create_run(req: RunApproveRequest, request: Request) -> dict[str, Any]:
        unlocked = _is_operator_unlocked(request)
        with db_session(db_path()) as conn:
            if not unlocked:
                t_row = conn.execute("SELECT discovery_json FROM tasks WHERE id = ?", (req.task_id,)).fetchone()
                if t_row and t_row["discovery_json"]:
                    disc = json.loads(t_row["discovery_json"])
                    for aid in (disc.get("selected_team") or {}).values():
                        ag = fetch_agent_row(conn, aid)
                        if ag and is_premium_agent(ag):
                            raise HTTPException(
                                status_code=403,
                                detail=f"Agent '{aid}' is owner-only premium. Enter Operator Token or bring your own agent.",
                            )
            out = start_approved_run(
                conn,
                task_id=req.task_id,
                operator_id=req.operator_id,
                approved_boundary=req.approved_boundary,
                notes=req.notes,
                lease_ttl_seconds=app.state.settings.lease_ttl_seconds,
            )
            materialize_run_workspace(conn, out["id"], app.state.settings.resolve_runs_dir())
            return out

    @app.get("/api/runs/{run_id}")
    def run_detail(run_id: str) -> dict[str, Any]:
        with db_session(db_path()) as conn:
            return get_run_detail(conn, run_id)

    @app.get("/api/runs/{run_id}/workspace")
    def run_workspace(run_id: str) -> dict[str, Any]:
        runs_dir = app.state.settings.resolve_runs_dir()
        with db_session(db_path()) as conn:
            try:
                materialize_run_workspace(conn, run_id, runs_dir)
            except KeyError:
                raise HTTPException(status_code=404, detail=f"Run '{run_id}' not found.")
            except ValueError as exc:
                raise HTTPException(status_code=400, detail=str(exc))
        return list_workspace_files(runs_dir, run_id)

    @app.get("/api/runs/{run_id}/workspace/file")
    def run_workspace_file(run_id: str, path: str) -> dict[str, Any]:
        runs_dir = app.state.settings.resolve_runs_dir()
        try:
            return read_workspace_file(runs_dir, run_id, path)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))
        except FileNotFoundError:
            raise HTTPException(status_code=404, detail="Workspace file not found.")

    @app.get("/api/runs/{run_id}/events")
    def run_events(run_id: str) -> dict[str, Any]:
        with db_session(db_path()) as conn:
            return {"run_id": run_id, "events": list_events(conn, run_id)}

    @app.get("/api/runs/{run_id}/artifacts")
    def run_artifacts(run_id: str) -> dict[str, Any]:
        with db_session(db_path()) as conn:
            detail = get_run_detail(conn, run_id)
            return {
                "run_id": run_id,
                "artifacts": detail["artifacts"],
                "evaluations": detail["evaluations"],
                "provenance": detail["provenance"],
            }

    @app.post("/api/runs/{run_id}/pause", dependencies=[Depends(_verify_operator_token)])
    def run_pause(run_id: str, req: OperatorControlRequest | None = None) -> dict[str, Any]:
        body = req or OperatorControlRequest()
        with db_session(db_path()) as conn:
            return pause_run(conn, run_id, operator_id=body.operator_id, reason=body.reason)

    @app.post("/api/runs/{run_id}/resume", dependencies=[Depends(_verify_operator_token)])
    def run_resume(run_id: str, req: OperatorControlRequest | None = None) -> dict[str, Any]:
        body = req or OperatorControlRequest()
        with db_session(db_path()) as conn:
            return resume_run(
                conn, run_id, operator_id=body.operator_id, reason=body.reason,
                lease_ttl_seconds=app.state.settings.lease_ttl_seconds,
            )

    @app.post("/api/runs/{run_id}/cancel", dependencies=[Depends(_verify_operator_token)])
    def run_cancel(run_id: str, req: OperatorControlRequest | None = None) -> dict[str, Any]:
        body = req or OperatorControlRequest()
        with db_session(db_path()) as conn:
            return cancel_run(conn, run_id, operator_id=body.operator_id, reason=body.reason)

    # ---------------- Worker Lease Protocol ----------------

    @app.post("/api/worker/claim", dependencies=[Depends(_verify_worker_transport_token)])
    def worker_claim(req: WorkerClaimRequest) -> Response:
        with db_session(db_path()) as conn:
            lease = claim_next_lease(conn, req)
            if lease is None:
                return Response(status_code=204)
            return JSONResponse(status_code=200, content={"lease": lease})

    @app.post("/api/worker/{lease_id}/release", dependencies=[Depends(_verify_worker_transport_token)])
    def worker_release(lease_id: str, body: dict[str, Any]) -> dict[str, Any]:
        with db_session(db_path()) as conn:
            return release_lease(
                conn,
                lease_id,
                agent_id=str(body.get("agent_id") or ""),
                reason=str(body.get("reason") or "Worker error")[:300],
            )

    @app.post("/api/worker/{lease_id}/result", dependencies=[Depends(_verify_worker_transport_token)])
    def worker_result(lease_id: str, env: WorkerResultEnvelope) -> dict[str, Any]:
        with db_session(db_path()) as conn:
            out = submit_lease_result(conn, lease_id, env, settings=app.state.settings)
            if out.get("run_id"):
                try:
                    materialize_run_workspace(conn, str(out["run_id"]), app.state.settings.resolve_runs_dir())
                except (KeyError, ValueError):
                    pass
            return out

    # ---------------- Reviews ----------------

    @app.get("/api/reviews")
    def reviews_list(subject_agent_id: str | None = None) -> dict[str, Any]:
        with db_session(db_path()) as conn:
            return {"reviews": list_reviews(conn, subject_agent_id=subject_agent_id)}

    @app.post("/api/reviews", dependencies=[Depends(_verify_operator_token)])
    def reviews_submit(req: ReviewSubmitRequest) -> dict[str, Any]:
        with db_session(db_path()) as conn:
            try:
                return submit_review(
                    conn,
                    reviewer_agent_id=req.reviewer_agent_id,
                    subject_agent_id=req.subject_agent_id,
                    rating=req.rating,
                    comment=req.comment,
                    run_id=req.run_id,
                    task_id=req.task_id,
                )
            except ValueError as exc:
                raise HTTPException(status_code=400, detail=str(exc))

    # ---------------- Security Arena ----------------

    @app.get("/api/attacks")
    def attacks_list(active_only: bool = True) -> dict[str, Any]:
        with db_session(db_path()) as conn:
            reports = list_attack_reports(conn, active_only=active_only)
            latest_by_type: dict[str, Any] = {}
            for r in reports:
                latest_by_type.setdefault(r["attack_type"], r)
            return {"attack_types": list(ATTACK_TYPES), "latest": latest_by_type, "reports": reports}

    @app.post("/api/attacks/{attack_type}/run", dependencies=[Depends(_verify_operator_token)])
    def attack_run(attack_type: str, req: AttackRunRequest | None = None) -> dict[str, Any]:
        if attack_type not in ATTACK_TYPES:
            raise HTTPException(status_code=404, detail=f"Unknown attack '{attack_type}'.")
        with db_session(db_path()) as conn:
            try:
                return run_attack(
                    conn,
                    attack_type,
                    target_agent_id=req.target_agent_id if req else None,
                    flaw_mode=req.flaw_mode if req else None,
                    settings=app.state.settings,
                )
            except ValueError as exc:
                raise HTTPException(status_code=400, detail=str(exc))

    @app.post("/api/attacks/{attack_type}/reset", dependencies=[Depends(_verify_operator_token)])
    def attack_reset(attack_type: str) -> dict[str, Any]:
        if attack_type not in ATTACK_TYPES:
            raise HTTPException(status_code=404, detail=f"Unknown attack '{attack_type}'.")
        with db_session(db_path()) as conn:
            return reset_attack_scenario(conn, attack_type)

    return app


app = create_app(enable_embedded_workers=False)
