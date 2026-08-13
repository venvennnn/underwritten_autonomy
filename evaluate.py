#!/usr/bin/env python3
"""
Compare engine policy versions 0.1 / 0.2 / 0.3 and emit Stage-1 charts.

Figures (take numbers from here, not the HTML demo):
  artifacts/leakage_by_arm.png
  artifacts/escalation_versions.png
  artifacts/version_comparison.json
  artifacts/eval_results.json          (v0.3 primary run)
"""
from __future__ import annotations

import json
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np

from eval.harness import run_arm, run_evaluation
from sim.generator import PERSONAS, simulate_agent

ROOT = Path(__file__).resolve().parent
ART = ROOT / "artifacts"
ART.mkdir(parents=True, exist_ok=True)

VERSIONS = ("0.1", "0.2", "0.3")
VERSION_LABELS = {
    "0.1": "v0.1 request-only",
    "0.2": "v0.2 all × per tx",
    "0.3": "v0.3 agent scales base",
}


def _simulate_all(seed: int = 7) -> dict[str, list]:
    out = {}
    for persona in PERSONAS:
        out[persona] = simulate_agent(
            persona,
            warm_events=800,
            seed=seed + hash(persona) % 1000,
            include_adverse=True,
            include_confounders=True,
            per_tx_ceiling=500.0,
            warm_days=40.0,
        )
    return out


def compare_versions(seed: int = 7) -> dict:
    events_by_persona = _simulate_all(seed=seed)
    rows = []
    for version in VERSIONS:
        for persona, events in events_by_persona.items():
            r = run_arm(
                events, persona, "acc", tau=1.0, ceiling=500.0, version=version
            )
            rows.append(
                {
                    "version": version,
                    "persona": persona,
                    "leakage": r.leakage,
                    "escalation_rate_clean": r.escalation_rate_clean,
                    "autonomy_rate_clean": r.autonomy_rate_clean,
                    "clean_n": r.clean_n,
                    "adverse_n": r.adverse_n,
                }
            )

    # Mean escalation across personas per version (honest headline)
    summary = []
    for version in VERSIONS:
        subset = [r for r in rows if r["version"] == version]
        esc = float(np.mean([r["escalation_rate_clean"] for r in subset]))
        leak = float(np.mean([r["leakage"] for r in subset]))
        auto = float(np.mean([r["autonomy_rate_clean"] for r in subset]))
        summary.append(
            {
                "version": version,
                "label": VERSION_LABELS[version],
                "escalation_rate_clean_mean": esc,
                "leakage_mean": leak,
                "autonomy_rate_clean_mean": auto,
            }
        )

    payload = {
        "rows": rows,
        "summary": summary,
        "notes": {
            "v0.1": "Request-level haircuts only (deviation, burn, frequency, pacing, novelty).",
            "v0.2": "All eight factors multiply capacity on every transaction.",
            "v0.3": (
                "Stability, concentration (portfolio max-share), and history scale "
                "base capacity once after burn-in; request-level factors still haircut "
                "per request."
            ),
            "figures_source": "evaluate.py — not the HTML demo (JS bands diverge after v0.3).",
            "slowdrain": "adverse_low_and_slow uses uniform(0.55, 0.65)×ceiling.",
        },
    }
    (ART / "version_comparison.json").write_text(json.dumps(payload, indent=2))
    return payload


def plot_leakage_by_arm(eval_payload: dict) -> None:
    """Grouped bars: leakage by arm, one group per agent/persona."""
    results = eval_payload["results"]
    arms = ["static", "circuit", "gates_only", "deviation_only", "velocity_only", "acc"]
    personas = ["procurement", "research", "micro_ops"]
    colors = ["#1f4e5f", "#c45c26", "#2f6f4e"]

    fig, ax = plt.subplots(figsize=(9.0, 4.8))
    x = np.arange(len(arms))
    width = 0.25
    for i, (persona, color) in enumerate(zip(personas, colors)):
        vals = []
        for arm in arms:
            r = next(r for r in results if r["persona"] == persona and r["arm"] == arm)
            vals.append(r["leakage"])
        ax.bar(x + (i - 1) * width, vals, width=width, label=persona, color=color)
    ax.set_xticks(x)
    ax.set_xticklabels(arms, rotation=15)
    ax.set_ylabel("Leakage (adverse $ released)")
    ax.set_title("Leakage by arm — grouped by agent (v0.3 engine)")
    ax.legend(frameon=False)
    ax.grid(True, axis="y", ls=":", alpha=0.4)
    fig.tight_layout()
    fig.savefig(ART / "leakage_by_arm.png", dpi=160)
    plt.close(fig)


def plot_escalation_versions(comparison: dict) -> None:
    """Escalation rate across v0.1 → v0.2 → v0.3 (honesty chart)."""
    summary = comparison["summary"]
    rows = comparison["rows"]
    versions = [s["version"] for s in summary]
    means = [s["escalation_rate_clean_mean"] for s in summary]
    personas = ["procurement", "research", "micro_ops"]
    colors = {"procurement": "#1f4e5f", "research": "#c45c26", "micro_ops": "#2f6f4e"}

    fig, ax = plt.subplots(figsize=(8.2, 4.8))
    x = np.arange(len(versions))
    ax.plot(x, means, "-o", color="#111111", lw=2, ms=8, label="mean across agents")
    for persona in personas:
        ys = [
            next(
                r["escalation_rate_clean"]
                for r in rows
                if r["version"] == v and r["persona"] == persona
            )
            for v in versions
        ]
        ax.plot(
            x,
            ys,
            "--o",
            color=colors[persona],
            lw=1.4,
            ms=5,
            alpha=0.85,
            label=persona,
        )
    ax.set_xticks(x)
    ax.set_xticklabels([VERSION_LABELS[v] for v in versions], rotation=10)
    ax.set_ylabel("Escalation rate on clean traffic")
    ax.set_title("Escalation across versions — what our own evaluation caught")
    ax.set_ylim(0, max(0.5, max(means) * 1.35, max(r["escalation_rate_clean"] for r in rows) * 1.15))
    ax.legend(frameon=False, fontsize=8)
    ax.grid(True, ls=":", alpha=0.4)
    # Annotate mean percentages
    for i, m in enumerate(means):
        ax.annotate(f"{m:.0%}", (x[i], m), textcoords="offset points", xytext=(0, 10), ha="center", fontsize=9)
    fig.tight_layout()
    fig.savefig(ART / "escalation_versions.png", dpi=160)
    plt.close(fig)


def main() -> None:
    print("Comparing versions 0.1 / 0.2 / 0.3 …")
    comparison = compare_versions(seed=7)
    for s in comparison["summary"]:
        print(
            f"  {s['label']}: escalation={s['escalation_rate_clean_mean']:.1%}  "
            f"leakage_mean=${s['leakage_mean']:.0f}  autonomy={s['autonomy_rate_clean_mean']:.1%}"
        )

    print("Running full v0.3 evaluation (baselines + ablations) …")
    eval_payload = run_evaluation(seed=7, version="0.3")
    plot_leakage_by_arm(eval_payload)
    plot_escalation_versions(comparison)

    # Keep a results table handy for the deck
    table = []
    for s in comparison["summary"]:
        table.append(
            {
                "version": s["version"],
                "escalation": round(s["escalation_rate_clean_mean"], 4),
                "leakage_mean": round(s["leakage_mean"], 2),
                "autonomy": round(s["autonomy_rate_clean_mean"], 4),
            }
        )
    (ART / "results_table.json").write_text(json.dumps(table, indent=2))

    print("Wrote:")
    for name in (
        "version_comparison.json",
        "results_table.json",
        "eval_results.json",
        "leakage_by_arm.png",
        "escalation_versions.png",
        "frontier.png",
        "ablation.png",
        "limit_table.png",
    ):
        p = ART / name
        if p.exists():
            print(f"  {p}")


if __name__ == "__main__":
    main()
