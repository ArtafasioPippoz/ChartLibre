"""Searching for parameters at random, when nothing better is available.

Two jobs, and the second is only worth doing because of the first.

A fit needs a starting point.  A function that implements ``initial_guess``
supplies one read off the data, which is always the better answer - it knows
what its own parameters mean.  For the rest, and for a fit the optimiser walks
away from, the alternative is to look: sample the parameter space, keep the
best sum of squares, and hand that to the optimiser.  It is not clever, and
that is the point - it makes no assumption about the model at all, so it works
on the forty-five functions that have no estimator and on user functions this
library has never seen.

``monte_carlo_p0`` is also offered as an optimiser in its own right (see
``app/plugin_api/functions/optimizers.py``).

Drawing every parameter at random is hopeless past two or three of them: a
sine's frequency has to land near the right value *and* its amplitude, phase
and offset near theirs in the same draw, and 20,000 draws of four uniform
numbers almost never do that. Two things make the search work instead:

* the parameters the model is linear in (an amplitude, an offset, a slope)
  are not drawn but solved for, exactly, for every draw of the others - so a
  sine draws only its frequency and phase, and each draw is judged at its
  best amplitude and offset rather than at random ones;
* the best few draws are each polished by a local fit and the best floor
  wins: a draw near the right valley is rarely the lowest draw, but its
  polish is.

Pure numpy: no Qt, no repository, nothing that needs a window to test.
"""
from __future__ import annotations

from collections.abc import Callable
from typing import Any

import numpy as np
from scipy.optimize import least_squares

from app.utils.config import get_constant

# ----------------------------------------------------------------------
# Monte Carlo search
# ----------------------------------------------------------------------

#: Where a parameter has no bound, sampling has to happen somewhere. This is
#: the multiple of the current value used as a range, and the absolute range
#: used when that value is zero. Wide enough to escape a bad guess, narrow
#: enough that the samples are not all useless.
UNBOUNDED_SPAN: float = get_constant("unbounded_span", 10.0)


def _sampling_bounds(
    p0: np.ndarray,
    lower: np.ndarray,
    upper: np.ndarray,
    widen: float = 1.0,
) -> tuple[np.ndarray, np.ndarray]:
    """Return finite bounds to sample between.

    An infinite bound cannot be sampled from uniformly, so it is replaced by a
    window around the current value. This is why bounds are worth setting: a
    parameter with real limits is searched where the answer is, and one
    without is searched near wherever it happens to start. *widen* multiplies
    that window (see the rounds of :func:`monte_carlo_search`).
    """
    low = np.array(lower, dtype=float)
    high = np.array(upper, dtype=float)

    for index in range(p0.size):
        centre = float(p0[index])
        span = (abs(centre) if centre else 1.0) * UNBOUNDED_SPAN * widen
        if not np.isfinite(low[index]):
            low[index] = centre - span
        if not np.isfinite(high[index]):
            high[index] = centre + span
        if low[index] > high[index]:
            low[index], high[index] = high[index], low[index]

    return low, high


def sum_of_squares(
    model: Callable[[np.ndarray, np.ndarray], np.ndarray],
    x: np.ndarray,
    y: np.ndarray,
    params: np.ndarray,
) -> float:
    """Return the residual sum of squares, or infinity when it cannot be had.

    Infinity rather than an exception: a random sample will land on parameters
    a model cannot evaluate - a log of a negative, an overflow - and the search
    has to treat that as "bad, move on" rather than stop.
    """
    try:
        predicted = np.asarray(model(x, params), dtype=float)
    except Exception:
        return np.inf
    if predicted.shape != y.shape:
        return np.inf

    residual = y - predicted
    if not np.all(np.isfinite(residual)):
        return np.inf
    return float(np.sum(residual * residual))


def monte_carlo_p0(
    model: Callable[[np.ndarray, np.ndarray], np.ndarray],
    x: Any,
    y: Any,
    p0: Any,
    lower: Any,
    upper: Any,
    *,
    fixed: Any | None = None,
    iterations: int = 20_000,
    seed: int | None = None,
    should_continue: Callable[[int, float], bool] | None = None,
) -> tuple[np.ndarray, float, int]:
    """Search a model's parameters against ``y``; see :func:`monte_carlo_search`."""
    # Not an unconditional .ravel(): a 2-variable surface model's x is an
    # (N, 2) array of (x, y) independent columns (see fit_dialog's
    # _split_xy/_is_2d_fit), and flattening that to (2N,) before it ever
    # reaches ``model`` would silently interleave the two columns into one
    # meaningless vector. Only genuinely 1D input is reshaped.
    x_raw = np.asarray(x, dtype=float)
    x_array = x_raw.ravel() if x_raw.ndim <= 1 else x_raw
    y_array = np.asarray(y, dtype=float).ravel()

    def residual(params: np.ndarray) -> np.ndarray:
        predicted = np.asarray(model(x_array, params), dtype=float)
        if predicted.shape != y_array.shape:
            raise ValueError("The model gives a different number of values than the data.")
        return y_array - predicted

    return monte_carlo_search(
        residual,
        p0,
        lower,
        upper,
        fixed=fixed,
        iterations=iterations,
        seed=seed,
        should_continue=should_continue,
    )


#: Draws kept for the local polish; the best polished one wins.
POLISHED_DRAWS: int = 8

#: How much wider each round's window is than the one before, where a
#: parameter has no bound: x10, x100, x1000 the first. A round that does not
#: improve the fit ends the search.
WIDENINGS: tuple[float, ...] = (1.0, 10.0, 100.0, 1000.0)

#: The least relative improvement for which a wider round counts as better.
WIDER_IS_BETTER: float = 0.01

#: Relative tolerance of the test that the residual is linear in a parameter.
LINEAR_TOLERANCE: float = 1e-7


def _residual_or_none(residual: Callable[[np.ndarray], Any], params: np.ndarray) -> np.ndarray | None:
    """The residuals at *params*, or None where the model cannot give them.

    None rather than an exception: a random draw will land on parameters a
    model cannot evaluate - a log of a negative, an overflow - and the search
    has to treat that as "bad, move on". A stop request (``Stopped``, a
    BaseException) is not caught.
    """
    try:
        values = np.asarray(residual(np.asarray(params, dtype=float)), dtype=float)
    except Exception:
        return None
    return values if np.all(np.isfinite(values)) else None


def linear_parameters(
    residual: Callable[[np.ndarray], Any],
    low: np.ndarray,
    high: np.ndarray,
    free: np.ndarray,
    rng: np.random.Generator,
) -> list[int]:
    """The free parameters the residuals are linear in, all together.

    Tested, not declared: at two random points of the box each parameter's
    step of h and of 2h must change the residuals by the same amount, and a
    step in all of them at once must equal the sum of the single steps - which
    rules out a product of two of them (A*B is linear in each, not in both).
    """
    points = [rng.uniform(low, high) for _ in range(2)]

    def straight(index: int) -> bool:
        for point in points:
            step = max(1.0, abs(float(point[index])))
            values = []
            for shift in (0.0, step, 2.0 * step):
                moved = point.copy()
                moved[index] += shift
                found = _residual_or_none(residual, moved)
                if found is None:
                    return False
                values.append(found)
            first, second = values[1] - values[0], values[2] - values[1]
            scale = np.max(np.abs(values[0])) + np.max(np.abs(first))
            if not np.any(first) or np.max(np.abs(first - second)) > LINEAR_TOLERANCE * scale:
                return False
        return True

    chosen = [int(index) for index in np.flatnonzero(free) if straight(int(index))]
    for point in points:
        base = _residual_or_none(residual, point)
        steps = rng.uniform(0.5, 1.5, len(chosen))
        together = point.copy()
        together[chosen] += steps
        joint = _residual_or_none(residual, together)
        if base is None or joint is None:
            return []
        summed = base.copy()
        for index, step in zip(chosen, steps):
            alone = point.copy()
            alone[index] += step
            found = _residual_or_none(residual, alone)
            if found is None:
                return []
            summed += found - base
        scale = np.max(np.abs(base)) + np.max(np.abs(joint - base))
        if np.max(np.abs(joint - summed)) > LINEAR_TOLERANCE * scale:
            return []
    return chosen


def monte_carlo_search(
    residual: Callable[[np.ndarray], Any],
    p0: Any,
    lower: Any,
    upper: Any,
    *,
    fixed: Any | None = None,
    iterations: int = 20_000,
    batch: int = 500,
    seed: int | None = None,
    should_continue: Callable[[int, float], bool] | None = None,
) -> tuple[np.ndarray, float, int]:
    """Search the parameter space at random; return the best found, polished.

    Draws the non-linear parameters in the box, solves the linear ones for
    each draw (see the module docstring), keeps the best POLISHED_DRAWS and
    fits each locally within the bounds. *iterations* is a budget of
    evaluations of the model per round: a draw with two linear parameters
    costs three.

    A parameter with both bounds is drawn between them, and only there. One
    without is drawn in a window around its value (``_sampling_bounds``):
    half the draws uniformly, half evenly over its orders of magnitude, so a
    frequency started at 50 still reaches 1. When the answer may lie outside
    the window, the search goes round again in one ten times wider
    (WIDENINGS), for as long as each round improves the fit by WIDER_IS_BETTER.

    Returns ``(parameters, sum_of_squares, draws)``. The current values are
    among the candidates, so the result is never worse than what was started
    with.

    ``should_continue(done, best)`` is called every *batch* draws and
    returning False stops the drawing (the polish still runs). Fixed
    parameters are held at their given values and never drawn or moved: the
    user fixed them, and a search that moved them anyway would be answering a
    different question.
    """
    start = np.asarray(p0, dtype=float).ravel()
    held = (
        np.zeros(start.size, dtype=bool)
        if fixed is None
        else np.asarray(fixed, dtype=bool).ravel()
    )
    free = ~held
    lower_array = np.asarray(lower, dtype=float).ravel()
    upper_array = np.asarray(upper, dtype=float).ravel()

    def cost(params: np.ndarray) -> float:
        found = _residual_or_none(residual, params)
        return np.inf if found is None else float(found @ found)

    if not np.any(free) or start.size == 0:
        return start, cost(start), 0

    low, high = _sampling_bounds(start, lower_array, upper_array)
    rng = np.random.default_rng(seed)
    centre = np.where(start != 0.0, np.abs(start), 1.0)
    linear = linear_parameters(residual, low, high, free, rng)
    drawn = [int(index) for index in np.flatnonzero(free) if int(index) not in linear]

    def solve_linear(params: np.ndarray) -> tuple[np.ndarray, float]:
        """*params* with its linear parameters at their least-squares best."""
        if not linear:
            return params, cost(params)
        base = params.copy()
        base[linear] = 0.0
        at_zero = _residual_or_none(residual, base)
        if at_zero is None:
            return params, np.inf
        columns = []
        for index in linear:
            unit = base.copy()
            unit[index] = 1.0
            found = _residual_or_none(residual, unit)
            if found is None:
                return params, np.inf
            columns.append(found - at_zero)
        try:
            solved = np.linalg.lstsq(np.column_stack(columns), -at_zero, rcond=None)[0]
        except np.linalg.LinAlgError:
            return params, np.inf
        result = base.copy()
        result[linear] = np.clip(solved, lower_array[linear], upper_array[linear])
        if np.array_equal(result[linear], solved):
            remaining = at_zero + np.column_stack(columns) @ solved
            return result, float(remaining @ remaining)
        return result, cost(result)

    candidates: list[tuple[float, np.ndarray]] = [(cost(start), start.copy())]
    if linear:
        solved_start, solved_cost = solve_linear(start.copy())
        candidates.append((solved_cost, solved_start))
    # What "no better" is measured against: a round that gains less than a
    # millionth of a millionth of where the search started has found the floor.
    floor = 1e-12 * min((score for score, _params in candidates if np.isfinite(score)), default=0.0)

    unbounded = [index for index in drawn
                 if not (np.isfinite(lower_array[index]) and np.isfinite(upper_array[index]))]
    draws = max(1, int(iterations) // (len(linear) + 1))
    done = 0
    best: tuple[np.ndarray, float] | None = None
    for widen in WIDENINGS if unbounded else WIDENINGS[:1]:
        low, high = _sampling_bounds(start, lower_array, upper_array, widen)
        drawn_so_far = done
        stopped = False
        while done - drawn_so_far < draws:
            this_batch = min(batch, draws - (done - drawn_so_far))
            rows = rng.uniform(low[drawn], high[drawn], size=(this_batch, len(drawn)))
            _draw_magnitudes(rows, drawn, unbounded, centre, low, high, UNBOUNDED_SPAN * widen, rng)
            for row in rows:
                candidate = start.copy()
                candidate[drawn] = row
                candidate, score = solve_linear(candidate)
                if np.isfinite(score):
                    candidates.append((score, candidate))
            candidates.sort(key=lambda pair: pair[0])
            del candidates[POLISHED_DRAWS:]
            done += this_batch
            if should_continue is not None and not should_continue(done, candidates[0][0]):
                stopped = True
                break

        found = _polish_best(residual, candidates, free, lower_array, upper_array, cost)
        gained = best is None or found[1] < best[1] * (1.0 - WIDER_IS_BETTER) - floor
        if best is None or found[1] < best[1]:
            best = found
        if stopped or not gained:
            break
        # The polished best goes into the next, wider round, so a round never
        # loses what the narrower one found.
        candidates = [(best[1], best[0].copy())]

    assert best is not None
    return best + (done,)


def _draw_magnitudes(
    rows: np.ndarray,
    drawn: list[int],
    unbounded: list[int],
    centre: np.ndarray,
    low: np.ndarray,
    high: np.ndarray,
    span: float,
    rng: np.random.Generator,
) -> None:
    """Redraw half the rows' unbounded parameters evenly over their magnitudes.

    From the value / span to the value x span, either sign, inside the window:
    a uniform draw in a window from -500 to 500 almost never lands near 1, and
    one in every few decades here does.
    """
    half = rows.shape[0] // 2
    for index in unbounded:
        column = drawn.index(index)
        magnitude = centre[index] * np.exp(rng.uniform(-np.log(span), np.log(span), half))
        sign = np.where(rng.random(half) < 0.5, -1.0, 1.0)
        value = np.clip(sign * magnitude, low[index], high[index])
        rows[:half, column] = value


def _polish_best(
    residual: Callable[[np.ndarray], Any],
    candidates: list[tuple[float, np.ndarray]],
    free: np.ndarray,
    lower: np.ndarray,
    upper: np.ndarray,
    cost: Callable[[np.ndarray], float],
) -> tuple[np.ndarray, float]:
    """Fit each candidate locally over its free parameters; the lowest wins."""
    best_score, best = candidates[0]
    sizes = [found.size for _score, params in candidates
             if (found := _residual_or_none(residual, params)) is not None]
    if not sizes:
        return best, best_score
    low, high = lower[free], upper[free]

    for _score, params in candidates:
        def free_residual(values: np.ndarray, params: np.ndarray = params) -> np.ndarray:
            full = params.copy()
            full[free] = values
            found = _residual_or_none(residual, full)
            # A huge, finite residual steers the local fit away from where the
            # model cannot be evaluated; least_squares stops on a NaN.
            return found if found is not None else np.full(sizes[0], 1e150)

        try:
            result = least_squares(free_residual, np.clip(params[free], low, high),
                                   bounds=(low, high), max_nfev=50 * int(np.count_nonzero(free)))
        except Exception:
            continue
        polished = params.copy()
        polished[free] = result.x
        score = cost(polished)
        if score < best_score:
            best_score, best = score, polished
    return best, best_score
