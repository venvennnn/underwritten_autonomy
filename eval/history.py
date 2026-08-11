"""Incremental agent history — O(1) updates instead of O(n) rebuilds."""
from __future__ import annotations

from collections import defaultdict, deque
from dataclasses import dataclass, field

import numpy as np

from engine.risk_engine import AgentHistory, Counterparty
from sim.generator import SimEvent


@dataclass
class IncrementalHistory:
    window_days: float = 30.0
    t0: float | None = None
    # trailing 30d amounts with timestamps
    amt_q: deque = field(default_factory=deque)  # (ts, amount)
    day_spend: dict[int, float] = field(default_factory=lambda: defaultdict(float))
    hour_count: dict[int, int] = field(default_factory=lambda: defaultdict(int))
    cps: dict[str, Counterparty] = field(default_factory=dict)
    # executed amounts for spend_24h
    exec_q: deque = field(default_factory=deque)  # (ts, amount)
    spend_30d: float = 0.0

    def observe(self, e: SimEvent, executed: bool) -> None:
        if self.t0 is None:
            self.t0 = e.ts
        self.amt_q.append((e.ts, e.amount))
        self.spend_30d += e.amount
        day = int(e.ts // 86400.0)
        hour = int(e.ts // 3600.0)
        self.day_spend[day] += e.amount
        self.hour_count[hour] += 1
        cp = self.cps.get(e.cp_id)
        if cp is None:
            cp = Counterparty(cp_id=e.cp_id, category=e.category)
            self.cps[e.cp_id] = cp
        cp.tx_count += 1
        cp.cum_spend += e.amount
        if executed:
            self.exec_q.append((e.ts, e.amount))
        self._evict(e.ts)

    def _evict(self, now: float) -> None:
        cutoff = now - self.window_days * 86400.0
        while self.amt_q and self.amt_q[0][0] < cutoff:
            ts, amt = self.amt_q.popleft()
            self.spend_30d -= amt
            day = int(ts // 86400.0)
            hour = int(ts // 3600.0)
            self.day_spend[day] -= amt
            if self.day_spend[day] <= 1e-9:
                self.day_spend.pop(day, None)
            self.hour_count[hour] -= 1
            if self.hour_count[hour] <= 0:
                self.hour_count.pop(hour, None)
        while self.exec_q and self.exec_q[0][0] < now - 86400.0:
            self.exec_q.popleft()
        # Note: counterparties are not evicted (prior tx count is lifetime in window
        # approximation — acceptable for Stage-1 harness).

    def snapshot(self, now: float) -> AgentHistory:
        self._evict(now)
        amts = np.array([a for _, a in self.amt_q], dtype=float)
        daily = np.array(list(self.day_spend.values()), dtype=float) if self.day_spend else np.array([], dtype=float)
        hourly = np.array(list(self.hour_count.values()), dtype=float) if self.hour_count else np.array([], dtype=float)
        spend_24h = float(sum(a for _, a in self.exec_q))
        count_1h = sum(1 for ts, _ in self.amt_q if ts >= now - 3600.0)
        days_obs = 0.0 if self.t0 is None else max((now - self.t0) / 86400.0, 0.0)
        # shallow copy counterparties for isolation
        cps = {
            k: Counterparty(v.cp_id, v.category, v.tx_count, v.cum_spend)
            for k, v in self.cps.items()
        }
        return AgentHistory(
            tx_amounts=amts,
            daily_spend=daily,
            hourly_counts=hourly,
            spend_24h=spend_24h,
            count_1h=int(count_1h),
            days_observed=float(days_obs),
            counterparties=cps,
            spend_30d_total=float(max(self.spend_30d, 0.0)),
        )
