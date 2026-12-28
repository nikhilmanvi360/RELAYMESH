"""HTTP polling worker client for REAL external or local RelayMesh agents.

Workers hold ONLY their own Ed25519 private key and talk strictly to the control plane
over HTTP (zero direct database access).

Connect a real agent in two steps:
  1. Register (generates Ed25519 key locally, sends ONLY public key):
     python -m workers.runner --register --id my-scout --owner my-team \\
       --name "My Scout" --role researcher --capabilities evidence_retrieval,source_normalization

  2. Run (either forward leased work to your real agent's HTTP webhook, or use task-input mode):
     python -m workers.runner --agents my-scout --webhook http://127.0.0.1:9001/run
"""

from __future__ import annotations

import logging
import os
import threading
import time
import uuid
from pathlib import Path
from typing import Any

import httpx

from app.agents.runtime import AgentRuntime, HttpWebhookRuntime, TaskInputRuntime
from app.core.config import get_settings
from app.core.crypto import (
    build_worker_signing_body,
    ensure_agent_keyfile,
    load_agent_keyfile,
    sha256_hex,
    sign_payload,
)
from app.storage.db import utc_now_iso
from app.storage.demo_inventory import DEMO_RUNTIME

logger = logging.getLogger("relaymesh.worker")


class AgentWorker:
    """Single-agent worker that claims bounded leases and submits Ed25519-signed envelopes."""

    def __init__(
        self,
        *,
        agent_id: str,
        control_url: str,
        key_dir: Path,
        key_version: int = 1,
        demo_token: str | None = None,
        webhook_url: str | None = None,
        runtime: AgentRuntime | None = None,
        http_client: httpx.Client | None = None,
    ) -> None:
        self.agent_id = agent_id
        self.control_url = control_url.rstrip("/")
        self.key_version = key_version
        self.keypair = load_agent_keyfile(key_dir, agent_id, key_version)
        self.runtime: AgentRuntime = runtime or (
            HttpWebhookRuntime(webhook_url) if webhook_url else TaskInputRuntime()
        )
        self.headers: dict[str, str] = {}
        if demo_token:
            self.headers["X-RelayMesh-Demo-Token"] = demo_token
        self._external_client = http_client

    def _client(self) -> httpx.Client:
        if self._external_client is not None:
            return self._external_client
        return httpx.Client(base_url=self.control_url, timeout=15.0, headers=self.headers)

    def _build_claim_payload(self) -> dict[str, Any]:
        ts = utc_now_iso()
        nonce = uuid.uuid4().hex
        req_actions: list[str] = []
        body_hash = sha256_hex({"agent_id": self.agent_id, "requested_actions": req_actions})
        signing_body = build_worker_signing_body(
            agent_id=self.agent_id,
            key_version=self.key_version,
            action="claim",
            lease_id="",
            idempotency_key="",
            timestamp=ts,
            nonce=nonce,
            body_hash=body_hash,
        )
        return {
            "agent_id": self.agent_id,
            "key_version": self.key_version,
            "timestamp": ts,
            "nonce": nonce,
            "requested_actions": req_actions,
            "body_hash": body_hash,
            "signature": sign_payload(self.keypair.private_key_b64, signing_body),
        }

    def _build_result_envelope(self, lease: dict[str, Any], result: dict[str, Any]) -> dict[str, Any]:
        ts = utc_now_iso()
        nonce = uuid.uuid4().hex
        req_actions = list(lease.get("allowed_actions") or [])
        body_hash = sha256_hex({"requested_actions": req_actions, "result": result})
        signing_body = build_worker_signing_body(
            agent_id=self.agent_id,
            key_version=self.key_version,
            action="result",
            lease_id=lease["lease_id"],
            idempotency_key=lease["idempotency_key"],
            timestamp=ts,
            nonce=nonce,
            body_hash=body_hash,
        )
        return {
            "agent_id": self.agent_id,
            "key_version": self.key_version,
            "lease_id": lease["lease_id"],
            "idempotency_key": lease["idempotency_key"],
            "timestamp": ts,
            "nonce": nonce,
            "body_hash": body_hash,
            "signature": sign_payload(self.keypair.private_key_b64, signing_body),
            "requested_actions": req_actions,
            "result": result,
        }

    def step_once(self) -> dict[str, Any] | None:
        owns_client = self._external_client is None
        client = self._client()
        try:
            r = client.post("/api/worker/claim", json=self._build_claim_payload(), headers=self.headers)
            if r.status_code == 204 or not r.content:
                return None
            r.raise_for_status()
            lease = r.json().get("lease")
            if not lease:
                return None

            input_refs = lease.get("input_refs") or {}
            try:
                result = self.runtime.execute_stage(
                    stage=lease["stage"],
                    stage_input=input_refs,
                    attack_mode=input_refs.get("attack_mode"),
                )
            except Exception as exc:
                try:
                    client.post(
                        f"/api/worker/{lease['lease_id']}/release",
                        json={"agent_id": self.agent_id, "reason": f"{type(exc).__name__}: {str(exc)[:180]}"},
                        headers=self.headers,
                    )
                except Exception:
                    pass
                raise
            res = client.post(
                f"/api/worker/{lease['lease_id']}/result",
                json=self._build_result_envelope(lease, result),
                headers=self.headers,
            )
            return {
                "agent_id": self.agent_id,
                "lease_id": lease["lease_id"],
                "stage": lease["stage"],
                "status_code": res.status_code,
                "response": res.json() if res.content else {},
            }
        finally:
            if owns_client:
                client.close()


def register_via_http(
    *,
    control_url: str,
    key_dir: Path,
    agent_id: str,
    owner_id: str,
    display_name: str,
    role_hint: str,
    capabilities: list[str],
    allowed_actions: list[str],
    webhook_url: str = "",
    data_boundary: str = "sandboxed-task-inputs",
    operator_token: str | None = None,
) -> dict[str, Any]:
    """Generate Ed25519 keypair locally and register ONLY the public key with RelayMesh."""
    kp = ensure_agent_keyfile(key_dir, agent_id, 1)
    headers = {}
    if operator_token:
        headers["X-RelayMesh-Operator-Token"] = operator_token
    payload = {
        "id": agent_id,
        "owner_id": owner_id,
        "display_name": display_name,
        "role_hint": role_hint,
        "runtime_label": "webhook-agent" if webhook_url else "external-http-worker",
        "endpoint_url": webhook_url,
        "avatar_style": role_hint if role_hint in {"researcher", "analyst", "editor"} else "scout",
        "capabilities": capabilities,
        "allowed_actions": allowed_actions,
        "data_boundary": data_boundary,
        "public_key_b64": kp.public_key_b64,
        "generate_local_key": False,
    }
    with httpx.Client(base_url=control_url.rstrip("/"), timeout=15.0, headers=headers) as client:
        r = client.post("/api/agents/register", json=payload)
        r.raise_for_status()
        return r.json()


def run_team_until_idle(
    *,
    control_url: str,
    key_dir: Path,
    agent_ids: tuple[str, ...],
    demo_token: str | None = None,
    max_rounds: int = 8,
    http_client: httpx.Client | None = None,
) -> list[dict[str, Any]]:
    workers = [
        AgentWorker(
            agent_id=aid,
            control_url=control_url,
            key_dir=key_dir,
            demo_token=demo_token,
            http_client=http_client,
        )
        for aid in agent_ids
    ]
    logs: list[dict[str, Any]] = []
    for _ in range(max_rounds):
        progressed = False
        for w in workers:
            outcome = w.step_once()
            if outcome is not None:
                logs.append(outcome)
                progressed = True
        if not progressed:
            break
    return logs


def start_background_worker_loop(
    stop_event: threading.Event,
    *,
    control_url: str,
    key_dir: Path,
    demo_token: str | None = None,
    poll_interval: float = 0.75,
) -> threading.Thread:
    """Optional background supervisor polling ONLY local keyfiles that have an endpoint_url or opt-in."""

    def _loop() -> None:
        while not stop_event.is_set():
            try:
                with httpx.Client(base_url=control_url.rstrip("/"), timeout=5.0) as client:
                    r = client.get("/api/agents?status=active&include_attack_fixtures=false")
                    if r.status_code == 200:
                        agents = r.json().get("agents", [])
                        for a in agents:
                            aid = a["id"]
                            kv = int(a.get("key_version", 1))
                            key_path = key_dir / f"{aid}.v{kv}.json"
                            if not key_path.exists():
                                continue
                            # Real webhook agents run when endpoint_url is configured
                            endpoint = (a.get("endpoint_url") or "").strip()
                            if a.get("runtime_label") == DEMO_RUNTIME:
                                w = AgentWorker(
                                    agent_id=aid,
                                    control_url=control_url,
                                    key_dir=key_dir,
                                    key_version=kv,
                                    demo_token=demo_token,
                                )
                                w.step_once()
                            elif endpoint:
                                w = AgentWorker(
                                    agent_id=aid,
                                    control_url=control_url,
                                    key_dir=key_dir,
                                    key_version=kv,
                                    demo_token=demo_token,
                                    webhook_url=endpoint,
                                )
                                w.step_once()
            except Exception as exc:
                logger.debug("Background worker tick error: %s", exc)
            stop_event.wait(poll_interval)

    t = threading.Thread(target=_loop, name="relaymesh-workers", daemon=True)
    t.start()
    return t


def _default_actions_for_role(role: str) -> list[str]:
    if role == "researcher":
        return ["fixture:read_cards", "artifact:write_evidence_packet"]
    if role == "analyst":
        return ["artifact:read_evidence_packet", "fixture:verify_card_id", "artifact:write_audit_report"]
    if role == "editor":
        return ["artifact:read_audit_report", "artifact:write_final_brief"]
    return []


def main() -> None:
    import argparse
    import json

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    cfg = get_settings()
    parser = argparse.ArgumentParser(description="RelayMesh real agent worker & registration CLI.")
    parser.add_argument("--control-url", default=os.getenv("CONTROL_URL", cfg.control_url))
    parser.add_argument("--agents", default="", help="Comma-separated agent IDs to poll for.")
    parser.add_argument("--webhook", default="", help="Optional HTTP endpoint URL of your real AI agent.")
    parser.add_argument("--interval", type=float, default=0.75)
    parser.add_argument("--once", action="store_true")

    parser.add_argument("--register", action="store_true", help="Generate Ed25519 key locally and register agent.")
    parser.add_argument("--id", dest="agent_id", default="")
    parser.add_argument("--owner", default="")
    parser.add_argument("--name", default="")
    parser.add_argument("--role", choices=["researcher", "analyst", "editor", "general"], default="researcher")
    parser.add_argument("--capabilities", default="")
    parser.add_argument("--actions", default="")
    args = parser.parse_args()

    if args.register:
        if not args.agent_id or not args.owner or not args.name:
            parser.error("--register requires --id, --owner, and --name")
        caps = [c.strip() for c in args.capabilities.split(",") if c.strip()]
        acts = [a.strip() for a in args.actions.split(",") if a.strip()] or _default_actions_for_role(args.role)
        out = register_via_http(
            control_url=args.control_url,
            key_dir=cfg.resolve_key_dir(),
            agent_id=args.agent_id,
            owner_id=args.owner,
            display_name=args.name,
            role_hint=args.role,
            capabilities=caps,
            allowed_actions=acts,
            webhook_url=args.webhook,
            operator_token=cfg.operator_token,
        )
        print(json.dumps(out, indent=2))
        return

    agent_ids = tuple(a.strip() for a in args.agents.split(",") if a.strip())
    if not agent_ids:
        parser.error("Provide --agents id1,id2 (or use --register to enroll a new agent).")

    if args.once:
        workers = [
            AgentWorker(
                agent_id=aid,
                control_url=args.control_url,
                key_dir=cfg.resolve_key_dir(),
                demo_token=cfg.demo_token,
                webhook_url=args.webhook or None,
            )
            for aid in agent_ids
        ]
        results = [w.step_once() for w in workers]
        print(json.dumps([r for r in results if r is not None], indent=2))
        return

    workers = [
        AgentWorker(
            agent_id=aid,
            control_url=args.control_url,
            key_dir=cfg.resolve_key_dir(),
            demo_token=cfg.demo_token,
            webhook_url=args.webhook or None,
        )
        for aid in agent_ids
    ]
    logger.info("Polling %s -> %s", agent_ids, args.control_url)
    try:
        while True:
            did_work = False
            for w in workers:
                try:
                    out = w.step_once()
                    if out is not None:
                        did_work = True
                        logger.info("Completed %s (%s) -> HTTP %s", out["stage"], w.agent_id, out["status_code"])
                except Exception as exc:
                    logger.warning("Worker %s error: %s", w.agent_id, exc)
            if not did_work:
                time.sleep(args.interval)
    except KeyboardInterrupt:
        logger.info("Stopped.")


if __name__ == "__main__":
    main()
