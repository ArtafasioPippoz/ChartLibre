"""Kissinger's method (DSC peaks at several heating rates) and the BET area of an isotherm."""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np

_R = 8.314462618
_AVOGADRO = 6.02214076e23


@dataclass(frozen=True)
class Kissinger:
    energy: float            # kJ/mol
    energy_error: float
    prefactor: float         # 1/s
    r_squared: float
    x: np.ndarray            # 1000 / Tp
    y: np.ndarray            # ln(beta / Tp²)
    line: np.ndarray


def kissinger(rate: np.ndarray, peak: np.ndarray) -> Kissinger:
    """ln(beta/Tp²) = ln(A R / Ea) - Ea / (R Tp); rate in K/min, peak temperature in K."""
    rate, peak = np.asarray(rate, dtype=float), np.asarray(peak, dtype=float)
    if np.any(rate <= 0) or np.any(peak <= 0):
        raise ValueError("Rates and peak temperatures (kelvin) must be positive.")
    if np.unique(rate).size < 3:
        raise ValueError("Kissinger needs at least three different heating rates.")
    x, y = 1.0 / peak, np.log(rate / 60.0 / peak ** 2)
    (slope, intercept), covariance = np.polyfit(x, y, 1, cov=True)
    if slope >= 0:
        raise ValueError("The peak does not move up with the rate: no activation energy can be read.")
    residual = y - (slope * x + intercept)
    total = float(np.sum((y - y.mean()) ** 2))
    return Kissinger(float(-slope * _R / 1000), float(np.sqrt(covariance[0, 0]) * _R / 1000),
                     float(np.exp(intercept) * -slope), 1.0 - float(residual @ residual) / total,
                     1000.0 * x, y, slope * x + intercept)


@dataclass(frozen=True)
class Bet:
    monolayer: float         # cm³/g STP
    c: float
    area: float              # m²/g
    r_squared: float
    pressure: np.ndarray     # p/p0 used
    transform: np.ndarray    # x / (v (1 - x))
    line: np.ndarray
    rising_to: float = float("nan")   # p/p0 where v (1 - p/p0) stops rising: BET holds below it (Rouquerol)


def bet(pressure: np.ndarray, volume: np.ndarray, *, low: float = 0.05, high: float = 0.30,
        cross_section: float = 0.162) -> Bet:
    """The BET line between *low* and *high* p/p0; volume in cm³/g STP, cross section in nm² (N2)."""
    pressure, volume = np.asarray(pressure, dtype=float), np.asarray(volume, dtype=float)
    adsorbed = (pressure > 0) & (pressure < 1) & (volume > 0)
    rising_to = float(pressure[adsorbed][np.argmax((volume * (1 - pressure))[adsorbed])]) if adsorbed.any() \
        else float("nan")
    chosen = (pressure >= low) & (pressure <= high) & (volume > 0) & (pressure < 1)
    x, v = pressure[chosen], volume[chosen]
    if np.unique(x).size < 3:
        raise ValueError("Fewer than three points between the two relative pressures.")
    y = x / (v * (1 - x))
    slope, intercept = np.polyfit(x, y, 1)
    if slope + intercept <= 0 or intercept <= 0:
        raise ValueError("The BET line gives a negative constant: choose a lower pressure range.")
    monolayer = 1.0 / (slope + intercept)
    residual = y - (slope * x + intercept)
    total = float(np.sum((y - y.mean()) ** 2))
    area = monolayer / 22414.0 * _AVOGADRO * cross_section * 1e-18
    return Bet(float(monolayer), float(slope / intercept + 1), float(area), 1.0 - float(residual @ residual) / total,
               x, y, slope * x + intercept, rising_to)
