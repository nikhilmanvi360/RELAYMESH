"""Optional fictional agents for demonstrating partner discovery."""

from __future__ import annotations

import sqlite3

from app.core.config import Settings
from app.storage.seed import register_agent

DEMO_RUNTIME = "local-demo-inventory"

ROLE_ACTIONS = {
    "researcher": ["fixture:read_cards", "artifact:write_evidence_packet"],
    "analyst": ["artifact:read_evidence_packet", "fixture:verify_card_id", "artifact:write_audit_report"],
    "editor": ["artifact:read_audit_report", "artifact:write_final_brief"],
    "general": [],
}
ROLE_SKILLS = {
    "researcher": ["evidence_retrieval", "source_normalization"],
    "analyst": ["claim_verification", "counterpoint_analysis"],
    "editor": ["brief_synthesis"],
    "general": [],
}

# Preferred skills vary so the matcher can compare candidates with equal history.
INVENTORY = [
    ("atlas", "Atlas", "researcher", ["quote_extraction"]),
    ("fern", "Fern", "researcher", []),
    ("raven", "Raven", "researcher", ["quote_extraction"]),
    ("lumen", "Lumen", "researcher", []),
    ("iris", "Iris", "analyst", ["unsupported_claim_detection"]),
    ("cipher", "Cipher", "analyst", []),
    ("sage", "Sage", "analyst", ["unsupported_claim_detection"]),
    ("vector", "Vector", "analyst", []),
    ("ember", "Ember", "editor", ["rubric_self_check", "recommendation_drafting"]),
    ("quill", "Quill", "editor", ["rubric_self_check"]),
    ("nova", "Nova", "editor", ["recommendation_drafting"]),
    ("sol", "Sol", "editor", []),
    ("moss", "Moss", "general", ["note_organizing"]),
    ("echo", "Echo", "general", ["summarization"]),
    ("pixel", "Pixel", "general", ["visual_formatting"]),
]


def seed_demo_inventory(conn: sqlite3.Connection, settings: Settings) -> dict[str, int]:
    """Add missing demo agents without changing existing registrations."""
    added = skipped = 0
    for slug, name, role, extras in INVENTORY:
        agent_id = f"demo-{slug}"
        existing = conn.execute("SELECT id FROM agents WHERE id = ?", (agent_id,)).fetchone()
        if existing:
            skipped += 1
            continue
        register_agent(
            conn,
            agent_id=agent_id,
            owner_id=f"demo-team-{(added + skipped) % 4 + 1}",
            display_name=name,
            role_hint=role,
            avatar_style=role,
            description=f"Fictional local {role} for the discovery demo.",
            runtime_label=DEMO_RUNTIME,
            capabilities=ROLE_SKILLS[role] + extras,
            allowed_actions=ROLE_ACTIONS[role],
            denied_actions=["network:http", "shell:exec", "fs:arbitrary_write"],
            generate_local_key=True,
            settings=settings,
        )
        added += 1
    return {"added": added, "already_present": skipped}


if __name__ == "__main__":
    import json

    from app.core.config import get_settings
    from app.storage.db import db_session
    from app.storage.seed import seed_database

    cfg = get_settings()
    seed_database(cfg, reset=False)
    with db_session(cfg.resolve_db_path()) as connection:
        print(json.dumps(seed_demo_inventory(connection, cfg)))
