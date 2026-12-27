"""Nanoindentation, Oliver and Pharr: hardness and modulus from the unloading curve. Load in mN, depth in nm."""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from scipy.optimize import least_squares

#: A diamond tip's Young's modulus (GPa) and Poisson's ratio.
DIAMOND = (1141.0, 0.07)


@dataclass(frozen=True)
class Indentation:
    max_load: float          # mN
    max_depth: float         # nm
    stiffness: float         # mN/nm
    contact_depth: float     # nm
    area: float              # nm²
    hardness: float          # GPa
    reduced_modulus: float   # GPa
    modulus: float           # GPa, of the sample
    unload_depth: np.ndarray
    unload_fit: np.ndarray


def analyse(depth: np.ndarray, load: np.ndarray, *, poisson: float = 0.3, area_coefficient: float = 24.5,
            epsilon: float = 0.75, beta: float = 1.034) -> Indentation:
    """The points in the order recorded; P = B (h - hf)^m is fitted to the upper part of the unloading."""
    depth, load = np.asarray(depth, dtype=float), np.asarray(load, dtype=float)
    top = len(load) - 1 - int(np.argmax(load[::-1]))  # the last maximum: after a hold at full load
    p_max, h_max = float(load[top]), float(depth[top])
    after_depth, after_load = depth[top:], load[top:]
    keep = after_load >= 0.2 * p_max
    h, p = after_depth[keep], after_load[keep]
    if p_max <= 0 or h.size < 5:
        raise ValueError("The record needs an unloading curve of at least five points above 20 % of the peak load.")

    def model(q: np.ndarray, x: np.ndarray) -> np.ndarray:
        return p_max * np.clip((x - q[0]) / (h_max - q[0]), 0.0, None) ** q[1]

    start = [min(float(h.min()) * 0.9, h_max * 0.6), 1.5]
    found = least_squares(lambda q: (model(q, h) - p) / p_max, start,
                          bounds=([0.0, 1.0], [float(h.min()) - 1e-9, 3.0]))
    final, power = found.x
    stiffness = float(power * p_max / (h_max - final))
    contact = h_max - epsilon * p_max / stiffness
    if contact <= 0:
        raise ValueError("The contact depth comes out negative: check the units and the unloading curve.")
    area = area_coefficient * contact ** 2
    # 1 mN/nm² = 1e6 GPa
    hardness = p_max / area * 1e6
    reduced = np.sqrt(np.pi) / (2 * beta) * stiffness / np.sqrt(area) * 1e6
    tip_e, tip_nu = DIAMOND
    rest = 1.0 / reduced - (1 - tip_nu ** 2) / tip_e
    if rest <= 0:
        raise ValueError("The reduced modulus is stiffer than the diamond tip allows: check the area function.")
    return Indentation(p_max, h_max, stiffness, float(contact), float(area), float(hardness), float(reduced),
                       float((1 - poisson ** 2) / rest), h, model(found.x, h))
