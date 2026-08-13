"""
Engine policy v0.1 — request-level haircuts only.

Historical snapshot. Do not edit after creation.
Agent-level factors (stability, concentration, history_depth) are not applied.
Band thresholds are imported from the frozen table in engine.bands.
"""
from __future__ import annotations

from . import bands

VERSION = "0.1"
LABEL = "request-level-only"

# Factors that multiply capacity on each request.
REQUEST_LEVEL: tuple[str, ...] = (
    "deviation",
    "burn_rate",
    "frequency",
    "grant_pacing",
    "cp_novelty",
)

# Not applied in v0.1 (held at 1.0).
AGENT_LEVEL: tuple[str, ...] = ()

# Aggregation: ACC = B × Π(request_level). Agent factors ignored.
AGGREGATION = "request_product_only"

# Re-export frozen band helpers so callers can import from this module.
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
