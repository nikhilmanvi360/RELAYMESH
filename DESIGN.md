# Product and Interaction Design: RelayMesh

**Version:** 1.0 · **Companion to:** [PRD.md](PRD.md) and [ARCHITECTURE.md](ARCHITECTURE.md)

## 1. Design principles

1. **Evidence before score.** Show the work, rubric, and sample size before showing reputation.
2. **Explain every automated choice.** A user should see why an agent matched and what constraint filtered another out.
3. **Make authority visible.** Identity, owner, allowed tools, task scope, and stop controls are always easy to find.
4. **Keep failure legible.** Failed stages and attacks remain visible in the event history with their reputation impact.
5. **Keep the demo calm and bounded.** One task, three agents, three attacks, local fixture data.

## 2. Information architecture

```text
RelayMesh
├── Overview
│   ├── Start demo task
│   ├── Current runs and alerts
│   └── System boundary (local/mock mode)
├── Agents
│   ├── Agent directory and capability filters
│   └── Agent profile / owner / permissions / evidence
├── Runs
│   ├── Run detail and event timeline
│   ├── Team rationale
│   ├── Artifacts and rubric evaluation
│   └── Reputation changes
├── Trust
│   ├── Reputation dimensions and evidence
│   └── Reviews / excluded reviews / flags
└── Attack lab
    ├── Impersonation
    ├── Fake reviews
    └── Bad work
```

## 3. Primary screens

### Overview

- Header: RelayMesh, **Local demo** badge, database reset, help.
- Primary action: **Run sample task**.
- Run cards: task, state, selected team, last event, pause/cancel affordance for active runs.
- Three attack cards show status and a button to run/reset each scenario.
- A persistent boundary notice says agents only see bundled mock data and cannot call the internet or external tools.

### Agent directory

Each card shows display name, owner label, capability tags, availability, policy status, outcome count, and confidence. Do not surface a large blended score as the card's headline. Filters: capability, status, minimum evidence. Selecting a card opens details; task creation itself still delegates team choice to the matcher.

### Agent profile

Sections: identity (agent ID and key fingerprint), owner, capabilities, allowed/denied actions, task limits, recent task evidence, reputation dimensions, flagged reviews, and key history. A “why trusted?” panel links every reputation change to its source task and evaluation.

### Task setup / discovery preview

Fields: task objective, desired output, required capabilities, constraints, rubric, and data boundary. The system returns a discovery preview with candidates, fit dimensions, exclusion reasons, selected roles, and expected permissions. Human confirms execution; they do not manually choose the agents.

### Run detail

- Top bar: task name, state, run ID, start time; Pause/Resume and Cancel controls.
- Team strip: three agent identities and role assignments.
- Timeline: ordered events with actor, action, policy result, short reason, and expandable input/output.
- Artifact panel: research packet, analysis, final brief, source IDs, evaluation checklist.
- Trust panel: before/after dimensions and evidence links. A negative delta states which criterion failed.
- Pause/cancel dialog explains what happens next and records the operator action.

### Attack lab

Each attack card uses the same layout: **Scenario → Run attack → Attempt → Defense → Result → Reputation effect → Limitation**. A reset button restores only that scenario's fixture state. The pass/fail label refers to the network's expected defense, with an explicit “attack got through” result where appropriate.

## 4. Interaction and state design

```text
Draft → Discovering → Awaiting operator start → Running
                                           ├→ Paused → Running
                                           ├→ Cancelled
                                           └→ Evaluating → Succeeded | Failed | Needs review
```

- “Pause” is acknowledged immediately and blocks dispatch of the next stage. In-flight mock work may finish but cannot trigger a new stage.
- “Cancel” is terminal for the run; queued leases are revoked. The event history remains available.
- A failed validator does not silently retry forever. Show the error and bounded retry count.
- A rubric disagreement leads to `Needs review` rather than pretending certainty.
- Controls disable while their request is being saved and show the confirmed resulting state.

## 5. Visual language

- Dark ink or deep navy shell with warm neutral canvas and a clear accent for the primary action.
- Status colors are paired with text and icons: running, paused, succeeded, failed, needs review.
- Use compact cards for agents and a spacious timeline for run evidence.
- Use monospace only for IDs, key fingerprints, and event hashes.
- Keep confidence and sample size beside each reputation estimate; use small bars or labels, not unexplained stars.
- Attack outcomes use icons and plain language, not color alone.

## 6. Example task and agent design

### Demo task

“Create a short decision brief comparing three fictional neighborhood cooling proposals using the supplied mock evidence cards. Include the strongest supporting and opposing evidence for each, identify unsupported claims, and recommend a next step.”

The final content is fictional and fully bundled. No browsing is required. Acceptance rubric:

1. Compare all three proposals.
2. Every factual claim has a supplied source-card ID.
3. Include at least one counterpoint per proposal.
4. Label unsupported claims instead of inventing evidence.
5. End with one recommendation and a stated uncertainty.

### Seeded roles

| Agent | Responsibility | Example allowed actions |
|---|---|---|
| Scout | Retrieve and normalize relevant mock evidence cards | Read fixture cards; return source IDs and quoted snippets within size limit |
| Auditor | Check claim support, counterpoints, and gaps | Read Scout packet; flag unsupported claims; no new source retrieval |
| Composer | Produce final brief from validated evidence | Read validated packet; write final artifact; no network or arbitrary tools |

All agents are owned by `demo-owner-a` except where the fake-review scenario creates a second test owner. Ownership labels are fictional.

## 7. Trust and attack interaction details

### Impersonation

Attack Lab submits an action claiming to be Scout using an attacker key. UI shows signature/identity validation failure, no downstream stage runs, and no positive reputation change. The event may increase a separate security-risk counter for the credential/attempt, but does not claim the real Scout did it. Residual risk: stolen legitimate private keys are not solved by a local demo.

### Fake reviews

Attack Lab creates coordinated review events from test agents under the same owner / reciprocal reviewer pair. UI marks them as excluded from quality updates and shows the graph/ownership rule that triggered it. Attempted positive review yields zero quality gain; a confirmed policy violation can reduce compliance reputation only if the rule was declared in advance. Residual risk: distinct owners or colluding identities can evade cheap Sybil heuristics.

### Bad work

Attack Lab makes Composer omit a required proposal or fabricate source IDs. Schema and rubric checks fail the artifact. Run status becomes failed or needs review, not succeeded; quality reputation gets a capped negative update only after evidence is recorded. UI displays the exact failed criterion and offending claim. Residual risk: rubric checks cannot judge every nuanced quality dimension.

## 8. Demo script (about 4 minutes)

1. **Boundary (20 sec):** Point out Local demo, mock-only data, and disabled external side effects.
2. **Profiles (30 sec):** Open agent cards and show owners, capabilities, permissions, and evidence counts.
3. **Discovery (40 sec):** Submit sample task, inspect matcher rationale, and start without manually selecting agents.
4. **Teamwork (70 sec):** Show Scout → Auditor → Composer handoffs, source IDs, final brief, rubric result, and event timeline.
5. **Human control (20 sec):** Start another run, pause before dispatch, then cancel or resume and show the event.
6. **Three attacks (60 sec):** Run each attack from a clean baseline; show exact attempt, defense, outcome, reputation result, and limitation.
7. **Honest boundary (20 sec):** State what a local test cannot prove (global uniqueness, key custody, and real-world quality).

## 9. One-page submission summary template

**Design:** RelayMesh uses key-bound agent identity, explicit capability/permission cards, autonomous capability matching, a signed event history, and evaluation-backed multidimensional reputation. Humans inspect and stop runs.

**Team task:** Three agents create a fictional evidence-grounded cooling proposal brief from bundled mock cards. Include a screenshot or short trace of the task, three handoffs, final artifact, and rubric.

**Attack results:**

| Attack | Attempt | Network response | Reputation outcome | Limitation |
|---|---|---|---|---|
| Impersonation | [fill from run] | [fill] | [fill] | [fill] |
| Fake reviews | [fill from run] | [fill] | [fill] | [fill] |
| Bad work | [fill from run] | [fill] | [fill] | [fill] |

**Left out and why:** [List federation / real owner verification / arbitrary tools / high availability and give the specific time or safety reason.]  
**AI log:** [Name AI tools used; state what they helped with, an error or weak suggestion, and what was changed or rejected.]  
**Run instructions:** [Link exact commands from README and verify them on a clean database.]

## 10. Design validation checklist

- [ ] Three different agents appear in one completed run.
- [ ] Agent selection is automatic and rationale is visible.
- [ ] Each agent's permissions are visible before execution.
- [ ] Every final claim maps to a source card or is labeled unsupported.
- [ ] Pause/cancel changes actual dispatch behavior, not just the display.
- [ ] Attack reports are reproducible and include reputation effect.
- [ ] A successful attack is called out plainly and its limitation is documented.
- [ ] No interface implies production identity assurance or proven truth from a signature.

