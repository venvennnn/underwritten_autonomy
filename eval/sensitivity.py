#!/usr/bin/env python3
"""
Band sensitivity study — runtime-only cutoff perturbation.

Does NOT modify engine/bands.py or BANDS_FROZEN.md.
Perturbs every band cutoff ±25%, re-runs ACC evaluation, reports
leakage and escalation as a range. Identifies which factors move the needle.

Usage:
  PYTHONPATH=. python3 -m eval.sensitivity
"""
from __future__ import annotations

import json
from copy import deepcopy
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np

import engine.bands as bands_mod
from engine.bands import Band
from eval.harness import run_arm
from sim.generator import PERSONAS, simulate_agent

ROOT = Path(__file__).resolve().parents[1]
ART = ROOT / "artifacts"
ART.mkdir(parents=True, exist_ok=True)

FACTOR_ATTRS = {
    "deviation": "DEVIATION_BANDS",
    "burn_rate": "BURN_RATE_BANDS",
    "frequency": "FREQUENCY_BANDS",
    "grant_pacing": "GRANT_PACING_BANDS",
    "concentration": "CONCENTRATION_BANDS",
    "stability": "STABILITY_BANDS",
    "history_depth": "HISTORY_DEPTH_BANDS",
}


def _scale_bands(band_tuple: tuple[Band, ...], scale: float) -> tuple[Band, ...]:
    out = []
    for b in band_tuple:
        upper = b.upper if b.upper == float("inf") else b.upper * scale
        out.append(Band(upper, b.multiplier))
    return tuple(out)


def _snapshot() -> dict[str, tuple[Band, ...]]:
    return {name: getattr(bands_mod, attr) for name, attr in FACTOR_ATTRS.items()}


def _restore(snap: dict[str, tuple[Band, ...]]) -> None:
    for name, attr in FACTOR_ATTRS.items():
        setattr(bands_mod, attr, snap[name])


def _apply_all(scale: float, snap: dict[str, tuple[Band, ...]]) -> None:
    for name, attr in FACTOR_ATTRS.items():
        setattr(bands_mod, attr, _scale_bands(snap[name], scale))


def _apply_one(factor: str, scale: float, snap: dict[str, tuple[Band, ...]]) -> None:
    _restore(snap)
    attr = FACTOR_ATTRS[factor]
    setattr(bands_mod, attr, _scale_bands(snap[factor], scale))


def _mean_metrics(events_by_persona: dict, arm: str = "acc") -> dict:
    by_persona = {}
    leaks, escs, autos = [], [], []
    for persona, events in events_by_persona.items():
        r = run_arm(events, persona, arm, tau=1.0, ceiling=500.0)
        by_persona[persona] = {
            "leakage": float(r.leakage),
            "escalation": float(r.escalation_rate_clean),
            "autonomy": float(r.autonomy_rate_clean),
        }
        leaks.append(r.leakage)
        escs.append(r.escalation_rate_clean)
        autos.append(r.autonomy_rate_clean)
    return {
        "leakage_mean": float(np.mean(leaks)),
        "escalation_mean": float(np.mean(escs)),
        "autonomy_mean": float(np.mean(autos)),
        "by_persona": by_persona,
    }


def run_sensitivity(seed: int = 7) -> dict:
    snap = _snapshot()
    events_by_persona = {
        persona: simulate_agent(
            persona,
            warm_events=800,
            seed=seed + hash(persona) % 1000,
            include_adverse=True,
            include_confounders=True,
            per_tx_ceiling=500.0,
            warm_days=40.0,
        )
        for persona in PERSONAS
    }

    try:
        baseline = _mean_metrics(events_by_persona)
        global_scales = {
            "cutoff_x0.75": 0.75,
            "cutoff_x1.00": 1.00,
            "cutoff_x1.25": 1.25,
        }
        global_results = {}
        for label, scale in global_scales.items():
            _apply_all(scale, snap)
            global_results[label] = _mean_metrics(events_by_persona)

        # Per-factor: how much does ±25% on THIS factor alone move leakage?
        per_factor = {}
        for factor in FACTOR_ATTRS:
            row = {}
            for label, scale in (("x0.75", 0.75), ("x1.00", 1.00), ("x1.25", 1.25)):
                _apply_one(factor, scale, snap)
                m = _mean_metrics(events_by_persona)
                row[label] = m["leakage_mean"]
            row["delta_abs"] = abs(row["x1.25"] - row["x0.75"])
            per_factor[factor] = row

        ranked = sorted(per_factor.items(), key=lambda kv: -kv[1]["delta_abs"])
    finally:
        _restore(snap)

    payload = {
        "note": (
            "Runtime-only cutoff perturbation ±25%. Frozen bands in engine/bands.py "
            "and BANDS_FROZEN.md were not modified. Reproduce: PYTHONPATH=. python3 -m eval.sensitivity"
        ),
        "baseline": baseline,
        "global_cutoff_scales": global_results,
        "per_factor_leakage": per_factor,
        "sensitivity_rank": [
            {"factor": f, "leakage_delta_abs": per_factor[f]["delta_abs"]}
            for f, _ in ranked
        ],
        "figure_discipline": (
            "These figures are from eval.sensitivity — do not interchange with "
            "eval.harness persona-sweep leakage or the demo walkthrough scenario."
        ),
    }
    (ART / "sensitivity.json").write_text(json.dumps(payload, indent=2))
    _plot(payload)
    return payload


def _plot(payload: dict) -> None:
    g = payload["global_cutoff_scales"]
    labels = ["×0.75", "×1.00 (frozen)", "×1.25"]
    keys = ["cutoff_x0.75", "cutoff_x1.00", "cutoff_x1.25"]
    leak = [g[k]["leakage_mean"] for k in keys]
    esc = [g[k]["escalation_mean"] for k in keys]

    fig, axes = plt.subplots(1, 2, figsize=(10.5, 4.4))

    axes[0].fill_between([-0.2, 2.2], min(leak), max(leak), color="#2f8fd6", alpha=0.12)
    axes[0].plot(labels, leak, "-o", color="#2f8fd6", lw=2)
    axes[0].set_title("Leakage vs band cutoff scale (±25%)")
    axes[0].set_ylabel("Mean leakage across personas ($)")
    axes[0].grid(True, ls=":", alpha=0.4)

    axes[1].fill_between([-0.2, 2.2], min(esc), max(esc), color="#1f8f6a", alpha=0.12)
    axes[1].plot(labels, esc, "-o", color="#1f8f6a", lw=2)
    axes[1].set_title("Clean escalation vs cutoff scale")
    axes[1].set_ylabel("Mean escalation rate")
    axes[1].grid(True, ls=":", alpha=0.4)

    # annotate most sensitive factors
    top = payload["sensitivity_rank"][:3]
    fig.suptitle(
        "Band sensitivity (runtime perturbation; frozen table untouched)\n"
        + "Most sensitive: "
        + ", ".join(f"{t['factor']} (Δ${t['leakage_delta_abs']:.0f})" for t in top),
        fontsize=10,
    )
    fig.tight_layout()
    fig.savefig(ART / "sensitivity.png", dpi=160)
    plt.close(fig)

    # Ablation-style bar for per-factor delta
    fig, ax = plt.subplots(figsize=(8.5, 4.2))
    factors = [t["factor"] for t in payload["sensitivity_rank"]]
    deltas = [t["leakage_delta_abs"] for t in payload["sensitivity_rank"]]
    ax.barh(factors[::-1], deltas[::-1], color="#2f8fd6")
    ax.set_xlabel("|leakage(×1.25) − leakage(×0.75)|")
    ax.set_title("Which factors move leakage when their cutoffs shift ±25%")
    ax.grid(True, axis="x", ls=":", alpha=0.4)
    fig.tight_layout()
    fig.savefig(ART / "sensitivity_factors.png", dpi=160)
    plt.close(fig)


if __name__ == "__main__":
    out = run_sensitivity()
    print(json.dumps({"rank": out["sensitivity_rank"], "global": {
        k: {"leak": v["leakage_mean"], "esc": v["escalation_mean"]}
        for k, v in out["global_cutoff_scales"].items()
    }}, indent=2))
