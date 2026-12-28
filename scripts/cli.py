"""RelayMesh CLI — zero demo data, ready for real agents.

Examples:
  python -m scripts.cli init                   # create empty SQLite DB
  python -m scripts.cli reset                  # wipe DB back to empty world
  python -m scripts.cli serve                  # start 2D Agent World at http://127.0.0.1:8000
  python -m scripts.cli serve --lan            # two-laptop private LAN mode
  python -m scripts.cli register --id a1 --owner t1 --name "Scout" --role researcher --capabilities evidence_retrieval
  python -m scripts.cli attack impersonation --target a1
  python -m scripts.cli verify-ledger          # verify SHA-256 chain & Ed25519 signatures
"""

from __future__ import annotations

import argparse
import json
import os
import sys

import uvicorn

from app.api.main import create_app
from app.core.config import get_settings
from app.storage.db import db_session
from app.storage.events import verify_ledger_integrity
from app.storage.seed import register_agent, seed_database
from attacks.scenarios import ATTACK_TYPES, reset_attack_scenario, run_attack


def _default_actions(role: str) -> list[str]:
    if role == "researcher":
        return ["fixture:read_cards", "artifact:write_evidence_packet"]
    if role == "analyst":
        return ["artifact:read_evidence_packet", "fixture:verify_card_id", "artifact:write_audit_report"]
    if role == "editor":
        return ["artifact:read_audit_report", "artifact:write_final_brief"]
    return []


def cmd_init(_: argparse.Namespace) -> None:
    print(json.dumps(seed_database(get_settings(), reset=False), indent=2))


def cmd_reset(_: argparse.Namespace) -> None:
    print(json.dumps(seed_database(get_settings(), reset=True), indent=2))


def cmd_serve(args: argparse.Namespace) -> None:
    if args.lan:
        os.environ["RELAYMESH_LAN"] = "true"
        host = args.host or "0.0.0.0"
        embedded = False
        print(f"Starting RelayMesh (LAN mode) at http://{host}:{args.port}")
    else:
        cfg = get_settings()
        host = args.host or cfg.host
        embedded = not args.no_workers
        print(f"Starting RelayMesh Agent World at http://{host}:{args.port} (webhook workers: {'ON' if embedded else 'OFF'})")

    fresh_cfg = get_settings()
    app = create_app(
        settings=fresh_cfg.__class__(**{**fresh_cfg.__dict__, "host": host, "port": args.port}),
        enable_embedded_workers=embedded,
    )
    uvicorn.run(app, host=host, port=args.port, log_level="info")


def cmd_register(args: argparse.Namespace) -> None:
    cfg = get_settings()
    seed_database(cfg, reset=False)
    caps = [c.strip() for c in args.capabilities.split(",") if c.strip()]
    acts = [a.strip() for a in args.actions.split(",") if a.strip()] or _default_actions(args.role)
    with db_session(cfg.resolve_db_path()) as conn:
        agent = register_agent(
            conn,
            agent_id=args.agent_id,
            owner_id=args.owner,
            display_name=args.name,
            role_hint=args.role,
            avatar_style=args.role,
            capabilities=caps,
            allowed_actions=acts,
            endpoint_url=args.webhook,
            public_key_b64=args.pubkey or None,
            generate_local_key=not bool(args.pubkey),
            settings=cfg,
        )
    print(json.dumps(agent, indent=2))


def cmd_attack(args: argparse.Namespace) -> None:
    cfg = get_settings()
    seed_database(cfg, reset=False)
    targets = list(ATTACK_TYPES) if args.target == "all" else [args.target]
    reports = []
    with db_session(cfg.resolve_db_path()) as conn:
        for t in targets:
            if args.action == "reset":
                reports.append(reset_attack_scenario(conn, t))
            else:
                reports.append(run_attack(conn, t, target_agent_id=args.agent_id, settings=cfg))
    print(json.dumps(reports[0] if len(reports) == 1 else reports, indent=2))


def cmd_verify_ledger(_: argparse.Namespace) -> None:
    cfg = get_settings()
    seed_database(cfg, reset=False)
    with db_session(cfg.resolve_db_path()) as conn:
        res = verify_ledger_integrity(conn)
    print(json.dumps(res, indent=2))
    if not res["valid"]:
        sys.exit(1)


def main() -> None:
    parser = argparse.ArgumentParser(prog="relaymesh", description="RelayMesh Agent World CLI")
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("init", help="Initialize empty SQLite DB.").set_defaults(func=cmd_init)
    sub.add_parser("reset", help="Clear DB back to empty world.").set_defaults(func=cmd_reset)

    p_serve = sub.add_parser("serve", help="Run RelayMesh 2D Agent World server.")
    p_serve.add_argument("--host", default=None)
    p_serve.add_argument("--port", type=int, default=8000)
    p_serve.add_argument("--lan", action="store_true")
    p_serve.add_argument("--no-workers", action="store_true")
    p_serve.set_defaults(func=cmd_serve)

    p_reg = sub.add_parser("register", help="Register a real agent with Ed25519 key.")
    p_reg.add_argument("--id", dest="agent_id", required=True)
    p_reg.add_argument("--owner", required=True)
    p_reg.add_argument("--name", required=True)
    p_reg.add_argument("--role", choices=["researcher", "analyst", "editor", "general"], default="researcher")
    p_reg.add_argument("--capabilities", default="")
    p_reg.add_argument("--actions", default="")
    p_reg.add_argument("--webhook", default="")
    p_reg.add_argument("--pubkey", default="", help="Base64 raw 32-byte Ed25519 public key (BYO).")
    p_reg.set_defaults(func=cmd_register)

    p_atk = sub.add_parser("attack", help="Run or reset security checks against a real agent.")
    p_atk.add_argument("target", choices=[*ATTACK_TYPES, "all"])
    p_atk.add_argument("--agent-id", default=None, help="Target registered agent ID.")
    p_atk.add_argument("--action", choices=["run", "reset"], default="run")
    p_atk.set_defaults(func=cmd_attack)

    sub.add_parser("verify-ledger", help="Verify SHA-256 chain & Ed25519 signatures.").set_defaults(func=cmd_verify_ledger)

    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
