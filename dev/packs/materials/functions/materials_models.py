"""Fit models for materials science: kinetics, mechanics, heat capacity, transport, optics, dielectrics."""
from __future__ import annotations

import numpy as np

from app.plugin_api.functions.base import base_function

_R = 8.314462618  # J/(mol K)
_TINY = 1e-12


def _line(x: np.ndarray, y: np.ndarray) -> tuple[float, float] | None:
    """(slope, intercept) of the finite points, None when there are not two different x."""
    keep = np.isfinite(x) & np.isfinite(y)
    if np.unique(x[keep]).size < 2:
        return None
    slope, intercept = np.polyfit(x[keep], y[keep], 1)
    return float(slope), float(intercept)


def _positive(values: np.ndarray) -> np.ndarray:
    return np.maximum(np.asarray(values, dtype=float), _TINY)


class vogel_fulcher_tammann(base_function):
    name = "Vogel-Fulcher-Tammann"
    category = "Materials science"
    description = "Viscosity or relaxation time of a glass former against temperature (K)."
    expression = "<b>VFT</b><br>y = A exp(B / (T - T0))"
    p0 = [1e-4, 1000.0, 200.0]
    params = ["A", "B", "T0"]

    @staticmethod
    def execute(x: np.ndarray, p: np.ndarray) -> np.ndarray:
        return p[0] * np.exp(np.clip(p[1] / np.maximum(x - p[2], 1e-3), -700, 700))

    @staticmethod
    def initial_guess(x: np.ndarray, y: np.ndarray) -> list[float] | None:
        t0 = 0.7 * float(np.min(x))
        found = _line(1.0 / _positive(x - t0), np.log(_positive(y)))
        return None if found is None else [float(np.exp(found[1])), found[0], t0]


class williams_landel_ferry(base_function):
    name = "Williams-Landel-Ferry"
    category = "Materials science"
    description = "Time-temperature shift factor. X is T - Tref, Y is log10 of aT."
    expression = "<b>WLF</b><br>log10 aT = -C1 (T - Tref) / (C2 + T - Tref)"
    p0 = [8.86, 101.6]
    params = ["C1", "C2"]

    @staticmethod
    def execute(x: np.ndarray, p: np.ndarray) -> np.ndarray:
        bottom = p[1] + x
        return -p[0] * x / np.where(np.abs(bottom) < 1e-9, 1e-9, bottom)


class avrami(base_function):
    name = "Avrami (JMAK)"
    category = "Materials science"
    description = "Transformed fraction against time."
    expression = "<b>JMAK</b><br>X = 1 - exp(-(k t)^n)"
    p0 = [0.1, 2.0]
    params = ["k", "n"]

    @staticmethod
    def execute(x: np.ndarray, p: np.ndarray) -> np.ndarray:
        return 1.0 - np.exp(-np.power(_positive(p[0] * x), p[1]))

    @staticmethod
    def initial_guess(x: np.ndarray, y: np.ndarray) -> list[float] | None:
        keep = (x > 0) & (y > 0.02) & (y < 0.98)
        found = _line(np.log(x[keep]), np.log(-np.log(1.0 - y[keep])))
        if found is None or found[0] <= 0:
            return None
        return [float(np.exp(found[1] / found[0])), found[0]]


class hall_petch(base_function):
    name = "Hall-Petch"
    category = "Materials science"
    description = "Yield stress or hardness against grain size."
    expression = "<b>Hall-Petch</b><br>y = s0 + k / sqrt(d)"
    p0 = [50.0, 500.0]
    params = ["s0", "k"]

    @staticmethod
    def execute(x: np.ndarray, p: np.ndarray) -> np.ndarray:
        return p[0] + p[1] / np.sqrt(_positive(x))

    @staticmethod
    def initial_guess(x: np.ndarray, y: np.ndarray) -> list[float] | None:
        found = _line(1.0 / np.sqrt(_positive(x)), y)
        return None if found is None else [found[1], found[0]]


class hollomon(base_function):
    name = "Hollomon hardening"
    category = "Materials science"
    description = "True stress against true plastic strain."
    expression = "<b>Hollomon</b><br>s = K e^n"
    p0 = [500.0, 0.2]
    params = ["K", "n"]

    @staticmethod
    def execute(x: np.ndarray, p: np.ndarray) -> np.ndarray:
        return p[0] * np.power(_positive(x), p[1])

    @staticmethod
    def initial_guess(x: np.ndarray, y: np.ndarray) -> list[float] | None:
        keep = (x > 0) & (y > 0)
        found = _line(np.log(x[keep]), np.log(y[keep]))
        return None if found is None else [float(np.exp(found[1])), found[0]]


class paris_law(base_function):
    name = "Paris law (log rate)"
    category = "Materials science"
    description = "Fatigue crack growth. X is the stress intensity range, Y is log10 of da/dN."
    expression = "<b>Paris</b><br>log10(da/dN) = log10 C + m log10(dK)"
    p0 = [-11.0, 3.0]
    params = ["log10 C", "m"]

    @staticmethod
    def execute(x: np.ndarray, p: np.ndarray) -> np.ndarray:
        return p[0] + p[1] * np.log10(_positive(x))

    @staticmethod
    def initial_guess(x: np.ndarray, y: np.ndarray) -> list[float] | None:
        found = _line(np.log10(_positive(x)), y)
        return None if found is None else [found[1], found[0]]


def _debye_integral(upper: np.ndarray, integrand) -> np.ndarray:
    """The integral of *integrand* from 0 to each of *upper*, on one fine grid."""
    upper = np.clip(upper, 0.0, 60.0)
    grid = np.linspace(0.0, 60.0, 60001)
    values = np.zeros_like(grid)
    values[1:] = integrand(grid[1:])
    total = np.concatenate(([0.0], np.cumsum((values[1:] + values[:-1]) * 0.5 * np.diff(grid))))
    return np.interp(upper, grid, total)


class debye_heat_capacity(base_function):
    name = "Debye heat capacity"
    category = "Materials science"
    description = "Molar heat capacity (J/mol K) against temperature (K); n atoms per formula unit."
    expression = "<b>Debye</b><br>C = 9 n R (T/θ)³ ∫₀^(θ/T) x⁴eˣ/(eˣ-1)² dx"
    p0 = [300.0, 1.0]
    params = ["theta_D", "n"]

    @staticmethod
    def execute(x: np.ndarray, p: np.ndarray) -> np.ndarray:
        theta, temperature = max(abs(p[0]), 1e-3), _positive(x)
        integral = _debye_integral(theta / temperature, lambda v: v ** 4 * np.exp(-v) / np.expm1(-v) ** 2)
        return 9.0 * p[1] * _R * (temperature / theta) ** 3 * integral


class einstein_heat_capacity(base_function):
    name = "Einstein heat capacity"
    category = "Materials science"
    description = "Molar heat capacity (J/mol K) against temperature (K)."
    expression = "<b>Einstein</b><br>C = 3 n R (θ/T)² e^(θ/T) / (e^(θ/T) - 1)²"
    p0 = [200.0, 1.0]
    params = ["theta_E", "n"]

    @staticmethod
    def execute(x: np.ndarray, p: np.ndarray) -> np.ndarray:
        ratio = np.clip(abs(p[0]) / _positive(x), 1e-8, 700.0)
        return 3.0 * p[1] * _R * ratio ** 2 * np.exp(-ratio) / np.expm1(-ratio) ** 2


class bloch_gruneisen(base_function):
    name = "Bloch-Grueneisen"
    category = "Materials science"
    description = "Resistivity of a metal against temperature (K)."
    expression = "<b>Bloch-Grüneisen</b><br>ρ = ρ0 + A (T/θ)⁵ ∫₀^(θ/T) x⁵/((eˣ-1)(1-e⁻ˣ)) dx"
    p0 = [0.1, 10.0, 300.0]
    params = ["rho0", "A", "theta_R"]

    @staticmethod
    def execute(x: np.ndarray, p: np.ndarray) -> np.ndarray:
        theta, temperature = max(abs(p[2]), 1e-3), _positive(x)
        integral = _debye_integral(theta / temperature, lambda v: v ** 5 * np.exp(-v) / np.expm1(-v) ** 2)
        return p[0] + p[1] * (temperature / theta) ** 5 * integral


class cauchy_dispersion(base_function):
    name = "Cauchy dispersion"
    category = "Materials science"
    description = "Refractive index against wavelength in micrometres."
    expression = "<b>Cauchy</b><br>n = A + B/λ² + C/λ⁴"
    p0 = [1.5, 0.005, 0.0]
    params = ["A", "B", "C"]

    @staticmethod
    def execute(x: np.ndarray, p: np.ndarray) -> np.ndarray:
        wavelength = _positive(x)
        return p[0] + p[1] / wavelength ** 2 + p[2] / wavelength ** 4

    @staticmethod
    def initial_guess(x: np.ndarray, y: np.ndarray) -> list[float] | None:
        found = _line(1.0 / _positive(x) ** 2, y)
        return None if found is None else [found[1], found[0], 0.0]


class sellmeier(base_function):
    name = "Sellmeier (two terms)"
    category = "Materials science"
    description = "Refractive index against wavelength in micrometres."
    expression = "<b>Sellmeier</b><br>n² = 1 + B1 λ²/(λ² - C1) + B2 λ²/(λ² - C2)"
    p0 = [1.0, 0.01, 1.0, 100.0]
    params = ["B1", "C1", "B2", "C2"]

    @staticmethod
    def execute(x: np.ndarray, p: np.ndarray) -> np.ndarray:
        square = x ** 2
        total = np.ones_like(square, dtype=float)
        for strength, resonance in ((p[0], p[1]), (p[2], p[3])):
            bottom = square - resonance
            total = total + strength * square / np.where(np.abs(bottom) < 1e-9, 1e-9, bottom)
        return np.sqrt(_positive(total))


class urbach_tail(base_function):
    name = "Urbach tail"
    category = "Materials science"
    description = "Absorption coefficient below the gap against photon energy (eV)."
    expression = "<b>Urbach</b><br>α = exp(a + E / Eu)"
    p0 = [-20.0, 0.1]
    params = ["a", "Eu"]

    @staticmethod
    def execute(x: np.ndarray, p: np.ndarray) -> np.ndarray:
        return np.exp(np.clip(p[0] + x / (p[1] if abs(p[1]) > 1e-6 else 1e-6), -700, 700))

    @staticmethod
    def initial_guess(x: np.ndarray, y: np.ndarray) -> list[float] | None:
        found = _line(x[y > 0], np.log(y[y > 0]))
        return None if found is None or found[0] <= 0 else [found[1], 1.0 / found[0]]


class bet_isotherm(base_function):
    name = "BET isotherm"
    category = "Materials science"
    description = "Adsorbed amount against relative pressure p/p0."
    expression = "<b>BET</b><br>v = vm C x / ((1 - x)(1 - x + C x))"
    p0 = [1.0, 50.0]
    params = ["vm", "C"]

    @staticmethod
    def execute(x: np.ndarray, p: np.ndarray) -> np.ndarray:
        bottom = (1.0 - x) * (1.0 - x + p[1] * x)
        return p[0] * p[1] * x / np.where(np.abs(bottom) < 1e-9, 1e-9, bottom)

    @staticmethod
    def initial_guess(x: np.ndarray, y: np.ndarray) -> list[float] | None:
        keep = (x > 0.04) & (x < 0.35) & (y > 0)
        found = _line(x[keep], x[keep] / (y[keep] * (1.0 - x[keep])))
        if found is None or found[1] <= 0 or sum(found) <= 0:
            return None
        return [1.0 / sum(found), found[0] / found[1] + 1.0]


def _havriliak_negami(frequency: np.ndarray, strength: float, log_tau: float, alpha: float, beta: float) -> np.ndarray:
    """strength / (1 + (i w tau)^alpha)^beta, the complex step of the permittivity."""
    wt = 2.0 * np.pi * _positive(frequency) * 10.0 ** np.clip(log_tau, -30, 30)
    return strength / (1.0 + (1j * wt) ** np.clip(alpha, 0.01, 1.0)) ** np.clip(beta, 0.01, 1.0)


def _step_guess(x: np.ndarray, y: np.ndarray) -> list[float] | None:
    if x.size < 4:
        return None
    order = np.argsort(x)
    ys = y[order]
    middle = 0.5 * (ys.max() + ys.min())
    f_half = float(x[order][np.argmin(np.abs(ys - middle))])
    return [float(ys.min()), float(np.ptp(ys)), float(-np.log10(2.0 * np.pi * max(f_half, _TINY)))]


def _loss_guess(x: np.ndarray, y: np.ndarray) -> list[float] | None:
    if x.size < 4:
        return None
    top = int(np.argmax(y))
    return [2.0 * float(y[top]), float(-np.log10(2.0 * np.pi * max(float(x[top]), _TINY)))]


class cole_cole_real(base_function):
    name = "Cole-Cole (real part)"
    category = "Materials science"
    description = "Permittivity' against frequency in Hz."
    expression = "<b>Cole-Cole</b><br>ε' = ε∞ + Re[Δε / (1 + (iωτ)^α)]"
    p0 = [2.0, 5.0, -4.0, 0.8]
    params = ["eps_inf", "d_eps", "log10 tau", "alpha"]

    @staticmethod
    def execute(x: np.ndarray, p: np.ndarray) -> np.ndarray:
        return p[0] + _havriliak_negami(x, p[1], p[2], p[3], 1.0).real

    @staticmethod
    def initial_guess(x: np.ndarray, y: np.ndarray) -> list[float] | None:
        found = _step_guess(x, y)
        return None if found is None else [*found, 0.8]


class cole_cole_imaginary(base_function):
    name = "Cole-Cole (loss part)"
    category = "Materials science"
    description = "Permittivity'' against frequency in Hz."
    expression = "<b>Cole-Cole</b><br>ε'' = -Im[Δε / (1 + (iωτ)^α)]"
    p0 = [5.0, -4.0, 0.8]
    params = ["d_eps", "log10 tau", "alpha"]

    @staticmethod
    def execute(x: np.ndarray, p: np.ndarray) -> np.ndarray:
        return -_havriliak_negami(x, p[0], p[1], p[2], 1.0).imag

    @staticmethod
    def initial_guess(x: np.ndarray, y: np.ndarray) -> list[float] | None:
        found = _loss_guess(x, y)
        return None if found is None else [*found, 0.8]


class havriliak_negami_real(base_function):
    name = "Havriliak-Negami (real part)"
    category = "Materials science"
    description = "Permittivity' against frequency in Hz."
    expression = "<b>Havriliak-Negami</b><br>ε' = ε∞ + Re[Δε / (1 + (iωτ)^α)^β]"
    p0 = [2.0, 5.0, -4.0, 0.8, 0.8]
    params = ["eps_inf", "d_eps", "log10 tau", "alpha", "beta"]

    @staticmethod
    def execute(x: np.ndarray, p: np.ndarray) -> np.ndarray:
        return p[0] + _havriliak_negami(x, p[1], p[2], p[3], p[4]).real

    @staticmethod
    def initial_guess(x: np.ndarray, y: np.ndarray) -> list[float] | None:
        found = _step_guess(x, y)
        return None if found is None else [*found, 0.8, 0.8]


class havriliak_negami_imaginary(base_function):
    name = "Havriliak-Negami (loss part)"
    category = "Materials science"
    description = "Permittivity'' against frequency in Hz."
    expression = "<b>Havriliak-Negami</b><br>ε'' = -Im[Δε / (1 + (iωτ)^α)^β]"
    p0 = [5.0, -4.0, 0.8, 0.8]
    params = ["d_eps", "log10 tau", "alpha", "beta"]

    @staticmethod
    def execute(x: np.ndarray, p: np.ndarray) -> np.ndarray:
        return -_havriliak_negami(x, p[0], p[1], p[2], p[3]).imag

    @staticmethod
    def initial_guess(x: np.ndarray, y: np.ndarray) -> list[float] | None:
        found = _loss_guess(x, y)
        return None if found is None else [*found, 0.8, 0.8]
