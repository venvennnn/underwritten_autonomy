# Prior work & attribution disclosure

**Project:** Underwritten Autonomy  
**Hackathon:** NTU InnovateX 2026 · Track 2 — Web3 Applications, AI Agents and Real-World Use Cases  
**Window statement:** All original code, frozen bands, simulator, evaluation harness, demo UI, and deck in this repository were built inside the hackathon window unless listed below.

## Datasets

| Asset | Licence | Use |
|---|---|---|
| [CreditTransAct](https://doi.org/10.17632/y64bbnm2s3.1) (DOI 10.17632/y64bbnm2s3.1) | CC BY 4.0 | Reference population for feature shortlisting only. Not used to fit band values. Segment fraud rates are authored assumptions and are **not** cited as evidence for history-depth tiering. |

## Libraries

Python: `numpy`, `polars`/`duckdb`, `pyarrow`, `matplotlib`, `pandas`, `scikit-learn`, `scipy` — used as ordinary dependencies.

Frontend: Google Fonts (`Sora`, `IBM Plex Mono`). Single-file HTML/JS demo with no framework.

## What we built inside the window

- Risk engine with median/MAD base capacity and multiplicative haircuts (`engine/`)
- Frozen expert-judgment bands (`BANDS_FROZEN.md`, `engine/bands.py`, tag `bands-v1.0`, freeze commit dated 2026-08-11)
- Policy versions: `bands_v1.py` (0.1), `bands_v2.py` (0.2), `bands_v3.py` (0.3) — v0.3 scales agent-level factors onto base capacity once; request-level factors still haircut per tx
- CreditTransAct reference study (`reference/`)
- Parameterised agent-spend simulator with personas, adverse processes, confounders (`sim/`)
- Controls-effectiveness evaluation (`evaluate.py`, `eval/`, `artifacts/`)
- Ops demo console (`underwritten-autonomy-demo.html`) — UI screenshots only after v0.3; **figures come from `evaluate.py`**
- Submission deck (`underwritten-autonomy-deck.html`)

## What we did not build / non-goals

Wallet, treasury manager, accounting integrations, vendor directory, fiat rails, on-chain reputation oracles, Solidity contracts (Stage 2 / P1 only). HTML demo is **not** synced to the v0.3 Python engine.

## Circularity defence

Sequencing enforced in git history:

1. Reference study commit (feature shortlist)
2. **Band freeze commit** `bands-v1.0` — before generator
3. Simulator + evaluation + demo
4. v0.3 aggregation policy + version comparison (thresholds unchanged)

Bands are expert judgment, not fitted to the simulator.
