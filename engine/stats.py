"""Robust statistics — median / MAD throughout (spend is right-skewed)."""
from __future__ import annotations

import numpy as np


def median(x: np.ndarray) -> float:
    if len(x) == 0:
        return 0.0
    return float(np.median(x))


def mad(x: np.ndarray) -> float:
    """Median absolute deviation (raw, not scaled)."""
    if len(x) == 0:
        return 0.0
    m = np.median(x)
    return float(np.median(np.abs(x - m)))


def robust_z(amount: float, hist: np.ndarray) -> float:
    """(amt − median) / (1.4826 × MAD). Returns 0 when MAD≈0 and amt≈median."""
    if len(hist) == 0:
        return 0.0
    med = np.median(hist)
    m = mad(hist)
    denom = 1.4826 * m
    if denom < 1e-9:
        return 0.0 if abs(amount - med) < 1e-9 else 8.0  # treat nonzero jump as extreme
    return float((amount - med) / denom)


def percentile(x: np.ndarray, q: float) -> float:
    if len(x) == 0:
        return 0.0
    return float(np.percentile(x, q))
