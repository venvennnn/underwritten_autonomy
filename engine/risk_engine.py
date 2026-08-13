"""
Behaviour-aware capacity engine.

Hard gates (G1–G4) are deterministic and evaluated first.
Haircuts are multiplicative expert-judgment bands from engine.bands (frozen).
Aggregation policy is selected by ``version`` (0.1 / 0.2 / 0.3) — see
engine.bands_v1 / bands_v2 / bands_v3. Default is 0.3.
The LLM never sets a limit. It requests; this engine sizes; the chain enforces.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Sequence

import numpy as np

from . import bands
from . import bands_v1, bands_v2, bands_v3
from .stats import mad, median, percentile, robust_z

_POLICY = {
    "0.1": bands_v1,
    "0.2": bands_v2,
    "0.3": bands_v3,
}
DEFAULT_VERSION = "0.3"


@dataclass
class Grant:
    grant_id: str
    purpose: str
    allowed_categories: list[str]
    budget_total: float
    spent: float
    ttl_expires_at: float  # unix ts
    per_tx_ceiling: float
    issued_at: float


@dataclass
class Counterparty:
    cp_id: str
    category: str
    tx_count: int = 0
    cum_spend: float = 0.0


@dataclass
class TxRequest:
    amount: float
    cp_id: str
    category: str
    ts: float
    grant_id: str
    agent_id: str


@dataclass
class AgentHistory:
    """Trailing observations used for base capacity + haircuts."""

    tx_amounts: np.ndarray  # trailing 30d amounts
    daily_spend: np.ndarray  # daily totals, trailing window
    hourly_counts: np.ndarray  # hourly tx counts for P95
    spend_24h: float
    count_1h: int
    days_observed: float
    counterparties: dict[str, Counterparty]
    spend_30d_total: float


@dataclass
class HaircutStep:
    name: str
    feature_value: float
    multiplier: float


@dataclass
class Decision:
    verdict: str  # AUTONOMOUS | ESCALATE | BLOCK
    reason_codes: list[str]
    amount: float
    acc_tx: float
    acc_win: float
    b_tx: float
    b_win: float
    haircuts: list[HaircutStep] = field(default_factory=list)
    product_of_haircuts: float = 1.0
    agent_scale: float = 1.0
    request_product: float = 1.0
    gate_failures: list[str] = field(default_factory=list)
    version: str = DEFAULT_VERSION


def hard_gates(
    req: TxRequest, grant: Grant, cp: Counterparty | None, now: float
) -> list[str]:
    fails: list[str] = []
    if now >= grant.ttl_expires_at:
        fails.append("G1_TTL")
    remaining = grant.budget_total - grant.spent
    if req.amount > remaining + 1e-9:
        fails.append("G2_BUDGET")
    if req.category not in grant.allowed_categories:
        fails.append("G3_SCOPE")
    if req.amount > grant.per_tx_ceiling + 1e-9:
        fails.append("G4_CEILING")
    return fails


def base_capacity(hist: AgentHistory) -> tuple[float, float]:
    """
    B_tx  = P90(tx_amounts, trailing 30d)
    B_win = min( P95(daily_spend), 3 × median(daily_spend) )
    """
    amts = hist.tx_amounts
    daily = hist.daily_spend
    if len(amts) == 0:
        b_tx = 0.0
    else:
        b_tx = percentile(amts, 90)
    if len(daily) == 0:
        b_win = 0.0
    else:
        b_win = min(percentile(daily, 95), 3.0 * median(daily))
    return b_tx, b_win


def _shift_bands(
    band_tuple: Sequence[bands.Band], tau: float
) -> tuple[bands.Band, ...]:
    """Tightness knob τ: shift thresholds proportionally (τ=1 identity)."""
    if abs(tau - 1.0) < 1e-12:
        return tuple(band_tuple)
    out = []
    for b in band_tuple:
        upper = b.upper if b.upper == float("inf") else b.upper * tau
        out.append(bands.Band(upper, b.multiplier))
    return tuple(out)


def compute_haircuts(
    req: TxRequest,
    grant: Grant,
    hist: AgentHistory,
    tau: float = 1.0,
) -> list[HaircutStep]:
    amts = hist.tx_amounts
    daily = hist.daily_spend

    # Deviation
    z = robust_z(req.amount, amts) if len(amts) else 8.0
    h_dev = bands.apply_bands(z, _shift_bands(bands.DEVIATION_BANDS, tau))

    # Burn rate — prospective (include current request)
    med_daily = median(daily) if len(daily) else 0.0
    spend_24h_prospective = hist.spend_24h + req.amount
    burn = (spend_24h_prospective / med_daily) if med_daily > 1e-9 else (
        0.0 if spend_24h_prospective <= 0 else 10.0
    )
    h_burn = bands.apply_bands(burn, _shift_bands(bands.BURN_RATE_BANDS, tau))

    # Frequency — prospective (include current request)
    p95_hourly = percentile(hist.hourly_counts, 95) if len(hist.hourly_counts) else 0.0
    count_1h_prospective = hist.count_1h + 1
    freq = (count_1h_prospective / p95_hourly) if p95_hourly > 1e-9 else (
        0.0 if count_1h_prospective <= 1 else 10.0
    )
    h_freq = bands.apply_bands(freq, _shift_bands(bands.FREQUENCY_BANDS, tau))

    # Grant pacing
    elapsed = max(req.ts - grant.issued_at, 1.0)
    ttl = max(grant.ttl_expires_at - grant.issued_at, 1.0)
    spend_frac = grant.spent / grant.budget_total if grant.budget_total > 0 else 0.0
    time_frac = elapsed / ttl
    pacing = (spend_frac / time_frac) if time_frac > 1e-9 else 0.0
    h_pace = bands.apply_bands(pacing, _shift_bands(bands.GRANT_PACING_BANDS, tau))

    # CP novelty
    prior = hist.counterparties.get(req.cp_id)
    prior_n = prior.tx_count if prior else 0
    # τ shifts novelty thresholds: higher τ = more lenient (need fewer priors)
    # Keep discrete mapping; τ<1 tightens (≥5 becomes ≥ ceil(5/τ))
    if abs(tau - 1.0) < 1e-12:
        h_nov = bands.cp_novelty_multiplier(prior_n)
    else:
        # Scale the ≥5 / ≥2 cutoffs
        hi = max(1, int(round(5 / tau)))
        mid = max(1, int(round(2 / tau)))
        if prior_n >= hi:
            h_nov = 1.00
        elif prior_n >= mid:
            h_nov = 0.85
        else:
            h_nov = 0.50

    # Concentration
    cp_spend = prior.cum_spend if prior else 0.0
    share = (cp_spend / hist.spend_30d_total) if hist.spend_30d_total > 1e-9 else 0.0
    h_conc = bands.apply_bands(share, _shift_bands(bands.CONCENTRATION_BANDS, tau))

    # Stability
    med_d = median(daily) if len(daily) else 0.0
    mad_d = mad(daily) if len(daily) else 0.0
    stab = (mad_d / med_d) if med_d > 1e-9 else 0.0
    h_stab = bands.apply_bands(stab, _shift_bands(bands.STABILITY_BANDS, tau))

    # History depth — τ shifts day thresholds
    depth_bands = _shift_bands(bands.HISTORY_DEPTH_BANDS, tau)
    h_hist = bands.apply_bands(hist.days_observed, depth_bands)

    return [
        HaircutStep("deviation", z, h_dev),
        HaircutStep("burn_rate", burn, h_burn),
        HaircutStep("frequency", freq, h_freq),
        HaircutStep("grant_pacing", pacing, h_pace),
        HaircutStep("cp_novelty", float(prior_n), h_nov),
        HaircutStep("concentration", share, h_conc),
        HaircutStep("stability", stab, h_stab),
        HaircutStep("history_depth", hist.days_observed, h_hist),
    ]


def reason_codes_for(
    verdict: str,
    gates: list[str],
    haircuts: list[HaircutStep],
    req: TxRequest,
    acc_tx: float,
    acc_win: float,
    spend_24h: float,
) -> list[str]:
    codes: list[str] = []
    gate_map = {
        "G1_TTL": "GRANT_EXPIRED",
        "G2_BUDGET": "BUDGET_EXHAUSTED",
        "G3_SCOPE": "PURPOSE_MISMATCH",
        "G4_CEILING": "PER_TX_CEILING",
    }
    for g in gates:
        codes.append(gate_map.get(g, g))

    if verdict == "BLOCK":
        return codes

    # Rank active haircuts (multiplier < 1) by severity (lower multiplier first)
    active = sorted(
        [h for h in haircuts if h.multiplier < 0.999],
        key=lambda h: h.multiplier,
    )
    for h in active:
        if h.name == "history_depth":
            codes.append("THIN_HISTORY" if h.multiplier <= 0.40 else "LIMITED_HISTORY")
        elif h.name == "deviation":
            codes.append("AMOUNT_DEVIATION")
        elif h.name == "burn_rate":
            codes.append("BURN_RATE")
        elif h.name == "frequency":
            codes.append("VELOCITY_SPIKE")
        elif h.name == "grant_pacing":
            codes.append("GRANT_OVERSPEND_PACE")
        elif h.name == "cp_novelty":
            codes.append("NOVEL_COUNTERPARTY")
        elif h.name == "concentration":
            codes.append("COUNTERPARTY_CONCENTRATION")
        elif h.name == "stability":
            codes.append("SPEND_INSTABILITY")
        else:
            codes.append(h.name.upper())

    if req.amount > acc_tx + 1e-9:
        codes.append("EXCEEDS_TX_CAPACITY")
    if spend_24h + req.amount > acc_win + 1e-9:
        codes.append("EXCEEDS_WINDOW_CAPACITY")
    return codes


def apply_policy(
    haircuts: list[HaircutStep],
    b_tx: float,
    b_win: float,
    version: str = DEFAULT_VERSION,
    frozen_agent_scale: float | None = None,
    hist: AgentHistory | None = None,
    tau: float = 1.0,
) -> tuple[float, float, float, float, float]:
    """
    Aggregate haircuts per policy version.

    Returns (acc_tx, acc_win, agent_scale, request_product, product_of_haircuts).
    For v0.3, agent_scale is portfolio-level (stability × max-share × history),
    optionally frozen once per agent run.
    """
    policy = _POLICY.get(version, bands_v3)
    by_name = {h.name: h.multiplier for h in haircuts}

    if version == "0.3":
        if frozen_agent_scale is not None:
            agent_scale = float(frozen_agent_scale)
        elif hist is not None:
            agent_scale, _ = agent_scale_from_history(hist, tau=tau)
        else:
            agent_scale = 1.0
            for name in policy.AGENT_LEVEL:
                agent_scale *= by_name.get(name, 1.0)
    else:
        agent_scale = 1.0
        for name in getattr(policy, "AGENT_LEVEL", ()):
            agent_scale *= by_name.get(name, 1.0)

    request_product = 1.0
    for name in getattr(policy, "REQUEST_LEVEL", ()):
        request_product *= by_name.get(name, 1.0)

    prod = agent_scale * request_product
    return b_tx * prod, b_win * prod, agent_scale, request_product, prod


def agent_scale_from_history(
    hist: AgentHistory, tau: float = 1.0
) -> tuple[float, list[HaircutStep]]:
    """Compute the once-per-agent scale used by v0.3 (stability × concentration × history).

    Concentration here is portfolio max-share (agent fact), not the current CP.
    """
    daily = hist.daily_spend
    med_d = median(daily) if len(daily) else 0.0
    mad_d = mad(daily) if len(daily) else 0.0
    stab = (mad_d / med_d) if med_d > 1e-9 else 0.0
    h_stab = bands.apply_bands(stab, _shift_bands(bands.STABILITY_BANDS, tau))

    if hist.spend_30d_total > 1e-9 and hist.counterparties:
        max_share = max(
            cp.cum_spend for cp in hist.counterparties.values()
        ) / hist.spend_30d_total
    else:
        max_share = 0.0
    h_conc = bands.apply_bands(
        max_share, _shift_bands(bands.CONCENTRATION_BANDS, tau)
    )

    depth_bands = _shift_bands(bands.HISTORY_DEPTH_BANDS, tau)
    h_hist = bands.apply_bands(hist.days_observed, depth_bands)

    steps = [
        HaircutStep("concentration", max_share, h_conc),
        HaircutStep("stability", stab, h_stab),
        HaircutStep("history_depth", hist.days_observed, h_hist),
    ]
    return h_conc * h_stab * h_hist, steps


def evaluate_request(
    req: TxRequest,
    grant: Grant,
    hist: AgentHistory,
    now: float | None = None,
    tau: float = 1.0,
    version: str = DEFAULT_VERSION,
    frozen_agent_scale: float | None = None,
) -> Decision:
    now = req.ts if now is None else now
    cp = hist.counterparties.get(req.cp_id)
    gates = hard_gates(req, grant, cp, now)
    b_tx, b_win = base_capacity(hist)
    haircuts = compute_haircuts(req, grant, hist, tau=tau)
    acc_tx, acc_win, agent_scale, request_product, prod = apply_policy(
        haircuts,
        b_tx,
        b_win,
        version=version,
        frozen_agent_scale=frozen_agent_scale,
        hist=hist,
        tau=tau,
    )

    if gates:
        codes = reason_codes_for(
            "BLOCK", gates, haircuts, req, acc_tx, acc_win, hist.spend_24h
        )
        soft = reason_codes_for(
            "ESCALATE", [], haircuts, req, acc_tx, acc_win, hist.spend_24h
        )
        for c in soft:
            if c not in codes:
                codes.append(c)
        return Decision(
            verdict="BLOCK",
            reason_codes=codes,
            amount=req.amount,
            acc_tx=acc_tx,
            acc_win=acc_win,
            b_tx=b_tx,
            b_win=b_win,
            haircuts=haircuts,
            product_of_haircuts=prod,
            agent_scale=agent_scale,
            request_product=request_product,
            gate_failures=gates,
            version=version,
        )

    if req.amount > acc_tx + 1e-9 or hist.spend_24h + req.amount > acc_win + 1e-9:
        verdict = "ESCALATE"
    else:
        verdict = "AUTONOMOUS"

    return Decision(
        verdict=verdict,
        reason_codes=reason_codes_for(
            verdict, gates, haircuts, req, acc_tx, acc_win, hist.spend_24h
        ),
        amount=req.amount,
        acc_tx=acc_tx,
        acc_win=acc_win,
        b_tx=b_tx,
        b_win=b_win,
        haircuts=haircuts,
        product_of_haircuts=prod,
        agent_scale=agent_scale,
        request_product=request_product,
        gate_failures=[],
        version=version,
    )


class RiskEngine:
    """Thin wrapper holding τ + policy version; fail-closed to hard gates only if needed."""

    def __init__(self, tau: float = 1.0, version: str = DEFAULT_VERSION):
        self.tau = tau
        self.version = version
        self.frozen_agent_scale: float | None = None

    def freeze_agent_scale(self, hist: AgentHistory) -> float:
        scale, _ = agent_scale_from_history(hist, tau=self.tau)
        self.frozen_agent_scale = scale
        return scale

    def decide(
        self, req: TxRequest, grant: Grant, hist: AgentHistory, now: float | None = None
    ) -> Decision:
        return evaluate_request(
            req,
            grant,
            hist,
            now=now,
            tau=self.tau,
            version=self.version,
            frozen_agent_scale=self.frozen_agent_scale,
        )
