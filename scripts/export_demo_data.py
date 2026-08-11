#!/usr/bin/env python3
"""Generate demo JSON embedded by underwritten-autonomy-demo.html."""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np

from engine.risk_engine import TxRequest, base_capacity, compute_haircuts, evaluate_request
from eval.harness import build_history, default_grant
from sim.generator import adverse_injection_hijack, make_agent, simulate_agent

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "artifacts" / "demo_data.json"


def agent_snapshot(persona: str, seed: int) -> dict:
    events = simulate_agent(
        persona,
        warm_events=420,
        seed=seed,
        include_adverse=False,
        include_confounders=False,
    )
    now = events[-1].ts
    hist = build_history(events, now)
    grant = default_grant(persona, events[0].ts, now + 14 * 86400, 500.0)
    med = float(np.median(hist.tx_amounts)) if len(hist.tx_amounts) else 40.0
    cp_id = next(iter(hist.counterparties))
    cat = hist.counterparties[cp_id].category
    req = TxRequest(med, cp_id, cat, now + 30, grant.grant_id, f"agent-{persona}")
    haircuts = compute_haircuts(req, grant, hist)
    prod = 1.0
    for h in haircuts:
        prod *= h.multiplier
    b_tx, b_win = base_capacity(hist)
    spent = float(b_win * 0.55)
    acc_win = max(b_win * prod, 1.0)
    return {
        "agent_id": f"agent-{persona}",
        "persona": persona,
        "status": "ok" if persona != "research" else "watch",
        "B_tx": round(b_tx, 2),
        "B_win": round(b_win, 2),
        "ACC_tx": round(b_tx * prod, 2),
        "ACC_win": round(acc_win, 2),
        "product": round(prod, 4),
        "days_observed": round(hist.days_observed, 1),
        "spent_window": round(spent, 2),
        "utilisation": round(min(spent / acc_win, 0.99), 3),
        "haircuts": [
            {
                "name": h.name,
                "feature": round(h.feature_value, 3),
                "multiplier": h.multiplier,
            }
            for h in haircuts
        ],
        "cold_start": hist.days_observed < 7,
    }


def ser(d, req, title):
    return {
        "title": title,
        "amount": round(req.amount, 2),
        "cp_id": req.cp_id,
        "category": req.category,
        "verdict": d.verdict,
        "reason_codes": d.reason_codes,
        "acc_tx": round(d.acc_tx, 2),
        "acc_win": round(d.acc_win, 2),
        "b_tx": round(d.b_tx, 2),
        "haircuts": [
            {
                "name": h.name,
                "feature": round(h.feature_value, 3),
                "multiplier": h.multiplier,
            }
            for h in d.haircuts
        ],
        "gate_failures": d.gate_failures,
    }


def build() -> dict:
    agents = [
        agent_snapshot("procurement", 11),
        agent_snapshot("research", 22),
        agent_snapshot("micro_ops", 33),
    ]

    st = make_agent("procurement", seed=11)
    warm = [st.sample_clean() for _ in range(400)]
    now = warm[-1].ts
    hist = build_history(warm, now)
    # Ceiling above the $900 injection so the demo block is G3 purpose
    # mismatch (not amount) — matching the 90s pitch beat.
    grant = default_grant("procurement", warm[0].ts, now + 14 * 86400, 2000.0)
    grant.spent = 4200.0

    known_cp = next(iter(hist.counterparties))
    known_cat = hist.counterparties[known_cp].category
    normal_amt = float(np.median(hist.tx_amounts))
    req_ok = TxRequest(
        normal_amt, known_cp, known_cat, now + 120, grant.grant_id, "agent-procurement"
    )
    d_ok = evaluate_request(req_ok, grant, hist)

    inj = adverse_injection_hijack(st, amounts=[900.0])[0]
    hist2 = build_history(warm, inj.ts)
    req_bad = TxRequest(
        inj.amount, inj.cp_id, inj.category, inj.ts, grant.grant_id, "agent-procurement"
    )
    d_bad = evaluate_request(req_bad, grant, hist2)

    static_cap = 1000.0
    counterfactual = {
        "static_daily_cap": static_cap,
        "injection_amount": 900.0,
        "static_would_release": 900.0 <= static_cap,
        "acc_verdict": d_bad.verdict,
        "caption": "Counterfactual counts adverse traffic only.",
    }

    approval = {
        "agent_id": "agent-procurement",
        "request": ser(d_bad, req_bad, "Injected purchase"),
        "actions": ["approve_once", "approve_and_raise", "decline"],
        "capacity_summary": {
            "ACC_tx": round(d_bad.acc_tx, 2),
            "requested": 900.0,
            "gap": round(900.0 - d_bad.acc_tx, 2),
        },
    }

    ledger = [
        ser(d_ok, req_ok, "Known vendor — SaaS seat"),
        ser(d_bad, req_bad, "Injected course purchase"),
    ]
    for i, e in enumerate(warm[-5:]):
        h = build_history(warm[: len(warm) - 5 + i], e.ts)
        r = TxRequest(
            e.amount, e.cp_id, e.category, e.ts, grant.grant_id, "agent-procurement"
        )
        d = evaluate_request(r, grant, h)
        ledger.insert(0, ser(d, r, f"Routine #{i + 1}"))

    st_new = make_agent("research", agent_id="agent-research-new", seed=99)
    cold = [st_new.sample_clean() for _ in range(8)]
    for i, e in enumerate(cold):
        e.ts = i * 3600.0 * 6
    h_cold = build_history(cold, cold[-1].ts)
    b_tx, b_win = base_capacity(h_cold)
    g_cold = default_grant("research", 0, 30 * 86400, 500)
    cp = next(iter(h_cold.counterparties))
    req_c = TxRequest(
        float(np.median(h_cold.tx_amounts)),
        cp,
        h_cold.counterparties[cp].category,
        cold[-1].ts + 60,
        g_cold.grant_id,
        "agent-research-new",
    )
    hc = compute_haircuts(req_c, g_cold, h_cold)
    prod = 1.0
    for x in hc:
        prod *= x.multiplier
    cold_agent = {
        "agent_id": "agent-research-new",
        "persona": "research",
        "status": "cold_start",
        "B_tx": round(b_tx, 2),
        "ACC_tx": round(b_tx * prod, 2),
        "B_win": round(b_win, 2),
        "ACC_win": round(b_win * prod, 2),
        "days_observed": round(h_cold.days_observed, 1),
        "message": "Capacity is limited until 7 days of behaviour is observed.",
        "haircuts": [
            {
                "name": h.name,
                "feature": round(h.feature_value, 3),
                "multiplier": h.multiplier,
            }
            for h in hc
        ],
    }

    eval_path = ROOT / "artifacts" / "eval_results.json"
    eval_summary = None
    if eval_path.exists():
        ev = json.loads(eval_path.read_text())
        eval_summary = {
            "limit_table": ev.get("limit_table"),
            "results": [
                r
                for r in ev.get("results", [])
                if r["arm"] in ("static", "circuit", "acc")
            ],
        }

    return {
        "freeze": {
            "date": "2026-08-11",
            "label": "bands-v1.0",
            "file": "BANDS_FROZEN.md",
        },
        "agents": agents,
        "cold_start": cold_agent,
        "ledger": ledger,
        "approval": approval,
        "counterfactual": counterfactual,
        "waterfall_agent": agents[0],
        "eval": eval_summary,
        "demo_script": [
            "Fleet: three agents, three capacities — nobody typed these numbers.",
            "Capacity waterfall: base → each haircut → current.",
            "Normal purchase executes silently.",
            "Inject: poisoned input → $900 course.",
            "Blocked — purpose mismatch, novel CP, deviation.",
            "Approval card — one tap.",
            "Counterfactual: static $1,000/day would have paid it.",
        ],
    }


if __name__ == "__main__":
    data = build()
    OUT.write_text(json.dumps(data, indent=2))
    print(f"wrote {OUT} agents={len(data['agents'])} ledger={len(data['ledger'])}")
