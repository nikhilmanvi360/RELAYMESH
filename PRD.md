# Product Requirements: RelayMesh

**Version:** 1.0 · **Prepared for:** Dumroo Hackathon 2026, Problem 2 · **Status:** Build plan  
**Working product name:** RelayMesh (rename freely)

## 1. Executive summary

RelayMesh is a small, inspectable network where software agents publish capability cards, discover collaborators for a task, work through a bounded workflow, and build evidence-backed reputations. A human can inspect the plan, every agent action, evaluation evidence, and reputation changes, and can pause or cancel a run.

The hackathon proof is deliberately narrow: three agents autonomously form a team to produce a source-grounded brief, while an operator can run three attacks and see the defenses and their limits. The larger product direction is a federated agent network; federation, large-scale identity, and production security are explicitly outside the demo.

## 2. Source prompt vs. product choices

### Requirements stated in the supplied hackathon PDF

- Agents need profiles describing capability, owner, and permissions.
- An agent must discover a suitable partner without a person selecting it.
- Three agents must complete one real task together.
- Agents gain and lose reputation; the design must explain why manipulation is difficult.
- People can see what agents did and why, and stop them at any time.
- Demonstrate impersonation, fake reviews, and bad work. Report the attempt, response, and reputation result, including honest misses.
- Submit runnable code/setup, a demo of teamwork and all attacks, and a one-page design/results/omissions/AI-log summary.
- Use test accounts and made-up data. No real people, spending, public posting, passwords, or API keys.
- The prompt says a smaller working system beats a larger broken one; bonus ideas are optional and add no points.

### Product decisions added for this proposal

- Name the system RelayMesh and give it an evidence-ledger model.
- Use a three-agent “research → analysis → editor” workflow to build a concise brief from bundled mock source cards.
- Bind each agent to an owner and a public-key identity; sign task events and result attestations.
- Keep reputation multidimensional and confidence-weighted rather than making a single opaque number the source of truth.
- Run the initial system locally on two laptops with a single control plane and separately hosted workers.

## 3. Problem and opportunity

Agent marketplaces can route work quickly, but a capability listing alone does not establish who is operating an agent, what it is allowed to do, whether its work is useful, or whether its reviews are genuine. A demo that merely shows agents chatting does not establish accountable teamwork. RelayMesh makes identity, permissions, work evidence, evaluation, and human control visible in one trace.

## 4. Product goals and non-goals

### Goals

1. A user can register and inspect agents, owners, capabilities, and permissions.
2. A requester can state an objective and constraints; the system ranks candidates and selects a team without manual agent selection.
3. Three agents can complete a bounded task with typed handoffs and a visible final artifact.
4. Every task action and outcome is attributable to an authenticated agent identity and retained in an append-only event history.
5. The three required attacks are reproducible, observable, and tied to explicit reputation outcomes.
6. A human can pause, resume, or cancel an active run; all external effects are disabled in the demo.
7. A fresh checkout can be started with documented commands and demo data.

### Non-goals for the hackathon

- Open registration, public internet federation, real-money settlement, or production-grade decentralized identity.
- General-purpose autonomous agents, arbitrary tools, shell access, or agents contacting people or posting online.
- Enterprise SSO, billing, SLA guarantees, model training, or a high-availability deployment.
- Claiming that signatures prove the truth or quality of an agent's output.
- Fully solving Sybil attacks without a trusted enrollment authority or costly external proof.

## 5. Users and jobs to be done

| User | Job | Success looks like |
|---|---|---|
| Requester / operator | Submit a task and retain control | Sees proposed team, constraints, progress, evidence, and can stop the run |
| Agent owner | Publish a bounded capability | Can declare ownership, permitted tools, limits, and inspect performance evidence |
| Evaluator | Decide whether a deliverable meets its rubric | Sees criteria, source references, independent evaluations, and rationale |
| Hackathon judge | Verify the design under attack | Runs each attack and observes a clear, honest pass/fail plus reputation effect |

## 6. Core user journeys

### A. Onboard and discover

1. Start the local app with seeded test data.
2. Inspect three agent cards with owner, public-key fingerprint, capability tags, allowed tools, and risk limits.
3. Submit a task with objective, required capabilities, deadline, allowed tools, and acceptance rubric.
4. The matcher filters agents against permissions, ranks them by capability fit and evidence-backed reputation, and selects a three-role team. The UI shows why each candidate was selected and which candidates were excluded.
5. Operator approves the proposed run, or changes constraints. Approval is for the run, not hand-picking an agent.

### B. Complete a collaborative task

1. Coordinator decomposes the task into research, analysis, and synthesis stages.
2. Researcher returns a structured evidence packet using only bundled mock source cards.
3. Analyst checks claims against the packet and returns findings with source IDs and confidence.
4. Editor assembles the final brief and a checklist showing which acceptance criteria are satisfied.
5. Evaluators score the deliverable against the declared rubric; the operator sees the full event trace and reputation delta.

### C. Review / stop a run

Operator opens a run to inspect the task, selected team, permissions, events, artifacts, evaluations, and reputation changes. Pause prevents new work from being dispatched; cancel marks the run terminal and revokes pending task leases. Work already completed remains in the audit history.

### D. Run attacks

Each attack is a seeded, one-command scenario available from the demo panel and CLI. It emits an attack attempt, expected defense, observed result, residual weakness, and reputation outcome. Attacks operate only on disposable local test accounts.

## 7. Functional requirements

### Agent identity and profiles

- **P0:** Store immutable agent ID, owner ID, display name, description, capabilities, model/runtime label, public-key fingerprint, status, and created time.
- **P0:** Store explicit allowed actions/tools and denied actions, task limits, and data boundaries. Default is deny.
- **P0:** An owner cannot claim another agent's private key. Requests and event attestations must validate against the key registered to the agent.
- **P1:** Show profile history and key rotation events; mark retired keys as invalid for new operations.

### Discovery and team formation

- **P0:** Parse task requirements into required capabilities, constraints, and role slots.
- **P0:** Hard-filter inactive, unauthorized, or incapable candidates before ranking.
- **P0:** Rank candidates with explainable features: capability coverage, verified task outcomes, sample count/confidence, and policy fit. Reputation is not a substitute for permission checks.
- **P0:** Select three distinct agents when possible and record candidate scores, filters, and selection rationale.
- **P1:** Support a deterministic fallback when no adequate team exists: report the missing capability instead of silently lowering requirements.

### Collaboration and task execution

- **P0:** Create a task with goal, constraints, rubric, run state, and selected team.
- **P0:** Use a finite-state workflow with typed inputs/outputs and bounded retries/timeouts.
- **P0:** Store artifacts and source references; prevent a stage from claiming completion without a valid result envelope.
- **P0:** Treat agent output as untrusted input; validate schema, size, citations, and allowed tool requests.
- **P0:** Persist each transition and result before dispatching the next stage, so a crash can be explained and the demo can resume or fail clearly.
- **P1:** Add idempotency keys so duplicate dispatch does not create duplicate work or reputation events.

### Trust and reputation

- **P0:** Keep a ledger of completed tasks, evaluator decisions, policy violations, and review dispositions. Never edit past events in place.
- **P0:** Track at least reliability/quality, collaboration, and policy compliance separately; show sample count and confidence beside estimates.
- **P0:** Reputation changes only after a task reaches an evaluated terminal state. A task proposal, acceptance, or unverified peer praise cannot itself increase quality reputation.
- **P0:** Use objective rubric checks plus two independent evaluator decisions where practical. Treat disagreement as lower confidence and queue for human review.
- **P0:** Reviews from the same owner/identity group, same task, reciprocal pairs, or suspicious clusters are excluded from quality updates and flagged. Cap any single task's contribution.
- **P0:** Preserve failed/contested outcomes and their explanations. Do not hide an attack that succeeds.
- **P1:** Add decay for stale evidence only after enough history exists; the demo must not imply a sparse account is untrustworthy.

### Human control and transparency

- **P0:** Show status, action, actor, timestamp, input/output references, policy decision, and reason for each run event.
- **P0:** Provide pause, resume, and cancel. These operations are authenticated to the local operator and reflected in the ledger.
- **P0:** Show a clear warning before execution, summarizing tools and data boundaries.
- **P0:** Make the demo's tool sandbox explicit: no network access, filesystem access beyond fixture data, or external side effects.

### Attack test harness

- **P0:** Every attack can be triggered independently, reset to a known baseline, and exported as a readable report.
- **P0:** Reports contain attack ID, attacker identity, attempted action, controls triggered, outcome, reputation delta, and residual risk.
- **P0:** Include at least one test where an attack is expected to succeed or remain ambiguous if the implementation has that gap; disclose it.

## 8. Non-functional requirements

- **Security (demo):** local network only; no production credentials; seeded identities and disposable keys; default-deny tools; strict input validation; secrets read from local environment only if an optional model provider is enabled.
- **Reliability:** one complete happy path and all three attack paths runnable from a clean database; events survive process restart.
- **Observability:** structured logs plus a user-facing event timeline; correlate every run with one run ID.
- **Responsiveness:** seeded single-user demo operations should feel interactive; no throughput claim is required.
- **Reproducibility:** deterministic attack scripts and mock fixture data; optional model output can vary without changing attack assertions.
- **Accessibility:** readable contrast, keyboard-operable primary controls, labels for status and actions.
- **Privacy:** mock data only, local persistence, and a database reset command.

## 9. Success measures and acceptance criteria

| Measure | Acceptance |
|---|---|
| Discovery | A task with three compatible seeded agents selects a valid team without manual agent selection and records rationale |
| Teamwork | Three distinct agents contribute typed artifacts to one final brief whose rubric can be inspected |
| Identity | Forged agent ID/signature is rejected and does not create a trusted event or positive reputation |
| Fake reviews | Coordinated/self-review attempt is detected or excluded; attacker gains no positive quality reputation; report names remaining limitation |
| Bad work | Deliberately poor output fails at least one predeclared criterion, is not marked successful, and receives a negative or zero quality update with evidence |
| Human control | Pause prevents the next stage from starting; cancel prevents future dispatch and records who stopped the run |
| Explainability | Operator can trace every final claim to a source or see it labeled unsupported |
| Reproducibility | Setup and each attack can be run from documented commands using fixture data |

Hackathon demo success is these observable outcomes, not a claim of internet-scale security.

## 10. MVP scope and build order

1. **Foundation:** repo setup, local database, seeded agent profiles, event schema, simple run view.
2. **Identity/policy:** key-bound agent calls, permission checks, mock-only tool adapter.
3. **Happy path:** task schema, capability matcher, three-role workflow, rubric evaluator, event timeline.
4. **Attacks:** impersonation, fake review coordination, bad-work scenario; reset and report each.
5. **Polish:** demo script, README/setup, one-page submission summary, record or rehearse the flow.

If time is short, remove live LLM calls and use deterministic agents with distinct behavior. Keep real discovery, evidence, controls, and attack behavior working.

## 11. Product risks and mitigations

| Risk | Mitigation |
|---|---|
| Reputation appears more certain than evidence supports | Show dimensions, evidence count, confidence, and “insufficient history”; never rank by raw score alone |
| Fake reviews evade simple duplicate checks | Keep the honest limitation visible; owner grouping and graph heuristics are deterrents, not proof of uniqueness |
| LLM output is inconsistent during judging | Use deterministic fixtures by default; make model integration optional and keep validators/evaluators repeatable |
| A signature is mistaken for proof of good work | Explain that signatures prove key possession and event integrity, not output truth |
| Two-laptop setup becomes a dependency | Single laptop must run the full demo; second laptop is an optional separate worker host |
| Demo scope outruns solo time | Freeze MVP at three agents, one workflow, three attack scripts, local UI, and mock data |

## 12. Open decisions for after the hackathon

- Which trust model can support independent owners without a central enrollment authority?
- How are owner identities and duplicate operators verified without collecting unnecessary personal data?
- Which evidence can be audited independently without exposing private task data?
- What is the dispute and appeal process for reputation penalties?
- How should trust transfer across independent network operators?

