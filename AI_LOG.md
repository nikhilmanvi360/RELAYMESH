# AI Log — RelayMesh

Record of AI assistance used to build RelayMesh (Dumroo Hackathon 2026 · Problem 2), mistakes caught during testing, and changes made.

## Tools Used
- **Antigravity** (AI coding assistant), guided by `PRD.md`, `ARCHITECTURE.md`, and `DESIGN.md`.
- **Live external LLM APIs tested as real agents:** NVIDIA NIM (`nvidia/nemotron-3.5-lightning-30b-a3b`), Groq (`openai/gpt-oss-120b`), and OpenRouter (`nvidia/nemotron-3.5-lightning:free`, `google/gemma-4-31b-it:free` fallback). API keys live strictly in local gitignored `.env`.

## What AI Helped Build
- FastAPI control plane (`app/api/main.py`) with strict CSP headers and optional operator/worker token guards.
- Append-only SQLite WAL database (`app/storage/db.py`, `events.py`) with `BEFORE UPDATE`/`BEFORE DELETE` triggers, SHA-256 hash chain, and read-only `simulate_ledger_tamper()`.
- Ed25519 identity/signing (`app/core/crypto.py`), default-deny policy enforcement (`app/core/policy.py`), capability-first discovery (`app/discovery/matcher.py`), dual rubric evaluators (`app/trust/evaluator.py`), conservative reputation (`app/trust/reputation.py`), and anti-Sybil review filtering (`app/trust/reviews.py`).
- Multi-provider OpenAI-compatible webhook bridge (`workers/llm_bridge.py`) and signed polling worker (`workers/runner.py`).
- Three reproducible attacks (`attacks/scenarios.py`): `impersonation`, `fake_reviews`, and `bad_work`.
- Locked-viewport 2D Overworld/Underworld canvas UI (`app/ui/static/world.js`, `app.js`, `styles.css`, `index.html`) featuring collectible Pokémon-style agent cards, readable Team Brief with clickable source quotes, Replay choreography, Underworld attack animations, and read-only tamper test.
- Materialized per-run shared workspace (`app/storage/workspace.py` → `runs/<run_id>/{input,work,output}/log.jsonl`), plain-code expense claims verifier (`verify_expense_claims`), and 3 clickable case study presets (`Solar vs Battery`, `Expense Audit`, `Injection Trap`).

## Mistakes AI Made & What Was Changed
1. **Blocked Python 3.15 runtime (`os error 4551`):** Initial `pyproject.toml` targeted `uv`-managed Python 3.15, blocked by Windows Application Control. Switched to host Python 3.14 and updated dependency pins.
2. **Canvas dark wedges bug:** `_roundRect()` passed `r = 999` straight into `ctx.arcTo()` on pill labels, drawing huge wedges across the village. Caught via headless Chrome screenshots and fixed by clamping `r <= min(w / 2, h / 2)`.
3. **Stale / invalid free model IDs:** Initial defaults (`mistralai/mistral-large-2-instruct` on NVIDIA `410 Gone`, `openai/gpt-oss-120b:free` on OpenRouter `404`) failed live calls. Queried live `/models` catalogs and switched to verified active models.
4. **60s timeout & stuck leases:** OpenRouter's free-tier compose stage took ~65–112s and laptop sleep dropped DNS mid-call, leaving leases stuck in `claimed`. Raised timeouts to `120s` (client) / `105s` (bridge) and added automatic stale-lease recovery + `POST /api/worker/{lease_id}/release`.
5. **CSP inline styles & modal flicker:** Initial `app.js` used inline `style` attributes blocked by `style-src 'self'` and re-rendered open dialogs every 1.5s. Replaced with CSS classes, native `<progress>` bars, and change-signature guards.
6. **Underworld pile-up & reversed shield arc:** After running all 3 attacks, `Fake Reviews` probe actors overlapped using global `idx % 3` and covered the altar label pill, while the `Fake ID` shield arc faced right instead of left. Caught from a real user screenshot and fixed with deterministic slots (`x = 510, 700, 890`), amber quarantine floor ellipse, left-facing shield (`0.68π → 1.32π`), and soft gradient crimson spotlight.
7. **Missing prompt-injection directive & same-model JSON repair:** `workers/llm_bridge.py` previously failed over immediately on invalid JSON and didn't explicitly mark input text as untrusted data. Added the untrusted-data security rule and one targeted same-model JSON-repair retry before failover.
8. **Cleanup of unused bloat & warnings:** Removed unused `fixtures/` directory, demo startup data, unused imports, and top-level `TestClient` import in `scripts/cli.py`.

## Honest Remaining Limitations
- Stolen legitimate private keys cannot be distinguished from the owner without hardware custody.
- Colluding *distinct* owners writing varied reviews on trivial completed tasks can bypass local Sybil heuristics.
- A privileged host operator can rewrite a local SQLite file; production requires external witnessing.
- In-flight HTTP calls to external LLM APIs finish externally if Cancel is pressed mid-request (late results are rejected).
