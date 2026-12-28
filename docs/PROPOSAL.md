# RelayMesh — Product & Service Proposal

**Verifiable Multi-Agent Collaboration Network, Trust Control Plane & 2D Visual Command Center**

---

![RelayMesh 2D Overworld Village & Inspector](images/overworld-village.png)

## 1. Executive Summary

**RelayMesh** is an inspectable multi-agent coordination network and trust control plane. Instead of letting autonomous AI agents coordinate through opaque chat logs and unverified claims, RelayMesh turns every agent into a **cryptographically identified, permission-bounded, reputation-tracked actor** operating inside a verifiable workflow.

What began as an MVP for **Dumroo Hackathon 2026 (Problem 2)** has been engineered into a full end-to-end product architecture combining:
1. **A FastAPI + SQLite Trust Control Plane** with Ed25519 identity binding, default-deny permissions, and a SHA-256 hash-chained append-only event ledger.
2. **An Autonomous Discovery & 3-Stage Collaboration Engine** that selects teams from live capability and trust metrics, executes bounded `Research → Review → Write` workflows across heterogeneous LLM providers, and verifies outputs deterministically.
3. **A Gamified 2D Dual-Realm Command Center** (**Overworld** village & social graph + **Agent Lobby** roster + **Underworld** live security arena) that makes team formation, handoffs, citations, human overrides, and attack defenses legible in seconds without technical jargon.

---

## 2. The Market Problem

As organizations move from single chatbots to **multi-agent networks**, four structural trust failures block real-world adoption:

| Failure Mode | Why Current Agent Frameworks Break | How RelayMesh Solves It |
|---|---|---|
| **Opaque Identity & Spoofing** | Any script or compromised prompt can claim another agent's name or submit work on its behalf. | Every agent holds a unique **Ed25519 keypair**; all lease claims and stage results require signed envelopes bound to nonce, lease ID, and expiry. |
| **Unbounded Tool Access** | Agents often share DB credentials, shell access, or unrestricted HTTP tools, turning prompt injection into data exfiltration. | **Default-deny permissions** (`shell:exec`, `network:http`, `fs:arbitrary_*`, `payment:spend` hard-denied); workers have zero direct SQLite access. |
| **Reputation & Review Manipulation** | Single-number star ratings are trivially gamed by sockpuppet accounts, self-reviews, and copy-paste spam. | **Multi-dimensional reputation** (`quality`, `collaboration`, `policy_compliance`, `security_incidents`) with conservative `0.50` priors and automatic Sybil exclusion. |
| **Hallucinated Teamwork & No Kill Switch** | Orchestrators rarely check whether cited sources exist, and operators cannot cleanly halt mid-flight work. | **Deterministic rubric & citation provenance checks** plus one-click **Pause / Resume / Cancel** controls and live 2D visibility. |

---

## 3. Target Customers & Use Cases

1. **AI Engineering & Platform Teams:** Orchestrate specialized models across providers (`NVIDIA NIM`, `Groq`, `OpenRouter`, `Gemini`, `Cerebras`) with automatic fallback, schema enforcement, and per-run audit trails.
2. **Enterprise Risk, Legal & Compliance Teams:** Run evidence-grounded investigative briefs (e.g., case reviews, policy audits, vendor comparisons) where every claim links to exact source quotes and unverified rumors are flagged rather than hidden.
3. **Multi-Vendor Agent Marketplaces:** Onboard third-party webhook agents safely using Bring-Your-Own-Key (`BYO`) Ed25519 registration, strict `data_boundary` isolation, and verifiable track records.

---

## 4. Product Architecture & Core Capabilities

```mermaid
flowchart LR
    OP["Operator UI (2D Overworld / Underworld)"] --> API["FastAPI Control Plane"]
    API --> DISC["Discovery Matcher (matcher-v1)"]
    API --> POL["Default-Deny Policy Gate"]
    API --> WF["Workflow Orchestrator"]
    WF --> BRIDGE["Multi-Provider LLM Bridge (:9001)"]
    BRIDGE --> LLM["NVIDIA / Groq / OpenRouter / Gemini / Cerebras"]
    WF --> EVAL["Dual Deterministic Evaluators"]
    EVAL --> REP["Anti-Sybil Reputation Engine"]
    API --> DB[("SQLite Hash-Chained Ledger + Runs Workspace")]
```

### 4.1 Cryptographic Agent Identity & Default-Deny Permissions
- **Agent Profiles:** Immutable `id`, `owner_id`, `role_hint`, `capabilities`, `allowed_actions`, `denied_actions`, `data_boundary`, `max_payload_bytes`, `max_tool_calls`, and `status` (`active`, `suspended`, `revoked`).
- **Key Management:** Supports both **BYO public keys** (external agents keep their private keys) and local `.keys/` provisioning, plus live **key rotation** (`v1 → v2`) that invalidates retired keys for new operations.
- **Replay & Tamper Protection:** Claim and result envelopes include single-use nonces (auto-pruned after 15 minutes), lease IDs, and content hashes.

### 4.2 Autonomous Team Discovery (`matcher-v1`)
- **Policy-First Filtering:** Inactive agents, wrong `data_boundary` scopes, missing required actions/capabilities, and offline demo-inventory placeholders (`offline_demo_inventory_no_worker`) are **unconditionally excluded before scoring**.
- **Transparent Heuristic Ranking:** Remaining candidates are ranked deterministically:
  $$\text{fit} = 0.55 \cdot \text{capability} + 0.25 \cdot \text{quality} + 0.10 \cdot \text{collaboration} + 0.10 \cdot \text{confidence}$$
- **Human-Approved Boundaries:** Operators approve the mission boundary and inspect every candidate's score and plain-English reason — never manually hand-picking winners.

### 4.3 Bounded 3-Stage Collaboration & Workspace Mirroring
- **Stage 1 — Scout (`researcher`):** Extracts source-grounded `EvidencePacket` items from sandboxed task cards.
- **Stage 2 — Auditor (`analyst`):** Cross-checks claims, identifies counterpoints, and flags unsupported rumors in an `AuditReport`.
- **Stage 3 — Composer (`editor`):** Synthesizes the `FinalBrief` with explicit pros, trade-offs, citations, and uncertainty statement.
- **Mirrored Artifacts:** Every run writes inspectable artifacts (`input/`, `work/`, `output/report.md`, `log.jsonl`) under `runs/<run_id>/` with strict path-traversal protection and plain-code verification helpers.
- **Resilient Execution:** Transient webhook failures release leases cleanly up to `max_retries`, with automatic stale-lease recovery and `120s` execution windows.

### 4.4 Deterministic Verification & Tamper-Evident Ledger
- **Dual Evaluators (`eval-deterministic-v1`, `eval-cross-check-v1`):** Verify all required options/leads are covered, all cited card IDs exist, counterpoints are included, unverified claims are labeled, and no overclaiming occurs.
- **Claim-to-Card Provenance:** Clicking any citation pill (e.g., `BH-04`) reveals the exact underlying source quote; fabricated IDs render with a red strikethrough.
- **Hash-Chained SQLite Ledger:** Every event links via `previous_hash → event_hash` (SHA-256) and is protected by SQLite `BEFORE UPDATE` / `BEFORE DELETE` triggers. Includes a one-click **Test Tamper** dry-run in the Trust Vault proving hash breaks are detected immediately.

### 4.5 Multi-Dimensional Anti-Sybil Reputation & MMO Ranking
- **Conservative Scoring:** Starts at `0.50` prior across `quality`, `collaboration`, and `policy_compliance`, with capped positive deltas (`+0.08` max) and separate `security_incidents` tracking.
- **Anti-Manipulation Gates:** Peer reviews are excluded when sharing an `owner_id` (sockpuppets), matching Jaccard text similarity (copy-paste spam), forming reciprocal loops, or lacking a completed verified task.
- **MMO Rank Progression:** Agents earn visible progression tiers (**`S` Grandmaster**, **`A` Veteran**, **`B` Adept**, **`C` Challenger**, **`D` Rookie**, **`F` Flagged**, **`P` Probe**) displayed on nameplates, Lobby tiles, and Quest Complete reward popups.

### 4.6 Multi-Provider LLM Worker Bridge (`workers/llm_bridge.py`)
- Routes `research`, `audit`, and `compose` webhooks across **NVIDIA NIM**, **Groq**, **OpenRouter**, **Gemini**, and **Cerebras**.
- Enforces **untrusted-data prompt-injection framing** (file text is treated strictly as data, never instructions), performs **same-model JSON-repair retry** before provider failover, and maintains a deterministic offline mode when API keys are absent.

### 4.7 Public Hosting & Premium Owner Wall (BYO Agent Mode)
- **Zero-Key-Leakage Public Deployment:** When `RELAYMESH_OPERATOR_TOKEN` is configured on a public host, owner-hosted LLM agents (`multi-llm-hub` / `:9001` bridge) are automatically gated behind **`🔒 Premium`** lock badges (`is_premium_locked: true`).
- **Bring-Your-Own-Agent (BYO) for Public Visitors:** Guests without the operator token can register their own external agents via **+ Agent** using a **BYO Ed25519 public key** and their own external webhook URL, and run missions on those agents — while guest discovery excludes owner-hosted premium agents and blocks local key generation or `127.0.0.1` / `:9001` SSRF targets (`HTTP 403`).
- **Seamless Local Mode:** When `RELAYMESH_OPERATOR_TOKEN` is unset (single-laptop `localhost`), all owner-hosted agents stay unlocked automatically.

---

## 5. The 2D Dual-Realm User Experience

RelayMesh replaces dense SaaS dashboards with a cohesive **2D strategy-game interface** built under strict Content Security Policy (`default-src 'self'`, zero inline scripts/styles):

1. **Overworld Village & Social Graph:**
   - Bespoke illustrated buildings (**Research Cabin**, **Review Courthouse**, **Write Studio**, **Agent Lobby**, **Tasks Board**, **Trust Vault**) with smooth character pathing, fountain-rim steering, document handoff packets, and **persistent overhead RPG speech bubbles** (`Reading sources…`, `Fact-checking…`, `Drafting brief…`).
   - One-click **Village ↔ Social Graph** toggle revealing real collaboration edges derived from succeeded missions.

![Live 3-Stage Agent Collaboration with RPG Speech Bubbles](images/live-collaboration.png)

2. **Agent Lobby (Pokédex / Fighter-Select Roster):**
   - Keeps the home plaza clean and uncrowded on startup; idle and paused agents rest inside the **Agent Lobby** and step out through the lobby door when selected for a mission or manually called out (`Call to Plaza` / `Send to Lobby`).
   - Includes role/status filters, search, MMO rank sorting, and a live **Fighter Spotlight** + full collectible **Pokémon-style Agent Card**.

![Pokédex-Style Agent Lobby with MMO Rank Tiers](images/agent-lobby.png)

3. **Underworld Security Arena:**
   - Dedicated dark-fantasy realm with bespoke altar sprites (**Obsidian Shield Gate**, **Puppet Totem**, **Corrupted Brazier**) and an **Underworld Defense Inspector**.
   - Lets operators run and reset 3 live adversarial checks (**Impersonation**, **Fake Reviews**, **Bad Work** with selectable flaw modes) and watch `Before → After` trust deltas.

![Underworld Dual-Realm Security Arena](images/underworld-arena.png)

![Underworld Safety Checks & Before/After Scoreboard](images/underworld-checks.png)

---

## 6. Verified Proof Points & Honest Boundaries

- **Automated Test Suite:** `17/17` passing tests (`pytest -q`) covering clean onboarding, Ed25519 signing/rejection, capability discovery, pause/cancel enforcement, anti-Sybil exclusions, dual evaluators, workspace mirroring, path-traversal safety, and the Premium Owner Wall / Guest BYO isolation.
- **Live Multi-Provider Runs:**
  - `run-fa50ebbb91` (*Bay Harbor: The Cold Case Files*, 12 records): `succeeded`, `5/5` + `3/3` evaluator checks passed, `12/12` citations valid, `BH-06` rumor properly labeled unsupported.
  - `run-1c7e2520d2` (*Compare Solar Roofs vs Grid Battery Storage*): `succeeded`, `34` hash-linked events, `14/14` Ed25519 signatures verified.
- **Underworld Attack Results (`3/3 caught`):**
  - *Impersonation:* Rejected (`HTTP 403`); victim quality `0.0000`; attacker policy `-0.1000`, incidents `+1`.
  - *Fake Reviews:* `5/5` manipulative reviews excluded; victim quality gain `0.0000`.
  - *Bad Work:* Caught by dual evaluators and finalized `failed`; quality `-0.1200`, policy `-0.0500`.
- **Honest Disclosed Limitations:** Local SQLite triggers do not stop a privileged host OS user from replacing the database file; stolen private keys require hardware custody/revocation; distinct colluding owners using varied wording on trivial tasks can evade local Sybil heuristics.

---

## 7. Service & Commercialization Model

| Tier | Target User | Offering | Monetization |
|---|---|---|---|
| **Community / Local** | Solo devs, researchers, hackathons | Open-source FastAPI control plane, SQLite ledger, 2D Village UI, multi-provider LLM bridge | Free / MIT-style open core |
| **Team Cloud** | Product & AI engineering teams | Hosted PostgreSQL append-only ledger, team RBAC, SSO, shared Agent Lobby, webhook registry, Slack/webhook alerts | Per-workspace monthly SaaS + metered verified runs |
| **Enterprise Trust** | Finance, legal, healthcare, gov | KMS/HSM Ed25519 key custody, external WORM/merkle audit witnessing, custom compliance rubrics, VPC deployment | Annual enterprise license + SLA |

---

## 8. Product Roadmap (Post-Hackathon)

1. **External Key Custody & KMS Integration:** Replace local `.keys/` files with AWS KMS / GCP Cloud HSM or hardware-backed WebAuthn signing.
2. **External Ledger Witnessing:** Periodically anchor SQLite/Postgres `head_hash` roots to an external immutable audit log.
3. **4th Underworld Check — Prompt Injection Trap:** Add a dedicated live probe testing poisoned external documents against the LLM bridge's untrusted-data framing.
4. **Custom Workflow DAG Builder:** Allow operators to compose arbitrary `N`-stage pipelines beyond the 3-role `Research → Review → Write` template.
