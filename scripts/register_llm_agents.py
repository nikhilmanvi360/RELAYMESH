"""Register all 5 real multi-provider LLM agents into RelayMesh over HTTP.

Generates a unique local Ed25519 keypair per agent in `.keys/` (gitignored) and sends
ONLY the public key to the RelayMesh control plane (`POST /api/agents/register`).
Never sends API keys to RelayMesh — keys stay strictly inside `workers/llm_bridge.py`.

Usage:
  python -m scripts.register_llm_agents
  python -m scripts.register_llm_agents --only-configured
"""

from __future__ import annotations

import argparse
import json
import os

from dotenv import load_dotenv

from app.core.config import REPO_ROOT, get_settings
from workers.llm_bridge import PROVIDERS, _provider_key
from workers.runner import register_via_http

load_dotenv(REPO_ROOT / ".env", override=False)

AGENT_SPECS = [
    {
        "provider": "nvidia",
        "id": "nvidia-scout",
        "owner_id": "multi-llm-hub",
        "display_name": "NVIDIA Scout",
        "role_hint": "researcher",
        "capabilities": ["evidence_retrieval", "source_normalization", "quote_extraction"],
        "allowed_actions": ["fixture:read_cards", "artifact:write_evidence_packet"],
    },
    {
        "provider": "groq",
        "id": "groq-auditor",
        "owner_id": "multi-llm-hub",
        "display_name": "Groq Auditor",
        "role_hint": "analyst",
        "capabilities": ["claim_verification", "counterpoint_analysis", "unsupported_claim_detection"],
        "allowed_actions": ["artifact:read_evidence_packet", "fixture:verify_card_id", "artifact:write_audit_report"],
    },
    {
        "provider": "gemini",
        "id": "gemini-auditor",
        "owner_id": "multi-llm-hub",
        "display_name": "Gemini Auditor",
        "role_hint": "analyst",
        "capabilities": ["claim_verification", "counterpoint_analysis", "unsupported_claim_detection"],
        "allowed_actions": ["artifact:read_evidence_packet", "fixture:verify_card_id", "artifact:write_audit_report"],
    },
    {
        "provider": "openrouter",
        "id": "openrouter-composer",
        "owner_id": "multi-llm-hub",
        "display_name": "OpenRouter Composer",
        "role_hint": "editor",
        "capabilities": ["brief_synthesis", "rubric_self_check", "recommendation_drafting"],
        "allowed_actions": ["artifact:read_audit_report", "artifact:write_final_brief"],
    },
    {
        "provider": "cerebras",
        "id": "cerebras-composer",
        "owner_id": "multi-llm-hub",
        "display_name": "Cerebras Composer",
        "role_hint": "editor",
        "capabilities": ["brief_synthesis", "recommendation_drafting"],
        "allowed_actions": ["artifact:read_audit_report", "artifact:write_final_brief"],
    },
]


def main() -> None:
    cfg = get_settings()
    parser = argparse.ArgumentParser(description="Register multi-provider LLM agents into RelayMesh.")
    parser.add_argument("--control-url", default=os.getenv("CONTROL_URL", cfg.control_url))
    parser.add_argument("--bridge-url", default=os.getenv("LLM_BRIDGE_URL", "http://127.0.0.1:9001"))
    parser.add_argument("--operator-token", default=os.getenv("RELAYMESH_OPERATOR_TOKEN", cfg.operator_token or ""))
    parser.add_argument("--only-configured", action="store_true", help="Skip providers without an API key set in .env.")
    args = parser.parse_args()
    op_token = (args.operator_token or "").strip() or None

    results = []
    for spec in AGENT_SPECS:
        pname = spec["provider"]
        has_key = bool(_provider_key(PROVIDERS[pname]))
        if args.only_configured and not has_key:
            print(f"SKIP {spec['id']} ({PROVIDERS[pname].api_key_env} not set)")
            continue
        webhook = f"{args.bridge_url.rstrip('/')}/agent/{pname}"
        try:
            out = register_via_http(
                control_url=args.control_url,
                key_dir=cfg.resolve_key_dir(),
                agent_id=spec["id"],
                owner_id=spec["owner_id"],
                display_name=spec["display_name"],
                role_hint=spec["role_hint"],
                capabilities=spec["capabilities"],
                allowed_actions=spec["allowed_actions"],
                webhook_url=webhook,
                operator_token=op_token,
            )
            results.append({"id": spec["id"], "provider": pname, "key_configured": has_key, "fingerprint": out["agent"]["key_fingerprint"]})
        except Exception as exc:
            results.append({"id": spec["id"], "provider": pname, "error": str(exc)})

    print(json.dumps(results, indent=2))


if __name__ == "__main__":
    main()
