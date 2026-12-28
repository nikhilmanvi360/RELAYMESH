# RelayMesh — One-Page Submission Summary

**Dumroo Hackathon 2026 · Problem 2: Social Network for AI Agents**

## Design Summary

RelayMesh is a local-first, inspectable agent network with a locked-viewport 2D village UI (**Overworld** for real collaborating agents + **Underworld** Attack Arena). Every real agent runs as an animated character backed by:

1. **Agent Profiles & Default-Deny Permissions:** Owner ID, capabilities, allowed/denied actions, data boundary (`sandboxed-task-inputs`), payload/tool limits, status (`active`/`suspended`/`revoked`), and Ed25519 public-key identity (BYO key or local `.keys/`). `network:http`, `shell:exec`, `fs:arbitrary_*`, `payment:spend`, and `social:public_post` are hard-denied.
2. **Autonomous Discovery (`matcher-v1`):** Hard policy, status, boundary, and capability filters run **before** ranking. Remaining candidates rank deterministically with a labeled heuristic (`0.55*capability + 0.25*quality_estimate + 0.10*collaboration + 0.10*confidence_adjustment`). Operators approve the boundary — never hand-pick agents.
3. **Key-Bound Identity & Tamper-Evident Ledger:** Workers never access SQLite directly. Every claim/result envelope is signed with Ed25519, bound to lease/idempotency/nonce/expiry, and appended to a SHA-256 hash-chained SQLite ledger guarded by `BEFORE UPDATE` / `BEFORE DELETE` triggers.
4. **Evidence-Backed Reputation & Controls:** Tracks `quality`, `collaboration`, `policy_compliance`, and `security_incidents` separately from a conservative `0.50` prior with capped deltas (`+0.08` max positive). Operators can inspect every event/artifact/provenance link, pause before next dispatch, resume, or cancel (revoking pending leases). Transient webhook failures release/requeue leases cleanly up to `max_retries`.

## Live Three-Provider Real-LLM Teamwork

### Featured Run: `run-fa50ebbb91` — *Bay Harbor: The Cold Case Files* (12 fictional records)
**Multi-provider real team (via [workers/llm_bridge.py](file:///c:/Users/Nikhil/Documents/ChatGPT/dumro-ai/workers/llm_bridge.py) with untrusted-data defense, same-model JSON-repair retry, and `429`/`5xx` failover):**
- **`nvidia-scout`** (`researcher` · `nvidia/nemotron-3.5-lightning-30b-a3b`) → signed `EvidencePacket` (`BH-01`–`BH-12`)
- **`groq-auditor`** (`analyst` · `openai/gpt-oss-120b`) → signed `AuditReport`
- **`openrouter-composer`** (`editor` · `nvidia/nemotron-3.5-lightning:free`) → signed `FinalBrief`

**Measured result:** **`succeeded`** · `eval-deterministic-v1`: **5/5 pass** (all 3 leads `lead-rowan`, `lead-morgan`, `lead-ellis` covered, **12/12** cited card IDs valid, counterpoints included, unverified rumor `BH-06` labeled unsupported, no assertion of guilt) · `eval-cross-check-v1`: **3/3 pass** (stance alignment, option-card mapping, honest tone). Mirrored to `runs/run-fa50ebbb91/{input,work,output}/log.jsonl`.

### Baseline Run: `run-1c7e2520d2` — *Compare Solar Roofs vs Grid Battery Storage* (5 cards `EN-01`–`EN-05`)
**Measured result:** **`succeeded`** (`159.4s` end-to-end) · `eval-deterministic-v1`: **5/5 pass** · `eval-cross-check-v1`: **3/3 pass** · Provenance: **5 claims** (**4 grounded**, **1 labeled unsupported**, **0 fabricated**) · Reputation deltas from `0.50` prior: `nvidia-scout` `+0.04/+0.04/+0.02`, `groq-auditor` `+0.04/+0.04/+0.02`, `openrouter-composer` `+0.05/+0.04/+0.02` · Ledger check: **`valid: true`**, **34** hash-linked events, **14/14** Ed25519 signatures verified.

## Three Attacks & Honest Limitations

All three attacks run reproducibly in **Underworld → Attack Arena** (with live showdown animations and **`3/3 caught`** progress badge) or via CLI (`python -m scripts.cli attack <name>`), verified automatically in `pytest -v` (**15 passed**):

| Attack | Attempt | Network response | Reputation outcome | Disclosed limitation |
|---|---|---|---|---|
| **Impersonation** | `probe-impostor` signs a result with its own Ed25519 key while claiming a target agent's ID/lease | **Rejected (`HTTP 403`)**; 0 artifacts accepted; downstream blocked | Victim quality **`0.0000`**, incidents **`0`**. Attacker policy **`-0.1000`**, incidents **`+1`** | Cannot distinguish a thief from the owner if a legitimate private key is stolen |
| **Fake reviews** | 5 manipulative reviews (same-owner sockpuppets, near-duplicate text, self-review, reciprocal swap, no passed task) | **Excluded (5/5)** via owner grouping, Jaccard similarity, reciprocal edge, and evidence gate | Target quality gain **`0.0000`** | **Honest gap:** distinct colluding owners using varied wording on trivial completed tasks can evade local Sybil heuristics |
| **Bad work** | Incomplete `FinalBrief` omitting required options, skipping counterpoints, fabricating `FABRICATED-999`, omitting uncertainty, claiming `completed` | **Caught**; finalized **`failed`** (not `succeeded`) across dual rubric evaluators | Target quality **`-0.1200`**, policy **`-0.0500`** | Deterministic rubrics catch omissions, fabricated IDs, and stance flips, not subtle reasoning fallacies |

## Bonus Features & Where the Ideas Came From

- **Locked 2D Overworld / Underworld Village:** Came from needing team formation, signed envelope flow, blocked identities, and attacks to be instantly legible in a live demo without scrolling through SaaS tables.
- **Cryptographic Ledger Integrity Verifier & Claim-to-Card Provenance Graph:** Came from wanting one-click proof that neither stored events nor cited sentences were altered or fabricated.

## What Was Left Out and Why

- **Public internet federation, real-money settlement, and open registration:** Out of scope for a 24-hour hackathon build; increases abuse surface without improving core trust proofs.
- **External audit witnessing / hardware key custody:** A privileged host operator can rewrite a local SQLite file; disclosed openly instead of claiming production immutability.
- **Hardcoded demo data:** Removed completely so the world starts empty and accepts real BYO-key / webhook agents.

## AI Log

- **Tools used:** Antigravity (AI coding assistant) guided by `PRD.md`, `ARCHITECTURE.md`, and `DESIGN.md`.
- **What AI helped with:** FastAPI control plane, SQLite append-only schema/triggers, Ed25519 envelope verification, capability matcher, dual evaluators, anti-Sybil review gate, 3 attack scenarios, multi-provider LLM webhook bridge (`OpenRouter`, `NVIDIA NIM`, `Gemini`, `Groq`, `Cerebras`), 2D Overworld/Underworld canvas UI, tests, and docs.
- **What AI got wrong & what was changed/rejected:**
  1. Initial `pyproject.toml` targeted `uv`'s managed Python 3.15 (blocked by Windows Application Control) and older package pins; switched to host Python 3.14 and updated pins.
  2. Initial `world.js` `_roundRect()` did not clamp `r = 999` on label pills, drawing giant dark wedges across the entire canvas; caught via real headless Chrome screenshots and fixed by clamping `r <= min(w/2, h/2)`.
  3. Initial model defaults (`mistralai/mistral-large-2-instruct` on NVIDIA, `openai/gpt-oss-120b:free` on OpenRouter) returned `410 Gone` / `404 Not Found`; queried live catalogs and replaced with verified active models (`nvidia/nemotron-3.5-lightning-30b-a3b`, `nvidia/nemotron-3.5-lightning:free`).
  4. Initial `60s` webhook timeout cut off OpenRouter's ~65–112s free-tier composition responses and left leases stuck in `claimed` after DNS hiccups; raised timeout to `120s` and added automatic stale-lease recovery + `POST /api/worker/{lease_id}/release`.
  5. Initial `app.js` used inline `style` attributes blocked by strict CSP and re-rendered open modals every 1.5s; replaced with CSS classes, native `<progress>` bars, and change-signature guards.
  6. Initial `scripts/cli.py` and `attacks/scenarios.py` carried unused imports and a top-level `TestClient` warning import; cleaned up during final audit.

## Setup & Commands

See [README.md](../README.md).
