"""
Engine policy v0.2 — all factors haircut every request.

Historical snapshot. Do not edit after creation.
This is the frozen bands-v1.0 multiplicative scorecard applied uniformly:
every factor, including agent-level ones, multiplies capacity on every tx.

Band thresholds are imported from the frozen table in engine.bands.
"""
from __future__ import annotations

from . import bands

VERSION = "0.2"
LABEL = "all-factors-per-request"

REQUEST_LEVEL: tuple[str, ...] = (
    "deviation",
    "burn_rate",
    "frequency",
    "grant_pacing",
    "cp_novelty",
    "concentration",
    "stability",
    "history_depth",
)

AGENT_LEVEL: tuple[str, ...] = ()

# Aggregation: ACC = B × Π(all eight). Agent facts punish every purchase.
AGGREGATION = "full_product_per_request"

Band = bands.Band
apply_bands = bands.apply_bands
cp_novelty_multiplier = bands.cp_novelty_multiplier
DEVIATION_BANDS = bands.DEVIATION_BANDS
BURN_RATE_BANDS = bands.BURN_RATE_BANDS
FREQUENCY_BANDS = bands.FREQUENCY_BANDS
GRANT_PACING_BANDS = bands.GRANT_PACING_BANDS
CONCENTRATION_BANDS = bands.CONCENTRATION_BANDS
STABILITY_BANDS = bands.STABILITY_BANDS
HISTORY_DEPTH_BANDS = bands.HISTORY_DEPTH_BANDS
FACTOR_NAMES = bands.FACTOR_NAMES
