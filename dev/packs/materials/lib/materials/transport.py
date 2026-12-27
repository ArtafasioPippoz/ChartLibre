"""Van der Pauw's sheet resistance and the Hall coefficient."""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from scipy.optimize import brentq

_E = 1.602176634e-19


def sheet_resistance(r_a: float, r_b: float) -> float:
    """Ohm per square: exp(-pi Ra/Rs) + exp(-pi Rb/Rs) = 1."""
    if not (r_a > 0 and r_b > 0):
        raise ValueError("Both resistances must be positive.")
    mean = (r_a + r_b) / 2
    guess = np.pi * mean / np.log(2)
    return float(brentq(lambda rs: np.exp(-np.pi * r_a / rs) + np.exp(-np.pi * r_b / rs) - 1.0,
                        guess * 1e-3, guess * 2.0))


@dataclass(frozen=True)
class Hall:
    coefficient: float       # m³/C
    carrier_density: float   # 1/cm³
    resistivity: float       # ohm cm; nan without a sheet resistance
    mobility: float          # cm²/(V s); nan without a sheet resistance
    carrier: str             # "electrons" or "holes"


def hall(field: np.ndarray, voltage: np.ndarray, current: float, thickness: float,
         sheet: float = float("nan")) -> Hall:
    """R_H = slope(V_H against B) * d / I; field in T, voltage in V, current in A, thickness in m."""
    field, voltage = np.asarray(field, dtype=float), np.asarray(voltage, dtype=float)
    if current == 0 or thickness <= 0:
        raise ValueError("Give the current and a thickness larger than zero.")
    if np.unique(field).size > 1:
        slope = float(np.polyfit(field, voltage, 1)[0])
    elif field.size and field[0] != 0:
        slope = float(np.mean(voltage) / field[0])
    else:
        raise ValueError("The Hall voltage needs a field different from zero.")
    if slope == 0:
        raise ValueError("The Hall voltage does not change with the field.")
    coefficient = slope * thickness / current
    density = 1.0 / (abs(coefficient) * _E) / 1e6
    resistivity = sheet * thickness * 100.0
    mobility = abs(coefficient) * 1e6 / resistivity if np.isfinite(resistivity) and resistivity > 0 else float("nan")
    return Hall(coefficient, density, resistivity, mobility, "electrons" if coefficient < 0 else "holes")
