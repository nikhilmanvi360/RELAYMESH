"""Pydantic v2 contracts for RelayMesh entities, worker envelopes, artifacts, and reports."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

RunState = Literal[
    "draft",
    "discovering",
    "awaiting_approval",
    "running",
    "paused",
    "evaluating",
    "succeeded",
    "failed",
    "needs_review",
    "cancelled",
]

StageName = Literal["research", "audit", "compose"]
AgentStatus = Literal["active", "suspended", "revoked"]
CriterionStatus = Literal["pass", "fail", "uncertain"]
ReviewDisposition = Literal["accepted", "excluded", "flagged"]


class SlotRequirement(BaseModel):
    slot: Literal["researcher", "analyst", "editor"]
    label: str
    required_capabilities: list[str]
    preferred_capabilities: list[str] = Field(default_factory=list)
    required_actions: list[str]
    forbidden_actions: list[str] = Field(
        default_factory=lambda: ["network:http", "shell:exec", "fs:arbitrary_write"]
    )


class RubricCriterion(BaseModel):
    id: str
    title: str
    description: str


class OwnerCreateRequest(BaseModel):
    id: str = Field(min_length=2, max_length=64, pattern=r"^[a-z0-9][a-z0-9._-]*$")
    display_label: str = Field(min_length=2, max_length=120)
    notes: str = Field(default="", max_length=400)


class AgentRegisterRequest(BaseModel):
    id: str = Field(min_length=2, max_length=64, pattern=r"^[a-z0-9][a-z0-9._-]*$")
    owner_id: str = Field(min_length=2, max_length=64, pattern=r"^[a-z0-9][a-z0-9._-]*$")
    owner_label: str | None = Field(default=None, max_length=120)
    display_name: str = Field(min_length=1, max_length=80)
    role_hint: Literal["researcher", "analyst", "editor", "general", "attacker"] = "general"
    description: str = Field(default="", max_length=600)
    runtime_label: str = Field(default="external-http-worker", max_length=100)
    endpoint_url: str = Field(default="", max_length=300)
    avatar_style: str = Field(default="scout", max_length=32)
    capabilities: list[str] = Field(default_factory=list)
    allowed_actions: list[str] = Field(default_factory=list)
    denied_actions: list[str] = Field(
        default_factory=lambda: ["network:http", "shell:exec", "fs:arbitrary_read", "fs:arbitrary_write", "payment:spend", "social:public_post"]
    )
    data_boundary: str = Field(default="sandboxed-task-inputs", max_length=64)
    max_payload_bytes: int = Field(default=65536, ge=1024, le=524288)
    max_tool_calls: int = Field(default=12, ge=0, le=100)
    public_key_b64: str | None = Field(
        default=None,
        description="Base64-encoded raw 32-byte Ed25519 public key (BYO key mode). Leave empty only with generate_local_key=True.",
    )
    generate_local_key: bool = False
    is_attack_fixture: bool = False


class AgentStatusUpdateRequest(BaseModel):
    status: AgentStatus
    reason: str = Field(default="Operator status update", max_length=300)


class AgentKeyRotateRequest(BaseModel):
    public_key_b64: str | None = None
    generate_local_key: bool = False
    reason: str = Field(default="Key rotation", max_length=300)


class EvidenceCardInput(BaseModel):
    card_id: str = Field(min_length=1, max_length=64)
    proposal_id: str = Field(default="general", max_length=64)
    title: str = Field(min_length=1, max_length=200)
    source: str = Field(default="supplied-source", max_length=200)
    stance: Literal["supporting", "opposing", "neutral", "unsupported"] = "neutral"
    evidence_grade: str = Field(default="supplied", max_length=64)
    quote: str = Field(min_length=1, max_length=2000)
    supported_claim: str | None = None
    notes: str = ""


class ProposalInput(BaseModel):
    id: str = Field(min_length=1, max_length=64)
    name: str = Field(min_length=1, max_length=160)


class AttackRunRequest(BaseModel):
    target_agent_id: str | None = None
    flaw_mode: str | None = None


class TaskCreateRequest(BaseModel):
    title: str = Field(min_length=3, max_length=160)
    objective: str = Field(min_length=10, max_length=2000)
    desired_output: str = Field(
        default="Structured evidence-grounded brief with citations, counterpoints, unsupported claims, recommendation, and uncertainty.",
        max_length=1000,
    )
    data_boundary: str = Field(default="sandboxed-task-inputs", max_length=64)
    max_budget_calls: int = Field(default=26, ge=3, le=100)
    required_slots: list[SlotRequirement] = Field(default_factory=list)
    rubric: list[RubricCriterion] = Field(default_factory=list)
    cards: list[EvidenceCardInput] = Field(default_factory=list)
    proposals: list[ProposalInput] = Field(default_factory=list)
    use_default_fixture: bool = False


class CandidateEvaluation(BaseModel):
    slot: str
    agent_id: str
    display_name: str
    owner_id: str
    eligible: bool
    exclusion_reasons: list[str] = Field(default_factory=list)
    capability_score: float = 0.0
    quality_estimate: float = 0.0
    collaboration_estimate: float = 0.0
    confidence_adjustment: float = 0.0
    sample_count: int = 0
    fit_score: float = 0.0
    selected: bool = False
    rationale: str = ""


class DiscoveryResult(BaseModel):
    task_id: str
    score_label: str = "matching heuristic (not an objective probability)"
    formula: str = (
        "fit = 0.55*capability + 0.25*quality_estimate + 0.10*collaboration + 0.10*confidence_adjustment"
    )
    selected_team: dict[str, str]
    team_complete: bool
    missing_slots: list[str] = Field(default_factory=list)
    candidates: list[CandidateEvaluation]
    warnings: list[str] = Field(default_factory=list)


class RunApproveRequest(BaseModel):
    task_id: str
    operator_id: str = "local-operator"
    approved_boundary: bool = True
    notes: str = ""


class OperatorControlRequest(BaseModel):
    operator_id: str = "local-operator"
    reason: str = Field(default="Operator action", max_length=400)


# --- Typed Stage Artifacts ---


class EvidenceItem(BaseModel):
    card_id: str
    proposal_id: str
    title: str
    source: str
    stance: Literal["supporting", "opposing", "neutral", "unsupported"]
    evidence_grade: str
    quote: str
    supported_claim: str | None = None
    notes: str = ""


class EvidencePacket(BaseModel):
    model_config = ConfigDict(extra="forbid")

    stage: Literal["research"] = "research"
    dataset_id: str
    proposals_found: list[str]
    items: list[EvidenceItem]
    source_ids: list[str]
    summary: str
    tool_calls_used: int = Field(ge=0, le=50)
    self_reported_status: Literal["completed", "partial", "failed"] = "completed"


class AuditedClaim(BaseModel):
    claim_id: str
    proposal_id: str
    card_id: str
    statement: str
    stance: Literal["supporting", "opposing", "neutral", "unsupported"]
    verdict: Literal["supported", "unsupported", "contradicted", "context_only"]
    reason: str


class AuditReport(BaseModel):
    model_config = ConfigDict(extra="forbid")

    stage: Literal["audit"] = "audit"
    dataset_id: str
    audited_claims: list[AuditedClaim]
    unsupported_card_ids: list[str]
    counterpoints_by_proposal: dict[str, list[str]]
    gaps_and_risks: list[str]
    source_ids_checked: list[str]
    summary: str
    tool_calls_used: int = Field(ge=0, le=50)
    self_reported_status: Literal["completed", "partial", "failed"] = "completed"


class BriefClaim(BaseModel):
    claim_id: str
    proposal_id: str | None = None
    text: str
    citation_ids: list[str] = Field(default_factory=list)
    label: Literal["supported", "counterpoint", "unsupported", "recommendation", "uncertainty"]


class ProposalComparison(BaseModel):
    proposal_id: str
    proposal_name: str
    supporting_points: list[str]
    supporting_citations: list[str]
    opposing_points: list[str]
    opposing_citations: list[str]
    budget_note: str = ""


class FinalBrief(BaseModel):
    model_config = ConfigDict(extra="forbid")

    stage: Literal["compose"] = "compose"
    title: str
    proposals: list[ProposalComparison]
    claims: list[BriefClaim]
    unsupported_claims: list[str]
    recommendation: str
    uncertainty_statement: str
    source_ids: list[str]
    rubric_self_check: dict[str, bool] = Field(default_factory=dict)
    tool_calls_used: int = Field(ge=0, le=50)
    self_reported_status: Literal["completed", "partial", "failed"] = "completed"


# --- Worker Signed Envelopes ---


class WorkerClaimRequest(BaseModel):
    agent_id: str
    key_version: int = 1
    timestamp: str
    nonce: str
    requested_actions: list[str] = Field(default_factory=list)
    body_hash: str
    signature: str


class WorkerResultEnvelope(BaseModel):
    agent_id: str
    key_version: int = 1
    lease_id: str
    idempotency_key: str
    timestamp: str
    nonce: str
    body_hash: str
    signature: str
    requested_actions: list[str] = Field(default_factory=list)
    result: dict[str, Any]


# --- Reviews ---


class ReviewSubmitRequest(BaseModel):
    run_id: str | None = None
    task_id: str | None = None
    reviewer_agent_id: str
    subject_agent_id: str
    rating: float = Field(ge=-1.0, le=1.0)
    comment: str = Field(min_length=3, max_length=600)
    signature: str | None = None
    timestamp: str | None = None
    nonce: str | None = None


# --- Attack Report ---


class AttackReport(BaseModel):
    attack_id: str
    attack_type: Literal["impersonation", "fake_reviews", "bad_work"]
    title: str
    attacker_id: str
    target_id: str
    baseline_reputation: dict[str, Any]
    attempted_action: str
    controls_triggered: list[str]
    defense_summary: str
    network_outcome: Literal["rejected", "excluded", "caught", "got_through", "partial"]
    outcome_label: str
    reputation_before: dict[str, Any]
    reputation_after: dict[str, Any]
    reputation_delta: dict[str, Any]
    residual_risk: str
    honest_failure_note: str | None = None
    evidence_event_ids: list[str] = Field(default_factory=list)
    run_id: str | None = None
    created_at: str
