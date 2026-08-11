"""
FROZEN HAIRCUT BANDS — expert-judgment scorecard.

Freeze date: 2026-08-11
This module is the machine-readable freeze. BANDS_FROZEN.md is the human record.
Do not edit band thresholds or multipliers after the freeze commit lands.
The generator and evaluation may import these values; they must not redefine them.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Sequence

# Freeze metadata — filled with git SHA by freeze script / commit message.
FREEZE_DATE = "2026-08-11"
FREEZE_LABEL = "bands-v1.0"
# Populated in BANDS_FROZEN.md at commit time; kept here as a sentinel.
FREEZE_COMMIT = "d927759cb47e0c79b6a92183a5413169680018a9"


@dataclass(frozen=True)
class Band:
    """Half-open upper edge; last band may use float('inf')."""

    upper: float
    multiplier: float


def apply_bands(value: float, bands: Sequence[Band]) -> float:
    """Return multiplier for the first band whose upper bound exceeds value."""
    for b in bands:
        if value < b.upper:
            return b.multiplier
    return bands[-1].multiplier


# --- Frozen bands (PRD §8.2) -------------------------------------------------

DEVIATION_BANDS: tuple[Band, ...] = (
    Band(2.0, 1.00),
    Band(4.0, 0.70),
    Band(8.0, 0.40),
    Band(float("inf"), 0.15),
)

BURN_RATE_BANDS: tuple[Band, ...] = (
    Band(1.5, 1.00),
    Band(3.0, 0.60),
    Band(6.0, 0.30),
    Band(float("inf"), 0.10),
)

FREQUENCY_BANDS: tuple[Band, ...] = (
    Band(2.0, 1.00),
    Band(5.0, 0.65),
    Band(float("inf"), 0.25),
)

GRANT_PACING_BANDS: tuple[Band, ...] = (
    Band(1.5, 1.00),
    Band(3.0, 0.75),
    Band(float("inf"), 0.45),
)

# CP novelty uses prior tx count thresholds (not continuous bands).
# ≥5 → 1.00 · 2–4 → 0.85 · 1st (0 prior) → 0.50 · exactly 1 handled as 2–4? 
# PRD: ≥5 → 1.00 · 2–4 → 0.85 · 1st → 0.50
# So prior_tx == 0 → 0.50; prior_tx in 1..4 → need mapping.
# "2–4" means 2,3,4 prior; "1st" means zero prior. What about exactly 1 prior?
# Interpret: ≥5 → 1.00; 2–4 → 0.85; ≤1 → 0.50 (1st or second sighting still novel).
def cp_novelty_multiplier(prior_tx_count: int) -> float:
    if prior_tx_count >= 5:
        return 1.00
    if prior_tx_count >= 2:
        return 0.85
    return 0.50  # 0 or 1 prior


CONCENTRATION_BANDS: tuple[Band, ...] = (
    Band(0.4, 1.00),
    Band(0.7, 0.80),
    Band(float("inf"), 0.60),
)

STABILITY_BANDS: tuple[Band, ...] = (
    Band(0.3, 1.00),
    Band(0.7, 0.85),
    Band(float("inf"), 0.65),
)

# History depth in days observed
HISTORY_DEPTH_BANDS: tuple[Band, ...] = (
    Band(7.0, 0.40),
    Band(30.0, 0.75),
    Band(float("inf"), 1.00),
)


FACTOR_NAMES = (
    "deviation",
    "burn_rate",
    "frequency",
    "grant_pacing",
    "cp_novelty",
    "concentration",
    "stability",
    "history_depth",
)
