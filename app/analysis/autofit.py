"""Autofit: the library's models tried on one curve and ranked by fit and number of parameters.

Plain arrays in, a ranking out: no Qt, no repository. Each model starts from values read off the data (its
estimator, a periodogram for the sine) or, when asked, from a Monte Carlo search, and is fitted by
app.analysis.fit. The score charges each model for its parameters: chi-squared (or the sum of squares) alone
always prefers the model with more of them. Among the models the score cannot tell apart, the one with
fewest parameters is suggested. Asked for, the models are tried combined with a straight line too
(app.analysis.autofit_combined).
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

from app.analysis import Stopped, autofit_combined, autofit_learned
from app.analysis import fit as fit_engine
from app.functions import library
from app.plugin_api.functions.monte_carlo import monte_carlo_p0

POLYNOMIALS, PERIODIC, SEEDED, SEARCHED = "Polynomials", "Periodic", "Curves and peaks", "Monte Carlo"
LEARNED = "Machine learning (scikit-learn)"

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
#: Seconds a model may take, its search and its fit: some special functions are sums computed point by point.
MODEL_SECONDS = 20.0
#: The highest order of a special function looked for.
MOST_ORDER = 20.0
#: Seconds between two provisional rankings.
REPORT_EVERY = 1.0
#: A longer series is ranked on this many of its points, drawn at random: a million points took two minutes, and
#: the differences between models are as plain on ten thousand. The Fit window then reads them all.
RANKED_POINTS = 10_000

#: The groups of the library a search can be asked for, by category, in the order they are offered. Not among them:
#: NIST's reference problems (one data set's model each), the waveforms (they jump) and the polynomials of a degree
#: to fit, which are the plain ones written differently. The last is not the library's: see autofit_learned.
GROUPS: tuple[str, ...] = (
    "Basic functions", "Periodic functions", "Growth and saturation", "Sigmoidal curves", "Peak functions",
    "Statistical distributions", "Reliability models", "Adsorption and surface", "Semiconductor and process",
    "Special functions", "Physical laws", LEARNED)
DEFAULT_GROUPS: tuple[str, ...] = GROUPS[:5]
#: The special functions and laws that wave, at a rate k: kept to what the points can show, and charged, as the sine.
_WAVES = frozenset({
    "Sine integral", "Cosine integral", "Fresnel S", "Fresnel C", "Sinc", "Airy Ai", "Airy Bi", "Airy Ai′", "Airy Bi′",
    "Bessel J", "Bessel Y", "Spherical Bessel j", "Spherical Bessel y", "Struve H", "Clausen function", "Jacobi sn",
    "Jacobi cn", "Jacobi dn", "Jacobi theta θ₃", "Fabry-Pérot cavity"})
#: The same curve under another name, its parameters written differently: not tried beside the other.
_TWINS = {"Cosine": "Sine", "Gaussian process window": "Gaussian peak", "Normal PDF": "Gaussian peak",
          "Cauchy PDF": "Lorentzian peak", "Tanh sigmoid": "Logistic 4P", "Cauchy CDF": "Arctan sigmoid",
          "Normal CDF": "Error-function sigmoid", "Saturating exponential": "Exponential decay",
          "Poisson yield": "Exponential survival", "Inverse temperature linear": "Reciprocal"}
#: Models that hold x at zero from below (library.py's Max(1e-12, x)): on a negative x they fit a flat piece.
_POSITIVE_X = ("pos(x)", "pos(x*", "pos(k*x", "Max(1.0e-12, x)", "Max(0.0, x)", "Max(1.0e-12, x*")


@dataclass(slots=True)
class Candidate:
    """One model as fitted."""

    name: str
    family: str
    #: None for a learned model, which has no formula: its score, chi2 and R2 are of points left out of the fit.
    parameters: int | None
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
    #: A learned model as fitted.
    estimator: Any = None
    #: A combination with a line, which the library has not: its formula, as a library entry.
    entry: Mapping[str, Any] | None = None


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
                 "Adjusted R2": c.adjusted_r2,
                 "Note": c.problem or ("cross-validated" if c.family == LEARNED else "")} for i, c in enumerate(self.candidates, 1)]
        return pd.DataFrame(rows)

    def quality(self, index: int) -> str:
        """"good" for an excellent fit, as good as the best one; "bad" for a poor one or one with a problem; else ""."""
        candidate = self.candidates[index]
        if candidate.problem:
            return "bad"
        usable = [c for c in self.candidates if not c.problem]
        best = min(usable, key=lambda c: c.score)
        if candidate.adjusted_r2 < POOR_R2 or (
                candidate.reduced_chi2 > POOR_VARIANCE * min(c.reduced_chi2 for c in usable)):
            return "bad"
        # Reduced chi-squared is a ratio: 2 of AIC are this much of it.
        near = AS_GOOD * (best.score / self.points if self.score == REDUCED_CHI2 else 1.0)
        excellent = candidate.reduced_chi2 <= EXCELLENT_CHI2 if self.weighted else candidate.adjusted_r2 >= EXCELLENT_R2
        return "good" if excellent and candidate.score - best.score <= near else ""

    def curve(self, index: int, points: int = 400) -> pd.DataFrame:
        """The model at *index* drawn over the data's range."""
        candidate = self.candidates[index]
        grid = np.linspace(float(self.x.min()), float(self.x.max()), points)
        return pd.DataFrame({"x": grid, "Fit": self.values(index, grid)})

    def values(self, index: int, x: np.ndarray) -> np.ndarray:
        """The model at *index* at *x*."""
        candidate = self.candidates[index]
        if candidate.family == LEARNED:
            return autofit_learned.predict(candidate.name, candidate.estimator, x)
        return evaluate(candidate.entry or candidate.name, x, candidate.params)


def evaluate(model: str | Mapping[str, Any], x: np.ndarray, params: np.ndarray) -> np.ndarray:
    """A library model, by its name or its entry, at *x*."""
    entry = library.get(model) if isinstance(model, str) else model
    values = np.asarray(library.numeric(entry)(x, params), dtype=float)
    return np.broadcast_to(values, x.shape).copy()


#: Adjusted R2 from which a fit can be called excellent, and under which it is poor.
EXCELLENT_R2, POOR_R2 = 0.95, 0.5
#: Reduced chi-squared up to which a fit is as good as the points' errors allow.
EXCELLENT_CHI2 = 1.5
#: Times the best model's residual variance: from here on (twice the distance) a fit is visibly worse.
POOR_VARIANCE = 4.0


def _length(candidate: Candidate) -> float:
    """Its parameters, to put the simplest first: a model without a formula is after every one that has it."""
    return math.inf if candidate.parameters is None else candidate.parameters


def family_of(entry: Mapping[str, Any]) -> str:
    if entry["category"] == LEARNED:
        return LEARNED
    guess = str(entry.get("guess", ""))
    if entry["category"] == "Basic functions" and entry["params"][0] in ("C", "c0", "intercept"):
        return POLYNOMIALS
    if entry["name"] in ("Sine", "Damped sine"):
        return PERIODIC
    return SEEDED if guess else SEARCHED


def always_searched(group: str) -> bool:
    """Whether no model of *group* reads its start off the data: asked for, it is searched by Monte Carlo."""
    return group != LEARNED and all(
        family_of(entry) == SEARCHED for entry in library.entries(ndim=1) if entry["category"] == group)


def models(groups: Sequence[str] = DEFAULT_GROUPS, *, searched: bool = False) -> list[dict]:
    """The library's models of *groups*, those with fewer parameters first.

    Those that only a Monte Carlo search can start are left out of a group that has others, unless *searched*.
    """
    unknown = set(groups) - set(GROUPS)
    if unknown:
        raise ValueError(f"No group of models called {', '.join(sorted(unknown))}.")
    started = {group for group in groups if searched or always_searched(group)}
    chosen = [entry for entry in library.entries(ndim=1)
              if entry["category"] in groups and (entry["category"] in started or family_of(entry) != SEARCHED)]
    names = {entry["name"] for entry in chosen}
    chosen = [entry for entry in chosen if _TWINS.get(entry["name"]) not in names]
    order = (POLYNOMIALS, PERIODIC, SEEDED, SEARCHED)
    chosen = sorted(chosen, key=lambda entry: (len(entry["params"]), order.index(family_of(entry))))
    if LEARNED in groups:
        chosen += [{"name": name, "category": LEARNED, "params": []} for name in autofit_learned.MODELS]
    return chosen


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
    name = _frequency(entry)
    if name:
        index, turn = entry["params"].index(name), 2.0 * np.pi if name == "f0" else 1.0
        # A Bessel function of less than half a turn is a curve of its own: only the top is a limit for it.
        lower[index] = frequencies[0] / turn if name != "k" else 0.0
        upper[index] = frequencies[1] / turn
    if entry["category"] == "Special functions" and "n" in entry["params"]:
        # An order below 0 is infinite at x = 0, and most tries would be lost there.
        index = entry["params"].index("n")
        lower[index], upper[index] = 0.0, MOST_ORDER
    return lower, upper


def _whole_order(entry: Mapping[str, Any], params: np.ndarray) -> float | None:
    """The whole number nearest to the order n of a special function; None when it has none."""
    if entry["category"] != "Special functions" or "n" not in entry["params"]:
        return None
    return float(np.rint(params[entry["params"].index("n")]))


def _library_name(entry: Mapping[str, Any]) -> str:
    """Its name in the library: for a combination, that of the model in it."""
    return str(entry.get("base", entry["name"]))


def _frequency(entry: Mapping[str, Any]) -> str:
    """The parameter that says how fast the model waves, "" when it does not."""
    if entry["category"] == "Periodic functions":
        return next((name for name in ("omega", "f0") if name in entry["params"]), "")
    return "k" if _library_name(entry) in _WAVES else ""


def _outside(entry: Mapping[str, Any], params: np.ndarray, x: np.ndarray) -> bool:
    """A peak or a step whose middle the data never reach: its tail stands in for some simpler curve."""
    if entry["category"] not in ("Peak functions", "Sigmoidal curves"):
        return False
    middle = next((i for i, name in enumerate(entry["params"]) if name in ("mu", "x0", "center")), None)
    return middle is not None and not x.min() <= params[middle] <= x.max()


def _reason_not_to_try(entry: Mapping[str, Any], x: np.ndarray, max_parameters: int, distinct: int) -> str:
    if entry["category"] == LEARNED:
        return "too few points" if x.size < autofit_learned.FEWEST_POINTS else ""
    count = len(entry["params"])
    if count > max_parameters:
        return f"more than {max_parameters} parameters"
    if x.size <= count + 2 or distinct <= count:
        return "too few points"
    code = str(entry.get("code", ""))
    if x.min() < 0.0 and (any(piece in code for piece in _POSITIVE_X) or _library_name(entry) == "Michaelis-Menten"):
        return "not defined for negative x"
    if x.min() <= 0.0 <= x.max() and _library_name(entry) in ("Reciprocal", "Inverse temperature linear"):
        return "not defined at x = 0"
    return ""


def autofit(
    x: Any, y: Any, sigma: Any = None, *,
    groups: Sequence[str] = DEFAULT_GROUPS,
    searched: bool = False, combined: bool = False,
    max_parameters: int = DEFAULT_MAX_PARAMETERS, score: str = AICC,
    max_points: int = RANKED_POINTS, max_iterations: int = DEFAULT_MAX_ITERATIONS,
    search_draws: int = SEARCH_DRAWS, x_name: str = "x", y_name: str = "y",
    should_stop: Callable[[], bool] | None = None, progress: list[int] | None = None,
    on_ranking: Callable[[AutofitResult], None] | None = None,
) -> AutofitResult:
    """Fit every model of *groups* (see models) with at most *max_parameters* to (x, y) and rank them by *score*.

    *sigma*: each point's error. Rows with a missing value (or an error that is not positive) are left out.
    A series longer than *max_points* (0: no limit) is ranked on that many of its points, drawn at random.
    *combined*: each model with a shape of its own is tried multiplied by a straight line and added to one too.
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

    chosen = models(groups, searched=searched)
    if combined:
        shapes = [entry for entry in chosen if family_of(entry) not in (POLYNOMIALS, LEARNED)]
        learned = [entry for entry in chosen if entry["category"] == LEARNED]
        chosen = [entry for entry in chosen if entry["category"] != LEARNED] + [
            {**entry, "name": autofit_combined.name_of(entry["name"], form), "base": entry["name"], "form": form}
            for entry in shapes for form in autofit_combined.FORMS] + learned
    if progress is not None:
        progress[:] = [0, len(chosen)]
    found: list[tuple[Candidate, np.ndarray]] = []

    def ranking() -> AutofitResult:
        # Copies: the next ranking writes its own differences and weights.
        candidates = sorted((replace(candidate) for candidate, _values in found), key=lambda c: (c.score, _length(c)))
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
            end = time.monotonic() + MODEL_SECONDS

            def enough(end: float = end) -> bool:
                return time.monotonic() > end or (should_stop is not None and should_stop())

            try:
                if entry["category"] == LEARNED:
                    candidate, values = _learned(entry["name"], x, y, sigma, score, floor, enough)
                elif "form" in entry:
                    alone = next((c for c, _values in found if c.name == entry["base"]), None)
                    candidate, values = _with_line(entry, alone, x, y, sigma, score, floor, frequencies, max_parameters,
                                                   max_iterations, search_draws, enough)
                    if score != REDUCED_CHI2:  # as for the frequencies: the best of many combinations fits noise too
                        candidate.score += 2.0 * math.log(sum("form" in other for other in chosen))
                else:
                    candidate, values = _fitted(entry, x, y, sigma, score, floor, frequencies, max_iterations,
                                                search_draws, enough)
            except Stopped:
                if should_stop is not None and should_stop():
                    raise
                reason = f"too slow: stopped after {MODEL_SECONDS:g} s"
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


def _start(entry: Mapping[str, Any], model: Callable[..., np.ndarray], x: np.ndarray, y: np.ndarray,
           lower: np.ndarray, upper: np.ndarray, frequencies: tuple[float, float], search_draws: int,
           should_stop: Callable[[], bool] | None) -> Any:
    """Where to start the fit: from a periodogram, a Monte Carlo search or the model's estimator; None when it has none."""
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
    return start


def _fitted(entry: Mapping[str, Any], x: np.ndarray, y: np.ndarray, sigma: np.ndarray | None, score: str,
            floor: float, frequencies: tuple[float, float],
            max_iterations: int, search_draws: int, should_stop: Callable[[], bool] | None,
            start: np.ndarray | None = None) -> tuple[Candidate, np.ndarray]:
    """*start*: where the fit starts from, when it is known; else it is read off the data, or searched."""
    model = library.numeric(entry)
    count = len(entry["params"])
    lower, upper = _limits(entry, frequencies)
    family = family_of(entry)
    if start is None:
        start = _start(entry, model, x, y, lower, upper, frequencies, search_draws, should_stop)
    else:
        start = np.clip(start, lower, upper)
    if start is None or not np.all(np.isfinite(start)):
        raise ValueError("no starting values could be read off the data")

    with np.errstate(all="ignore"):
        fit = fit_engine.fit_curve(model, x, y, np.asarray(start, dtype=float), lower, upper, sigma=sigma,
                                   max_nfev=max_iterations, should_stop=should_stop)
    whole = _whole_order(entry, fit.params)
    if whole is not None:
        # An order is a whole number in most uses, and next to one is not as good: at x = 0 J0 is 1, J0.001 is 0.
        index = entry["params"].index("n")
        fixed = np.arange(count) == index
        with np.errstate(all="ignore"):
            rounded = fit_engine.fit_curve(model, x, y, np.where(fixed, whole, fit.params), lower, upper, fixed,
                                           sigma=sigma, max_nfev=max_iterations, should_stop=should_stop)
        of = "ss_res" if sigma is None else "chi2"
        if rounded.metrics[of] <= fit.metrics[of] * (1.0 + AS_GOOD / x.size):
            fit = rounded
            fit.std[index] = 0.0
    if not np.all(np.isfinite(fit.fit_values)) or not np.all(np.isfinite(fit.params)):
        raise ValueError("the fit did not give finite values")
    if _library_name(entry) in ("Exponential decay", "Exponential growth") and fit.params[entry["params"].index("k")] < 0.0:
        raise ValueError("the data go the other way")
    misfit = max(float(fit.metrics["ss_res"] if sigma is None else fit.metrics["chi2"]), floor)
    dof = x.size - count
    total = float(np.sum(np.square(y - y.mean())))
    squares = float(fit.metrics["ss_res"])
    r2 = 1.0 - squares / total if total > 0.0 else math.nan
    problem = ""
    near = 1e-6 * (np.abs(fit.params) + 1e-300)
    at_limit = (np.abs(fit.params - lower) <= near) | (np.abs(fit.params - upper) <= near)
    if entry["category"] == "Special functions":
        at_limit &= np.array([name != "n" for name in entry["params"]])  # an order of 0 is an answer
    if not fit.success:
        problem = "did not converge: try more iterations"
    elif np.any(at_limit):
        problem = "a parameter is at its limit"
    elif not np.all(np.isfinite(fit.std)):
        problem = "the data do not fix every parameter"
    elif _outside(entry, fit.params, x):
        problem = "its middle is outside the data"
    value = criterion(score, misfit=misfit, points=x.size, parameters=count, weighted=sigma is not None)
    if score != REDUCED_CHI2 and _frequency(entry):
        # The best of many frequencies fits noise too: the gain expected from trying that many is taken back.
        value += 2.0 * math.log(max(frequencies[1] / frequencies[0] / 2.0, 1.0))
    candidate = Candidate(
        name=entry["name"], family=family, parameters=count, labels=list(entry["labels"]), params=fit.params,
        std=fit.std, score=value, chi2=misfit, reduced_chi2=misfit / dof, r2=r2,
        adjusted_r2=1.0 - (1.0 - r2) * (x.size - 1) / dof, problem=problem,
        entry=entry if "base" in entry else None)
    return candidate, fit.fit_values


def _with_line(wanted: Mapping[str, Any], alone: Candidate | None, x: np.ndarray, y: np.ndarray,
               sigma: np.ndarray | None, score: str, floor: float, frequencies: tuple[float, float], max_parameters: int,
               max_iterations: int, search_draws: int,
               should_stop: Callable[[], bool] | None) -> tuple[Candidate, np.ndarray]:
    """A library model combined with a line (*wanted*: its base and its form), the better of the fits from two starts.

    One is the model's own fit, *alone*; the other what its estimator reads once the data's slope is taken away,
    which finds the peak or the wave that the slope hid from it.
    """
    base = library.get(str(wanted["base"]))
    assert base is not None
    names = base["params"]
    starts = [] if alone is None else [dict(zip(names, alone.params))]
    if family_of(base) != SEARCHED:
        level = y - np.polyval(np.polyfit(x - x.mean(), y, 1), x - x.mean())
        lower, upper = _limits(base, frequencies)
        with np.errstate(all="ignore"):
            read = _start(base, library.numeric(base), x, level, lower, upper, frequencies, search_draws, should_stop)
        if read is not None and np.all(np.isfinite(read)):
            starts.append(dict(zip(names, read)))
    if not starts:
        raise ValueError("no starting values could be read off the data")
    entry = autofit_combined.combine(base, str(wanted["form"]), x, starts[0])
    reason = _reason_not_to_try(entry, x, max_parameters, int(np.unique(x).size))
    if reason:
        raise ValueError(reason)
    model = library.numeric(entry)
    every = (x, y, sigma)
    few = _part(x.size, SEARCH_POINTS)  # a long series: which start is the better is seen on a part of it
    x, y, sigma = x[few], y[few], None if sigma is None else sigma[few]
    solved = [autofit_combined.solved_start(entry, model, x, y, sigma, near) for near in starts]
    inside = [name for name in entry["params"] if name not in entry["linear"]]
    if len(inside) == 1:  # one rate: a line beside it moves it far, and trying many costs nothing
        rate = {"k": abs}.get(inside[0], float)  # a decay's or a growth's, positive in both
        tried = [autofit_combined.solved_start(entry, model, x, y, sigma,
                                               {**near, inside[0]: rate(near[inside[0]]) * factor})
                 for near in starts for factor in np.geomspace(0.03, 30.0, 25)]
        unit = 1.0 if sigma is None else sigma
        with np.errstate(all="ignore"):
            solved.append(min((start for start in tried if start is not None), default=None, key=lambda start: float(
                np.nan_to_num(np.sum(np.square((y - model(x, start)) / unit)), nan=np.inf))))
    fits = []
    failed: Exception | None = None
    for start in solved:
        if start is None:
            continue
        try:
            fits.append(_fitted(entry, x, y, sigma, score, floor, frequencies, max_iterations, search_draws,
                                should_stop, start))
        except ValueError as error:
            failed = error
    if not fits:
        raise failed or ValueError("no starting values could be read off the data")
    best = min(fits, key=lambda fit: (bool(fit[0].problem), fit[0].score))
    if x.size == every[0].size:
        return best
    return _fitted(entry, *every, score, floor, frequencies, max_iterations, search_draws, should_stop, best[0].params)


def _learned(name: str, x: np.ndarray, y: np.ndarray, sigma: np.ndarray | None, score: str, floor: float,
             should_stop: Callable[[], bool] | None) -> tuple[Candidate, np.ndarray]:
    """A scikit-learn model, judged by its error on points left out of the fit."""
    estimator, values, left_out = autofit_learned.fit(name, x, y, seed=SEED, should_stop=should_stop)
    unit = 1.0 if sigma is None else sigma
    misfit = max(float(np.sum(np.square((y - left_out) / unit))), floor)
    points = x.size
    if score == REDUCED_CHI2:
        value = misfit / points
    else:
        # The error left out already holds AIC's charge of 2 a parameter; without errors the noise is one of them.
        value = misfit if sigma is not None else points * math.log(misfit / points) + 2.0
        if score == BIC:  # charged log(points) instead: for as many parameters as the two errors say it spent
            inside = max(float(np.sum(np.square((y - values) / unit))), floor)
            spent = (misfit - inside if sigma is not None else points * math.log(misfit / inside)) / 2.0
            counted = max(spent, 0.0) + (0.0 if sigma is not None else 1.0)
            value += counted * (math.log(points) - 2.0)
    total = float(np.sum(np.square(y - y.mean())))
    r2 = 1.0 - float(np.sum(np.square(y - left_out))) / total if total > 0.0 else math.nan
    return Candidate(name=name, family=LEARNED, parameters=None, labels=[], params=np.empty(0), std=np.empty(0),
                     score=value, chi2=misfit, reduced_chi2=misfit / points, r2=r2, adjusted_r2=r2,
                     estimator=estimator), values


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
    if entry["category"] == "Physical laws":  # in units of their own, most of them: only what is surely x or y moves
        scales = {"A": height, "offset": float(y.min()), "x0": float(x.mean()), "f0": float(x.mean()),
                  "M": float(x.mean()), "r0": float(x.mean()), "mu": float(x.mean()), "G": spread / 5.0}
        return np.asarray([scales.get(name, float(declared)) for name, declared in zip(entry["params"], entry["values"])])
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
    chosen = min(as_good, key=lambda c: (_length(c), c.score))
    return next(i for i, candidate in enumerate(candidates) if candidate is chosen)
