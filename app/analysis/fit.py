"""Least-squares curve fitting on plain arrays: estimates, errors, inference.

The engine behind the Fit data operation. A model is any callable
``model(x, p) -> y`` - the scanned fit functions, the multi-peak builder, a
user formula - and the result carries everything the report prints:
parameters, standard errors, covariance and correlation, t and p values,
95% confidence intervals and the goodness-of-fit measures.

Nothing here knows about Qt or the repository, so it runs in a test, a
script or a worker thread exactly as it runs behind the dialog.
"""
from __future__ import annotations

import math
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

import numpy as np
from scipy import stats

from app.analysis import Stopped
from app.plugin_api.functions.optimizers import (
    BY_KEY,
    DEFAULT_OPTIMIZER,
    RELATIVE_STEP,
    run_optimizer,
)

Model = Callable[[np.ndarray, np.ndarray], np.ndarray]


@dataclass(slots=True)
class CurveFit:
    """One fitted (or merely evaluated) model."""

    params: np.ndarray
    std: np.ndarray
    cov: np.ndarray
    corr: np.ndarray
    fit_values: np.ndarray
    residual: np.ndarray
    metrics: dict[str, float]
    success: bool
    message: str
    #: Residual degrees of freedom: points minus parameters estimated.
    dof: int
    tvalues: np.ndarray
    pvalues: np.ndarray
    ci_low: np.ndarray
    ci_high: np.ndarray


# ----------------------------------------------------------------------
# Building blocks
# ----------------------------------------------------------------------
def primary_x(value: np.ndarray) -> np.ndarray:
    """The first independent variable of a 1D or 2D model input."""
    arr = np.asarray(value, dtype=float)
    return arr[:, 0] if arr.ndim == 2 else arr


def multi_peak_code(family: str = "Gaussian", count: int = 1, *, tie_width: bool = False,
                    tie_eta: bool = False) -> tuple[str, list[str]]:
    """A sum of *count* Gaussian, Lorentzian or pseudo-Voigt peaks plus an offset, as a SymPy expression of the
    library's form, and its parameters' symbols in order: for each peak its amplitude A1, centre c1, then its width
    w1 unless widths are tied, then its eta1 (pseudo-Voigt) unless tied; then the shared width w and eta when
    tied; the offset last."""
    symbols: list[str] = []
    peaks: list[tuple[str, str, str, str]] = []
    for i in range(1, count + 1):
        symbols += [f"A{i}", f"c{i}"]
        if not tie_width:
            symbols.append(f"w{i}")
        if family == "Pseudo-Voigt" and not tie_eta:
            symbols.append(f"eta{i}")
        peaks.append((f"A{i}", f"c{i}", "w" if tie_width else f"w{i}", "eta" if tie_eta else f"eta{i}"))
    if tie_width:
        symbols.append("w")
    if family == "Pseudo-Voigt" and tie_eta:
        symbols.append("eta")
    symbols.append("offset")
    terms = []
    for amp, centre, width, eta in peaks:
        gauss = f"exp(-(x - {centre})**2/(2*pos({width})**2))"
        lorentz = f"(0.5*pos({width}))**2/((x - {centre})**2 + (0.5*pos({width}))**2)"
        if family == "Gaussian":
            terms.append(f"{amp}*{gauss}")
        elif family == "Lorentzian":
            terms.append(f"{amp}*{lorentz}")
        else:
            share = f"Min(1.0, Max(0.0, {eta}))"
            terms.append(f"{amp}*({share}*{lorentz} + (1 - {share})*{gauss})")
    return " + ".join([*terms, "offset"]), symbols


def multi_peak_model(
    family: str = "Gaussian",
    count: int = 1,
    *,
    tie_width: bool = False,
    tie_eta: bool = False,
) -> Model:
    """multi_peak_code as numpy: f(x, p), p its parameters in order."""
    from app.functions import library

    code, symbols = multi_peak_code(family, count, tie_width=tie_width, tie_eta=tie_eta)
    function = library.numeric({"name": f"Multi {family} ({count})", "kind": "expression", "code": code,
                                "params": symbols, "ndim": 1})

    def model(x_or_xy: np.ndarray, p: np.ndarray) -> np.ndarray:
        return function(primary_x(x_or_xy), p)

    model.jacobian = lambda x_or_xy, p: function.jacobian(primary_x(x_or_xy), p)  # type: ignore[attr-defined]
    return model


def analytic_jacobian(model: Model, x: np.ndarray, p: np.ndarray, rows: int | None = None) -> np.ndarray | None:
    """The model's own derivatives at *p*, when it has them, or None.

    An expression model - a library function, a stored SymPy function, the
    multi-peak builder - carries ``model.jacobian(x, p)``, SymPy's derivative
    of the formula with respect to each parameter. None when the model has
    none (a code function), or it fails, or gives a shape other than *rows*
    by the parameters, or anything not finite: the caller then takes finite
    differences.
    """
    jacobian = getattr(model, "jacobian", None)
    if jacobian is None:
        return None
    params = np.asarray(p, dtype=float)
    try:
        with np.errstate(all="ignore"):
            value = jacobian(x, params)
    except Exception:
        return None
    if value is None:
        return None
    matrix = np.asarray(value, dtype=float)
    if matrix.ndim != 2 or matrix.shape[1] != params.size or (rows is not None and matrix.shape[0] != rows):
        return None
    return matrix if np.all(np.isfinite(matrix)) else None


def model_jacobian(model: Model, x: np.ndarray, p: np.ndarray) -> np.ndarray:
    """Derivative of the model with respect to each parameter: analytic when it can, else central differences.

    The step is relative to each parameter (RELATIVE_STEP): the absolute
    1e-6 it used to have for anything below 1 was larger than a parameter of
    1e-7, and the NIST Hahn1 errors came out with no correct digit.
    """
    params = np.asarray(p, dtype=float)
    base = np.asarray(model(x, params), dtype=float)
    exact = analytic_jacobian(model, x, params, base.size)
    if exact is not None:
        return exact
    jac = np.empty((base.size, params.size), dtype=float)
    for col in range(params.size):
        value = float(params[col])
        step = RELATIVE_STEP * (abs(value) if value != 0.0 else 1.0)
        p_plus = params.copy(); p_plus[col] += step
        p_minus = params.copy(); p_minus[col] -= step
        jac[:, col] = (
            np.asarray(model(x, p_plus), dtype=float) - np.asarray(model(x, p_minus), dtype=float)
        ) / (2.0 * step)
    return jac


def residual_jacobian(model: Model, x: np.ndarray, p: np.ndarray) -> np.ndarray:
    """Jacobian of the residuals (target - model): the model's, negated."""
    return -model_jacobian(model, x, p)


def weights_sigma(data: np.ndarray) -> np.ndarray:
    """Relative weights: each residual divided by the size of its target."""
    return np.maximum(np.abs(data), np.nanmedian(np.abs(data)) * 1e-6 + 1e-12).astype(float)


def fit_metrics(target: np.ndarray, fit: np.ndarray, p_count: int) -> dict[str, float]:
    """R2, RMSE, residual sum of squares, AIC and BIC."""
    residual = target - fit
    n = int(target.size)
    ss_res = float(np.nansum(np.square(residual)))
    ss_tot = float(np.nansum(np.square(target - np.nanmean(target))))
    return {
        "rmse": float(np.sqrt(np.nanmean(np.square(residual)))),
        "r2": 1.0 - ss_res / ss_tot if ss_tot > 0.0 else math.nan,
        "ss_res": ss_res,
        "aic": n * math.log(max(ss_res / max(n, 1), 1e-300)) + 2.0 * p_count,
        "bic": n * math.log(max(ss_res / max(n, 1), 1e-300)) + p_count * math.log(max(n, 1)),
    }


def param_uncertainty(
    jac_free: np.ndarray,
    residual: np.ndarray,
    free: np.ndarray,
    n_params: int,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Standard errors, covariance and correlation of the free parameters.

    The usual least-squares estimate: (J'J)^-1 scaled by the residual
    variance. Fixed parameters get NaN everywhere - they have no error.

    (J'J)^-1 is taken through the singular values of J rather than by
    inverting J'J: forming J'J squares the condition number, and with
    parameters of very different sizes (NIST Misra1c: 636 and 0.0002) the
    pseudo-inverse then dropped a direction and reported an error 1e14 times
    too small. Only directions at rounding level are dropped here, as
    SciPy's curve_fit does.
    """
    std = np.full(n_params, np.nan, dtype=float)
    cov_full = np.full((n_params, n_params), np.nan, dtype=float)
    corr_full = np.full((n_params, n_params), np.nan, dtype=float)
    if jac_free.size == 0 or jac_free.shape[1] == 0:
        return std, cov_full, corr_full
    try:
        dof = max(1, residual.size - jac_free.shape[1])
        # Columns to unit length first, then back: on NIST Filip the columns
        # (x^0 ... x^10) differ by ten orders of magnitude and, unscaled, the
        # rounding-level cut below dropped real directions.
        norms = np.linalg.norm(jac_free, axis=0)
        norms[norms == 0.0] = 1.0
        _u, singular, vt = np.linalg.svd(jac_free / norms, full_matrices=False)
        keep = singular > np.finfo(float).eps * max(jac_free.shape) * singular[0]
        singular, vt = singular[keep], vt[keep]
        cov = (vt.T / singular**2) @ vt / np.outer(norms, norms) * float(np.dot(residual, residual) / dof)
    except (np.linalg.LinAlgError, ValueError, IndexError):
        return std, cov_full, corr_full
    free_idx = np.flatnonzero(free)
    cov_full[np.ix_(free_idx, free_idx)] = cov
    std_free = np.sqrt(np.maximum(np.diag(cov), 0.0))
    std[free_idx] = std_free
    denom = np.outer(std_free, std_free)
    with np.errstate(divide="ignore", invalid="ignore"):
        corr = np.divide(cov, denom, out=np.full_like(cov, np.nan), where=denom > 0.0)
    corr_full[np.ix_(free_idx, free_idx)] = corr
    return std, cov_full, corr_full


def parameter_inference(
    params: np.ndarray, std: np.ndarray, dof: int, *, level: float = 0.95
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """t value, two-sided p value (is the parameter zero?) and confidence interval.

    From Student's t with the residual degrees of freedom, as Origin, SPSS
    and statsmodels report them. NaN where a parameter has no error.
    """
    params = np.asarray(params, dtype=float)
    std = np.asarray(std, dtype=float)
    nan = np.full(params.shape, np.nan)
    if dof < 1:
        return nan, nan.copy(), nan.copy(), nan.copy()
    with np.errstate(divide="ignore", invalid="ignore"):
        tvalues = np.where(std > 0, params / std, np.nan)
    pvalues = 2.0 * stats.t.sf(np.abs(tvalues), dof)
    half = stats.t.ppf(0.5 + level / 2.0, dof) * std
    return tvalues, pvalues, params - half, params + half


def confidence_band(
    model: Model,
    x: np.ndarray,
    params: np.ndarray,
    cov: np.ndarray,
    *,
    dof: int,
    residual_variance: float = 0.0,
    level: float = 0.95,
    prediction: bool = False,
) -> tuple[np.ndarray, np.ndarray]:
    """Lower and upper band of the fitted curve at *x* (delta method).

    Confidence: where the true curve lies. Prediction: where a new
    measurement would fall - wider, by the residual variance. Fixed
    parameters (NaN in *cov*) contribute nothing.
    """
    params = np.asarray(params, dtype=float)
    curve = np.asarray(model(x, params), dtype=float)
    gradient = model_jacobian(model, x, params)
    sigma = np.nan_to_num(np.asarray(cov, dtype=float), nan=0.0)
    variance = np.einsum("ij,jk,ik->i", gradient, sigma, gradient)
    if prediction:
        variance = variance + float(residual_variance)
    half = stats.t.ppf(0.5 + level / 2.0, max(int(dof), 1)) * np.sqrt(np.maximum(variance, 0.0))
    return curve - half, curve + half


# ----------------------------------------------------------------------
# The fit
# ----------------------------------------------------------------------
@dataclass(frozen=True, slots=True)
class GlobalLayout:
    """Where each series' parameters sit in a global fit's vector.

    A global fit fits one model to several series at once. A shared
    parameter is one entry for all of them; an unshared one is an entry per
    series. Entries go parameter by parameter: a shared one once, an
    unshared one series by series - the order of the dialog's table.
    """

    shared: tuple[bool, ...]
    n_series: int

    @property
    def index(self) -> np.ndarray:
        """(series, parameter) -> the entry in the global vector."""
        index = np.empty((self.n_series, len(self.shared)), dtype=int)
        position = 0
        for column, shared in enumerate(self.shared):
            if shared:
                index[:, column] = position
                position += 1
            else:
                index[:, column] = np.arange(position, position + self.n_series)
                position += self.n_series
        return index

    @property
    def size(self) -> int:
        return sum(1 if shared else self.n_series for shared in self.shared)

    def entries(self) -> list[tuple[int, int | None]]:
        """(parameter, series) of each entry in order; series None when shared."""
        return [
            (column, None) if shared else (column, series)
            for column, shared in enumerate(self.shared)
            for series in ([None] if shared else range(self.n_series))
        ]

    def expand(self, per_series: np.ndarray) -> np.ndarray:
        """A (series, parameter) table as the global vector; shared from series 0."""
        per_series = np.asarray(per_series)
        return np.array([per_series[series or 0, column] for column, series in self.entries()])


def global_model(model: Model, layout: GlobalLayout) -> Model:
    """*model* over several series at once, for :func:`fit_curve`.

    x is (n, 2): the x value and the series it belongs to (0, 1, ...); each
    series is evaluated with its own parameters picked out of the global
    vector, so fit_curve fits them all - shared and not - in one problem,
    with errors and correlations across series.
    """
    index = layout.index

    def combined(x: np.ndarray, theta: np.ndarray) -> np.ndarray:
        x = np.asarray(x, dtype=float)
        values, series = x[:, 0], x[:, 1].astype(int)
        theta = np.asarray(theta, dtype=float)
        out = np.empty(values.shape[0], dtype=float)
        for number in range(layout.n_series):
            mask = series == number
            if np.any(mask):
                out[mask] = model(values[mask], theta[index[number]])
        return out

    return combined


def fit_separately(
    model: Model,
    layout: GlobalLayout,
    x: np.ndarray,
    target: np.ndarray,
    p0: np.ndarray,
    lower: np.ndarray,
    upper: np.ndarray,
    fixed: np.ndarray,
    sigma: np.ndarray | None = None,
    **options: Any,
) -> tuple[CurveFit, list[CurveFit]]:
    """Fit every series of a stacked (x, series) dataset on its own.

    *layout* has no shared parameter, so a series' parameters are its own
    entries of the global vector (``layout.index[series]``). Each series gets
    its own fit - with its own residual variance, degrees of freedom and
    errors, which a global fit would pool - and the returned CurveFit is the
    same fits laid out as the global vector and the stacked points, which is
    what the dialog's table and its bookkeeping hold. Also returned: the
    per-series fits, in series order.
    """
    if any(layout.shared):
        raise ValueError("fit_separately needs a layout with no shared parameter.")
    x = np.asarray(x, dtype=float)
    target = np.asarray(target, dtype=float)
    series_of_point = x[:, 1].astype(int)
    index = layout.index
    parts: list[CurveFit] = []
    for number in range(layout.n_series):
        mask = series_of_point == number
        entries = index[number]
        parts.append(
            fit_curve(
                model,
                x[mask, 0],
                target[mask],
                np.asarray(p0, dtype=float)[entries],
                np.asarray(lower, dtype=float)[entries],
                np.asarray(upper, dtype=float)[entries],
                np.asarray(fixed, dtype=bool)[entries],
                sigma=None if sigma is None else np.asarray(sigma, dtype=float)[mask],
                **options,
            )
        )

    def stacked(name: str) -> np.ndarray:
        return layout.expand(np.vstack([getattr(part, name) for part in parts]))

    size = layout.size
    cov = np.zeros((size, size))
    corr = np.zeros((size, size))
    for number, part in enumerate(parts):
        square = np.ix_(index[number], index[number])
        cov[square] = part.cov
        corr[square] = part.corr
    fit_values = np.empty(target.size)
    residual = np.empty(target.size)
    for number, part in enumerate(parts):
        mask = series_of_point == number
        fit_values[mask] = part.fit_values
        residual[mask] = part.residual
    combined = CurveFit(
        params=stacked("params"),
        std=stacked("std"),
        cov=cov,
        corr=corr,
        fit_values=fit_values,
        residual=residual,
        metrics={},
        success=all(part.success for part in parts),
        message="; ".join(part.message for part in parts),
        dof=sum(part.dof for part in parts),
        tvalues=stacked("tvalues"),
        pvalues=stacked("pvalues"),
        ci_low=stacked("ci_low"),
        ci_high=stacked("ci_high"),
    )
    return combined, parts


def linear_basis(model: Model, x: np.ndarray, n_params: int) -> np.ndarray | None:
    """The columns g_i(x) when ``model(x, p) == sum(p_i * g_i(x))``, else None.

    Checked, not assumed: the model must be zero at p = 0 and reproduce two
    unrelated parameter vectors from the columns to 1e-9. Polynomials of any
    degree, a line through the origin, a sum of fixed sinusoids pass; a
    model with a parameter inside an exp or a denominator does not.
    """
    if n_params == 0:
        return None
    try:
        with np.errstate(all="ignore"):
            zero = np.asarray(model(x, np.zeros(n_params)), dtype=float)
            basis = np.column_stack(
                [np.asarray(model(x, np.eye(n_params)[i]), dtype=float) for i in range(n_params)]
            )
            if not np.all(np.isfinite(basis)) or np.any(zero != 0.0):
                return None
            rng = np.random.default_rng(0)
            for _ in range(2):
                probe = rng.normal(0.0, 1.0, n_params) * 3.0
                value = np.asarray(model(x, probe), dtype=float)
                expected = basis @ probe
                scale = float(np.max(np.abs(expected))) or 1.0
                if not np.allclose(value, expected, rtol=1e-9, atol=1e-12 * scale):
                    return None
    except (ArithmeticError, ValueError, TypeError, IndexError):
        return None
    return basis


def _solve_linear(
    basis: np.ndarray, target: np.ndarray, free: np.ndarray, p0: np.ndarray, sigma: np.ndarray | None
) -> np.ndarray:
    """The exact least-squares parameters of a linear model, fixed ones kept."""
    rhs = target - basis[:, ~free] @ p0[~free]
    columns = basis[:, free]
    if sigma is not None:
        rhs = rhs / sigma
        columns = columns / sigma[:, None]
    # Columns scaled to unit length first: x^10 and 1 differ by ten orders of
    # magnitude on NIST Filip, and an unscaled solve loses those digits.
    norms = np.linalg.norm(columns, axis=0)
    norms[norms == 0.0] = 1.0
    solution, *_ = np.linalg.lstsq(columns / norms, rhs, rcond=None)
    params = p0.copy()
    params[free] = solution / norms
    return params


def fit_curve(
    model: Model,
    x: np.ndarray,
    target: np.ndarray,
    p0: np.ndarray,
    lower: np.ndarray | None = None,
    upper: np.ndarray | None = None,
    fixed: np.ndarray | None = None,
    *,
    optimise: bool = True,
    optimizer: str = DEFAULT_OPTIMIZER,
    loss: str = "linear",
    max_nfev: int = 800,
    weighted: bool = False,
    sigma: np.ndarray | None = None,
    should_stop: Callable[[], bool] | None = None,
) -> CurveFit:
    """Fit *model* to (x, target) starting from *p0*, or just evaluate it.

    ``optimise=False`` evaluates the model at *p0* as it stands - what the
    dialog's Preview and Apply do - with the errors of every free parameter
    computed at that point, so a hand-tuned curve still gets error bars.

    *should_stop* is polled before every evaluation of the model; when it
    returns True the fit raises :class:`Stopped` - how a fit running in
    the background is stopped.

    *sigma* is each point's own error - an error-bar column - and weighs
    each residual by 1/sigma; it wins over *weighted*, the relative weights
    1/|target| for data that has no errors of its own.
    """
    if optimizer not in BY_KEY:
        # Before the exact linear path too, which never reaches an optimiser.
        raise ValueError(f"Unknown optimizer {optimizer!r}: use one of {', '.join(BY_KEY)}.")
    p0 = np.asarray(p0, dtype=float)
    n_params = p0.size
    lower = np.full(n_params, -np.inf) if lower is None else np.asarray(lower, dtype=float)
    upper = np.full(n_params, np.inf) if upper is None else np.asarray(upper, dtype=float)
    fixed = np.zeros(n_params, dtype=bool) if fixed is None else np.asarray(fixed, dtype=bool)
    target = np.asarray(target, dtype=float)

    free = ~fixed if optimise else np.zeros_like(fixed, dtype=bool)
    if sigma is not None:
        sigma = np.asarray(sigma, dtype=float)
        if sigma.shape != target.shape or not np.all(np.isfinite(sigma) & (sigma > 0.0)):
            raise ValueError("Every point needs a positive, finite error to weight the fit by.")
    elif weighted:
        sigma = weights_sigma(target)
    if not np.any(free):
        p_opt = p0.copy()
        jac_free = np.empty((target.size, 0))
        success = True
        message = (
            "Evaluated at the current parameters."
            if not optimise
            else "All parameters fixed; evaluated model only."
        )
    else:

        def residual_fun(p_free: np.ndarray) -> np.ndarray:
            if should_stop is not None and should_stop():
                raise Stopped("The fit was stopped.")
            p = p0.copy()
            p[free] = p_free
            r = target - model(x, p)
            if sigma is not None:
                r = r / sigma
            return np.asarray(r, dtype=float)

        def residual_jac(p_free: np.ndarray) -> np.ndarray | None:
            # The residuals' Jacobian from the model's analytic one, None to
            # let the optimiser take central differences instead.
            p = p0.copy()
            p[free] = p_free
            exact = analytic_jacobian(model, x, p, target.size)
            if exact is None:
                return None
            jac = -exact[:, free]
            return jac / sigma[:, None] if sigma is not None else jac

        # A model linear in its parameters (any polynomial) has an exact
        # least-squares answer: solved directly, not iterated towards. The
        # optimiser worsened a good start on high-degree polynomials (NIST
        # Filip, degree 10: 7.3 correct digits in, 5.4 out, and none in the
        # errors). Only for plain least squares, and only when the answer
        # respects the bounds; otherwise the optimiser runs as before.
        basis = linear_basis(model, x, n_params) if loss == "linear" else None
        exact = _solve_linear(basis, target, free, p0, sigma) if basis is not None else None
        if exact is not None and np.all(np.isfinite(exact)) and np.all(
            (exact[free] >= lower[free]) & (exact[free] <= upper[free])
        ):
            p_opt = exact
            jac_free = -basis[:, free] if basis is not None else np.empty((target.size, 0))
            success = True
            message = "Linear least squares: the model is linear in its parameters, solved exactly."
        else:
            outcome = run_optimizer(
                optimizer,
                residual_fun,
                p0[free],
                lower[free],
                upper[free],
                max_nfev=max(1, int(max_nfev)),
                loss=loss,
                jacobian=residual_jac if getattr(model, "jacobian", None) is not None else None,
            )
            p_opt = p0.copy()
            p_opt[free] = outcome.params
            # The model's own Jacobian at the optimum - analytic for an
            # expression, central differences otherwise - rather than the
            # one the optimiser last took a step with.
            jac_free = residual_jacobian(model, x, p_opt)[:, free]
            success = bool(outcome.success)
            message = f"{BY_KEY[outcome.optimizer].label}: {outcome.message}"

    fit_values = np.asarray(model(x, p_opt), dtype=float)
    residual = target - fit_values
    uncertainty_free = free.copy()
    if not optimise and n_params:
        uncertainty_free = ~fixed  # a fixed parameter was given, not estimated: no error of its own
        jac_free = residual_jacobian(model, x, p_opt)[:, uncertainty_free]
    estimated = int(np.count_nonzero(uncertainty_free))
    metrics = fit_metrics(target, fit_values, estimated)
    if sigma is None:
        std, cov, corr = param_uncertainty(jac_free, residual, uncertainty_free, n_params)
    else:
        # The weighted problem is the one solved, so its errors come from it:
        # Jacobian and residuals both divided by sigma. (The weighted
        # Jacobian used to meet the unweighted residuals here.)
        std, cov, corr = param_uncertainty(
            jac_free / sigma[:, None], residual / sigma, uncertainty_free, n_params
        )
    dof = int(target.size - estimated)
    tvalues, pvalues, ci_low, ci_high = parameter_inference(p_opt, std, dof)
    if dof > 0:
        metrics["reduced_chi2"] = float(metrics["ss_res"] / dof)
    if sigma is not None:
        # The weighted sum the fit minimised; near 1 per degree of freedom
        # when the errors are honest and the model is right.
        metrics["chi2"] = float(np.sum(np.square(residual / sigma)))
        if dof > 0:
            metrics["chi2_reduced"] = metrics["chi2"] / dof
    return CurveFit(
        params=p_opt,
        std=std,
        cov=cov,
        corr=corr,
        fit_values=fit_values,
        residual=residual,
        metrics=metrics,
        success=success,
        message=message,
        dof=dof,
        tvalues=tvalues,
        pvalues=pvalues,
        ci_low=ci_low,
        ci_high=ci_high,
    )
