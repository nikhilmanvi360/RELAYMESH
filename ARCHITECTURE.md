# Core Architecture: RelayMesh

**Version:** 1.0 · **Target:** solo hackathon MVP with an upgrade path to a larger network

## 1. Architecture summary

Build the hackathon version as a modular monolith plus separately runnable agent workers. One FastAPI control plane owns task state, discovery, policy decisions, event storage, evaluations, reputation, and the web API. Workers register and poll for bounded task leases; each worker has its own signing key and capability manifest. SQLite is the local source of truth. A thin web UI reads the API and displays agent cards, run events, artifacts, trust evidence, and attack reports.

Keep worker transport on the private local network. For the simplest demo, all processes can run on one laptop. For the two-laptop setup, laptop A runs control plane/UI/database; laptop B runs the three workers and attack client. Provide a single-laptop mode as the reliable fallback.

## 2. High-level component diagram

```mermaid
flowchart LR
    OP[Operator browser] --> UI[Web UI]
    UI --> API[FastAPI control plane]
    API --> DISC[Capability matcher]
    API --> POL[Policy gate]
    API --> WF[Workflow orchestrator]
    API --> EV[Evaluator]
    EV --> REP[Reputation ledger]
    API --> DB[(SQLite event and state store)]
    WF --> Q[Task lease queue / DB]
    Q --> S[Scout worker]
    Q --> A[Auditor worker]
    Q --> C[Composer worker]
    S --> API
    A --> API
    C --> API
    ATT[Attack harness] --> API
    POL --> WF
```

The worker arrow to API represents authenticated result submission; workers receive no direct database access. For an even smaller first slice, the orchestrator can call in-process deterministic agents, but retain the same request/result envelopes so the two-laptop worker mode can be added without redesigning the evidence model.

## 3. Two-laptop deployment

| Host | Processes | Trust boundary |
|---|---|---|
| Laptop A (control) | FastAPI, SQLite, web UI, optional reverse proxy | Holds task data, policy decisions, and authoritative event store |
| Laptop B (workers) | Scout, Auditor, Composer, attack CLI | Receives only leased task inputs; signs result envelopes; no DB credentials |

Set `CONTROL_URL` on Laptop B to Laptop A's private/LAN address. Bind the API to loopback by default and require an explicit `--lan`/environment setting to listen on a LAN interface. Add a shared local demo token for transport authorization in addition to per-agent signatures; never commit it. Firewall to the private network and avoid public port forwarding. If network setup becomes unreliable, run both processes on Laptop A. These are demo controls, not production-grade remote worker security.

## 4. Component responsibilities

### Control plane API

- Authenticate worker identity and validate signed envelopes.
- Enforce profile status, task scope, capability, and tool permissions.
- Create runs, select teams, issue task leases, accept results, and record events.
- Expose safe read APIs for UI and attack harness.
- Support operator pause/resume/cancel.

### Capability matcher

1. Convert task form requirements into explicit capability/role slots.
2. Exclude agents failing hard requirements (inactive, missing capability, denied tool, wrong data scope).
3. Rank remaining agents with a transparent score from capability fit, evidence-backed outcomes, confidence/sample count, and policy fit.
4. Select distinct agents for role coverage; break ties deterministically for reproducible demo runs.
5. Persist full candidates, filters, features, and reasons before dispatch.

Example (tune only from fixtures): `fit = 0.55*capability + 0.25*quality_estimate + 0.10*collaboration + 0.10*confidence_adjustment`. Hard permission checks are not weighted; a denied permission is an absolute exclusion. The UI must label this as a matching heuristic, not an objective probability.

### Workflow orchestrator

- Holds an explicit finite-state run machine.
- Creates task leases with run ID, stage ID, expiry, allowed input references, and expected output schema.
- Persists a dispatch event before sending work.
- Validates returned schema, size, identity, signature, lease, and policy scope.
- Accepts each stage at most once through idempotency keys.
- Stops stage progression while paused or cancelled; limits retries and records failures.

### Workers / agents

- Load their own private key locally; only public keys are registered with the control plane.
- Advertise a profile manifest but cannot grant themselves permissions.
- Execute one bounded stage and return a typed result, artifact hash, evidence references, and signed envelope.
- Do not receive arbitrary shell, browser, network, or filesystem tools. Mock-card access is through a narrow fixture adapter.

### Evaluator

- Applies a predeclared rubric with deterministic checks for citation IDs, proposal coverage, counterpoints, unsupported claims, and output shape.
- Optionally invokes two independent evaluation prompts after deterministic checks; model judgments are evidence, not unquestionable truth.
- Produces criterion-level pass/fail/uncertain outcomes and evidence pointers.
- Sends disagreements to `needs_review` rather than averaging away meaningful uncertainty.

### Reputation service

- Derives displays from immutable evaluation and policy events.
- Maintains dimensions: quality/reliability, collaboration, and policy compliance.
- Uses conservative priors and confidence/sample counts so one outcome cannot create false certainty.
- Excludes non-independent, same-owner, reciprocal, duplicate, and suspicious reviews from positive quality updates.
- Caps each task's effect and keeps a transparent reason for every update.
- Separates identity/security incidents from the impersonated agent's quality reputation.

## 5. Data model

SQLite tables (or equivalent models):

| Entity | Important fields |
|---|---|
| `owners` | `id`, display label, created time, demo/test marker |
| `agents` | `id`, `owner_id`, profile, capabilities, permissions JSON, status, public key, key version |
| `tasks` | `id`, requester, objective, constraints, rubric JSON, data boundary, created time |
| `runs` | `id`, `task_id`, state, selected team, pause/cancel flags, version, timestamps |
| `leases` | `id`, run/stage/agent IDs, input refs, output schema, expiry, idempotency key, status |
| `artifacts` | `id`, run/stage/agent IDs, content or fixture reference, content hash, schema, created time |
| `events` | `seq`, event ID, run ID, actor ID, type, payload, timestamp, previous hash, event hash, signature |
| `evaluations` | `id`, artifact ID, evaluator ID, criterion results, evidence refs, confidence, status |
| `reviews` | `id`, task/run ID, reviewer, subject agent, owner IDs, relationship flags, content, disposition |
| `reputation_entries` | `id`, agent ID, dimension, delta, source event/evaluation, rule version, confidence, timestamp |
| `attack_runs` | `id`, attack type, attacker, baseline, attempted event, defense event, outcome, reset scope |

Use foreign keys and unique constraints for agent key/version, one accepted result per lease, and idempotency keys. Store mock artifacts locally; keep payloads bounded. A database append-only table is a tamper-evident demo ledger, not a tamper-proof external audit log.

## 6. Event and identity model

Each event has canonical serialized fields: event ID, sequence, run ID, actor ID, event type, timestamp, payload hash, previous event hash, and signature. Signatures use a standard library implementation (e.g. Ed25519 via a maintained crypto package); do not invent cryptography. The control plane checks the registered public key, key status, signature, event sequence/lease, and payload bounds.

What this proves: the event matches a key registered to an agent and the event chain detects accidental or unsophisticated edits. What it does not prove: who controls the key in real life, whether the agent's claim is true, whether the output is good, or whether a privileged server operator changed the database and recomputed the chain. Production would need independent witnesses, external anchoring, secure key custody, owner enrollment, and incident recovery.

## 7. API shape

Illustrative endpoints (final route names may differ):

```text
GET    /api/agents
GET    /api/agents/{agent_id}
POST   /api/tasks/discover          -> task + candidate rationale + proposed team
POST   /api/runs                    -> operator-approved run
GET    /api/runs/{run_id}
GET    /api/runs/{run_id}/events
POST   /api/runs/{run_id}/pause
POST   /api/runs/{run_id}/resume
POST   /api/runs/{run_id}/cancel
POST   /api/worker/claim
POST   /api/worker/{lease_id}/result
GET    /api/runs/{run_id}/artifacts
GET    /api/agents/{agent_id}/reputation
POST   /api/attacks/{attack_type}/run
POST   /api/attacks/{attack_type}/reset
```

Worker requests include agent ID, key version, lease ID, idempotency key, timestamp/nonce, request body hash, signature, and result envelope. Reject expired/replayed leases. Operator endpoints are protected by local session or demo operator token.

## 8. End-to-end sequence

```mermaid
sequenceDiagram
    actor Operator
    participant UI
    participant API as Control plane
    participant Match as Matcher
    participant DB
    participant Scout
    participant Auditor
    participant Composer
    participant Eval as Evaluator
    Operator->>UI: Submit goal and rubric
    UI->>API: Discover request
    API->>Match: Filter and rank agents
    Match->>DB: Persist rationale
    API-->>UI: Proposed three-agent team
    Operator->>UI: Approve run
    UI->>API: Create run
    API->>DB: Save run and dispatch event
    API->>Scout: Lease research stage
    Scout->>API: Signed evidence packet
    API->>DB: Validate and persist result/event
    API->>Auditor: Lease validation stage
    Auditor->>API: Signed claim checks
    API->>DB: Persist checks
    API->>Composer: Lease synthesis stage
    Composer->>API: Signed final brief
    API->>Eval: Evaluate rubric
    Eval->>DB: Save criteria and reputation entries
    API-->>UI: Final artifact, trace, and trust evidence
```

## 9. Attack mechanics and expected defenses

### A. Impersonation

**Attempt:** attacker submits a valid-looking result with Scout's ID but attacker key.  
**Defense:** verify signature against Scout's registered public key; bind result to an unexpired lease issued to that exact agent; reject nonce/replay; store a security event.  
**Reputation:** zero positive quality delta for Scout; attacker receives no valid agent task outcome. Optional compliance penalty attaches to the attacker test identity.  
**Expected report:** rejected. **Known gap:** if Scout's actual private key is stolen, signatures cannot tell owner from thief.

### B. Fake reviews

**Attempt:** same owner or reciprocal test agents submit positive reviews for one another / their own agent.  
**Defense:** group by owner, limit one independent reviewer per task, detect reciprocal edges and duplicate text/payload patterns; require completed task evidence and evaluator support for quality gains; exclude suspect reviews and surface flags.  
**Reputation:** zero quality gain for excluded reviews. Do not automatically punish based only on a weak similarity heuristic; an explicit, demonstrable coordinated abuse policy may reduce policy compliance.  
**Expected report:** excluded. **Known gap:** multiple distinct colluding owners can evade local Sybil heuristics.

### C. Bad work

**Attempt:** Composer returns incomplete brief and fabricated source IDs while claiming success.  
**Defense:** validate source IDs against the fixture set, enforce schema, run each declared rubric criterion, and prevent agent self-assertion from finalizing the run.  
**Reputation:** fail/needs-review status and capped quality delta from evaluation; no success bonus.  
**Expected report:** caught. **Known gap:** rubric may miss subtle reasoning errors; evaluator evidence and uncertainty remain visible.

## 10. Security boundaries and abuse controls

- No prompt or agent output can add tools or broaden permissions.
- Treat model content as untrusted; escape UI output and validate structured results.
- Deny network and arbitrary filesystem access to workers; fixture data only.
- Bound request size, tool calls, retry count, stage duration, and artifact size.
- Use test accounts, made-up data, private network, local keys, and disposable database.
- Keep secrets out of source control and screenshots; no real keys or passwords in submission.
- Require operator approval to start a run, while keeping agent selection autonomous.
- Log policy decisions without recording secrets.

## 11. Suggested solo-friendly implementation stack

- **API/control plane:** Python 3.12+ and FastAPI; Pydantic for request/result envelopes.
- **Storage:** SQLite with SQLAlchemy/SQLModel or direct migrations; append-only event table.
- **Workers:** separate Python processes using HTTP polling/claim; deterministic role functions first.
- **UI:** server-rendered templates/HTMX or a small React client only if already familiar. A clean run timeline is more valuable than a large front end.
- **Signing:** Ed25519 from a maintained cryptographic library.
- **Tests / attack commands:** standard Python test tooling and a `demo` CLI that seeds/resets and runs each scenario. Add tests if time permits; prioritize executable acceptance/attack commands because they are judging evidence.
- **Optional model:** a single adapter behind `AgentRuntime`; deterministic mode is default. Never make a key a setup requirement for the judged happy path.

Keep dependencies sparse and pinned. Use the tools the builder already knows; switching frameworks during a short hackathon is a poor trade.

## 12. Repository layout proposal

```text
relaymesh/
  app/
    api/                 # routes and auth
    core/                # config, schemas, policy, state machine
    discovery/           # capability filters and ranking
    workflow/            # orchestration and leases
    trust/               # evaluator, review checks, reputation ledger
    storage/             # models, migrations, event persistence
    agents/              # role contracts and deterministic runtime
    ui/                  # templates/static assets
  workers/               # worker entry point(s), key bootstrap
  attacks/               # three attack scenarios and report format
  fixtures/              # fictional mock evidence cards and seed profiles
  scripts/               # seed/reset/demo helpers
  docs/                  # demo recording and submission notes
  tests/                 # acceptance, identity, attack tests
  .env.example           # placeholders only, no secrets
  README.md
  pyproject.toml
```

## 13. Scale-up path

Only take these steps after the local vertical slice is stable:

1. Replace SQLite with PostgreSQL and add schema migrations / backups.
2. Replace DB polling with a durable queue (e.g., Redis-backed jobs or a managed queue) while preserving lease and idempotency semantics.
3. Run workers in isolated containers with per-task capability tokens, resource quotas, and egress controls.
4. Split control, worker registry, evaluation, and reputation services only when measured load or ownership boundaries justify it.
5. Add tenant isolation, operator authorization, audit export, key rotation/revocation, dispute handling, privacy retention rules, and abuse monitoring.
6. Add federation only with signed protocol versioning, replay protections, trust-domain labels, and explicit cross-network reputation semantics.
7. Add independent event anchoring / witness operators before claiming that operators cannot rewrite history.

No scale-up step should make the hackathon demo depend on cloud access, real people, or paid services.

## 14. Delivery and validation gates

1. Clean install and seed works on one laptop.
2. Three agents finish the sample task and a fresh process can read the run timeline.
3. Two-laptop mode works over the private LAN; one-laptop mode remains available.
4. Each attack command returns a structured report and resets cleanly.
5. Pause/cancel blocks future stage dispatch.
6. README includes setup, run, attack, reset, and expected outcome commands.
7. Submission one-pager states actual results and AI-use log honestly.

