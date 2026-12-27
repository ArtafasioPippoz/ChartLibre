"""Sample size and power: of an effect size, the number of observations and the power, give two, get the third.

Plain numbers in, no Qt. The power functions are statsmodels'; a correlation uses Fisher's z. The unknown is
found by bisection, the same way for every test.
"""
from __future__ import annotations

import math
from collections.abc import Callable
from dataclasses import dataclass

import numpy as np
from scipy import stats
from statsmodels.stats.power import FTestAnovaPower, NormalIndPower, TTestIndPower, TTestPower

ONE_SAMPLE, PAIRED, TWO_SAMPLE, ANOVA = "one_sample", "paired", "two_sample", "anova"
ONE_PROPORTION, TWO_PROPORTIONS, CORRELATION = "one_proportion", "two_proportions", "correlation"
TESTS = (ONE_SAMPLE, PAIRED, TWO_SAMPLE, ANOVA, ONE_PROPORTION, TWO_PROPORTIONS, CORRELATION)
PROPORTION_TESTS = (ONE_PROPORTION, TWO_PROPORTIONS)

SOLVE_N, SOLVE_POWER, SOLVE_EFFECT = "n", "power", "effect"

MAX_N = 10_000_000


@dataclass(frozen=True, slots=True)
class PowerAnswer:
    """The three quantities, the unknown one filled in, and the curve of power against n."""

    test: str
    #: Cohen's d (t tests), f (ANOVA), h (proportions) or r (correlation).
    effect: float
    #: Per group (two samples, two proportions), in total (ANOVA), else the number of observations or pairs.
    n: int
    power: float
    alpha: float
    two_sided: bool
    groups: int
    curve_n: np.ndarray
    curve_power: np.ndarray


def proportion_effect(p: float, reference: float) -> float:
    """Cohen's h between two proportions."""
    return 2.0 * math.asin(math.sqrt(p)) - 2.0 * math.asin(math.sqrt(reference))


def proportion_from_effect(h: float, reference: float) -> float:
    """The proportion at distance *h* above *reference* (at most 1)."""
    return math.sin(min(math.pi / 2.0, math.asin(math.sqrt(reference)) + h / 2.0)) ** 2


def smallest_n(test: str, groups: int = 2) -> int:
    return {ANOVA: groups + 1, CORRELATION: 4}.get(test, 2)


def power_of(test: str, effect: float, n: float, *, alpha: float, two_sided: bool = True, groups: int = 2) -> float:
    """The probability that *test* rejects when the true effect is *effect* (its size, sign apart)."""
    effect = abs(float(effect))
    side = "two-sided" if two_sided else "larger"
    if test in (ONE_SAMPLE, PAIRED):
        value = TTestPower().power(effect, n, alpha, alternative=side)
    elif test == TWO_SAMPLE:
        value = TTestIndPower().power(effect, n, alpha, ratio=1.0, alternative=side)
    elif test == ANOVA:
        value = FTestAnovaPower().power(effect, n, alpha, k_groups=groups)
    elif test == TWO_PROPORTIONS:
        value = NormalIndPower().power(effect, n, alpha, ratio=1.0, alternative=side)
    elif test == ONE_PROPORTION:
        value = NormalIndPower().power(effect, n, alpha, ratio=0.0, alternative=side)
    elif test == CORRELATION:
        shift = math.atanh(min(effect, 1.0 - 1e-12)) * math.sqrt(max(n - 3.0, 0.0))
        critical = float(stats.norm.isf(alpha / 2.0 if two_sided else alpha))
        value = stats.norm.sf(critical - shift) + (stats.norm.cdf(-critical - shift) if two_sided else 0.0)
    else:
        raise ValueError(f"Unsupported test: {test}")
    # Far past certainty the noncentral distributions overflow to NaN: the power is 1 there.
    return 1.0 if math.isnan(float(value)) else float(value)


def _first(low: float, high: float, enough: Callable[[float], bool]) -> float:
    """The smallest value of [low, high] for which *enough* holds (it holds from there on)."""
    for _step in range(100):
        middle = (low + high) / 2.0
        low, high = (low, middle) if enough(middle) else (middle, high)
    return high


def solve(test: str, unknown: str, *, effect: float = 0.5, n: int = 30, power: float = 0.8, alpha: float = 0.05,
          two_sided: bool = True, groups: int = 3) -> PowerAnswer:
    """Find *unknown* ("n", "power" or "effect") from the other two."""
    if not 0.0 < alpha < 1.0:
        raise ValueError("alpha must lie between 0 and 1")
    if unknown != SOLVE_POWER and not alpha < power < 1.0:
        raise ValueError("the power must lie between alpha and 1")
    if unknown != SOLVE_EFFECT:
        effect = abs(float(effect))
        if effect == 0.0:
            raise ValueError("the effect is zero: no number of observations can detect it")
        if test == CORRELATION and effect >= 1.0:
            raise ValueError("a correlation lies between -1 and 1")
    if test == ANOVA:
        two_sided = True

    def reached(e: float, m: float) -> float:
        return power_of(test, e, m, alpha=alpha, two_sided=two_sided, groups=groups)

    minimum = smallest_n(test, groups)
    if unknown == SOLVE_N:
        high = minimum
        while reached(effect, high) < power:
            if high >= MAX_N:
                raise ValueError(f"more than {MAX_N:,} observations would be needed")
            high = min(2 * high, MAX_N)
        n = math.ceil(_first(minimum, high, lambda m: reached(effect, m) >= power) - 1e-6)
        power = reached(effect, n)
    else:
        n = int(n)
        if n < minimum:
            raise ValueError(f"this test needs at least {minimum} observations")
        if unknown == SOLVE_POWER:
            power = reached(effect, n)
        elif unknown == SOLVE_EFFECT:
            top = 1.0 - 1e-9 if test == CORRELATION else 100.0
            if reached(top, n) < power:
                raise ValueError("no effect size reaches this power with so few observations")
            effect = _first(0.0, top, lambda e: reached(e, n) >= power)
        else:
            raise ValueError(f"Unsupported unknown: {unknown}")

    curve_n = np.unique(np.round(np.linspace(minimum, max(2 * n, minimum + 10), 100)))
    curve = np.array([reached(effect, m) for m in curve_n], dtype=float)
    return PowerAnswer(test, float(effect), n, float(power), alpha, two_sided, groups, curve_n, curve)
