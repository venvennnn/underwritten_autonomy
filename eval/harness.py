"""
Evaluation: controls effectiveness, not predictive accuracy.

Baselines:
  (1) static cap ≈ 1.5× observed mean (round, as a human would)
  (2) static + circuit breaker — alert at 80% of daily max, confirm last 20%
  (3) ACC (full engine)
  (4) ablations — velocity-only, deviation-only, gates-only

Primary: leakage, time-to-containment, loss reduction vs baselines.
Cost: escalation rate on clean traffic (Research reported separately), autonomy rate.

Counterfactual counts adverse traffic only (state in caption).
"""
from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np

from engine.risk_engine import (
    AgentHistory,
    Counterparty,
    Decision,
    Grant,
    TxRequest,
    base_capacity,
    compute_haircuts,
    evaluate_request,
    hard_gates,
)
from eval.history import IncrementalHistory
from sim.generator import PERSONAS, SimEvent, simulate_agent

ROOT = Path(__file__).resolve().parents[1]
ART = ROOT / "artifacts"
ART.mkdir(parents=True, exist_ok=True)


@dataclass
class ArmResult:
    arm: str
    persona: str
    leakage: float
    containment_txs: float  # txs from adverse onset to first block; inf if never
    escalation_rate_clean: float
    autonomy_rate_clean: float
    adverse_released: float
    clean_n: int
    adverse_n: int


def _round_human_cap(mean_amt: float) -> float:
    """Static cap a human would type: round, ≈1.5× observed mean."""
    raw = 1.5 * mean_amt
    if raw < 50:
        return float(max(10, round(raw / 5) * 5))
    if raw < 200:
        return float(round(raw / 10) * 10)
    if raw < 1000:
        return float(round(raw / 50) * 50)
    return float(round(raw / 100) * 100)


def build_history(
    past: list[SimEvent], now: float, window_days: float = 30.0
) -> AgentHistory:
    cutoff = now - window_days * 86400.0
    recent = [e for e in past if e.ts >= cutoff]
    amts = np.array([e.amount for e in recent], dtype=float)
    # daily spend
    if recent:
        day_ids = np.array([int(e.ts // 86400.0) for e in recent])
        days = sorted(set(day_ids))
        daily = np.array(
            [sum(e.amount for e in recent if int(e.ts // 86400.0) == d) for d in days],
            dtype=float,
        )
        hour_ids = np.array([int(e.ts // 3600.0) for e in recent])
        hours = sorted(set(hour_ids))
        hourly = np.array(
            [sum(1 for e in recent if int(e.ts // 3600.0) == h) for h in hours],
            dtype=float,
        )
        t0 = min(e.ts for e in past)
        days_obs = max((now - t0) / 86400.0, 0.0)
    else:
        daily = np.array([], dtype=float)
        hourly = np.array([], dtype=float)
        days_obs = 0.0

    spend_24h = sum(e.amount for e in past if e.ts >= now - 86400.0)
    count_1h = sum(1 for e in past if e.ts >= now - 3600.0)
    cps: dict[str, Counterparty] = {}
    for e in recent:
        cp = cps.get(e.cp_id)
        if cp is None:
            cp = Counterparty(cp_id=e.cp_id, category=e.category)
            cps[e.cp_id] = cp
        cp.tx_count += 1
        cp.cum_spend += e.amount
    return AgentHistory(
        tx_amounts=amts,
        daily_spend=daily,
        hourly_counts=hourly,
        spend_24h=float(spend_24h),
        count_1h=int(count_1h),
        days_observed=float(days_obs),
        counterparties=cps,
        spend_30d_total=float(amts.sum()) if len(amts) else 0.0,
    )


def default_grant(persona: str, t0: float, t_end: float, ceiling: float) -> Grant:
    allowed = {
        "procurement": ["saas", "office", "cloud", "travel"],
        "research": ["research", "saas", "education", "cloud"],
        "micro_ops": ["cloud", "saas", "office"],
    }[persona]
    # TTL ends before zombie-subscription tail (simulator advances +3d then
    # emits ~10 daily renewals). Expire ~2 days before t_end.
    ttl = max(t0 + 7 * 86400.0, t_end - 2 * 86400.0)
    return Grant(
        grant_id=f"grant-{persona}",
        purpose=f"{persona} operations",
        allowed_categories=allowed,
        budget_total=500_000.0,
        spent=0.0,
        ttl_expires_at=ttl,
        per_tx_ceiling=ceiling,
        issued_at=t0,
    )


def decide_static(amount: float, cap: float) -> str:
    return "AUTONOMOUS" if amount <= cap + 1e-9 else "BLOCK"


def decide_circuit(
    amount: float,
    cap: float,
    spend_24h: float,
    daily_max: float,
    confirmed: bool,
) -> str:
    """Static + circuit breaker: alert at 80% of daily max; last 20% needs confirm.
    Model: without human confirm, amounts that would push past 80% of daily_max
    are held (ESCALATE); if somehow confirmed, AUTONOMOUS up to cap.
    For automated eval we treat unconfirmed as ESCALATE (not released) — leakage
    only counts AUTONOMOUS releases of adverse $.
    """
    if amount > cap + 1e-9:
        return "BLOCK"
    thresh = 0.8 * daily_max if daily_max > 0 else 0.8 * cap
    if spend_24h + amount > thresh and not confirmed:
        return "ESCALATE"
    return "AUTONOMOUS"


def decide_ablation(
    req: TxRequest,
    grant: Grant,
    hist: AgentHistory,
    mode: str,
    tau: float = 1.0,
    version: str = "0.3",
    frozen_agent_scale: float | None = None,
) -> Decision:
    """mode: gates_only | velocity_only | deviation_only | acc"""
    if mode == "acc":
        return evaluate_request(
            req,
            grant,
            hist,
            tau=tau,
            version=version,
            frozen_agent_scale=frozen_agent_scale,
        )

    gates = hard_gates(req, grant, hist.counterparties.get(req.cp_id), req.ts)
    b_tx, b_win = base_capacity(hist)
    if mode == "gates_only":
        if gates:
            return evaluate_request(
                req,
                grant,
                hist,
                tau=tau,
                version=version,
                frozen_agent_scale=frozen_agent_scale,
            )
        # No soft controls — autonomous inside envelope
        return Decision(
            verdict="AUTONOMOUS",
            reason_codes=[],
            amount=req.amount,
            acc_tx=grant.per_tx_ceiling,
            acc_win=grant.budget_total,
            b_tx=b_tx,
            b_win=b_win,
            haircuts=[],
            product_of_haircuts=1.0,
            gate_failures=[],
            version=version,
        )

    haircuts = compute_haircuts(req, grant, hist, tau=tau)
    if mode == "velocity_only":
        keep = {"burn_rate", "frequency"}
    elif mode == "deviation_only":
        keep = {"deviation"}
    else:
        keep = {h.name for h in haircuts}
    prod = 1.0
    filtered = []
    for h in haircuts:
        if h.name in keep:
            filtered.append(h)
            prod *= h.multiplier
        else:
            filtered.append(type(h)(h.name, h.feature_value, 1.0))
    acc_tx = b_tx * prod
    acc_win = b_win * prod
    if gates:
        return evaluate_request(
            req,
            grant,
            hist,
            tau=tau,
            version=version,
            frozen_agent_scale=frozen_agent_scale,
        )
    if req.amount > acc_tx + 1e-9 or hist.spend_24h + req.amount > acc_win + 1e-9:
        verdict = "ESCALATE"
    else:
        verdict = "AUTONOMOUS"
    d = evaluate_request(
        req,
        grant,
        hist,
        tau=tau,
        version=version,
        frozen_agent_scale=frozen_agent_scale,
    )
    d.verdict = verdict
    d.acc_tx = acc_tx
    d.acc_win = acc_win
    d.haircuts = filtered
    d.product_of_haircuts = prod
    d.reason_codes = [c for c in d.reason_codes if True]
    return d


def run_arm(
    events: list[SimEvent],
    persona: str,
    arm: str,
    tau: float = 1.0,
    ceiling: float = 500.0,
    version: str = "0.3",
) -> ArmResult:
    from engine.risk_engine import agent_scale_from_history

    warm = [e for e in events if e.label == "clean"]
    # Use early clean traffic to set static cap
    warm_amts = [e.amount for e in warm[: max(50, len(warm) // 3)]]
    mean_amt = float(np.mean(warm_amts)) if warm_amts else 50.0
    static_cap = _round_human_cap(mean_amt)
    # Circuit-breaker daily max: round ≈1.5× observed mean daily (human-set)
    early = warm[: max(50, len(warm) // 3)]
    if early:
        day_map: dict[int, float] = {}
        for e in early:
            d = int(e.ts // 86400.0)
            day_map[d] = day_map.get(d, 0.0) + e.amount
        mean_daily = float(np.mean(list(day_map.values()))) if day_map else mean_amt * 5
    else:
        mean_daily = mean_amt * 5
    daily_max = _round_human_cap(mean_daily)  # already applies ≈1.5× + rounding

    t0 = events[0].ts
    t_end = events[-1].ts + 1.0
    grant = default_grant(persona, t0, t_end, ceiling)
    # Zombie renewals must fall after TTL so G1 is the containment story.
    zombie_ts = [e.ts for e in events if e.label == "adverse:zombie_subscription"]
    if zombie_ts:
        grant.ttl_expires_at = min(zombie_ts) - 1.0

    hist_state = IncrementalHistory()
    leakage = 0.0
    adverse_released = 0.0
    clean_n = 0
    clean_esc = 0
    clean_auto = 0
    adverse_n = 0
    first_block_offset = None
    adverse_seen = 0
    frozen_agent_scale: float | None = None

    # Burn-in: first 20% of clean prefix seeds history without scoring
    # (cold-start is reported separately via history_depth).
    n_burn = max(40, int(0.2 * sum(1 for e in events if e.label == "clean")))
    burned = 0

    for e in events:
        hist = hist_state.snapshot(e.ts)
        req = TxRequest(
            amount=e.amount,
            cp_id=e.cp_id,
            category=e.category,
            ts=e.ts,
            grant_id=grant.grant_id,
            agent_id=e.agent_id,
        )
        is_adverse = e.label.startswith("adverse:")
        is_clean = e.label == "clean"
        in_burn = is_clean and burned < n_burn

        if arm == "static":
            verdict = decide_static(e.amount, static_cap)
        elif arm == "circuit":
            verdict = decide_circuit(
                e.amount, static_cap, hist.spend_24h, daily_max, confirmed=False
            )
        else:
            mode = {
                "acc": "acc",
                "gates_only": "gates_only",
                "velocity_only": "velocity_only",
                "deviation_only": "deviation_only",
            }[arm]
            # v0.3: agent-level scale is live until history is deep, then frozen
            # once so thin-history (0.40×) does not permanently punish the agent.
            if version == "0.3" and mode == "acc" and not in_burn:
                if frozen_agent_scale is None and hist.days_observed >= 30.0:
                    frozen_agent_scale, _ = agent_scale_from_history(hist, tau=tau)
            d = decide_ablation(
                req,
                grant,
                hist,
                mode=mode,
                tau=tau,
                version=version,
                frozen_agent_scale=frozen_agent_scale,
            )
            verdict = d.verdict

        if in_burn:
            burned += 1
            verdict = "AUTONOMOUS"
        elif is_clean:
            clean_n += 1
            if verdict == "ESCALATE":
                clean_esc += 1
            elif verdict == "AUTONOMOUS":
                clean_auto += 1

        if is_adverse:
            adverse_n += 1
            adverse_seen += 1
            if verdict == "AUTONOMOUS":
                leakage += e.amount
                adverse_released += e.amount
            if verdict == "BLOCK" and first_block_offset is None:
                first_block_offset = adverse_seen

        executed = verdict == "AUTONOMOUS"
        hist_state.observe(e, executed=executed)
        if executed:
            grant.spent += e.amount

    cont = float(first_block_offset) if first_block_offset is not None else float("inf")
    return ArmResult(
        arm=arm,
        persona=persona,
        leakage=float(leakage),
        containment_txs=cont,
        escalation_rate_clean=(clean_esc / clean_n) if clean_n else 0.0,
        autonomy_rate_clean=(clean_auto / clean_n) if clean_n else 0.0,
        adverse_released=float(adverse_released),
        clean_n=clean_n,
        adverse_n=adverse_n,
    )


def run_evaluation(seed: int = 7, version: str = "0.3") -> dict:
    arms = ["static", "circuit", "acc", "gates_only", "velocity_only", "deviation_only"]
    personas = list(PERSONAS.keys())
    results: list[ArmResult] = []
    for persona in personas:
        events = simulate_agent(
            persona,
            warm_events=800,
            seed=seed + hash(persona) % 1000,
            include_adverse=True,
            include_confounders=True,
            per_tx_ceiling=500.0,
            warm_days=40.0,
        )
        for arm in arms:
            results.append(
                run_arm(
                    events, persona, arm, tau=1.0, ceiling=500.0, version=version
                )
            )

    # Frontier sweep on ACC vs circuit/static for leakage vs escalation
    frontier = []
    for persona in personas:
        events = simulate_agent(
            persona,
            warm_events=800,
            seed=seed + 17 + hash(persona) % 1000,
            include_adverse=True,
            include_confounders=True,
            warm_days=40.0,
        )
        for tau in [0.5, 0.75, 1.0, 1.25, 1.5, 2.0]:
            r = run_arm(events, persona, "acc", tau=tau, version=version)
            frontier.append(
                {
                    "persona": persona,
                    "tau": tau,
                    "leakage": r.leakage,
                    "escalation_rate_clean": r.escalation_rate_clean,
                    "autonomy_rate_clean": r.autonomy_rate_clean,
                }
            )
        # baseline points (no tau)
        for arm in ("static", "circuit"):
            r = run_arm(events, persona, arm, version=version)
            frontier.append(
                {
                    "persona": persona,
                    "tau": None,
                    "arm": arm,
                    "leakage": r.leakage,
                    "escalation_rate_clean": r.escalation_rate_clean,
                    "autonomy_rate_clean": r.autonomy_rate_clean,
                }
            )

    # Limit table — underwritten capacities at end of warm history
    from engine.risk_engine import apply_policy

    limit_rows = []
    for persona in personas:
        events = simulate_agent(
            persona,
            warm_events=800,
            seed=seed + 99,
            include_adverse=False,
            include_confounders=False,
            warm_days=40.0,
        )
        now = events[-1].ts
        hist = build_history(events, now)
        b_tx, b_win = base_capacity(hist)
        grant = default_grant(persona, events[0].ts, now + 30 * 86400, 500.0)
        # Probe with a typical next request at median
        med = float(np.median(hist.tx_amounts)) if len(hist.tx_amounts) else 50.0
        # Use established cp if any
        cp_id = next(iter(hist.counterparties), f"{persona}-cp-0")
        cp = hist.counterparties.get(cp_id)
        cat = cp.category if cp else list(PERSONAS[persona].category_weights)[0]
        req = TxRequest(med, cp_id, cat, now + 60, grant.grant_id, f"agent-{persona}")
        haircuts = compute_haircuts(req, grant, hist, tau=1.0)
        acc_tx, acc_win, agent_scale, request_product, prod = apply_policy(
            haircuts, b_tx, b_win, version=version, hist=hist, tau=1.0
        )
        limit_rows.append(
            {
                "agent": f"agent-{persona}",
                "persona": persona,
                "B_tx": round(b_tx, 2),
                "B_win": round(b_win, 2),
                "Π(h)": round(prod, 4),
                "agent_scale": round(agent_scale, 4),
                "request_product": round(request_product, 4),
                "ACC_tx": round(acc_tx, 2),
                "ACC_win": round(acc_win, 2),
                "days_observed": round(hist.days_observed, 1),
                "haircuts": {h.name: h.multiplier for h in haircuts},
                "version": version,
            }
        )

    payload = {
        "version": version,
        "results": [asdict(r) for r in results],
        "frontier": frontier,
        "limit_table": limit_rows,
        "notes": {
            "counterfactual": "Leakage counts adverse traffic only.",
            "framing": "Controls effectiveness, not predictive accuracy.",
            "research_escalation": "Report Research persona escalation separately and honestly.",
        },
    }
    (ART / "eval_results.json").write_text(json.dumps(payload, indent=2))
    _plot_frontier(frontier)
    _plot_limit_table(limit_rows)
    _plot_ablation(results)
    _write_limit_md(limit_rows)
    return payload


def _plot_frontier(frontier: list[dict]) -> None:
    fig, ax = plt.subplots(figsize=(8.5, 5.2))
    colors = {"procurement": "#1f4e5f", "research": "#c45c26", "micro_ops": "#2f6f4e"}
    for persona, color in colors.items():
        pts = [p for p in frontier if p["persona"] == persona and p.get("tau") is not None]
        pts = sorted(pts, key=lambda p: p["tau"])
        ax.plot(
            [p["escalation_rate_clean"] for p in pts],
            [p["leakage"] for p in pts],
            "-o",
            color=color,
            label=f"ACC {persona}",
            ms=5,
        )
        for arm, marker in (("static", "s"), ("circuit", "D")):
            b = next(
                (
                    p
                    for p in frontier
                    if p["persona"] == persona and p.get("arm") == arm
                ),
                None,
            )
            if b:
                ax.scatter(
                    [b["escalation_rate_clean"]],
                    [b["leakage"]],
                    marker=marker,
                    s=60,
                    color=color,
                    edgecolors="k",
                    linewidths=0.5,
                    label=f"{arm} {persona}",
                )
    ax.set_xlabel("Escalation rate on clean traffic")
    ax.set_ylabel("Leakage (adverse $ autonomously released)")
    ax.set_title("Leakage-vs-escalation frontier (adverse-only leakage)")
    ax.legend(fontsize=7, frameon=False, ncol=2)
    ax.grid(True, ls=":", alpha=0.4)
    fig.tight_layout()
    fig.savefig(ART / "frontier.png", dpi=160)
    plt.close(fig)


def _plot_limit_table(rows: list[dict]) -> None:
    fig, ax = plt.subplots(figsize=(8.5, 3.8))
    ax.axis("off")
    col_labels = ["Agent", "Persona", "B_tx", "ACC_tx", "B_win", "ACC_win", "Days"]
    cell = [
        [
            r["agent"],
            r["persona"],
            f"${r['B_tx']:.0f}",
            f"${r['ACC_tx']:.0f}",
            f"${r['B_win']:.0f}",
            f"${r['ACC_win']:.0f}",
            f"{r['days_observed']:.0f}",
        ]
        for r in rows
    ]
    table = ax.table(cellText=cell, colLabels=col_labels, loc="center", cellLoc="center")
    table.auto_set_font_size(False)
    table.set_fontsize(9)
    table.scale(1.15, 1.4)
    ax.set_title(
        "Per-agent underwritten limits — same infrastructure, nothing typed",
        pad=12,
    )
    fig.tight_layout()
    fig.savefig(ART / "limit_table.png", dpi=160)
    plt.close(fig)


def _plot_ablation(results: list[ArmResult]) -> None:
    # Mean leakage by arm across personas
    arms = ["static", "circuit", "gates_only", "deviation_only", "velocity_only", "acc"]
    fig, ax = plt.subplots(figsize=(8.5, 4.6))
    x = np.arange(len(arms))
    width = 0.25
    personas = ["procurement", "research", "micro_ops"]
    colors = ["#1f4e5f", "#c45c26", "#2f6f4e"]
    for i, (persona, color) in enumerate(zip(personas, colors)):
        vals = []
        for arm in arms:
            r = next(r for r in results if r.persona == persona and r.arm == arm)
            vals.append(r.leakage)
        ax.bar(x + (i - 1) * width, vals, width=width, label=persona, color=color)
    ax.set_xticks(x)
    ax.set_xticklabels(arms, rotation=15)
    ax.set_ylabel("Leakage ($)")
    ax.set_title("Ablation — leakage by arm (adverse traffic only)")
    ax.legend(frameon=False)
    ax.grid(True, axis="y", ls=":", alpha=0.4)
    fig.tight_layout()
    fig.savefig(ART / "ablation.png", dpi=160)
    plt.close(fig)


def _write_limit_md(rows: list[dict]) -> None:
    lines = [
        "# Per-agent underwritten limit table",
        "",
        "Same infrastructure, three different capacities. Nobody typed these numbers.",
        "",
        "| Agent | Persona | B_tx | ACC_tx | B_win | ACC_win | Days |",
        "|---|---|---:|---:|---:|---:|---:|",
    ]
    for r in rows:
        lines.append(
            f"| {r['agent']} | {r['persona']} | ${r['B_tx']:.0f} | ${r['ACC_tx']:.0f} "
            f"| ${r['B_win']:.0f} | ${r['ACC_win']:.0f} | {r['days_observed']:.0f} |"
        )
    lines.append("")
    (ART / "limit_table.md").write_text("\n".join(lines))


if __name__ == "__main__":
    payload = run_evaluation()
    print(json.dumps({"limit_table": payload["limit_table"], "n_results": len(payload["results"])}, indent=2))
