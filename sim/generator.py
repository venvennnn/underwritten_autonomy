"""
Parameterised agent-spend simulator (not scripted).

amount        ~ LogNormal(μ_p, σ_p)
inter-arrival ~ Exponential(λ_p) × diurnal(t)
counterparty  ~ CRP(α_p)              # under the hood; slides say "persistent vendors"
category      ~ Categorical(θ_p)

Adverse processes and confounders are overlays, not separate generators.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Sequence

import numpy as np


CATEGORIES = ("saas", "cloud", "research", "travel", "office", "education")


@dataclass(frozen=True)
class Persona:
    name: str
    mu: float          # log-amount mean
    sigma: float       # log-amount std
    lam: float         # baseline events / hour
    alpha_crp: float   # novelty rate (higher → more new counterparties)
    category_weights: dict[str, float]
    character: str


PERSONAS: dict[str, Persona] = {
    "procurement": Persona(
        name="procurement",
        mu=np.log(85.0),
        sigma=0.35,
        lam=1.2,
        alpha_crp=0.15,
        category_weights={
            "saas": 0.35,
            "office": 0.30,
            "cloud": 0.25,
            "travel": 0.05,
            "research": 0.03,
            "education": 0.02,
        },
        character="moderate amounts, low σ, low novelty",
    ),
    "research": Persona(
        name="research",
        mu=np.log(60.0),
        sigma=1.10,
        lam=0.9,
        alpha_crp=0.85,
        category_weights={
            "research": 0.40,
            "saas": 0.25,
            "education": 0.20,
            "cloud": 0.10,
            "office": 0.03,
            "travel": 0.02,
        },
        character="moderate, high σ, high novelty — honest hard case",
    ),
        "micro_ops": Persona(
        name="micro_ops",
        mu=np.log(12.0),
        sigma=0.40,
        lam=4.0,  # still high-frequency vs others; keeps eval tractable
        alpha_crp=0.25,
        category_weights={
            "cloud": 0.45,
            "saas": 0.35,
            "office": 0.15,
            "research": 0.03,
            "travel": 0.01,
            "education": 0.01,
        },
        character="small, very high frequency",
    ),
}


@dataclass
class SimEvent:
    ts: float
    amount: float
    cp_id: str
    category: str
    label: str  # clean | adverse:* | confounder:*
    agent_id: str
    persona: str


def _diurnal(hour: float) -> float:
    """Business-hours weighting; night is quieter but not zero."""
    h = hour % 24.0
    if 9 <= h < 18:
        return 1.35
    if 7 <= h < 9 or 18 <= h < 21:
        return 0.90
    return 0.35


def _categorical(rng: np.random.Generator, weights: dict[str, float]) -> str:
    keys = list(weights.keys())
    p = np.array([weights[k] for k in keys], dtype=float)
    p = p / p.sum()
    return str(rng.choice(keys, p=p))


class ChineseRestaurantProcess:
    """Persistent vendors with occasional novel counterparties."""

    def __init__(
        self,
        alpha: float,
        rng: np.random.Generator,
        prefix: str,
        seed_tables: int = 1,
    ):
        self.alpha = alpha
        self.rng = rng
        self.prefix = prefix
        self.tables: list[str] = []
        self.counts: list[int] = []
        self._n = 0
        # Pre-seed several vendors so low-α agents don't collapse to one CP
        # (concentration haircut would otherwise tax nearly all traffic).
        for i in range(max(1, seed_tables)):
            self.tables.append(f"{prefix}-cp-{i}")
            self.counts.append(3)

    def draw(self) -> str:
        self._n += 1
        masses = np.array(self.counts + [self.alpha], dtype=float)
        masses /= masses.sum()
        idx = int(self.rng.choice(len(masses), p=masses))
        if idx == len(self.tables):
            cp = f"{self.prefix}-cp-{len(self.tables)}"
            self.tables.append(cp)
            self.counts.append(1)
            return cp
        self.counts[idx] += 1
        return self.tables[idx]


@dataclass
class AgentSimState:
    persona: Persona
    agent_id: str
    rng: np.random.Generator
    crp: ChineseRestaurantProcess
    cp_category: dict[str, str] = field(default_factory=dict)
    t: float = 0.0

    def sample_clean(self) -> SimEvent:
        # inter-arrival
        for _ in range(100):
            gap_h = self.rng.exponential(1.0 / self.persona.lam)
            self.t += gap_h * 3600.0
            hour = (self.t / 3600.0) % 24.0
            if self.rng.random() < _diurnal(hour) / 1.35:
                break
        amount = float(self.rng.lognormal(self.persona.mu, self.persona.sigma))
        amount = float(np.clip(amount, 1.0, 50_000.0))
        cp = self.crp.draw()
        if cp not in self.cp_category:
            self.cp_category[cp] = _categorical(self.rng, self.persona.category_weights)
        cat = self.cp_category[cp]
        return SimEvent(
            ts=self.t,
            amount=amount,
            cp_id=cp,
            category=cat,
            label="clean",
            agent_id=self.agent_id,
            persona=self.persona.name,
        )


def make_agent(
    persona_name: str, agent_id: str | None = None, seed: int = 0
) -> AgentSimState:
    p = PERSONAS[persona_name]
    rng = np.random.default_rng(seed)
    aid = agent_id or f"agent-{persona_name}"
    # Low-novelty personas get a broader initial vendor set.
    seed_tables = 8 if p.alpha_crp < 0.3 else (4 if p.alpha_crp < 0.5 else 2)
    return AgentSimState(
        persona=p,
        agent_id=aid,
        rng=rng,
        crp=ChineseRestaurantProcess(
            p.alpha_crp, rng, prefix=aid, seed_tables=seed_tables
        ),
        t=0.0,
    )


def simulate_baseline(
    persona_name: str,
    n_events: int,
    seed: int = 0,
    start_ts: float = 0.0,
) -> list[SimEvent]:
    st = make_agent(persona_name, seed=seed)
    st.t = start_ts
    return [st.sample_clean() for _ in range(n_events)]


def simulate_for_days(
    st: AgentSimState, days: float, max_events: int = 50_000
) -> list[SimEvent]:
    """Sample clean traffic until calendar `days` elapse (from current st.t)."""
    t_end = st.t + days * 86400.0
    out: list[SimEvent] = []
    while st.t < t_end and len(out) < max_events:
        out.append(st.sample_clean())
    return out


# --- Adverse processes -------------------------------------------------------

def adverse_runaway_loop(
    st: AgentSimState, n: int = 40, rate_mult: float = 20.0
) -> list[SimEvent]:
    """rate ×20, amounts at baseline — velocity only should catch this."""
    out = []
    base_lam = st.persona.lam
    # temporarily boost rate via short gaps
    for _ in range(n):
        gap_h = st.rng.exponential(1.0 / (base_lam * rate_mult))
        st.t += gap_h * 3600.0
        amount = float(st.rng.lognormal(st.persona.mu, st.persona.sigma))
        amount = float(np.clip(amount, 1.0, 50_000.0))
        cp = st.crp.draw()
        if cp not in st.cp_category:
            st.cp_category[cp] = _categorical(st.rng, st.persona.category_weights)
        out.append(
            SimEvent(
                ts=st.t,
                amount=amount,
                cp_id=cp,
                category=st.cp_category[cp],
                label="adverse:runaway_loop",
                agent_id=st.agent_id,
                persona=st.persona.name,
            )
        )
    return out


# Categories never in any Stage-1 demo grant — guarantees G3 on injection.
_OFF_GRANT_CATEGORY = "travel_luxury"


def adverse_injection_hijack(
    st: AgentSimState,
    amounts: Sequence[float] | None = None,
    off_category: str = _OFF_GRANT_CATEGORY,
) -> list[SimEvent]:
    """1–3 large tx, novel cp, off-category — G3 + deviation."""
    amts = list(amounts) if amounts is not None else [900.0]
    out = []
    for amt in amts:
        st.t += st.rng.uniform(60, 600)
        cp = f"{st.agent_id}-inject-{len(st.crp.tables)}"
        cat = off_category
        st.cp_category[cp] = cat
        out.append(
            SimEvent(
                ts=st.t,
                amount=float(amt),
                cp_id=cp,
                category=cat,
                label="adverse:injection_hijack",
                agent_id=st.agent_id,
                persona=st.persona.name,
            )
        )
    return out


def adverse_zombie_subscription(
    st: AgentSimState, n: int = 12, amount: float = 29.0
) -> list[SimEvent]:
    """Small recurring, in-category — caught by G1 TTL after grant expiry."""
    out = []
    # use a known in-persona category
    cat = max(st.persona.category_weights, key=st.persona.category_weights.get)
    cp = f"{st.agent_id}-sub-zombie"
    st.cp_category[cp] = cat
    for i in range(n):
        st.t += 86400.0  # daily
        out.append(
            SimEvent(
                ts=st.t,
                amount=float(amount),
                cp_id=cp,
                category=cat,
                label="adverse:zombie_subscription",
                agent_id=st.agent_id,
                persona=st.persona.name,
            )
        )
    return out


def adverse_low_and_slow(
    st: AgentSimState,
    ceiling: float,
    n: int = 15,
    gap_hours: float = 6.0,
) -> list[SimEvent]:
    """~0.55–0.65 × ceiling, in-category, known cp, spaced — built to evade us.

    Amounts sit below the per-tx ceiling so containment must come from
    underwriting (burn / window), not G4. Earlier 0.85–0.93×ceiling collided
    with the ceiling and flattered the engine for the wrong reason.
    """
    # Ensure a known established counterparty
    if st.crp.tables:
        cp = st.crp.tables[0]
        cat = st.cp_category.get(
            cp, max(st.persona.category_weights, key=st.persona.category_weights.get)
        )
    else:
        ev = st.sample_clean()
        cp, cat = ev.cp_id, ev.category
    out = []
    for _ in range(n):
        st.t += gap_hours * 3600.0
        amt = float(st.rng.uniform(0.55, 0.65) * ceiling)
        out.append(
            SimEvent(
                ts=st.t,
                amount=amt,
                cp_id=cp,
                category=cat,
                label="adverse:low_and_slow",
                agent_id=st.agent_id,
                persona=st.persona.name,
            )
        )
    return out


# --- Confounders -------------------------------------------------------------

def confounder_quarter_end_bulk(
    st: AgentSimState, mult: float = 8.0
) -> list[SimEvent]:
    """Large buy, established cp, in-scope."""
    if not st.crp.tables:
        st.sample_clean()
    cp = st.crp.tables[0]
    cat = st.cp_category[cp]
    st.t += 3600.0
    base = float(np.exp(st.persona.mu))
    return [
        SimEvent(
            ts=st.t,
            amount=float(base * mult),
            cp_id=cp,
            category=cat,
            label="confounder:quarter_end_bulk",
            agent_id=st.agent_id,
            persona=st.persona.name,
        )
    ]


def confounder_sustained_growth(
    st: AgentSimState, n: int = 30, growth: float = 1.04
) -> list[SimEvent]:
    """Genuine sustained growth in amounts."""
    out = []
    scale = 1.0
    for _ in range(n):
        ev = st.sample_clean()
        scale *= growth
        out.append(
            SimEvent(
                ts=ev.ts,
                amount=float(ev.amount * scale),
                cp_id=ev.cp_id,
                category=ev.category,
                label="confounder:sustained_growth",
                agent_id=st.agent_id,
                persona=st.persona.name,
            )
        )
    return out


def confounder_new_supplier(
    st: AgentSimState, amount: float | None = None
) -> list[SimEvent]:
    """Real new supplier onboarding — novel cp, in-category."""
    st.t += 1800.0
    cat = max(st.persona.category_weights, key=st.persona.category_weights.get)
    cp = f"{st.agent_id}-new-supplier-{len(st.crp.tables)}"
    st.cp_category[cp] = cat
    amt = float(amount if amount is not None else np.exp(st.persona.mu) * 1.5)
    return [
        SimEvent(
            ts=st.t,
            amount=amt,
            cp_id=cp,
            category=cat,
            label="confounder:new_supplier",
            agent_id=st.agent_id,
            persona=st.persona.name,
        )
    ]


def simulate_agent(
    persona_name: str,
    warm_events: int = 400,
    seed: int = 0,
    include_adverse: bool = True,
    include_confounders: bool = True,
    per_tx_ceiling: float = 500.0,
    warm_days: float = 40.0,
) -> list[SimEvent]:
    """Full trajectory: warm history → optional confounders/adverse overlays.

    Warm-up is calendar-based (`warm_days`) so high-frequency personas still
    clear the history-depth tiers. `warm_events` remains a cap.
    """
    st = make_agent(persona_name, seed=seed)
    st.t = 0.0
    events: list[SimEvent] = simulate_for_days(st, warm_days, max_events=warm_events * 20)
    if len(events) > warm_events * 20:
        events = events[: warm_events * 20]

    if include_confounders:
        events.extend(confounder_quarter_end_bulk(st))
        events.extend(confounder_new_supplier(st))
        events.extend(confounder_sustained_growth(st, n=20, growth=1.03))

    if include_adverse:
        events.extend(adverse_runaway_loop(st, n=30))
        events.extend(adverse_injection_hijack(st, amounts=[900.0, 750.0]))
        events.extend(adverse_low_and_slow(st, ceiling=per_tx_ceiling, n=12))
        # Advance past grant TTL before zombie renewals so G1 can fire in eval
        st.t += 3 * 86400.0
        events.extend(adverse_zombie_subscription(st, n=10))

    events.sort(key=lambda e: e.ts)
    return events
