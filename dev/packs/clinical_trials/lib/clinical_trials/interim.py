"""Group-sequential boundaries: when a trial looked at several times may stop for efficacy.

Jennison and Turnbull, Group Sequential Methods with Applications to Clinical Trials (2000), chapters 2, 7 and
19: the z statistics of the looks are those of a Brownian motion seen at the information fractions, and the
chance of going on is carried from a look to the next by numerical integration (Armitage, McPherson and Rowe).

Pocock's boundary is one z for all the looks, O'Brien and Fleming's is C / sqrt(t); both are solved for the
fractions given, equally spaced or not. The spending functions are Lan and DeMets' (Biometrika 70, 1983). Of a
two-sided test each side spends half of alpha, as in gsDesign, Stata and PASS. No futility boundary.
"""
from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np
from scipy import optimize, stats

OBRIEN_FLEMING, POCOCK = "obrien_fleming", "pocock"
SPEND_OBRIEN_FLEMING, SPEND_POCOCK = "spend_obrien_fleming", "spend_pocock"
SPENDING = (SPEND_OBRIEN_FLEMING, SPEND_POCOCK)

MAX_LOOKS = 20
#: The closest two looks may be: nearer ones are one look, and need a much finer integration.
MIN_STEP = 0.01
#: No boundary is beyond this z: its tail is the smallest a number can hold.
_Z_MAX = 37.0
#: Standard deviations of the process kept on a side with no boundary.
_TAIL = 9.0
_NODES, _WEIGHTS = np.polynomial.legendre.leggauss(12)


@dataclass(frozen=True, slots=True)
class Boundary:
    """One entry a look. The probabilities add up look after look."""

    times: np.ndarray
    z: np.ndarray
    #: The p-value to go below at the look, of the same sides as the test.
    nominal_p: np.ndarray
    alpha_spent: np.ndarray
    power: np.ndarray
    #: Of the last look against the trial with one analysis only.
    inflation: float
    #: The sample expected, against the same trial: with no effect, and with the one the power is for.
    expected_null: float
    expected_effect: float


def equal_looks(count: int) -> np.ndarray:
    return np.arange(1, count + 1) / count


def parse_numbers(text: str) -> list[float]:
    """Numbers separated by commas or semicolons."""
    pieces = [piece.strip() for piece in text.replace(";", ",").split(",") if piece.strip()]
    try:
        return [float(piece) for piece in pieces]
    except ValueError:
        raise ValueError(f"Not numbers separated by commas: {text}") from None


def checked_times(times: Sequence[float]) -> np.ndarray:
    t = np.asarray(times, dtype=float)
    if not 1 <= len(t) <= MAX_LOOKS:
        raise ValueError(f"The looks are from 1 to {MAX_LOOKS}.")
    if not np.all(np.isfinite(t)) or t[0] < MIN_STEP - 1e-9 or np.any(np.diff(t) < MIN_STEP - 1e-9):
        raise ValueError(f"The information fractions grow, by at least {MIN_STEP:g} each.")
    if not math.isclose(t[-1], 1.0, abs_tol=1e-9):
        raise ValueError("The last information fraction is 1: the end of the trial.")
    return t


def spent(kind: str, alpha: float, t: np.ndarray) -> np.ndarray:
    """The one-sided *alpha* spent by each information fraction."""
    if kind == SPEND_POCOCK:
        return alpha * np.log(1 + (math.e - 1) * t)
    return 2 * stats.norm.sf(stats.norm.isf(alpha / 2) / np.sqrt(t))


class _Process:
    """The Brownian motion of the trials still going on, moved from look to look."""

    def __init__(self, times: np.ndarray, two_sided: bool, drift: float) -> None:
        self._times, self._two_sided, self._drift = times, two_sided, drift
        self._steps = np.diff(times, prepend=0.0)
        self._panel = 1.5 * math.sqrt(float(self._steps.min()))
        # Before the first look: all the probability at 0.
        self._x, self._mass = np.zeros(1), np.ones(1)
        self._look = 0

    def crossing(self, z: float, *, upper_only: bool = False) -> float:
        """The probability of crossing at the next look, not before, with the boundary *z* there."""
        k = self._look
        sd = math.sqrt(self._steps[k])
        centre = self._x + self._drift * self._steps[k]
        edge = z * math.sqrt(self._times[k])
        out = stats.norm.sf((edge - centre) / sd)
        if self._two_sided and not upper_only:
            out = out + stats.norm.cdf((-edge - centre) / sd)
        return float(self._mass @ out)

    def go_on(self, z: float) -> None:
        """Keep the trials below the boundary *z* at the next look."""
        k = self._look
        root = math.sqrt(self._times[k])
        mean = self._drift * self._times[k]
        # Beyond _TAIL there is nothing to integrate, however far the boundary.
        high = min(z * root, mean + _TAIL * root)
        low = max(-z * root if self._two_sided else -math.inf, mean - _TAIL * root)
        if high <= low:
            self._x, self._mass = np.zeros(1), np.zeros(1)
        else:
            edges = np.linspace(low, high, max(2, math.ceil((high - low) / self._panel)) + 1)
            half = np.diff(edges)[:, None] / 2
            x = (edges[:-1, None] + half + half * _NODES).ravel()
            weights = (half * _WEIGHTS).ravel()
            sd = math.sqrt(self._steps[k])
            centre = self._x + self._drift * self._steps[k]
            density = stats.norm.pdf((x[:, None] - centre) / sd) @ self._mass / sd
            self._x, self._mass = x, weights * density
        self._look += 1


def crossing_probabilities(z: Sequence[float], times: Sequence[float], *, two_sided: bool = True,
                           drift: float = 0.0, upper_only: bool = False) -> np.ndarray:
    """The probability of crossing first at each look. *drift* is the mean of z at the end of the trial;
    *upper_only* counts only the crossings on the side of a positive drift: the trial still stops at both."""
    process = _Process(np.asarray(times, dtype=float), two_sided, drift)
    found = []
    for bound in z:
        found.append(process.crossing(float(bound), upper_only=upper_only))
        process.go_on(float(bound))
    return np.array(found)


def _bounds(kind: str, alpha: float, t: np.ndarray, two_sided: bool) -> np.ndarray:
    if kind not in SPENDING:
        shape = np.ones(len(t)) if kind == POCOCK else 1 / np.sqrt(t)
        # Between the fixed test's z, which looks too often, and the one of looks that never overlap (Bonferroni).
        side = alpha / (2 if two_sided else 1)
        low, high = float(stats.norm.isf(side)), float(stats.norm.isf(side / len(t)))
        if len(t) == 1:
            return np.array([low])
        constant = optimize.brentq(
            lambda c: crossing_probabilities(c * shape, t, two_sided=two_sided).sum() - alpha, low, high, xtol=1e-10)
        return constant * shape
    total = 2 * spent(kind, alpha / 2, t) if two_sided else spent(kind, alpha, t)
    process, found = _Process(t, two_sided, 0.0), []
    for step in np.diff(total, prepend=0.0):
        if process.crossing(_Z_MAX) >= step:
            z = _Z_MAX  # so little is spent at a very early look that no z has that tail
        else:
            z = optimize.brentq(lambda c: process.crossing(c) - step, 0.0 if two_sided else -_TAIL, _Z_MAX,
                                xtol=1e-10)
        found.append(z)
        process.go_on(z)
    return np.array(found)


def boundary(kind: str, times: Sequence[float], *, alpha: float = 0.05, two_sided: bool = True,
             power: float = 0.9) -> Boundary:
    """The boundary of *kind* at the information fractions *times*; *alpha* is of the whole test, both sides."""
    t = checked_times(times)
    if not 0 < alpha < 0.5 or not alpha < power < 1:
        raise ValueError("Alpha is between 0 and 0.5, the power between alpha and 1.")
    z = _bounds(kind, alpha, t, two_sided)
    fixed = float(stats.norm.isf(alpha / (2 if two_sided else 1)) + stats.norm.ppf(power))
    null = crossing_probabilities(z, t, two_sided=two_sided)

    # The power is of showing the effect that is there: stopping for the opposite one is not counted, as in the
    # book's tables (it is counted in the size expected, as the trial stops).
    def shown(drift: float) -> np.ndarray:
        return crossing_probabilities(z, t, two_sided=two_sided, drift=drift, upper_only=True)

    drift = optimize.brentq(lambda d: shown(d).sum() - power, 0.0, 2 * abs(fixed) + 5, xtol=1e-10)
    effect = crossing_probabilities(z, t, two_sided=two_sided, drift=drift)
    inflation = drift**2 / fixed**2
    return Boundary(times=t, z=z, nominal_p=stats.norm.sf(z) * (2 if two_sided else 1),
                    alpha_spent=np.cumsum(null), power=np.cumsum(shown(drift)), inflation=inflation,
                    expected_null=inflation * _expected_time(null, t),
                    expected_effect=inflation * _expected_time(effect, t))


def _expected_time(crossing: np.ndarray, t: np.ndarray) -> float:
    return float(crossing[:-1] @ t[:-1] + (1 - crossing[:-1].sum()) * t[-1])


def sizes(found: Boundary, fixed_size: int) -> np.ndarray:
    """Subjects, or events, at each look, from those of the trial with one analysis only."""
    return np.ceil(found.times * found.inflation * fixed_size - 1e-6).astype(int)


def crossed_at(found: Boundary, observed: Sequence[float], *, two_sided: bool = True) -> int | None:
    """The first look (from 1) whose observed z is on or beyond the boundary."""
    for look, (value, bound) in enumerate(zip(observed, found.z), start=1):
        if (abs(value) if two_sided else value) >= bound:
            return look
    return None
