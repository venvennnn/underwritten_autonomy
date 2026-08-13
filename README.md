# Underwritten Autonomy

**NTU InnovateX Hackathon 2026 · Track 2 — Web3 Applications, AI Agents and Real-World Use Cases**

> We don't give agents static spending limits. We underwrite autonomous exposure from behaviour, then enforce it cryptographically.

Authorization asks whether an agent *can* spend. Underwriting asks how much it should be trusted to spend *right now*. This repo is a Stage-1 evidence package: risk engine, frozen scorecard, simulator, evaluation, and a single-file demo.

## Quick demo

Open [`underwritten-autonomy-demo.html`](underwritten-autonomy-demo.html) in a browser (or GitHub Pages). Press **Play 90s path**.

## Architecture

| Layer | Where | Guarantee |
|---|---|---|
| Hard gates G1–G4 | ERC-7715 grant on ERC-4337 (P1) | Bounds **maximum possible loss** — independently verifiable |
| Risk engine + attestation | Off-chain sizing; **mandatory** EIP-712 attestation at execution | Shrinks **expected loss**; haircuts bind because the validator requires a fresh call-bound attestation (or degraded floor) |

```
any hard gate fails            → BLOCK
amt > ACC_tx                   → ESCALATE
spend_24h + amt > ACC_win      → ESCALATE
otherwise                      → AUTONOMOUS (+ sign attestation)
```

Haircut bands are **frozen** in [`BANDS_FROZEN.md`](BANDS_FROZEN.md) (tag `bands-v1.0`, commit `d927759`, 2026-08-11) *before* the generator — see git history. Full write-up: [`underwritten-autonomy-PRD.md`](underwritten-autonomy-PRD.md), [`underwritten-autonomy-spec.md`](underwritten-autonomy-spec.md).

## Repo map

```
engine/     risk engine + frozen bands
sim/        personas × adverse processes × confounders
eval/       leakage / containment / escalation / autonomy
reference/  CreditTransAct feature shortlist study
artifacts/  plots, limit table, frontier, eval JSON
```

## Reproduce evaluation

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
# Compare v0.1 / v0.2 / v0.3 and write charts (source of truth for figures)
PYTHONPATH=. python3 evaluate.py
# Optional: download CreditTransAct parquet into data/ for reference study
PYTHONPATH=. python3 scripts/export_demo_data.py
```

Policy versions: `engine/bands_v1.py` · `bands_v2.py` · `bands_v3.py` (default engine `version="0.3"`).
Band *thresholds* stay frozen in `engine/bands.py`; only aggregation changes.
After v0.3 the HTML demo’s JS bands can diverge — use it for UI screenshots; take every figure from `evaluate.py`.

Deck: open [`underwritten-autonomy-deck.html`](underwritten-autonomy-deck.html).

## Headline artifacts

- Per-agent underwritten limit table — `artifacts/limit_table.png`
- Leakage-vs-escalation frontier — `artifacts/frontier.png`
- Ablation — `artifacts/ablation.png`
- Reference study plots — `artifacts/ref_*.png`

## Disclosure

See [`DISCLOSURE.md`](DISCLOSURE.md) for dataset citation (CreditTransAct CC BY 4.0), libraries, and what was built inside the hackathon window.

## Stage scope

- **P0 / Stage 1 (this repo):** evidence — engine, freeze, sim, eval, demo, disclosure
- **P1 / Stage 2:** scoped-delegation grant contract, testnet loop, live injection demo
