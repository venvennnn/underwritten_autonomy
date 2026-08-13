"""
Engine policy v0.3 — agent-level scales base once; request-level haircuts per tx.

Stability, concentration, and history describe the agent in general.
They set starting room (scale B once), not a per-purchase penalty.

Deviation, burn, frequency, grant pacing, and novelty describe this request
and continue to haircut per request.

Band thresholds are unchanged from the frozen table in engine.bands.
"""
from __future__ import annotations

from . import bands

VERSION = "0.3"
LABEL = "agent-scales-base-request-haircuts"

AGENT_LEVEL: tuple[str, ...] = (
    "concentration",
    "stability",
    "history_depth",
)

REQUEST_LEVEL: tuple[str, ...] = (
    "deviation",
    "burn_rate",
    "frequency",
    "grant_pacing",
    "cp_novelty",
)

# Aggregation: ACC = (B × Π(agent_level)) × Π(request_level)
AGGREGATION = "agent_scales_base_then_request_product"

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
