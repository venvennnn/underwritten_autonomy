# CreditTransAct reference study

**Dataset:** CreditTransAct — DOI [10.17632/y64bbnm2s3.1](https://doi.org/10.17632/y64bbnm2s3.1), CC BY 4.0.

**Role:** independently generated reference population. Used only to shortlist features.
Band values are expert judgment and are frozen in a separate dated commit.

## Honest limitations

- CreditTransAct is synthetic; baseline spending and merchant category are generator inputs.
- Segment fraud rates (2.5 / 4.0 / 7.0 / 12.0%) are authored assumptions and **must not**
  be cited as evidence for history-depth tiering.
- Cross-generator independence ≠ empirical ground truth.

## Leakage check

```json
{
  "n_sample": 250000,
  "fraud_rate": 0.049092,
  "joint_logistic_auc": 0.9866116697873287,
  "single_feature_auc": {
    "transaction_amount": 0.6232390884028077,
    "avg_amount_deviation_sigma": 0.9338759432405125,
    "account_age_days": 0.3496210562995049,
    "chargeback_history_count": 0.4921398589173511,
    "merchant_category_vs_history_enc": 0.9057460194008715,
    "transaction_velocity_1h_enc": 0.9104052533913836
  },
  "leakage_flag": false,
  "note": "No trivial leakage at AUC>=0.99 on agent-analogue feature set."
}
```

## Feature shortlist

- **amount_deviation** → Deviation haircut — (amt − median)/(1.4826 × MAD)
  - Evidence: avg_amount_deviation_sigma separates; amount right-skewed → median/MAD
- **velocity** → Frequency / burn-rate haircuts
  - Evidence: transaction_velocity_1h shows categorical lift; needed for runaway loops
- **counterparty_novelty** → CP novelty haircut
  - Evidence: merchant_category_vs_history is a coarse novelty proxy with lift
- **concentration** → Concentration haircut
  - Evidence: top category share varies widely across customers (plot 3)
- **history_depth** → History-depth haircut (account_age_days analogue)
  - Evidence: account_age_days available; thin history → smaller capacity. NOT justified by segment fraud rates.
- **stability** → Stability haircut — MAD(daily)/median(daily)
  - Evidence: per-customer CV spread is wide (plot 2); mean/σ would misfire on skew

## Rejected / weak

- **chargeback_history_count** — no clean agent analogue; chargebacks are post-hoc human-card outcomes
- **segment fraud rates 2.5/4/7/12%** — authored generator assumptions — must not justify history-depth tiers

## Plots

1. Tail shape — `artifacts/ref_tail_shape.png`
2. Per-customer CV — `artifacts/ref_per_customer_cv.png`
3. Novelty & concentration — `artifacts/ref_novelty_concentration.png`

## Sequencing

`reference study → freeze bands → build generator → evaluate`
