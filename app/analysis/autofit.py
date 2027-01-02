"""Autofit: the library's models tried on one curve and ranked by fit and number of parameters.

Plain arrays in, a ranking out: no Qt, no repository. Each model starts from values read off the data (its
estimator, a periodogram for the sine) or, when asked, from a Monte Carlo search, and is fitted by
app.analysis.fit. The score charges each model for its parameters: chi-squared (or the sum of squares) alone
always prefers the model with more of them. Among the models the score cannot tell apart, the one with
fewest parameters is suggested.
"""
from __future__ import annotations

import math
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from typing import Any

import numpy as np
import pandas as pd
from scipy.signal import lombscargle

from app.analysis import Stopped
from app.analysis import fit as fit_engine
from app.functions import library
from app.plugin_api.functions.monte_carlo import monte_carlo_p0

POLYNOMIALS, PERIODIC, SEEDED, SEARCHED = "Polynomials", "Periodic", "Curves and peaks", "Monte Carlo"

AICC, BIC, REDUCED_CHI2 = "AICc", "BIC", "Reduced chi-squared"
SCORES: tuple[str, ...] = (AICC, BIC, REDUCED_CHI2)

#: Two models this close in AICc or BIC are equally supported (Burnham and Anderson).
AS_GOOD = 2.0
DEFAULT_MAX_PARAMETERS = 5
#: Evaluations of a model before its fit is given up as not converged: more than the Fit window's, whose user can
#: press Fit again.
DEFAULT_MAX_ITERATIONS = 3_000
#: Evaluations of a model in each round of its Monte Carlo start: fewer than the Fit window's, as many models are tried.
SEARCH_DRAWS = 3_000
#: The same data give the same ranking.
SEED = 20270102
#: Points a start is searched on.
SEARCH_POINTS = 1_000
#: Seconds between two provisional rankings.
REPORT_EVERY = 1.0
#: A longer series is ranked on this many of its points, drawn at random: a million points took two minutes, and
#: the differences between models are as plain on ten thousand. The Fit window then reads them all.
RANKED_POINTS = 10_000

#: Never tried: the reference problems are one data set's model each, the surfaces need two x.
_LEFT_OUT_CATEGORIES = {"NIST reference models", "Surfaces"}
#: The same curve under another name, its parameters written differently: not tried beside the other.
_TWINS = {"Cosine": "Sine", "Gaussian process window": "Gaussian peak", "Normal PDF": "Gaussian peak",
          "Cauchy PDF": "Lorentzian peak", "Tanh sigmoid": "Logistic 4P", "Cauchy CDF": "Arctan sigmoid",
          "Normal CDF": "Error-function sigmoid", "Saturating exponential": "Exponential decay",
          "Poisson yield": "Exponential survival", "Inverse temperature linear": "Reciprocal"}
#: Models that hold x at zero from below (library.py's Max(1e-12, x)): on a negative x they fit a flat piece.
_POSITIVE_X = ("Max(1.0e-12, x)", "Max(0.0, x)", "Max(1.0e-12, x*")


@dataclass(slots=True)
class Candidate:
    """One model as fitted."""

    name: str
    family: str
    parameters: int
    labels: list[str]
    params: np.ndarray
    std: np.ndarray
    score: float
    chi2: float
    reduced_chi2: float
    r2: float
    adjusted_r2: float
    #: Why it is not suggested ("" when it can be).
    problem: str = ""
    delta: float = math.nan
    weight: float = math.nan


@dataclass(slots=True)
class AutofitResult:
    x_name: str
    y_name: str
    score: str
    points: int
    weighted: bool
    #: Points in the data: more than *points* when the models were ranked on a part of them.
    available: int
    #: Best score first.
    candidates: list[Candidate]
    #: (model, why it was not tried or not listed).
    skipped: list[tuple[str, str]]
    #: Index in candidates of the suggested model; None when no model can be.
    suggested: int | None
    x: np.ndarray = field(default_factory=lambda: np.empty(0))
    y: np.ndarray = field(default_factory=lambda: np.empty(0))
    sigma: np.ndarray | None = None

    def ranking(self) -> pd.DataFrame:
        chi2 = "Chi-squared" if self.weighted else "Sum of squares"
        rows = [{"Rank": i, "Model": c.name, "Parameters": c.parameters, self.score: c.score, "Difference": c.delta,
                 **({} if self.score == REDUCED_CHI2 else {"Weight": c.weight}), chi2: c.chi2,
                 **({} if self.score == REDUCED_CHI2 else {"Reduced chi-squared": c.reduced_chi2}),
                 "Adjusted R2": c.adjusted_r2, "Note": c.problem} for i, c in enumerate(self.candidates, 1)]
        return pd.DataFrame(rows)

    def curve(self, index: int, points: int = 400) -> pd.DataFrame:
        """The model at *index* drawn over the data's range."""
        candidate = self.candidates[index]
        grid = np.linspace(float(self.x.min()), float(self.x.max()), points)
        return pd.DataFrame({"x": grid, "Fit": evaluate(candidate.name, grid, candidate.params)})


def evaluate(name: str, x: np.ndarray, params: np.ndarray) -> np.ndarray:
    values = np.asarray(library.numeric(library.get(name))(x, params), dtype=float)
    return np.broadcast_to(values, x.shape).copy()


def family_of(entry: Mapping[str, Any]) -> str:
    guess = str(entry.get("guess", ""))
    if entry["category"] == "Basic functions" and entry["params"][0] in ("C", "c0", "intercept"):
        return POLYNOMIALS
    if entry["name"] in ("Sine", "Damped sine"):
        return PERIODIC
    return SEEDED if guess else SEARCHED


def models(families: Sequence[str]) -> list[dict]:
    """The library's models of *families*, those with fewer parameters first."""
    chosen = [entry for entry in library.ENTRIES
              if entry.get("ndim", 1) == 1 and entry["category"] not in _LEFT_OUT_CATEGORIES
              and family_of(entry) in families]
    names = {entry["name"] for entry in chosen}
    chosen = [entry for entry in chosen if _TWINS.get(entry["name"]) not in names]
    order = (POLYNOMIALS, PERIODIC, SEEDED, SEARCHED)
    return sorted(chosen, key=lambda entry: (len(entry["params"]), order.index(family_of(entry))))


def criterion(score: str, *, misfit: float, points: int, parameters: int, weighted: bool) -> float:
    """The score of a fit, the lower the better.

    *misfit* is chi-squared when the points have errors, else the sum of squares; without errors the noise is
    estimated too, and counts as one more parameter.
    """
    if score == REDUCED_CHI2:
        return misfit / (points - parameters)
    counted = parameters if weighted else parameters + 1
    fit = misfit if weighted else points * math.log(misfit / points)
    if score == BIC:
        return fit + counted * math.log(points)
    return fit + 2.0 * counted + 2.0 * counted * (counted + 1) / (points - counted - 1)


def sine_start(x: np.ndarray, y: np.ndarray, low: float, high: float) -> list[float] | None:
    """Amplitude, angular frequency, phase and offset from a periodogram between *low* and *high*.

    Works on uneven points and on less than two periods, where the distance between crests says nothing.
    """
    if not high > low > 0.0:
        return None
    spread = float(np.ptp(x))
    count = int(np.clip(8 * (high - low) * spread / (2.0 * np.pi), 50, 20_000))
    grid = np.linspace(low, high, count)
    power = lombscargle(x - x.mean(), y, grid, floating_mean=True)
    if not np.any(np.isfinite(power)):
        return None
    omega = float(grid[int(np.nanargmax(power))])
    basis = np.column_stack((np.sin(omega * x), np.cos(omega * x), np.ones_like(x)))
    (a, b, offset), *_rest = np.linalg.lstsq(basis, y, rcond=None)
    return [float(np.hypot(a, b)), omega, float(np.arctan2(b, a)), float(offset)]


def _part(size: int, wanted: int) -> Any:
    """*wanted* of *size* points, in order: at random, so that no frequency is folded onto another."""
    if size <= wanted:
        return slice(None)
    return np.sort(np.random.default_rng(SEED).choice(size, wanted, replace=False))


def _frequencies(x: np.ndarray, distinct: int) -> tuple[float, float]:
    """The angular frequencies the points can show: half a period over the range, to two points a period.

    Beyond the second a sine goes through any points at all.
    """
    spread = float(np.ptp(x))
    return np.pi / spread, np.pi * (distinct - 1) / spread


def _limits(entry: Mapping[str, Any], frequencies: tuple[float, float]) -> tuple[np.ndarray, np.ndarray]:
    lower, upper = np.full(len(entry["params"]), -np.inf), np.full(len(entry["params"]), np.inf)
    for name, turn in (("omega", 1.0), ("f0", 2.0 * np.pi)):
        if name in entry["params"]:
            index = entry["params"].index(name)
            lower[index], upper[index] = frequencies[0] / turn, frequencies[1] / turn
    return lower, upper


def _outside(entry: Mapping[str, Any], params: np.ndarray, x: np.ndarray) -> bool:
    """A peak or a step whose middle the data never reach: its tail stands in for some simpler curve."""
    if entry["category"] not in ("Peak functions", "Sigmoidal curves"):
        return False
    middle = next((i for i, name in enumerate(entry["params"]) if name in ("mu", "x0", "center")), None)
    return middle is not None and not x.min() <= params[middle] <= x.max()


def _reason_not_to_try(entry: Mapping[str, Any], x: np.ndarray, max_parameters: int, distinct: int) -> str:
    count = len(entry["params"])
    if count > max_parameters:
        return f"more than {max_parameters} parameters"
    if x.size <= count + 2 or distinct <= count:
        return "too few points"
    code = str(entry.get("code", ""))
    if x.min() < 0.0 and (any(piece in code for piece in _POSITIVE_X) or entry["name"] == "Michaelis-Menten"):
        return "not defined for negative x"
    if x.min() <= 0.0 <= x.max() and entry["name"] in ("Reciprocal", "Inverse temperature linear"):
        return "not defined at x = 0"
    return ""


def autofit(
    x: Any, y: Any, sigma: Any = None, *,
    families: Sequence[str] = (POLYNOMIALS, PERIODIC, SEEDED),
    max_parameters: int = DEFAULT_MAX_PARAMETERS, score: str = AICC,
    max_points: int = RANKED_POINTS, max_iterations: int = DEFAULT_MAX_ITERATIONS,
    search_draws: int = SEARCH_DRAWS, x_name: str = "x", y_name: str = "y",
    should_stop: Callable[[], bool] | None = None, progress: list[int] | None = None,
    on_ranking: Callable[[AutofitResult], None] | None = None,
) -> AutofitResult:
    """Fit every model of *families* with at most *max_parameters* to (x, y) and rank them by *score*.

    *sigma*: each point's error. Rows with a missing value (or an error that is not positive) are left out.
    A series longer than *max_points* (0: no limit) is ranked on that many of its points, drawn at random.
    *progress* is a [done, total] kept up to date; *on_ranking* is given the
    ranking so far about once a second, on the thread that computes. Raises Stopped when *should_stop* says so.
    """
    if score not in SCORES:
        raise ValueError(f"Unknown score {score!r}.")
    x, y = np.asarray(x, dtype=float).ravel(), np.asarray(y, dtype=float).ravel()
    good = np.isfinite(x) & np.isfinite(y)
    if sigma is not None:
        sigma = np.asarray(sigma, dtype=float).ravel()
        good &= np.isfinite(sigma) & (sigma > 0.0)
        sigma = sigma[good]
    x, y = x[good], y[good]
    order = np.argsort(x, kind="stable")
    x, y = x[order], y[order]
    sigma = None if sigma is None else sigma[order]
    distinct = int(np.unique(x).size)
    available = int(x.size)
    frequencies = _frequencies(x, distinct) if distinct > 1 else (0.0, 0.0)
    part = _part(x.size, max_points or x.size)
    x, y, sigma = x[part], y[part], None if sigma is None else sigma[part]
    if x.size < 4 or distinct < 3:
        raise ValueError("Autofit needs at least four points, at three different x.")

    chosen = models(families)
    if progress is not None:
        progress[:] = [0, len(chosen)]
    found: list[tuple[Candidate, np.ndarray]] = []

    def ranking() -> AutofitResult:
        # Copies: the next ranking writes its own differences and weights.
        candidates = sorted((replace(candidate) for candidate, _values in found), key=lambda c: (c.score, c.parameters))
        suggested = _suggest(candidates, score)
        return AutofitResult(x_name, y_name, score, int(x.size), sigma is not None, available, candidates,
                             list(skipped), suggested, x, y, sigma)

    reported = time.monotonic()
    skipped: list[tuple[str, str]] = []
    # Exact data leave only rounding: below this every model is as exact as another, and the simplest is suggested.
    size = float(np.sqrt(np.mean(np.square(y)))) or 1.0
    exact = 1e-9 * size
    floor = y.size * exact ** 2 if sigma is None else float(np.sum(np.square(exact / sigma)))
    for done, entry in enumerate(chosen, 1):
        if should_stop is not None and should_stop():
            raise Stopped("Autofit was stopped.")
        reason = _reason_not_to_try(entry, x, max_parameters, distinct)
        if not reason:
            try:
                candidate, values = _fitted(entry, x, y, sigma, score, floor, frequencies, max_iterations,
                                            search_draws, should_stop)
            except Stopped:
                raise
            except Exception as error:  # one model that cannot be fitted is a line in the report, not the end
                reason = str(error) or type(error).__name__
            else:
                same = _same_curve(values, found, y, exact)
                if same:
                    reason = f"the same curve as {same}"
                else:
                    found.append((candidate, values))
        if reason:
            skipped.append((entry["name"], reason))
        if progress is not None:
            progress[0] = done
        if on_ranking is not None and found and done < len(chosen) and time.monotonic() - reported >= REPORT_EVERY:
            on_ranking(ranking())
            reported = time.monotonic()
    return ranking()


def _fitted(entry: Mapping[str, Any], x: np.ndarray, y: np.ndarray, sigma: np.ndarray | None, score: str,
            floor: float, frequencies: tuple[float, float],
            max_iterations: int, search_draws: int, should_stop: Callable[[], bool] | None) -> tuple[Candidate, np.ndarray]:
    model = library.numeric(entry)
    count = len(entry["params"])
    lower, upper = _limits(entry, frequencies)
    family = family_of(entry)
    few = _part(x.size, SEARCH_POINTS)
    x_few, y_few = x[few], y[few]
    if family == PERIODIC:
        start = sine_start(x_few, y_few, *frequencies)
        if start is not None and entry["name"] == "Damped sine":
            start = _damped_start(model, x_few, y_few, start)
    elif family == SEARCHED:
        with np.errstate(all="ignore"):  # most random tries overflow somewhere: that is how they are ruled out
            start, *_rest = monte_carlo_p0(
                model, x_few, y_few, np.clip(_scaled_start(entry, x, y), lower, upper), lower, upper,
                iterations=search_draws, seed=SEED,
                should_continue=None if should_stop is None else lambda _done, _best: not should_stop())
        if should_stop is not None and should_stop():
            raise Stopped("Autofit was stopped.")
    else:
        start = library.function_class(entry["name"]).initial_guess(x, y)
    if start is None or not np.all(np.isfinite(start)):
        raise ValueError("no starting values could be read off the data")

    with np.errstate(all="ignore"):
        fit = fit_engine.fit_curve(model, x, y, np.asarray(start, dtype=float), lower, upper, sigma=sigma,
                                   max_nfev=max_iterations, should_stop=should_stop)
    if not np.all(np.isfinite(fit.fit_values)) or not np.all(np.isfinite(fit.params)):
        raise ValueError("the fit did not give finite values")
    if entry["name"] in ("Exponential decay", "Exponential growth") and fit.params[1] < 0.0:
        raise ValueError("the data go the other way")
    misfit = max(float(fit.metrics["ss_res"] if sigma is None else fit.metrics["chi2"]), floor)
    dof = x.size - count
    total = float(np.sum(np.square(y - y.mean())))
    squares = float(fit.metrics["ss_res"])
    r2 = 1.0 - squares / total if total > 0.0 else math.nan
    problem = ""
    near = 1e-6 * (np.abs(fit.params) + 1e-300)
    if not fit.success:
        problem = "did not converge: try more iterations"
    elif np.any(np.abs(fit.params - lower) <= near) or np.any(np.abs(fit.params - upper) <= near):
        problem = "a parameter is at its limit"
    elif not np.all(np.isfinite(fit.std)):
        problem = "the data do not fix every parameter"
    elif _outside(entry, fit.params, x):
        problem = "its middle is outside the data"
    value = criterion(score, misfit=misfit, points=x.size, parameters=count, weighted=sigma is not None)
    if score != REDUCED_CHI2 and ("omega" in entry["params"] or "f0" in entry["params"]):
        # The best of many frequencies fits noise too: the gain expected from trying that many is taken back.
        value += 2.0 * math.log(max(frequencies[1] / frequencies[0] / 2.0, 1.0))
    candidate = Candidate(
        name=entry["name"], family=family, parameters=count, labels=list(entry["labels"]), params=fit.params,
        std=fit.std, score=value, chi2=misfit, reduced_chi2=misfit / dof, r2=r2,
        adjusted_r2=1.0 - (1.0 - r2) * (x.size - 1) / dof, problem=problem)
    return candidate, fit.fit_values


def _damped_start(model: Callable[..., np.ndarray], x: np.ndarray, y: np.ndarray, sine: list[float]) -> list[float]:
    """The sine's start with the decay rate that suits it best, the amplitude and phase solved for each."""
    _amplitude, omega, _phase, _offset = sine
    best: tuple[float, list[float]] = (math.inf, [])
    for rate in np.array([-3.0, -1.0, 0.1, 1.0, 3.0, 10.0]) / float(np.ptp(x)):
        fading = np.exp(-rate * x)
        basis = np.column_stack((fading * np.sin(omega * x), fading * np.cos(omega * x), np.ones_like(x)))
        (a, b, offset), *_rest = np.linalg.lstsq(basis, y, rcond=None)
        start = [float(np.hypot(a, b)), omega, float(np.arctan2(b, a)), float(rate), float(offset)]
        misfit = float(np.sum(np.square(y - model(x, np.asarray(start)))))
        if misfit < best[0]:
            best = (misfit, start)
    return best[1]


def _scaled_start(entry: Mapping[str, Any], x: np.ndarray, y: np.ndarray) -> np.ndarray:
    """The declared values moved to the data's scale, by what each parameter is: where the search looks around."""
    spread, height = float(np.ptp(x)) or 1.0, float(np.ptp(y)) or 1.0
    places = {"x0", "x_", "mu", "center", "x_shift", "location", "rise_midpoint", "fall_midpoint"}
    widths = {"sigma", "gamma", "width", "w", "sigma_left", "sigma_right", "lam", "eta", "theta", "K_half"}
    rates = {"k", "k1", "k2", "d", "rise_steepness", "fall_steepness", "D"}
    start = []
    for name, declared in zip(entry["params"], entry["values"]):
        # Lognormal's mu is in log x, and a Weibull's k and an exponential survival's lam are not what they look like.
        if name in places and not (name == "mu" and "log(" in entry["code"]):
            start.append(float(x.mean()))
        elif name == "k" and "Weibull" in entry["name"]:
            start.append(float(declared))
        elif name in rates or (name == "lam" and entry["name"] == "Exponential survival"):
            start.append(3.0 / spread)
        elif name in widths and not (name == "sigma" and "log(" in entry["code"]):
            start.append(spread / 5.0)
        elif name in ("A", "span", "Vmax", "Qmax", "plateau_span", "A1", "A2", "Y0"):
            start.append(height)
        elif name in ("offset", "bottom"):
            start.append(float(y.min()))
        elif name == "omega":
            start.append(4.0 * np.pi / spread)
        elif name == "f0":
            start.append(2.0 / spread)
        else:
            start.append(float(declared))
    return np.asarray(start)


def _same_curve(values: np.ndarray, found: Sequence[tuple[Candidate, np.ndarray]], y: np.ndarray, exact: float) -> str:
    """The model already found that draws the same curve with no more parameters ("" when none does)."""
    for candidate, other in found:
        noise = float(np.sqrt(np.mean(np.square(y - other))))
        if float(np.sqrt(np.mean(np.square(values - other)))) <= 1e-3 * noise + exact:
            return candidate.name
    return ""


def _suggest(candidates: list[Candidate], score: str) -> int | None:
    """Fill the differences and weights; the index of the simplest among the models as good as the best."""
    usable = [candidate for candidate in candidates if not candidate.problem]
    if not candidates:
        return None
    best = min((usable or candidates), key=lambda c: c.score).score
    for candidate in candidates:
        candidate.delta = candidate.score - best
    if score != REDUCED_CHI2 and usable:
        likelihood = [math.exp(-0.5 * candidate.delta) for candidate in usable]
        for candidate, value in zip(usable, likelihood):
            candidate.weight = value / sum(likelihood)
    if not usable:
        return None
    as_good = [c for c in usable if c.delta <= (0.0 if score == REDUCED_CHI2 else AS_GOOD)]
    chosen = min(as_good, key=lambda c: (c.parameters, c.score))
    return next(i for i, candidate in enumerate(candidates) if candidate is chosen)
