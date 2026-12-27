"""Impedance spectroscopy: a few equivalent circuits fitted to Z' and Z'' against frequency."""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from scipy.optimize import least_squares

#: name -> the parameters, in order. A CPE is 1 / (Q (i w)^n); a Warburg is sigma (1 - i) / sqrt(w).
CIRCUITS: dict[str, tuple[str, ...]] = {
    "R-(R||C)": ("Rs", "R1", "C1"),
    "R-(R||CPE)": ("Rs", "R1", "Q1", "n1"),
    "R-(R||CPE)-(R||CPE)": ("Rs", "R1", "Q1", "n1", "R2", "Q2", "n2"),
    "Randles (R-(CPE||(R-W)))": ("Rs", "Rct", "Q", "n", "sigma"),
}


def impedance(circuit: str, frequency: np.ndarray, p: np.ndarray) -> np.ndarray:
    jw = 2j * np.pi * np.asarray(frequency, dtype=float)
    if circuit == "R-(R||C)":
        return p[0] + p[1] / (1 + jw * p[1] * p[2])
    if circuit == "R-(R||CPE)":
        return p[0] + p[1] / (1 + p[1] * p[2] * jw ** p[3])
    if circuit == "R-(R||CPE)-(R||CPE)":
        return p[0] + p[1] / (1 + p[1] * p[2] * jw ** p[3]) + p[4] / (1 + p[4] * p[5] * jw ** p[6])
    branch = p[1] + p[4] * np.sqrt(2.0) / np.sqrt(jw)
    return p[0] + 1.0 / (p[2] * jw ** p[3] + 1.0 / branch)


@dataclass(frozen=True)
class ImpedanceFit:
    circuit: str
    values: np.ndarray
    errors: np.ndarray
    fitted: np.ndarray       # complex, at the measured frequencies
    deviation: float         # rms of |Z_fit - Z| / |Z|
    at_limit: tuple[str, ...] = ()   # parameters the fit pushed to the edge of what is allowed: not determined


def fit(circuit: str, frequency: np.ndarray, z: np.ndarray) -> ImpedanceFit:
    """Least squares on both parts, each point weighted by its modulus; several starting points."""
    frequency, z = np.asarray(frequency, dtype=float), np.asarray(z, dtype=complex)
    names = CIRCUITS[circuit]
    if frequency.size * 2 <= len(names):
        raise ValueError("Too few frequencies for this circuit.")
    if np.any(frequency <= 0) or np.any(z == 0):
        raise ValueError("Frequencies must be positive and no impedance zero.")
    exponent = np.array([name.startswith("n") for name in names])

    def unpack(free: np.ndarray) -> np.ndarray:
        return np.where(exponent, free, 10.0 ** np.where(exponent, 0.0, free))

    def residual(free: np.ndarray) -> np.ndarray:
        gap = (impedance(circuit, frequency, unpack(free)) - z) / np.abs(z)
        return np.concatenate((gap.real, gap.imag))

    low = np.where(exponent, 0.3, -15.0)
    high = np.where(exponent, 1.0, 12.0)
    high_f, low_f = z[np.argmax(frequency)].real, z[np.argmin(frequency)].real
    rs = max(high_f, 1e-3)
    span = max(low_f - high_f, rs * 0.1)
    peak = 2 * np.pi * float(frequency[np.argmax(-z.imag)])
    best = None
    for shift in (0.0, -1.5, 1.5):
        start = []
        for name in names:
            if name.startswith("n"):
                start.append(0.85)
            elif name == "Rs":
                start.append(np.log10(rs))
            elif name.startswith("R"):
                start.append(np.log10(span / (2 if "R2" in names else 1)))
            elif name == "sigma":
                start.append(np.log10(span / 10))
            else:  # a capacitance: 1 / (w R) at the arc's top, the two arcs a decade apart
                split = 1.0 if name.endswith("2") else -1.0 if "R2" in names else 0.0
                start.append(np.log10(1.0 / (peak * span)) + split + shift)
        found = least_squares(residual, np.clip(start, low + 1e-6, high - 1e-6), bounds=(low, high), x_scale="jac")
        if best is None or found.cost < best.cost:
            best = found
    values = unpack(best.x)
    spare = max(1, best.fun.size - len(names))
    covariance = np.linalg.pinv(best.jac.T @ best.jac) * 2 * best.cost / spare
    errors = np.sqrt(np.abs(np.diag(covariance))) * np.where(exponent, 1.0, values * np.log(10.0))
    edge = 1e-3 * (high - low)
    # n = 1 is a true capacitance, not a failure.
    limit = (best.x < low + edge) | ((best.x > high - edge) & ~exponent)
    if "R2" in names:  # two arcs can come out either way round: the faster one first
        tau = [(values[i] * values[i + 1]) ** (1 / values[i + 2]) for i in (1, 4)]
        if tau[0] > tau[1]:
            order = [0, 4, 5, 6, 1, 2, 3]
            values, errors, limit = values[order], errors[order], limit[order]
    fitted = impedance(circuit, frequency, values)
    return ImpedanceFit(circuit, values, errors, fitted, float(np.sqrt(np.mean(np.abs((fitted - z) / z) ** 2))),
                        tuple(name for name, stuck in zip(names, limit) if stuck))
