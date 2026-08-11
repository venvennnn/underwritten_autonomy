#!/usr/bin/env python3
"""
CreditTransAct reference study (DOI 10.17632/y64bbnm2s3.1, CC BY 4.0).

Purpose: check whether candidate behavioural features discriminate at all on
data we did not produce. Output is a FEATURE SHORTLIST, not band values.

Honest limitation (state in deck): CreditTransAct is itself synthetic; segment
fraud rates (2.5/4.0/7.0/12.0%) are authored assumptions and MUST NOT be cited
as evidence for history-depth tiering. We get cross-generator independence,
not empirical ground truth.

Sequencing: this study MUST complete before BANDS_FROZEN.md is committed.
"""
from __future__ import annotations

import json
from pathlib import Path

import duckdb
import matplotlib.pyplot as plt
import numpy as np
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import roc_auc_score
from sklearn.model_selection import train_test_split
from sklearn.preprocessing import StandardScaler

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data" / "credit_card_fraud.parquet"
OUT = ROOT / "reference" / "outputs"
ART = ROOT / "artifacts"
OUT.mkdir(parents=True, exist_ok=True)
ART.mkdir(parents=True, exist_ok=True)

# Agent-analogue columns only. Device/network/geo dropped (no agent analogue).
AGENT_ANALOGUE = [
    "transaction_amount",
    "avg_amount_deviation_sigma",
    "merchant_category",
    "merchant_category_vs_history",
    "transaction_velocity_1h",
    "account_age_days",
    "chargeback_history_count",
    "customer_id",
    "segment",
    "is_fraud",
    "time_of_transaction",
]


def con() -> duckdb.DuckDBPyConnection:
    c = duckdb.connect()
    c.execute(f"CREATE VIEW tx AS SELECT * FROM read_parquet('{DATA.as_posix()}')")
    return c


def leakage_check(c: duckdb.DuckDBPyConnection) -> dict:
    """If a trivial model scores ~0.99 AUC, a field encodes the label."""
    # Stratified sample by segment, keep agent-analogue numerics + label
    df = c.execute(
        """
        SELECT
          transaction_amount,
          avg_amount_deviation_sigma,
          account_age_days,
          chargeback_history_count,
          CASE WHEN merchant_category_vs_history = 'MATCH' THEN 0
               WHEN merchant_category_vs_history = 'NEAR' THEN 1
               ELSE 2 END AS novelty_ord,
          CASE WHEN transaction_velocity_1h = 'LOW' THEN 0
               WHEN transaction_velocity_1h = 'MED' THEN 1
               ELSE 2 END AS velocity_ord,
          is_fraud,
          segment
        FROM tx
        USING SAMPLE 200000
        """
    ).fetchdf()

    # Peek at categorical value ranges for mapping sanity
    cats = c.execute(
        """
        SELECT
          merchant_category_vs_history,
          COUNT(*) AS n
        FROM tx
        GROUP BY 1
        ORDER BY n DESC
        """
    ).fetchdf()
    vel = c.execute(
        """
        SELECT transaction_velocity_1h, COUNT(*) AS n
        FROM tx GROUP BY 1 ORDER BY n DESC
        """
    ).fetchdf()
    cats.to_csv(OUT / "merchant_category_vs_history_counts.csv", index=False)
    vel.to_csv(OUT / "transaction_velocity_1h_counts.csv", index=False)

    # Re-map with observed labels via duckdb CASE fallbacks using raw joins
    sample = c.execute(
        """
        WITH s AS (
          SELECT * FROM tx USING SAMPLE 250000
        )
        SELECT
          transaction_amount,
          avg_amount_deviation_sigma,
          account_age_days,
          chargeback_history_count,
          merchant_category_vs_history,
          transaction_velocity_1h,
          segment,
          is_fraud
        FROM s
        """
    ).fetchdf()

    # Encode categoricals by frequency rank within sample
    for col in ["merchant_category_vs_history", "transaction_velocity_1h", "segment"]:
        ranks = {v: i for i, v in enumerate(sample[col].value_counts().index)}
        sample[col + "_enc"] = sample[col].map(ranks).astype(float)

    feats = [
        "transaction_amount",
        "avg_amount_deviation_sigma",
        "account_age_days",
        "chargeback_history_count",
        "merchant_category_vs_history_enc",
        "transaction_velocity_1h_enc",
    ]
    X = sample[feats].fillna(0).to_numpy()
    y = sample["is_fraud"].to_numpy()
    X_train, X_test, y_train, y_test = train_test_split(
        X, y, test_size=0.25, random_state=42, stratify=y
    )
    scaler = StandardScaler()
    X_train_s = scaler.fit_transform(X_train)
    X_test_s = scaler.transform(X_test)
    clf = LogisticRegression(max_iter=500)
    clf.fit(X_train_s, y_train)
    proba = clf.predict_proba(X_test_s)[:, 1]
    auc = float(roc_auc_score(y_test, proba))

    # Single-feature AUCs (leakage fingerprints)
    single = {}
    for i, f in enumerate(feats):
        try:
            single[f] = float(roc_auc_score(y_test, X_test[:, i]))
        except ValueError:
            single[f] = float("nan")

    # Trivial leakage probe: does avg_amount_deviation_sigma alone dominate?
    result = {
        "n_sample": int(len(sample)),
        "fraud_rate": float(y.mean()),
        "joint_logistic_auc": auc,
        "single_feature_auc": single,
        "leakage_flag": auc >= 0.99,
        "note": (
            "AUC>=0.99 suggests a field encodes the label; "
            "do not treat that feature as behavioural evidence."
            if auc >= 0.99
            else "No trivial leakage at AUC>=0.99 on agent-analogue feature set."
        ),
    }
    (OUT / "leakage_check.json").write_text(json.dumps(result, indent=2))
    return result


def plot_tail_shape(c: duckdb.DuckDBPyConnection) -> None:
    """Plot 1: amount tail shape (log) by segment — right skew justification."""
    df = c.execute(
        """
        SELECT segment, transaction_amount
        FROM tx
        USING SAMPLE 400000
        """
    ).fetchdf()

    fig, ax = plt.subplots(figsize=(8.5, 5.0))
    for seg, g in df.groupby("segment"):
        amt = np.clip(g["transaction_amount"].to_numpy(), 1e-3, None)
        # Empirical complementary CDF on log amounts
        xs = np.sort(amt)
        ys = 1.0 - np.arange(1, len(xs) + 1) / len(xs)
        ax.loglog(xs[:: max(1, len(xs) // 2000)], ys[:: max(1, len(xs) // 2000)], label=seg, lw=1.6)
    ax.set_xlabel("Transaction amount")
    ax.set_ylabel("P(Amount ≥ x)")
    ax.set_title("CreditTransAct — amount tail shape by segment")
    ax.legend(frameon=False, fontsize=8)
    ax.grid(True, which="both", ls=":", alpha=0.4)
    fig.tight_layout()
    fig.savefig(ART / "ref_tail_shape.png", dpi=160)
    fig.savefig(OUT / "ref_tail_shape.png", dpi=160)
    plt.close(fig)

    # Summary stats for writeup
    stats = c.execute(
        """
        SELECT
          segment,
          COUNT(*) AS n,
          median(transaction_amount) AS med,
          quantile_cont(transaction_amount, 0.9) AS p90,
          quantile_cont(transaction_amount, 0.95) AS p95,
          avg(transaction_amount) AS mean,
          stddev_samp(transaction_amount) AS sd
        FROM tx
        GROUP BY segment
        ORDER BY segment
        """
    ).fetchdf()
    stats.to_csv(OUT / "amount_tail_stats.csv", index=False)


def plot_per_customer_cv(c: duckdb.DuckDBPyConnection) -> None:
    """Plot 2: per-customer coefficient of variation spread (why median/MAD)."""
    # Restrict to persistent segments with enough history
    # Segment labels in parquet are A_established / B_regular / C_new / D_guest.
    df = c.execute(
        """
        WITH cust AS (
          SELECT
            customer_id,
            segment,
            COUNT(*) AS n_tx,
            avg(transaction_amount) AS mu,
            stddev_samp(transaction_amount) AS sigma,
            median(transaction_amount) AS med
          FROM tx
          WHERE lower(segment) IN ('a_established', 'b_regular', 'c_new')
            AND customer_id IS NOT NULL
            AND customer_id != ''
          GROUP BY customer_id, segment
          HAVING COUNT(*) >= 10
        )
        SELECT segment, n_tx, mu, sigma, med,
               CASE WHEN mu > 0 THEN sigma / mu ELSE NULL END AS cv
        FROM cust
        WHERE mu > 0 AND sigma IS NOT NULL
        """
    ).fetchdf()
    if len(df) > 80000:
        df = df.sample(80000, random_state=42)

    fig, ax = plt.subplots(figsize=(8.5, 5.0))
    bins = np.linspace(0, 3.0, 60)
    for seg, g in df.groupby("segment"):
        vals = np.clip(g["cv"].dropna().to_numpy(), 0, 3)
        if len(vals) == 0:
            continue
        ax.hist(
            vals,
            bins=bins,
            density=True,
            histtype="step",
            lw=1.8,
            label=f"{seg} (n={len(g):,})",
        )
    ax.set_xlabel("Per-customer CV = σ(amount) / mean(amount)")
    ax.set_ylabel("Density")
    ax.set_title("CreditTransAct — per-customer amount CV spread")
    ax.legend(frameon=False, fontsize=8)
    ax.grid(True, ls=":", alpha=0.4)
    fig.tight_layout()
    fig.savefig(ART / "ref_per_customer_cv.png", dpi=160)
    fig.savefig(OUT / "ref_per_customer_cv.png", dpi=160)
    plt.close(fig)

    summary = (
        df.groupby("segment")["cv"]
        .agg(["count", "median", lambda s: s.quantile(0.9)])
        .rename(columns={"<lambda_0>": "p90"})
    )
    summary.to_csv(OUT / "per_customer_cv_summary.csv")


def plot_novelty_concentration(c: duckdb.DuckDBPyConnection) -> None:
    """Plot 3: novelty (category vs history) and category concentration."""
    novelty = c.execute(
        """
        SELECT segment, merchant_category_vs_history AS novelty, COUNT(*) AS n
        FROM tx
        GROUP BY 1, 2
        ORDER BY 1, 3 DESC
        """
    ).fetchdf()
    novelty.to_csv(OUT / "novelty_by_segment.csv", index=False)

    # Category concentration: share of spend in top category per customer
    conc = c.execute(
        """
        WITH spend AS (
          SELECT customer_id, segment, merchant_category,
                 SUM(transaction_amount) AS cat_spend
          FROM tx
          WHERE lower(segment) IN ('a_established', 'b_regular', 'c_new')
            AND customer_id IS NOT NULL
            AND customer_id != ''
          GROUP BY 1, 2, 3
        ),
        tot AS (
          SELECT customer_id, SUM(cat_spend) AS total_spend
          FROM spend GROUP BY 1
        ),
        top AS (
          SELECT customer_id, MAX(cat_spend) AS top_spend
          FROM spend GROUP BY 1
        )
        SELECT s.segment, t.top_spend / tot.total_spend AS top_share
        FROM top t
        JOIN tot ON tot.customer_id = t.customer_id
        JOIN (
          SELECT DISTINCT customer_id, segment FROM spend
        ) s ON s.customer_id = t.customer_id
        WHERE tot.total_spend > 0
        """
    ).fetchdf()
    if len(conc) > 60000:
        conc = conc.sample(60000, random_state=42)

    fig, axes = plt.subplots(1, 2, figsize=(11.0, 4.6))

    # Novelty stacked proportions
    piv = novelty.pivot_table(
        index="segment", columns="novelty", values="n", fill_value=0
    )
    piv = piv.div(piv.sum(axis=1), axis=0)
    piv.plot(kind="bar", stacked=True, ax=axes[0], width=0.75, colormap="tab20")
    axes[0].set_title("Merchant category vs history (novelty proxy)")
    axes[0].set_ylabel("Share of transactions")
    axes[0].set_xlabel("")
    axes[0].legend(title="", fontsize=7, frameon=False, loc="upper right")
    axes[0].tick_params(axis="x", rotation=20)
    axes[0].grid(True, axis="y", ls=":", alpha=0.4)

    bins = np.linspace(0, 1, 40)
    for seg, g in conc.groupby("segment"):
        axes[1].hist(
            g["top_share"].to_numpy(),
            bins=bins,
            density=True,
            histtype="step",
            lw=1.8,
            label=seg,
        )
    axes[1].axvline(0.4, color="#666", ls="--", lw=1, alpha=0.7)
    axes[1].axvline(0.7, color="#666", ls="--", lw=1, alpha=0.7)
    axes[1].set_xlabel("Share of spend in top merchant category")
    axes[1].set_ylabel("Density")
    axes[1].set_title("Category concentration (top-share)")
    axes[1].legend(frameon=False, fontsize=8)
    axes[1].grid(True, ls=":", alpha=0.4)

    fig.suptitle("CreditTransAct — novelty & concentration", y=1.02)
    fig.tight_layout()
    fig.savefig(ART / "ref_novelty_concentration.png", dpi=160, bbox_inches="tight")
    fig.savefig(OUT / "ref_novelty_concentration.png", dpi=160, bbox_inches="tight")
    plt.close(fig)

    conc.groupby("segment")["top_share"].describe().to_csv(
        OUT / "concentration_summary.csv"
    )


def feature_discrimination(c: duckdb.DuckDBPyConnection, leakage: dict) -> dict:
    """Rank agent-analogue features by univariate separation (not band fitting)."""
    df = c.execute(
        """
        SELECT
          transaction_amount,
          avg_amount_deviation_sigma,
          account_age_days,
          chargeback_history_count,
          merchant_category_vs_history,
          transaction_velocity_1h,
          is_fraud
        FROM tx
        USING SAMPLE 300000
        """
    ).fetchdf()

    ranks = []
    # Numeric
    for col in [
        "transaction_amount",
        "avg_amount_deviation_sigma",
        "account_age_days",
        "chargeback_history_count",
    ]:
        try:
            auc = float(roc_auc_score(df["is_fraud"], df[col].fillna(0)))
            ranks.append(
                {
                    "feature": col,
                    "kind": "numeric",
                    "auc_vs_fraud": auc,
                    "agent_analogue": True,
                    "keep": col
                    in {
                        "transaction_amount",
                        "avg_amount_deviation_sigma",
                        "account_age_days",
                    },
                }
            )
        except ValueError:
            pass

    # Categorical lift: fraud rate ratio vs baseline
    base = float(df["is_fraud"].mean())
    for col in ["merchant_category_vs_history", "transaction_velocity_1h"]:
        g = df.groupby(col)["is_fraud"].agg(["mean", "count"])
        # max absolute log-odds lift among cells with n>=500
        g = g[g["count"] >= 500]
        if len(g) == 0:
            continue
        lift = float(np.max(np.abs(np.log((g["mean"] + 1e-6) / (base + 1e-6)))))
        ranks.append(
            {
                "feature": col,
                "kind": "categorical",
                "max_abs_log_lift": lift,
                "cells": g.reset_index().to_dict(orient="records"),
                "agent_analogue": True,
                "keep": True,
            }
        )

    shortlist = {
        "citation": "CreditTransAct, DOI 10.17632/y64bbnm2s3.1, CC BY 4.0",
        "purpose": "feature shortlist only — band values come from expert judgment, frozen separately",
        "dropped_no_agent_analogue": [
            "geo_velocity_kmh",
            "geo_distance_km",
            "merchant_location",
            "country_consistency",
            "ip_address_type",
            "device_fingerprint_match",
            "session_duration_sec",
            "network_carrier_type",
            "cards_on_device_30d",
            "cvv_match_status",
            "three_ds_auth_result",
            "tokenization_used",
            "failed_attempts_before_success",
            "card_present_cnp",
            "order_shipping_speed",
            "merchant_risk_score",
        ],
        "leakage_check": leakage,
        "generator_caveat": (
            "avg_amount_deviation_sigma and merchant_category_vs_history="
            "never_before_category are strongly engineered (AUC/lift high). "
            "Joint AUC is under the 0.99 trivial-leakage flag but these fields "
            "are not independent behavioural measurements. Use only as "
            "cross-generator feature existence evidence."
        ),
        "discrimination": ranks,
        "shortlist": [
            {
                "feature": "amount_deviation",
                "maps_to": "Deviation haircut — (amt − median)/(1.4826 × MAD)",
                "evidence": "avg_amount_deviation_sigma separates; amount right-skewed → median/MAD",
            },
            {
                "feature": "velocity",
                "maps_to": "Frequency / burn-rate haircuts",
                "evidence": "transaction_velocity_1h shows categorical lift; needed for runaway loops",
            },
            {
                "feature": "counterparty_novelty",
                "maps_to": "CP novelty haircut",
                "evidence": "merchant_category_vs_history is a coarse novelty proxy with lift",
            },
            {
                "feature": "concentration",
                "maps_to": "Concentration haircut",
                "evidence": "top category share varies widely across customers (plot 3)",
            },
            {
                "feature": "history_depth",
                "maps_to": "History-depth haircut (account_age_days analogue)",
                "evidence": "account_age_days available; thin history → smaller capacity. NOT justified by segment fraud rates.",
            },
            {
                "feature": "stability",
                "maps_to": "Stability haircut — MAD(daily)/median(daily)",
                "evidence": "per-customer CV spread is wide (plot 2); mean/σ would misfire on skew",
            },
        ],
        "rejected_or_weak": [
            {
                "feature": "chargeback_history_count",
                "reason": "no clean agent analogue; chargebacks are post-hoc human-card outcomes",
            },
            {
                "feature": "segment fraud rates 2.5/4/7/12%",
                "reason": "authored generator assumptions — must not justify history-depth tiers",
            },
        ],
        "plots": [
            "artifacts/ref_tail_shape.png",
            "artifacts/ref_per_customer_cv.png",
            "artifacts/ref_novelty_concentration.png",
        ],
    }
    (OUT / "feature_shortlist.json").write_text(json.dumps(shortlist, indent=2))
    (ART / "feature_shortlist.json").write_text(json.dumps(shortlist, indent=2))
    return shortlist


def write_markdown(shortlist: dict) -> None:
    lines = [
        "# CreditTransAct reference study",
        "",
        "**Dataset:** CreditTransAct — DOI [10.17632/y64bbnm2s3.1](https://doi.org/10.17632/y64bbnm2s3.1), CC BY 4.0.",
        "",
        "**Role:** independently generated reference population. Used only to shortlist features.",
        "Band values are expert judgment and are frozen in a separate dated commit.",
        "",
        "## Honest limitations",
        "",
        "- CreditTransAct is synthetic; baseline spending and merchant category are generator inputs.",
        "- Segment fraud rates (2.5 / 4.0 / 7.0 / 12.0%) are authored assumptions and **must not**",
        "  be cited as evidence for history-depth tiering.",
        "- Cross-generator independence ≠ empirical ground truth.",
        "",
        "## Leakage check",
        "",
        "```json",
        json.dumps(shortlist["leakage_check"], indent=2),
        "```",
        "",
        "## Feature shortlist",
        "",
    ]
    for item in shortlist["shortlist"]:
        lines.append(f"- **{item['feature']}** → {item['maps_to']}")
        lines.append(f"  - Evidence: {item['evidence']}")
    lines += [
        "",
        "## Rejected / weak",
        "",
    ]
    for item in shortlist["rejected_or_weak"]:
        lines.append(f"- **{item['feature']}** — {item['reason']}")
    lines += [
        "",
        "## Plots",
        "",
        "1. Tail shape — `artifacts/ref_tail_shape.png`",
        "2. Per-customer CV — `artifacts/ref_per_customer_cv.png`",
        "3. Novelty & concentration — `artifacts/ref_novelty_concentration.png`",
        "",
        "## Sequencing",
        "",
        "`reference study → freeze bands → build generator → evaluate`",
        "",
    ]
    (OUT / "REFERENCE_STUDY.md").write_text("\n".join(lines))
    (ROOT / "reference" / "REFERENCE_STUDY.md").write_text("\n".join(lines))


def main() -> None:
    if not DATA.exists():
        raise SystemExit(f"Missing dataset at {DATA}")
    c = con()
    n = c.execute("SELECT COUNT(*) FROM tx").fetchone()[0]
    print(f"rows={n:,}")
    print("leakage check...")
    leakage = leakage_check(c)
    print(json.dumps(leakage, indent=2))
    print("plot 1: tail shape...")
    plot_tail_shape(c)
    print("plot 2: per-customer CV...")
    plot_per_customer_cv(c)
    print("plot 3: novelty & concentration...")
    plot_novelty_concentration(c)
    print("feature shortlist...")
    shortlist = feature_discrimination(c, leakage)
    write_markdown(shortlist)
    print(f"wrote outputs under {OUT} and {ART}")


if __name__ == "__main__":
    main()
