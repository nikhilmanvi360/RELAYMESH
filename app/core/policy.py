"""Default-deny policy enforcement for RelayMesh agents and task execution."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

GLOBAL_FORBIDDEN_ACTIONS = frozenset(
    {
        "network:http",
        "shell:exec",
        "fs:arbitrary_read",
        "fs:arbitrary_write",
        "payment:spend",
        "social:public_post",
    }
)


@dataclass(frozen=True)
class PolicyDecision:
    allowed: bool
    reason: str
    violated_rules: list[str]


def check_agent_slot_eligibility(
    agent: dict[str, Any],
    *,
    required_actions: list[str],
    forbidden_actions: list[str],
    required_boundary: str,
) -> PolicyDecision:
    """Hard, non-weighted eligibility check for discovery. Default is deny."""
    violations: list[str] = []

    if agent["status"] != "active":
        violations.append(f"agent_status={agent['status']} (must be active)")

    if agent.get("is_attack_fixture"):
        violations.append("attack_fixture_account_excluded_from_normal_discovery")

    if agent["data_boundary"] != required_boundary:
        violations.append(
            f"data_boundary={agent['data_boundary']} != required={required_boundary}"
        )

    allowed_actions = set(agent["allowed_actions"])
    denied_actions = set(agent["denied_actions"])

    for req in required_actions:
        if req in denied_actions:
            violations.append(f"required_action_explicitly_denied:{req}")
        elif req not in allowed_actions:
            violations.append(f"missing_allowed_action:{req}")

    hard_forbidden = set(forbidden_actions) | GLOBAL_FORBIDDEN_ACTIONS
    bad_granted = sorted(allowed_actions & hard_forbidden)
    for bad in bad_granted:
        violations.append(f"agent_holds_forbidden_capability:{bad}")

    if violations:
        return PolicyDecision(
            allowed=False,
            reason="; ".join(violations),
            violated_rules=violations,
        )
    return PolicyDecision(
        allowed=True,
        reason="Active, fixture-bounded, and authorized for required stage actions.",
        violated_rules=[],
    )


def check_runtime_actions(
    agent: dict[str, Any],
    requested_actions: list[str],
    *,
    stage_allowed_actions: list[str],
    payload_bytes: int,
    max_payload_bytes: int,
    tool_calls_used: int = 0,
) -> PolicyDecision:
    """Enforce runtime default-deny policy on worker submissions."""
    violations: list[str] = []

    if agent["status"] != "active":
        violations.append(f"agent_not_active:{agent['status']}")

    effective_cap = min(int(agent["max_payload_bytes"]), int(max_payload_bytes))
    if payload_bytes > effective_cap:
        violations.append(f"payload_too_large:{payload_bytes}>{effective_cap}")

    if tool_calls_used > int(agent["max_tool_calls"]):
        violations.append(
            f"tool_call_budget_exceeded:{tool_calls_used}>{agent['max_tool_calls']}"
        )

    agent_allowed = set(agent["allowed_actions"])
    agent_denied = set(agent["denied_actions"])
    stage_allowed = set(stage_allowed_actions)

    for action in requested_actions:
        if action in GLOBAL_FORBIDDEN_ACTIONS:
            violations.append(f"globally_forbidden_action:{action}")
        elif action in agent_denied:
            violations.append(f"agent_denied_action:{action}")
        elif action not in agent_allowed:
            violations.append(f"agent_not_permitted:{action}")
        elif action not in stage_allowed:
            violations.append(f"action_outside_lease_scope:{action}")

    if violations:
        return PolicyDecision(
            allowed=False,
            reason="; ".join(violations),
            violated_rules=violations,
        )
    return PolicyDecision(
        allowed=True,
        reason="Within agent permission grant, lease scope, and resource bounds.",
        violated_rules=[],
    )
