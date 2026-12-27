"""Tauc: the optical band gap from an absorption spectrum."""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np

HC_EV_NM = 1239.841984
ABSORBANCE, TRANSMITTANCE, REFLECTANCE, ALPHA = "absorbance", "transmittance", "reflectance", "alpha"
#: The power of (alpha h nu) that is straight above the gap.
EXPONENTS = {"direct": 2.0, "indirect": 0.5, "direct forbidden": 2.0 / 3.0, "indirect forbidden": 1.0 / 3.0}


@dataclass(frozen=True)
class Tauc:
    gap: float
    gap_error: float
    slope: float
    intercept: float
    r_squared: float
    energy_range: tuple[float, float]
    energy: np.ndarray
    value: np.ndarray


def absorption(y: np.ndarray, kind: str) -> np.ndarray:
    """What is proportional to the absorption coefficient; T and R in percent."""
    y = np.asarray(y, dtype=float)
    if kind == TRANSMITTANCE:
        return -np.log(np.clip(y / 100.0, 1e-6, None))
    if kind == REFLECTANCE:  # Kubelka-Munk
        r = np.clip(y / 100.0, 1e-6, 1.0)
        return (1.0 - r) ** 2 / (2.0 * r)
    if kind == ABSORBANCE:
        return y * np.log(10.0)
    return y


def analyse(x: np.ndarray, y: np.ndarray, *, x_is_wavelength: bool = True, kind: str = ABSORBANCE,
            transition: str = "direct", energy_range: tuple[float, float] | None = None) -> Tauc:
    """Fit the straight part of (alpha E)^n and read where it meets the axis.

    Without *energy_range* the straight part is the stretch around the steepest rise where the slope stays above
    80 % of it.
    """
    x = np.asarray(x, dtype=float)
    energy = HC_EV_NM / x if x_is_wavelength else x.copy()
    value = np.power(np.clip(absorption(y, kind) * energy, 0.0, None), EXPONENTS[transition])
    keep = np.isfinite(energy) & np.isfinite(value)
    energy, value = energy[keep], value[keep]
    order = np.argsort(energy)
    energy, value = energy[order], value[order]
    energy, first = np.unique(energy, return_index=True)
    value = value[first]
    if energy.size < 8:
        raise ValueError("A band gap needs at least eight points.")
    if energy_range is None:
        window = max(3, energy.size // 50) | 1
        padded = np.pad(value, window // 2, mode="edge")
        smooth = np.convolve(padded, np.ones(window) / window, mode="valid")
        slope = np.gradient(smooth, energy)
        # Not the two ends, where the smoothing has nothing on one side.
        steepest = window + int(np.argmax(slope[window:-window])) if energy.size > 3 * window else int(np.argmax(slope))
        if slope[steepest] <= 0:
            raise ValueError("The absorption never rises: there is no edge to fit.")
        low = high = steepest
        while low > 0 and slope[low - 1] >= 0.8 * slope[steepest]:
            low -= 1
        while high < energy.size - 1 and slope[high + 1] >= 0.8 * slope[steepest]:
            high += 1
        low, high = max(0, min(low, steepest - 2)), min(energy.size - 1, max(high, steepest + 2))
        chosen = np.arange(low, high + 1)
    else:
        a, b = sorted(energy_range)
        chosen = np.flatnonzero((energy >= a) & (energy <= b))
    if chosen.size < 3:
        raise ValueError("Fewer than three points in the fitted range.")
    (m, q), covariance = np.polyfit(energy[chosen], value[chosen], 1, cov=True)
    if m <= 0:
        raise ValueError("The chosen range does not rise: choose another.")
    gap = -q / m
    gradient = np.array([q / m ** 2, -1.0 / m])
    residual = value[chosen] - (m * energy[chosen] + q)
    total = float(np.sum((value[chosen] - value[chosen].mean()) ** 2))
    return Tauc(float(gap), float(np.sqrt(max(gradient @ covariance @ gradient, 0.0))), float(m), float(q),
                1.0 - float(residual @ residual) / total, (float(energy[chosen[0]]), float(energy[chosen[-1]])),
                energy, value)
