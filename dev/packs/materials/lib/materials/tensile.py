"""The tensile test: modulus, proof stress, strength, elongation, toughness and the true curve.

Stress in MPa, strain as a fraction.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd


@dataclass(frozen=True)
class TensileTest:
    modulus: float            # MPa
    intercept: float          # MPa at zero strain: the toe's offset
    elastic_range: tuple[float, float]
    proof_stress: float       # nan when the offset line never meets the curve
    proof_strain: float
    strength: float           # ultimate tensile strength
    strain_at_strength: float
    break_stress: float
    elongation: float         # plastic strain left after the break
    toughness: float          # MJ/m³
    strain: np.ndarray
    stress: np.ndarray
    true_strain: np.ndarray   # up to the strength: past it the section is not uniform
    true_stress: np.ndarray
    upper_yield: float = float("nan")   # ReH and ReL: nan for a curve without a yield point
    lower_yield: float = float("nan")


def numbers(values: pd.Series) -> np.ndarray:
    """The column as floats: text such as "0,25 %" reads as 0.25; what is not a number is nan."""
    if not pd.api.types.is_numeric_dtype(values):
        text = values.astype("string").str.strip().str.removesuffix("%").str.strip()
        values = text.str.replace(r"^([^.,]*),([^.,]*)$", r"\1.\2", regex=True)
    return pd.to_numeric(values, errors="coerce").to_numpy(float, na_value=np.nan)


def is_percent(name: str, values: pd.Series) -> bool:
    """Whether a strain column is in percent.

    Said by a "%" in its name or cells; else by a strain above 1, which as a fraction only
    rubbers reach (for those the unit is chosen by hand).
    """
    if "%" in name or "percent" in name.lower():
        return True
    if not pd.api.types.is_numeric_dtype(values) and values.astype("string").str.contains("%").any():
        return True
    found = numbers(values)
    found = found[np.isfinite(found)]
    return bool(found.size) and float(found.max()) > 1.0


def engineering(force: np.ndarray, displacement: np.ndarray, area: float,
                length: float) -> tuple[np.ndarray, np.ndarray]:
    """(strain, stress) from force in N, displacement in mm, section in mm² and gauge length in mm."""
    if area <= 0 or length <= 0:
        raise ValueError("The section and the gauge length must be larger than zero.")
    return np.asarray(displacement, dtype=float) / length, np.asarray(force, dtype=float) / area


def _yield_point(stress: np.ndarray, start: int, top: int) -> tuple[float, float]:
    """(upper, lower) yield strength: the first peak the stress falls from by 1 %, and the lowest it then goes to
    before rising past that peak; nan when it never falls before the strength, *top*."""
    highest = np.maximum.accumulate(stress[start:top + 1])
    fallen = np.flatnonzero(stress[start:top + 1] < 0.99 * highest)
    if not fallen.size:
        return float("nan"), float("nan")
    upper = float(highest[fallen[0]])
    after = stress[start + fallen[0]:top + 1]
    past = np.flatnonzero(after > upper)
    return upper, float(after[:past[0] if past.size else None].min())


def _elastic_points(strain: np.ndarray, stress: np.ndarray, strength: float) -> np.ndarray:
    """From 10 % to 40 % of the strength; the top comes down while the curve already bends inside.

    A soft (annealed) metal yields below 40 % of its strength: its modulus would come out many times too low.
    """
    first = int(np.argmax(stress >= 0.1 * strength))
    top = 0.4
    while True:
        chosen = np.arange(first, int(np.argmax(stress >= top * strength)) + 1)
        half = chosen.size // 2
        if half < 5 or top <= 0.15:
            return chosen
        slopes = [np.polyfit(strain[part], stress[part], 1)[0] if np.ptp(strain[part]) > 0 else 0.0
                  for part in (chosen[:half], chosen[half:])]
        if slopes[1] >= 0.9 * slopes[0]:
            return chosen
        top *= 0.75


def analyse(strain: np.ndarray, stress: np.ndarray, *, offset: float = 0.002,
            elastic_range: tuple[float, float] | None = None) -> TensileTest:
    """The test's values, the points in the order they were recorded.

    Without *elastic_range* (two strains) the modulus is read between 10 % and 40 % of the strength,
    lower when the curve bends before that.
    """
    strain, stress = np.asarray(strain, dtype=float), np.asarray(stress, dtype=float)
    if strain.size < 5:
        raise ValueError("A tensile curve needs at least five points.")
    top = int(np.argmax(stress))
    strength = float(stress[top])
    if strength <= 0:
        raise ValueError("The stress is never positive.")
    # The record ends where the specimen lets go: what follows the last point still carrying a tenth.
    end = top + int(np.max(np.nonzero(stress[top:] >= 0.1 * strength)[0])) + 1
    strain, stress = strain[:end], stress[:end]

    if elastic_range is None:
        chosen = _elastic_points(strain, stress, strength)
    else:
        low, high = sorted(elastic_range)
        chosen = np.flatnonzero((strain[:top + 1] >= low) & (strain[:top + 1] <= high))
    if chosen.size < 2 or np.ptp(strain[chosen]) <= 0:
        raise ValueError("Too few points in the elastic range: give it by hand.")
    modulus, intercept = (float(v) for v in np.polyfit(strain[chosen], stress[chosen], 1))
    if modulus <= 0:
        raise ValueError("The elastic range does not rise: choose another.")

    # The curve minus the offset line: positive while still nearly elastic, zero at the proof stress.
    gap = stress - (modulus * (strain - offset) + intercept)
    below = np.flatnonzero((gap[:-1] > 0) & (gap[1:] <= 0))
    proof_stress = proof_strain = float("nan")
    if below.size:
        i = int(below[0])
        t = gap[i] / (gap[i] - gap[i + 1])
        proof_strain = float(strain[i] + t * (strain[i + 1] - strain[i]))
        proof_stress = float(stress[i] + t * (stress[i + 1] - stress[i]))

    upper, lower = _yield_point(stress, int(chosen[-1]), top)
    return TensileTest(
        modulus, intercept, (float(strain[chosen[0]]), float(strain[chosen[-1]])), proof_stress, proof_strain,
        strength, float(strain[top]), float(stress[-1]),
        float(strain[-1] - (stress[-1] - intercept) / modulus),
        float(np.sum((stress[1:] + stress[:-1]) * 0.5 * np.diff(strain))), strain, stress,
        np.log1p(strain[:top + 1]), stress[:top + 1] * (1.0 + strain[:top + 1]), upper, lower)
