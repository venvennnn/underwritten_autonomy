# Haircut bands — FROZEN

**Freeze date:** 2026-08-11  
**Label:** `bands-v1.0`  
**Machine-readable source:** `engine/bands.py`  
**Freeze commit:** *(this commit's SHA — see git log / tag `bands-v1.0`)*

## Sequencing (load-bearing)

```
reference study → freeze bands → build generator → evaluate
```

The CreditTransAct reference study (`reference/REFERENCE_STUDY.md`) produced a
**feature shortlist only**. Band thresholds and multipliers below are
**expert judgment**, committed before the agent-spend generator exists.
If this commit lands after the generator, the circularity defence collapses.

## Scorecard type

This is an **expert-judgment scorecard**, not a fitted model. Describe it as
such at all times. Multiplicative haircuts so factors compound and capacity
can never go negative or exceed base:

```
ACC_tx  = B_tx  × Π(hᵢ)
ACC_win = B_win × Π(hᵢ)
```

## Base capacity (not bands — formulas)

```
B_tx  = P90(tx_amounts, trailing 30d)
B_win = min( P95(daily_spend), 3 × median(daily_spend) )
```

Median/MAD throughout. The `min()` stops one legitimate spike permanently
inflating the window envelope.

## Frozen bands

| Factor | Feature | Bands → multiplier |
|---|---|---|
| Deviation | `(amt − median)/(1.4826 × MAD)` | `<2 → 1.00` · `2–4 → 0.70` · `4–8 → 0.40` · `>8 → 0.15` |
| Burn rate | `spend_24h / median_daily` | `<1.5 → 1.00` · `1.5–3 → 0.60` · `3–6 → 0.30` · `>6 → 0.10` |
| Frequency | `count_1h / P95(hourly_count)` | `<2 → 1.00` · `2–5 → 0.65` · `>5 → 0.25` |
| Grant pacing | `(spent/budget) ÷ (elapsed/ttl)` | `<1.5 → 1.00` · `1.5–3 → 0.75` · `>3 → 0.45` |
| CP novelty | prior tx with this counterparty | `≥5 → 1.00` · `2–4 → 0.85` · `≤1 → 0.50` |
| Concentration | share of 30d spend to this cp | `<0.4 → 1.00` · `0.4–0.7 → 0.80` · `>0.7 → 0.60` |
| Stability | `MAD(daily)/median(daily)` | `<0.3 → 1.00` · `0.3–0.7 → 0.85` · `>0.7 → 0.65` |
| History depth | days observed | `<7 → 0.40` · `7–30 → 0.75` · `>30 → 1.00` |

### CP novelty note

PRD lists `1st → 0.50` and `2–4 → 0.85`. Exactly one prior tx is treated as
still-novel (`≤1 → 0.50`) so the first repeat does not jump to the mid band.

## What must not change after this commit

- Threshold edges and multipliers in the table above / `engine/bands.py`
- The set of eight factors
- The multiplicative aggregation rule

Allowed after freeze: generator, evaluation harness, UI, τ sweeps (τ scales
thresholds at runtime; it does not edit the frozen table), documentation.

## Reference study link

See `reference/REFERENCE_STUDY.md` and `artifacts/feature_shortlist.json`.
CreditTransAct DOI 10.17632/y64bbnm2s3.1 (CC BY 4.0). Segment fraud rates from
that dataset are **not** used to justify history-depth tiers.
