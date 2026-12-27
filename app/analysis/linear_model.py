"""Least-squares models of a designed experiment, the way JMP's Fit Model reports them.

No Qt here: the Fit Model dialog runs :func:`fit_models` on a worker thread.

A model is a list of *terms* over the factors: ``("A",)`` a main effect,
``("A", "B")`` an interaction, ``("A", "A")`` a quadratic. Continuous factors
are coded to -1..+1 between their low and high (the design's, or else the
data's own range), so every estimate is half the effect over that range and
estimates of different factors compare directly - JMP's scaled estimates.
Nominal factors enter with sum-to-zero contrasts, one estimate per level but
the last, which is minus the sum of the others.

Each response gets, like JMP's report:

- the parameter estimates, with standard error, t ratio and p-value;
- the effect tests (type III, one F test per term, all its levels at once);
- the analysis of variance of the whole model, and the summary of fit
  (RSquare, RSquare Adj, root mean square error, mean, observations);
- the lack-of-fit test, when replicated runs give a pure error to test
  against;
- the predicted values and residuals, raw and studentized.

``reduce`` drops terms backwards, the least significant first, until every
term left has p <= alpha - never a term a higher-order one still contains
(A stays while A*B or A*A is in the model).
"""
from __future__ import annotations

from app.functions import safe_formula
import json
import math
import warnings
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from typing import Any, cast

import numpy as np
import pandas as pd

from app.analysis import Stopped
from app.analysis.models import PICKLED, Feature, SavedModel
from app.utils.coercion import column_of, to_numbers
from app.utils.config import get_constant

CONTINUOUS = "continuous"
NOMINAL = "nominal"

Term = tuple[str, ...]


@dataclass(frozen=True, slots=True)
class Factor:
    """A factor: its column, its modelling type, and (continuous) the range coded to -1..+1."""

    name: str
    kind: str = CONTINUOUS
    low: float | None = None
    high: float | None = None


@dataclass(slots=True)
class ModelSpec:
    factors: list[Factor]
    responses: list[str]
    terms: list[Term]
    reduce: bool = False
    alpha: float = 0.05
    #: How the responses are modelled - JMP's personalities: "standard"
    #: (least squares), "stepwise", "glm", "nominal" (logistic), "ordinal".
    personality: str = "standard"
    #: Stepwise: "backward" (drop) or "forward" (add) - see :data:`STEPWISE`.
    direction: str = "backward"
    #: Generalized linear model: the response's distribution - see :data:`FAMILIES`.
    family: str = "normal"
    #: Generalized regression: the penalty - see :data:`PENALTIES`.
    penalty: str = "lasso"
    #: Least squares: how the parameter estimates' standard errors are found - see :data:`STD_ERRORS`.
    std_errors: str = "classical"
    #: With ``std_errors == "cluster"``: the column whose values name the clusters of rows.
    cluster: str = ""
    #: Proportional hazard (the response is the time): the column holding 1 for an event seen and 0 for a
    #: censored row ("" for none), and the column whose values each have their own baseline hazard.
    event: str = ""
    strata: str = ""
    #: Mixed model: the column whose values each have a random intercept, and the continuous factor with a
    #: random slope besides ("" for none).
    group: str = ""
    slope: str = ""


@dataclass(slots=True)
class ResponseFit:
    """One response's model and report."""

    response: str
    terms: list[Term]
    removed: list[Term]
    estimates: pd.DataFrame
    effect_tests: pd.DataFrame
    anova: pd.DataFrame
    summary: dict[str, float]
    lack_of_fit: pd.DataFrame | None
    rows: pd.Index
    predicted: pd.Series
    residuals: pd.Series
    studentized: pd.Series
    coding: dict[str, tuple[float, float]] = field(default_factory=dict)
    #: The prediction profile: for each continuous factor in the model, the
    #: predicted response from -1 to +1 coded with the others at their centre
    #: (nominal ones at their most frequent level), and its 95% confidence
    #: band. Columns Factor, Coded, Value, Predicted, Lower, Upper.
    profile: pd.DataFrame = field(default_factory=pd.DataFrame)
    #: The fitted model as a SavedModel (least squares only, so far): keep it, or score new rows with it.
    model: Any = None
    #: A note for the report when the model cannot test anything (no error
    #: degrees of freedom, say).
    note: str = ""
    #: The personality that fitted this, and how its whole-model table and
    #: its tests' p-values are titled (an ANOVA and Prob > F for least
    #: squares, a likelihood-ratio test and Prob > ChiSq for the others).
    personality: str = "standard"
    whole_title: str = "Analysis of variance"
    p_column: str = "Prob > F"
    #: A categorical response's levels, in the order modelled; the first is
    #: the one whose probability the predictions give.
    levels: list[str] = field(default_factory=list)
    #: The effect tests' column the effects are ranked and charted by:
    #: LogWorth, or for a penalized fit (no p-values) the standardized size.
    importance_column: str = "LogWorth"
    #: A categorical response's ROC curves (Level, FPR, TPR), their areas, and its
    #: confusion matrix (actual by most probable level) - AN-19.
    roc: pd.DataFrame = field(default_factory=pd.DataFrame)
    auc: dict[str, float] = field(default_factory=dict)
    confusion: pd.DataFrame | None = None
    #: Least squares: tests of the residuals - heteroskedasticity, autocorrelation, functional form,
    #: normality - as Test, Statistic, Prob, Note.
    diagnostics: pd.DataFrame = field(default_factory=pd.DataFrame)
    #: What the standard errors in the estimates are ("" for the classical ones).
    std_errors_note: str = ""
    #: Proportional hazard: the survival curves (Curve, Time, Survival).
    curves: pd.DataFrame = field(default_factory=pd.DataFrame)
    #: Mixed model: the variance components (Component, Variance, Std Dev, Share of total) and each group's
    #: predicted random effects (Group, Intercept, Slope).
    components: pd.DataFrame = field(default_factory=pd.DataFrame)
    random_effects: pd.DataFrame = field(default_factory=pd.DataFrame)


#: The personalities: key, name as JMP names it.
PERSONALITIES: tuple[tuple[str, str], ...] = (
    ("standard", "Standard Least Squares"),
    ("stepwise", "Stepwise"),
    ("glm", "Generalized Linear Model"),
    ("nominal", "Nominal Logistic"),
    ("ordinal", "Ordinal Logistic"),
    ("generalized", "Generalized Regression"),
    ("cox", "Proportional Hazard"),
    ("mixed", "Mixed Model"),
    ("repeated", "Repeated Measures"),
    ("manova", "MANOVA"),
    ("gee", "Generalized Estimating Equations"),
)
#: Generalized regression's penalties (JMP's estimation methods), its strength chosen by cross-validation.
PENALTIES: tuple[tuple[str, str], ...] = (
    ("lasso", "Lasso"),
    ("ridge", "Ridge"),
    ("elastic", "Elastic Net"),
)
#: Folds of the cross-validation that chooses the penalty.
CV_FOLDS = get_constant("fit_model_cv_folds", 5)
#: Generalized linear model families, each with its canonical link (log for Gamma).
FAMILIES: tuple[tuple[str, str], ...] = (
    ("normal", "Normal"),
    ("binomial", "Binomial"),
    ("poisson", "Poisson"),
    ("gamma", "Gamma"),
    ("negbin", "Negative binomial"),
    ("zip", "Zero-inflated Poisson"),
    ("zinb", "Zero-inflated negative binomial"),
)
#: The families of counts fitted by their own likelihoods rather than as a GLM.
COUNT_FAMILIES = frozenset({"negbin", "zip", "zinb"})
#: How a least-squares fit's standard errors are found: the classical ones, the heteroskedasticity-consistent
#: ones (HC1, HC3: a robust choice for small samples), or clustered on a column's values.
STD_ERRORS: tuple[tuple[str, str], ...] = (
    ("classical", "Classical"),
    ("HC1", "Robust (HC1)"),
    ("HC3", "Robust (HC3)"),
    ("cluster", "Clustered"),
)
STEPWISE: tuple[tuple[str, str], ...] = (("backward", "Backward"), ("forward", "Forward"))
#: The personalities whose response is a category rather than a number.
CATEGORICAL_RESPONSE = frozenset({"nominal", "ordinal"})


# ----------------------------------------------------------------------
# Terms
# ----------------------------------------------------------------------


def term_label(term: Term) -> str:
    """How a term reads in a report: A, A*B, A*A."""
    return "*".join(term)


def main_effects(factors: Sequence[Factor]) -> list[Term]:
    return [(f.name,) for f in factors]


def factorial(factors: Sequence[Factor], degree: int = 2) -> list[Term]:
    """Main effects and every interaction up to *degree* factors."""
    from itertools import combinations

    names = [f.name for f in factors]
    terms: list[Term] = []
    for size in range(1, max(1, degree) + 1):
        terms.extend(combinations(names, size))
    return terms


def response_surface(factors: Sequence[Factor]) -> list[Term]:
    """Main effects, two-factor interactions, and the square of each continuous factor."""
    terms = factorial(factors, 2)
    terms.extend((f.name, f.name) for f in factors if f.kind == CONTINUOUS)
    return terms


def _contained(small: Term, big: Term) -> bool:
    """Whether *small* is a lower-order part of *big* (A in A*B, A in A*A)."""
    if len(small) >= len(big):
        return False
    remaining = list(big)
    for name in small:
        if name not in remaining:
            return False
        remaining.remove(name)
    return True


# ----------------------------------------------------------------------
# Fitting
# ----------------------------------------------------------------------


def coding(factor: Factor, values: pd.Series) -> tuple[float, float]:
    """(centre, half range) of a continuous factor: from its low/high, else from the data."""
    numbers = to_numbers(values).dropna()
    low = factor.low if factor.low is not None else (float(numbers.min()) if len(numbers) else 0.0)
    high = factor.high if factor.high is not None else (float(numbers.max()) if len(numbers) else 1.0)
    half = (high - low) / 2.0
    return (low + high) / 2.0, half if half else 1.0


def fit_models(
    frame: pd.DataFrame, spec: ModelSpec, *, should_stop: Callable[[], bool] | None = None
) -> list[ResponseFit]:
    """Fit *spec*'s model to each of its responses in *frame*."""
    if not spec.factors:
        raise ValueError("choose at least one factor")
    if not spec.responses:
        raise ValueError("choose at least one response")
    if not spec.terms:
        raise ValueError("the model has no terms")
    if spec.personality == "manova":
        from app.analysis.repeated import fit_manova

        return [fit_manova(frame, spec)]
    fits = []
    for response in spec.responses:
        if should_stop is not None and should_stop():
            raise Stopped()
        if spec.personality in ("repeated", "gee"):
            from app.analysis.repeated import fit_gee, fit_repeated

            fits.append((fit_gee if spec.personality == "gee" else fit_repeated)(frame, spec, response))
        elif spec.personality == "mixed":
            fits.append(_fit_mixed(frame, spec, response))
        elif spec.personality == "cox":
            fits.append(_fit_cox(frame, spec, response))
        elif spec.personality == "glm" and spec.family in COUNT_FAMILIES:
            fits.append(_fit_counts(frame, spec, response))
        elif spec.personality == "glm":
            fits.append(_fit_glm(frame, spec, response))
        elif spec.personality == "generalized":
            fits.append(_fit_penalized(frame, spec, response))
        elif spec.personality in CATEGORICAL_RESPONSE:
            fits.append(_fit_logistic(frame, spec, response))
        else:
            fits.append(_fit_one(frame, spec, response, should_stop=should_stop))
    return fits


def _check(should_stop: Callable[[], bool] | None) -> None:
    """Raise Stopped when Stop was pressed: called between the slow steps of a fit."""
    if should_stop is not None and should_stop():
        raise Stopped()


@dataclass(slots=True)
class _Prepared:
    """A response's rows, coded, and how each term is spelled in a formula."""

    data: pd.DataFrame
    safe: dict[str, str]
    codes: dict[str, tuple[float, float]]
    factors: dict[str, Factor]

    def piece(self, term: Term) -> str:
        if len(term) == 2 and term[0] == term[1] and self.factors[term[0]].kind == CONTINUOUS:
            return f"I({self.safe[term[0]]}**2)"
        return ":".join(
            self.safe[name] if self.factors[name].kind == CONTINUOUS else f"C({self.safe[name]}, Sum)"
            for name in term
        )

    def formula(self, terms: Sequence[Term]) -> str:
        return "y ~ " + (" + ".join(self.piece(t) for t in terms) if terms else "1")


def _prepare(frame: pd.DataFrame, spec: ModelSpec, response: str, *, categorical: bool) -> _Prepared:
    safe = {f.name: f"x{index}" for index, f in enumerate(spec.factors)}
    data = pd.DataFrame(index=frame.index)
    if categorical:
        data["y"] = frame[response].astype("string")
    else:
        data["y"] = to_numbers(column_of(frame, response))
    codes: dict[str, tuple[float, float]] = {}
    for f in spec.factors:
        if f.kind == CONTINUOUS:
            centre, half = coding(f, column_of(frame, f.name))
            codes[f.name] = (centre, half)
            data[safe[f.name]] = (to_numbers(column_of(frame, f.name)) - centre) / half
        else:
            data[safe[f.name]] = frame[f.name].astype("string")
    data = data.dropna()
    if len(data) < 2:
        raise ValueError(f"{response}: fewer than two complete rows")
    return _Prepared(data, safe, codes, {f.name: f for f in spec.factors})


def _fit_one(frame: pd.DataFrame, spec: ModelSpec, response: str, *,
             should_stop: Callable[[], bool] | None = None) -> ResponseFit:
    """Least squares - standard, or stepwise backward or forward; *should_stop* polled between its steps."""
    import statsmodels.formula.api as smf

    prep = _prepare(frame, spec, response, categorical=False)
    data, piece = prep.data, prep.piece
    stepwise = spec.personality == "stepwise" or spec.reduce
    terms = [tuple(t) for t in spec.terms]
    removed: list[Term] = []

    if stepwise and spec.direction == "forward":
        # Forward: from the mean alone, add the most significant term whose
        # lower-order parts are already in, while it is significant.
        chosen: list[Term] = []
        while True:
            candidates = [
                t for t in terms if t not in chosen
                and all(other in chosen for other in terms if _contained(other, t))
            ]
            best: tuple[float, Term] | None = None
            for term in candidates:
                _check(should_stop)
                trial = chosen + [term]
                model = smf.ols(prep.formula(trial), data=data).fit()
                if model.df_resid <= 0:
                    continue
                p = float(_effect_tests(model, trial, piece).iloc[-1]["Prob > F"])
                if np.isfinite(p) and (best is None or p < best[0]):
                    best = (p, term)
            if best is None or best[0] > spec.alpha:
                break
            chosen.append(best[1])
        removed = [t for t in terms if t not in chosen]
        terms = chosen

    while True:
        _check(should_stop)
        model = smf.ols(prep.formula(terms), data=data).fit()
        tests = _effect_tests(model, terms, piece)
        if not stepwise or spec.direction == "forward" or model.df_resid <= 0:
            break
        candidates = [
            (p, t) for t, p in zip(terms, tests["Prob > F"])
            if np.isfinite(p) and p > spec.alpha and not any(_contained(t, other) for other in terms if other != t)
        ]
        if not candidates or len(terms) == 1:
            break
        worst = max(candidates)[1]
        terms.remove(worst)
        removed.append(worst)

    _check(should_stop)
    robust, std_errors_note = _robust_refit(model, prep, terms, spec, frame)
    _check(should_stop)
    estimates = _estimates(robust if robust is not None else model, terms, piece)
    estimates["VIF"] = _vif(model)
    _check(should_stop)
    diagnostics = _diagnostics(model)
    anova, summary = _whole_model(model, column_of(data, "y"))
    lack = _lack_of_fit(model, data, [prep.safe[f.name] for f in spec.factors])
    _check(should_stop)
    try:
        studentized = pd.Series(model.get_influence().resid_studentized_internal, index=data.index)
    except Exception:
        studentized = pd.Series(np.nan, index=data.index)
    _check(should_stop)
    profile = _profile(model, data, spec.factors, prep.safe, prep.codes, terms)
    note = ""
    if model.df_resid <= 0:
        note = "No degrees of freedom are left for error: the model has as many terms as runs, so nothing can be tested. Remove terms, or add runs."
    return ResponseFit(
        response=response,
        terms=terms,
        removed=removed,
        estimates=estimates,
        effect_tests=tests,
        anova=anova,
        summary=summary,
        lack_of_fit=lack,
        rows=data.index,
        predicted=pd.Series(model.fittedvalues, index=data.index),
        residuals=pd.Series(model.resid, index=data.index),
        studentized=studentized,
        coding=prep.codes,
        profile=profile,
        note=note,
        personality=spec.personality,
        diagnostics=diagnostics,
        std_errors_note=std_errors_note,
        model=_kept_linear(response, model, prep, spec, summary),
    )


def _robust_refit(model, prep: _Prepared, terms: list[Term], spec: ModelSpec, frame: pd.DataFrame):
    """The least-squares fit again with the robust or clustered covariance asked for, and a note saying so.

    (None, "") for the classical ones. The estimates are the same; the standard errors, t ratios and
    p-values of the Parameter estimates table come from it. The effect tests and the analysis of
    variance stay the classical ones - the note says so.
    """
    import statsmodels.formula.api as smf

    kind = spec.std_errors
    if kind == "classical" or model.df_resid <= 0:
        return None, ""
    if kind == "cluster":
        if not spec.cluster or spec.cluster not in frame.columns:
            return None, "Clustered standard errors need a column that names the clusters; the classical ones are shown."
        groups = frame.loc[prep.data.index, spec.cluster]
        keep = groups.notna()
        data = prep.data.loc[keep]
        codes = pd.factorize(groups[keep].astype(str))[0]
        if len(set(codes)) < 2:
            return None, "Clustered standard errors need at least two clusters; the classical ones are shown."
        refit = smf.ols(prep.formula(terms), data=data).fit(cov_type="cluster", cov_kwds={"groups": codes})
        dropped = int((~keep).sum())
        note = (f"Standard errors clustered on {spec.cluster} ({len(set(codes))} clusters)"
                + (f"; {dropped} row(s) without a cluster left out" if dropped else ""))
    else:
        refit = smf.ols(prep.formula(terms), data=prep.data).fit(cov_type=cast(Any, kind))
        note = f"Standard errors robust to unequal variances ({kind})"
    return refit, note + "; the effect tests and the analysis of variance are the classical ones."


def _vif(model) -> np.ndarray:
    """Variance inflation factor of each parameter (NaN for the intercept): 1 when the others do not explain it."""
    from statsmodels.stats.outliers_influence import variance_inflation_factor

    exog = np.asarray(model.model.exog, dtype=float)
    names = list(model.params.index)
    out = np.full(len(names), np.nan)
    if exog.shape[1] < 3 or exog.shape[0] <= exog.shape[1]:
        return np.where(np.array(names) == "Intercept", np.nan, 1.0) if exog.shape[1] < 3 else out
    with np.errstate(all="ignore"):
        for index, name in enumerate(names):
            if name != "Intercept":
                out[index] = float(variance_inflation_factor(exog, index))
    return out


def _diagnostics(model) -> pd.DataFrame:
    """Breusch-Pagan, White, Durbin-Watson, Ramsey RESET and Jarque-Bera of one least-squares fit.

    Each as a row: Test, Statistic, Prob, Note. A test the data cannot support (too few rows for the
    White regression, no spread in the residuals) is a note, not an error.
    """
    from statsmodels.stats import diagnostic as diag
    from statsmodels.stats.stattools import durbin_watson, jarque_bera

    rows: list[tuple[str, float, float, str]] = []
    n, k = int(model.nobs), int(len(model.params))
    resid = np.asarray(model.resid, dtype=float)
    exog = np.asarray(model.model.exog, dtype=float)

    def add(name: str, run, note: str = "") -> None:
        try:
            statistic, p_value, extra = run()
            rows.append((name, float(statistic), float(p_value), (extra or note)))
        except Exception as exc:
            rows.append((name, math.nan, math.nan, str(exc) or "not available"))

    spread = float(np.ptp(resid)) if resid.size else 0.0
    if n - k < 1 or spread == 0.0:
        return pd.DataFrame(
            [("Residual diagnostics", math.nan, math.nan, "No residual degrees of freedom or no spread in the residuals.")],
            columns=["Test", "Statistic", "Prob", "Note"],
        )
    add("Breusch-Pagan (equal variances)",
        lambda: (lambda r: (r[0], r[1], "LM test: do the residuals' variances depend on the factors?"))(diag.het_breuschpagan(resid, exog)))
    add("White (equal variances)",
        lambda: (lambda r: (r[0], r[1], "LM test with squares and cross products of the factors."))(diag.het_white(resid, exog)))
    add("Durbin-Watson (autocorrelation)",
        lambda: (durbin_watson(resid), math.nan, "In row order; 2 means no lag-1 correlation; no generic p-value."))
    add("Ramsey RESET (functional form)",
        lambda: (lambda r: (float(np.squeeze(r.fvalue)), float(np.squeeze(r.pvalue)),
                            "F test of fitted^2 and fitted^3 added to the model: is a curve missing?"))(
            diag.linear_reset(model, power=3, test_type="fitted", use_f=True)))
    add("Jarque-Bera (normal residuals)",
        lambda: (lambda r: (r[0], r[1], f"skewness = {r[2]:.3g}; kurtosis = {r[3]:.3g}"))(jarque_bera(resid)))
    return pd.DataFrame(rows, columns=["Test", "Statistic", "Prob", "Note"])


def _fit_penalized(frame: pd.DataFrame, spec: ModelSpec, response: str) -> ResponseFit:
    """Generalized regression: least squares with a Lasso, Ridge or Elastic Net penalty.

    For many factors, or factors that move together, where least squares
    overfits or cannot separate them. The design is the model's own (coded
    factors, sum contrasts), its columns standardized so the penalty treats
    them alike; the penalty's strength is the one that predicts best in
    CV_FOLDS-fold cross-validation. Lasso and Elastic Net set some estimates
    to exactly zero - the terms they leave out; Ridge shrinks all of them.
    Shrunk estimates have no standard errors or p-values: the effects are
    ranked by the size of their standardized estimates instead.
    """
    from patsy.highlevel import dmatrices
    from sklearn.linear_model import ElasticNetCV, LassoCV, RidgeCV
    from sklearn.model_selection import KFold

    prep = _prepare(frame, spec, response, categorical=False)
    terms = [tuple(t) for t in spec.terms]
    # return_type="dataframe": pandas frames, whatever patsy's annotations say.
    y_frame, x_frame = cast(Any, dmatrices(prep.formula(terms), prep.data, return_type="dataframe"))
    y = y_frame.iloc[:, 0].to_numpy(float)
    design = x_frame.drop(columns=["Intercept"], errors="ignore")
    if design.shape[1] == 0 or len(y) < CV_FOLDS + 2:
        raise ValueError(f"{response}: too few rows or terms for a penalized fit")
    x = design.to_numpy(float)
    mean, scale = x.mean(axis=0), x.std(axis=0)
    scale[scale == 0] = 1.0
    standard = (x - mean) / scale
    folds = KFold(CV_FOLDS, shuffle=True, random_state=0)
    if spec.penalty == "ridge":
        model = cast(Any, RidgeCV(alphas=np.logspace(-4, 4, 81), cv=folds)).fit(standard, y)
        alpha, l1_ratio = float(model.alpha_), 0.0
    elif spec.penalty == "elastic":
        model = cast(Any, ElasticNetCV)(l1_ratio=[0.1, 0.3, 0.5, 0.7, 0.9, 0.95, 1.0], cv=folds, max_iter=20000,
                                        random_state=0).fit(standard, y)
        alpha, l1_ratio = float(model.alpha_), float(model.l1_ratio_)
    else:
        model = LassoCV(cv=folds, max_iter=20000, random_state=0).fit(standard, y)
        alpha, l1_ratio = float(model.alpha_), 1.0
    standardized = np.asarray(model.coef_, dtype=float)
    coefficients = standardized / scale
    intercept = float(model.intercept_ - np.sum(coefficients * mean))
    predicted = pd.Series(intercept + x @ coefficients, index=prep.data.index)
    residuals = pd.Series(y, index=prep.data.index) - predicted
    zero = np.isclose(standardized, 0.0)

    # Each design column to its term, and its label as the other personalities spell it.
    slices = {name: span for name, span in x_frame.design_info.term_name_slices.items() if name != "Intercept"}
    offset = 1 if "Intercept" in x_frame.columns else 0
    labels, effect_rows = ["Intercept"], []
    names = list(design.columns)
    column_term: dict[int, str] = {}
    for term in terms:
        span = slices.get(_patsy_name(prep.piece(term)))
        if span is None:
            continue
        columns = range(span.start - offset, span.stop - offset)
        label = term_label(term)
        for column in columns:
            levels = [part.split("[S.", 1)[1].rstrip("]") for part in names[column].split(":") if "[S." in part]
            column_term[column] = label + ("[" + ",".join(levels) + "]" if levels else "")
        sizes = standardized[list(columns)]
        effect_rows.append((label, len(columns), int(np.count_nonzero(~np.isclose(sizes, 0.0))),
                            float(np.sqrt(np.sum(sizes ** 2)))))
    labels += [column_term.get(column, names[column]) for column in range(len(names))]
    estimates = pd.DataFrame({
        "Term": labels,
        "Estimate": [intercept, *coefficients],
        "Standardized": [np.nan, *standardized],
        "Zeroed": ["", *("Yes" if flag else "" for flag in zero)],
    })
    tests = pd.DataFrame(effect_rows, columns=["Term", "DF", "Nonzero", "Std Magnitude"])
    tests = tests.sort_values("Std Magnitude", ascending=False, kind="stable").reset_index(drop=True)
    tests["LogWorth"] = np.nan
    removed = [term for term, row in zip(terms, effect_rows) if row[2] == 0]

    total = float(np.sum((y - y.mean()) ** 2))
    error = float(np.sum(residuals.to_numpy() ** 2))
    nonzero = int(np.count_nonzero(~zero))
    anova = pd.DataFrame([("Model", nonzero, total - error), ("Error", len(y) - nonzero - 1, error),
                          ("C. Total", len(y) - 1, total)], columns=["Source", "DF", "Sum of Squares"])
    # The penalty's own judge: R² of predictions made for rows held out of the fit.
    from sklearn.model_selection import cross_val_predict

    held_out = cross_val_predict(_fixed_penalty(spec.penalty, alpha, l1_ratio), standard, y, cv=folds)
    summary = {
        "RSquare": 1.0 - error / total if total > 0 else math.nan,
        "RSquare (cross-validated)": 1.0 - float(np.sum((y - held_out) ** 2)) / total if total > 0 else math.nan,
        "Root Mean Square Error": math.sqrt(error / max(len(y) - nonzero - 1, 1)),
        "Penalty (alpha)": alpha,
        "L1 ratio": l1_ratio,
        "Nonzero parameters": float(nonzero),
        "Mean of Response": float(y.mean()),
        "Observations": float(len(y)),
    }
    return ResponseFit(
        response=response, terms=[t for t in terms if t not in removed], removed=removed,
        estimates=estimates, effect_tests=tests, anova=anova, summary=summary, lack_of_fit=None,
        rows=prep.data.index, predicted=predicted, residuals=residuals,
        studentized=pd.Series(np.nan, index=prep.data.index), coding=prep.codes,
        note=("Penalized estimates, shrunk towards zero by the penalty that predicted best in cross-validation: "
              "they have no standard errors or p-values. The effects are ranked by the size of their "
              "standardized estimates."),
        personality="generalized", whole_title="Model fit", importance_column="Std Magnitude",
    )


def _fixed_penalty(penalty: str, alpha: float, l1_ratio: float):
    """The plain estimator at the penalty cross-validation chose."""
    from sklearn.linear_model import ElasticNet, Lasso, Ridge

    if penalty == "ridge":
        return Ridge(alpha=alpha)
    if penalty == "elastic":
        return ElasticNet(alpha=alpha, l1_ratio=l1_ratio, max_iter=20000)
    return Lasso(alpha=alpha, max_iter=20000)


def _chi_square_table(rows: list[tuple[str, int, float, float]], statistic: str) -> pd.DataFrame:
    tests = pd.DataFrame(rows, columns=["Term", "DF", statistic, "Prob > ChiSq"])
    tests["LogWorth"] = -np.log10(tests["Prob > ChiSq"].clip(lower=1e-300))
    return tests


def _whole_model_test(llf: float, llnull: float, df: int) -> pd.DataFrame:
    """JMP's Whole Model Test: the likelihood ratio of the model against the intercept alone."""
    from scipy import stats

    chi2 = max(2.0 * (llf - llnull), 0.0)
    p = float(stats.chi2.sf(chi2, df)) if df > 0 else math.nan
    return pd.DataFrame(
        [("Difference", df, llf - llnull, chi2, p), ("Full", math.nan, -llf, math.nan, math.nan),
         ("Reduced", math.nan, -llnull, math.nan, math.nan)],
        columns=["Model", "DF", "-LogLikelihood", "Chi-Square", "Prob > ChiSq"],
    )


def _fit_cox(frame: pd.DataFrame, spec: ModelSpec, response: str) -> ResponseFit:
    """Proportional hazard: *response* is the time to the event."""
    from app.analysis.cox import fit_cox

    used = {response, spec.event, spec.strata} & {f.name for f in spec.factors}
    if used:
        raise ValueError(f"{', '.join(sorted(used))}: the time, event and strata columns cannot be factors too")
    terms = [tuple(t) for t in spec.terms]
    report = fit_cox(frame, response, spec.event, [(f.name, f.kind != CONTINUOUS) for f in spec.factors], terms,
                     strata_column=spec.strata)
    return ResponseFit(
        response=response, terms=terms, removed=[], estimates=report.estimates,
        effect_tests=_chi_square_table(report.term_tests, "L-R Chi-Square"),
        anova=_whole_model_test(report.llf, report.llnull, report.df), summary=report.summary,
        lack_of_fit=None, rows=report.rows, predicted=report.linear_predictor, residuals=report.martingale,
        studentized=pd.Series(np.nan, index=report.rows), personality="cox", whole_title="Whole model test",
        p_column="Prob > ChiSq", diagnostics=report.diagnostics, curves=report.curves, note=report.note,
    )


def _fit_mixed(frame: pd.DataFrame, spec: ModelSpec, response: str) -> ResponseFit:
    """A linear mixed model by REML: the effects fixed, the group's intercept (and slope) random."""
    from patsy import dmatrix
    from scipy import stats

    from app.analysis.mixed import fit_mixed

    names = {f.name for f in spec.factors}
    if not spec.group:
        raise ValueError("choose the column of the random effect")
    if spec.group == response or spec.group in names:
        raise ValueError(f"{spec.group}: the random effect's column cannot be the response or a factor too")
    prep = _prepare(frame, spec, response, categorical=False)
    if spec.slope and (spec.slope not in names or prep.factors[spec.slope].kind != CONTINUOUS):
        raise ValueError(f"{spec.slope}: a random slope needs a continuous factor of the model")
    groups = column_of(frame, spec.group).reindex(prep.data.index).dropna()
    data = prep.data.loc[groups.index]
    terms = [tuple(t) for t in spec.terms]
    built = dmatrix(prep.formula(terms).split("~", 1)[1], data, return_type="dataframe")
    slope = prep.safe[spec.slope] if spec.slope else ""
    if slope and slope not in built.columns:
        raise ValueError(f"{spec.slope}: add its main effect to give it a random slope")
    report = fit_mixed(data["y"], built, groups, slope)

    slices = dict(built.design_info.term_name_slices)
    labels = {"Intercept": "Intercept"}
    beta = report.params.to_numpy(float)
    term_tests = []
    for term in terms:
        span = slices.get(_patsy_name(prep.piece(term)))
        if span is None:
            continue
        for column in built.columns[span]:
            levels = [part.split("[S.", 1)[1].rstrip("]") for part in column.split(":") if "[S." in part]
            labels[column] = term_label(term) + ("[" + ",".join(levels) + "]" if levels else "")
        part = beta[span]
        chi2 = float(part @ np.linalg.solve(report.covariance[span, span], part))
        term_tests.append((term_label(term), len(part), chi2, float(stats.chi2.sf(chi2, len(part)))))
    z = beta / report.errors.to_numpy(float)
    estimates = pd.DataFrame({
        "Term": [labels.get(c, c) for c in built.columns], "Estimate": beta,
        "Std Error": report.errors.to_numpy(float), "z Ratio": z, "Prob > |z|": 2.0 * stats.norm.sf(np.abs(z)),
    })
    return ResponseFit(
        response=response, terms=terms, removed=[], estimates=estimates,
        effect_tests=_chi_square_table(term_tests, "Wald Chi-Square"), anova=report.tests,
        summary=report.summary, lack_of_fit=None, rows=data.index, predicted=report.fitted,
        residuals=report.residuals, studentized=report.residuals / report.summary["Root Mean Square Error"],
        coding=prep.codes, personality="mixed", whole_title="Random effects tests", p_column="Prob > ChiSq",
        components=report.components, random_effects=report.random_effects, note=report.note,
    )


def check_family(y: Any, family: str, response: str) -> None:
    """Refuse a response its distribution cannot give: the fit would run and return nonsense."""
    low, high = float(np.min(y)), float(np.max(y))
    if family == "binomial" and (low < 0 or high > 1):
        raise ValueError(f"{response}: a binomial response lies between 0 and 1")
    if family == "poisson" and low < 0:
        raise ValueError(f"{response}: a Poisson response cannot be negative")
    if family == "gamma" and low <= 0:
        raise ValueError(f"{response}: a gamma response must be above zero")


def _count_fit(model: Any, start: np.ndarray, family: str) -> Any:
    """*model* fitted, from statsmodels' own start and else from the Poisson fit's; an error that says what to
    do when its extra parameter runs off to its limit, as it does when the counts do not need it."""
    extra = {"negbin": ([], [0.1]), "zip": ([-2.0], []), "zinb": ([-2.0], [0.1])}[family]
    own = np.concatenate([extra[0], start, extra[1]])
    for method, params in (("bfgs", None), ("bfgs", own), ("nm", own)):
        try:
            with warnings.catch_warnings(), np.errstate(all="ignore"):
                warnings.simplefilter("ignore")
                result = model.fit(start_params=params, disp=False, maxiter=5000 if method == "nm" else 500,
                                   method=method)
                if np.isfinite(result.llf) and np.isfinite(np.asarray(result.bse, dtype=float)).all():
                    return result
        except (ValueError, np.linalg.LinAlgError):
            continue
    simpler = {"negbin": "Poisson", "zip": "Poisson", "zinb": "Zero-inflated Poisson or Negative binomial"}[family]
    raise ValueError(f"this distribution's extra parameters cannot be estimated: the counts probably do not need "
                     f"them. Use {simpler}")


def _fit_counts(frame: pd.DataFrame, spec: ModelSpec, response: str) -> ResponseFit:
    """Counts that spread more than Poisson's, or hold more zeros: negative binomial (log link, its dispersion
    estimated) and the zero-inflated models, whose extra zeros come with one constant probability."""
    from patsy import dmatrix
    from scipy import stats
    from statsmodels.discrete.count_model import ZeroInflatedNegativeBinomialP, ZeroInflatedPoisson
    from statsmodels.discrete.discrete_model import NegativeBinomial, Poisson

    prep = _prepare(frame, spec, response, categorical=False)
    y = prep.data["y"].to_numpy(float)
    if (y < 0).any() or not np.allclose(y, np.rint(y)):
        raise ValueError(f"{response}: a count is a whole number, zero or more")
    terms = [tuple(t) for t in spec.terms]
    design = dmatrix(prep.formula(terms).split("~", 1)[1], prep.data, return_type="dataframe")
    classes = {"negbin": NegativeBinomial, "zip": ZeroInflatedPoisson, "zinb": ZeroInflatedNegativeBinomialP}
    # The Poisson fit says whether the others were needed.
    start = Poisson(y, design).fit(disp=False)
    result = _count_fit(classes[spec.family](y, design), start.params.to_numpy(float), spec.family)
    params, errors = result.params, result.bse
    slices = dict(design.design_info.term_name_slices)
    covariance = result.cov_params().loc[design.columns, design.columns].to_numpy(float)
    beta = params[design.columns].to_numpy(float)
    labels, term_tests = {"Intercept": "Intercept"}, []
    for term in terms:
        span = slices.get(_patsy_name(prep.piece(term)))
        if span is None:
            continue
        for column in design.columns[span]:
            levels = [part.split("[S.", 1)[1].rstrip("]") for part in column.split(":") if "[S." in part]
            labels[column] = term_label(term) + ("[" + ",".join(levels) + "]" if levels else "")
        part = beta[span]
        chi2 = float(part @ np.linalg.solve(covariance[span, span], part))
        term_tests.append((term_label(term), len(part), chi2, float(stats.chi2.sf(chi2, len(part)))))
    se = errors[design.columns].to_numpy(float)
    z = beta / se
    estimates = pd.DataFrame({"Term": [labels.get(c, c) for c in design.columns], "Estimate": beta,
                              "Std Error": se, "z Ratio": z, "Prob > |z|": 2.0 * stats.norm.sf(np.abs(z))})
    mean = np.asarray(result.predict() if spec.family == "negbin" else result.predict(which="mean"), dtype=float)
    llf = float(result.llf)
    summary = {"Observations": float(len(y)), "Zeros": float((y == 0).sum()), "-2 LogLikelihood": -2.0 * llf,
               "AIC": float(result.aic), "BIC": float(result.bic), "AIC of a Poisson fit": float(start.aic)}
    if "alpha" in params:
        summary["Dispersion (alpha)"] = float(params["alpha"])
    if "inflate_const" in params:
        summary["Share of extra zeros"] = float(1.0 / (1.0 + math.exp(-float(params["inflate_const"]))))
    null = classes[spec.family](y, design[["Intercept"]])
    llnull = float(_count_fit(null, np.array([math.log(max(float(y.mean()), 1e-12))]), spec.family).llf)
    note = "" if result.mle_retvals.get("converged", True) else \
        "The fit did not converge: do not rely on these estimates."
    residuals = pd.Series(y - mean, index=prep.data.index)
    return ResponseFit(
        response=response, terms=terms, removed=[], estimates=estimates,
        effect_tests=_chi_square_table(term_tests, "Wald Chi-Square"),
        anova=_whole_model_test(llf, llnull, design.shape[1] - 1), summary=summary, lack_of_fit=None,
        rows=prep.data.index, predicted=pd.Series(mean, index=prep.data.index), residuals=residuals,
        studentized=pd.Series(np.nan, index=prep.data.index), coding=prep.codes, personality="glm",
        whole_title="Whole model test", p_column="Prob > ChiSq", note=note,
    )


def _fit_glm(frame: pd.DataFrame, spec: ModelSpec, response: str) -> ResponseFit:
    """A generalized linear model: the response's family with its canonical link (log for Gamma)."""
    import statsmodels.api as sm
    import statsmodels.formula.api as smf

    families = {
        "normal": sm.families.Gaussian(),
        "binomial": sm.families.Binomial(),
        "poisson": sm.families.Poisson(),
        "gamma": sm.families.Gamma(link=sm.families.links.Log()),
    }
    prep = _prepare(frame, spec, response, categorical=False)
    check_family(prep.data["y"], spec.family, response)
    terms = [tuple(t) for t in spec.terms]
    model = smf.glm(prep.formula(terms), data=prep.data, family=families.get(spec.family, families["normal"])).fit()
    wald = model.wald_test_terms(skip_single=False, scalar=True).table
    rows = []
    for term in terms:
        name = _patsy_name(prep.piece(term))
        line = wald.loc[name] if name in wald.index else None
        rows.append((term_label(term), int(line["df_constraint"]) if line is not None else 1,
                     float(line["statistic"]) if line is not None else math.nan,
                     float(line["pvalue"]) if line is not None else math.nan))
    estimates = _estimates(model, terms, prep.piece).rename(columns={"t Ratio": "z Ratio", "Prob > |t|": "Prob > |z|"})
    null = smf.glm("y ~ 1", data=prep.data, family=model.family).fit()
    summary = {
        "Observations": float(model.nobs),
        "Deviance": float(model.deviance),
        "Pearson Chi-Square": float(model.pearson_chi2),
        "AIC": float(model.aic),
        "BIC": float(model.bic_llf),
    }
    return ResponseFit(
        response=response, terms=terms, removed=[], estimates=estimates,
        effect_tests=_chi_square_table(rows, "Wald Chi-Square"),
        anova=_whole_model_test(float(model.llf), float(null.llf), int(model.df_model)),
        summary=summary, lack_of_fit=None, rows=prep.data.index,
        predicted=pd.Series(model.fittedvalues, index=prep.data.index),
        residuals=pd.Series(model.resid_deviance, index=prep.data.index),
        studentized=pd.Series(model.resid_pearson, index=prep.data.index),
        coding=prep.codes, profile=_profile(model, prep.data, spec.factors, prep.safe, prep.codes, terms),
        personality="glm", whole_title="Whole model test", p_column="Prob > ChiSq",
    )


def _levels(values: pd.Series) -> list[str]:
    """A categorical response's levels: numerically when they are numbers, else alphabetically."""
    distinct = list(dict.fromkeys(values.astype("string")))
    numbers = to_numbers(pd.Series(distinct))
    if numbers.notna().all():
        return [distinct[i] for i in np.argsort(numbers.to_numpy(), kind="stable")]
    return sorted(distinct)


def _fit_logistic(frame: pd.DataFrame, spec: ModelSpec, response: str) -> ResponseFit:
    """Nominal (binary or multinomial) or ordinal logistic regression, after JMP.

    Each term's test is a likelihood ratio: the model refitted without it.
    Predictions give the probability of the first level.
    """
    import statsmodels.api as sm
    from patsy.highlevel import dmatrix
    from statsmodels.miscmodels.ordinal_model import OrderedModel

    prep = _prepare(frame, spec, response, categorical=True)
    levels = _levels(column_of(prep.data, "y"))
    if len(levels) < 2:
        raise ValueError(f"{response}: a logistic model needs at least two levels")
    terms = [tuple(t) for t in spec.terms]
    ordinal = spec.personality == "ordinal"
    codes = column_of(prep.data, "y").map(dict(zip(levels, range(len(levels))))).astype(int)
    design = cast(Any, dmatrix(prep.formula(terms).split("~", 1)[1], prep.data, return_type="dataframe"))
    slices = design.design_info.term_name_slices

    unstable: list[bool] = []

    def fit(columns: list[str]):
        exog = design[columns]
        if ordinal:
            return OrderedModel(codes, exog.drop(columns=["Intercept"], errors="ignore"), distr="logit").fit(
                method="bfgs", disp=0, maxiter=500)
        model = sm.Logit((codes == 0).astype(int), exog) if len(levels) == 2 else sm.MNLogit(codes, exog)
        try:
            with warnings.catch_warnings(record=True) as caught:
                warnings.simplefilter("always")
                fitted = model.fit(disp=0, maxiter=200)
            # statsmodels 0.15 no longer raises on separation: it warns.
            if not any(issubclass(w.category, _separation_warnings()) for w in caught):
                return fitted
        except (np.linalg.LinAlgError, *_separation_errors()):
            pass
        # The effects separate the levels: Newton's Hessian is singular.
        # As JMP, fit anyway by a gradient method and say it is unstable.
        unstable.append(True)
        return model.fit(method="bfgs", disp=0, maxiter=2000)

    columns = list(design.columns)
    from statsmodels.tools.sm_exceptions import (
        ConvergenceWarning,
        HessianInversionWarning,
    )

    with warnings.catch_warnings():
        # Separation also overflows exp(), logs zeros and leaves the Hessian
        # singular on the way: the report's note says it once, plainly.
        for category in (RuntimeWarning, ConvergenceWarning, HessianInversionWarning):
            warnings.simplefilter("ignore", category)
        return _logistic_report(response, spec, prep, levels, terms, ordinal, codes, design, slices, fit,
                                columns, unstable)


def _separation_warnings() -> tuple[type[Warning], ...]:
    """statsmodels' perfect-separation warning, the only signal from 0.15 on."""
    try:
        from statsmodels.tools.sm_exceptions import PerfectSeparationWarning
    except ImportError:
        return ()
    return (PerfectSeparationWarning,)


def _separation_errors() -> tuple[type[Exception], ...]:
    """statsmodels' perfect-separation error, where the installed version still raises one."""
    try:
        from statsmodels.tools.sm_exceptions import PerfectSeparationError
    except ImportError:
        return ()
    return (PerfectSeparationError,)


def _logistic_report(response, spec, prep, levels, terms, ordinal, codes, design, slices, fit, columns,
                     unstable) -> ResponseFit:
    """The fitted logistic model, its likelihood-ratio tests and its estimates (see _fit_logistic)."""
    from scipy import stats

    full = fit(columns)
    counts = codes.value_counts().to_numpy(dtype=float)
    llnull = float((counts * np.log(counts / counts.sum())).sum())
    width = 1 if ordinal or len(levels) == 2 else len(levels) - 1
    rows = []
    for term in terms:
        span = slices.get(_patsy_name(prep.piece(term)))
        if span is None:
            continue
        dropped = columns[span]
        kept = [c for c in columns if c not in dropped]
        if ordinal and not [c for c in kept if c != "Intercept"]:
            reduced_llf = llnull
        else:
            reduced_llf = float(fit(kept).llf)
        chi2 = max(2.0 * (float(full.llf) - reduced_llf), 0.0)
        df = len(dropped) * width
        rows.append((term_label(term), df, chi2, float(stats.chi2.sf(chi2, df))))

    labels = _labels(columns, terms, prep.piece, slices)
    params, errors, z, p = full.params, full.bse, full.tvalues, full.pvalues
    if isinstance(params, pd.DataFrame):  # multinomial: one column per level after the first
        records = []
        for j, column in enumerate(params.columns):
            level = levels[j + 1]
            for name in params.index:
                records.append((f"{labels.get(name, name)} [{level}]", params.loc[name, column],
                                errors.loc[name, column], z.loc[name, column], p.loc[name, column]))
        estimates = pd.DataFrame(records, columns=["Term", "Estimate", "Std Error", "z Ratio", "Prob > |z|"])
    else:
        names = list(params.index)
        estimates = pd.DataFrame({
            "Term": [labels.get(n, n) for n in names],
            "Estimate": params.to_numpy(), "Std Error": np.asarray(errors), "z Ratio": np.asarray(z),
            "Prob > |z|": np.asarray(p),
        })

    probabilities = np.asarray(full.predict(design[columns].drop(columns=["Intercept"], errors="ignore")
                                            if ordinal else design[columns]))
    first = probabilities if probabilities.ndim == 1 else probabilities[:, 0]
    df_model = len(full.params) - (len(levels) - 1 if ordinal else width)
    llf = float(full.llf)
    summary = {
        "Observations": float(len(codes)),
        "-LogLikelihood": -llf,
        "RSquare (U)": 1 - llf / llnull if llnull else math.nan,
        "AICc": float(-2 * llf + 2 * len(np.ravel(full.params)) * len(codes) / max(len(codes) - len(np.ravel(full.params)) - 1, 1)),
    }
    profile = pd.DataFrame(columns=["Factor", "Coded", "Value", "Predicted", "Lower", "Upper"])
    if not ordinal and len(levels) == 2 and not unstable:
        profile = _probability_profile(full, design, prep, spec.factors, terms)
    note = ("Unstable: the effects separate the response levels (quasi-complete separation), so the "
            "estimates grow without bound and their standard errors mean little. Remove effects - "
            "keep the main effects, say - or add runs." if unstable else "")
    from app.analysis import explain

    matrix = np.column_stack([first, 1.0 - first]) if probabilities.ndim == 1 else probabilities
    actual = np.asarray(levels, dtype=object)[np.asarray(codes, dtype=int)]
    roc_curves, areas = explain.roc(actual, matrix, levels)
    for level, area in areas.items():
        summary[f"AUC ({level})"] = area
    return ResponseFit(
        response=response, terms=terms, removed=[], estimates=estimates,
        effect_tests=_chi_square_table(rows, "L-R Chi-Square"),
        anova=_whole_model_test(llf, llnull, int(df_model)),
        summary=summary, lack_of_fit=None, rows=prep.data.index,
        predicted=pd.Series(first, index=prep.data.index),
        residuals=pd.Series((codes == 0).astype(float).to_numpy() - first, index=prep.data.index),
        studentized=pd.Series(np.nan, index=prep.data.index),
        coding=prep.codes, profile=profile,
        personality=spec.personality, whole_title="Whole model test", p_column="Prob > ChiSq", levels=levels,
        note=note, roc=roc_curves, auc=areas, confusion=explain.confusion(actual, matrix, levels),
    )


def _labels(columns: list[str], terms: list[Term], piece, slices) -> dict[str, str]:
    """Design column names (patsy's) to the report's: A, A*B, Cat[level]."""
    labels = {"Intercept": "Intercept"}
    for term in terms:
        span = slices.get(_patsy_name(piece(term)))
        if span is None:
            continue
        for column in columns[span]:
            label = term_label(term)
            levels = [part.split("[S.", 1)[1].rstrip("]") for part in column.split(":") if "[S." in part]
            labels[column] = label + ("[" + ",".join(levels) + "]" if levels else "")
    return labels


def _probability_profile(model, design: pd.DataFrame, prep: _Prepared, factors, terms) -> pd.DataFrame:
    """A binary logistic model's probability of the first level along each continuous factor."""
    from patsy.build import build_design_matrices

    used = {name for term in terms for name in term}
    held = {prep.safe[f.name]: (0.0 if f.kind == CONTINUOUS else prep.data[prep.safe[f.name]].mode().iloc[0])
            for f in factors}
    grid = np.linspace(-1.0, 1.0, PROFILE_POINTS)
    pieces = []
    for f in factors:
        if f.kind != CONTINUOUS or f.name not in used:
            continue
        new = pd.DataFrame({column: [value] * len(grid) for column, value in held.items()})
        new[prep.safe[f.name]] = grid
        exog = build_design_matrices([design.design_info], new, return_type="dataframe")[0]
        p = np.asarray(model.predict(exog))
        centre, half = prep.codes[f.name]
        pieces.append(pd.DataFrame({"Factor": f.name, "Coded": grid, "Value": centre + grid * half,
                                    "Predicted": p, "Lower": np.nan, "Upper": np.nan}))
    return pd.concat(pieces, ignore_index=True) if pieces else pd.DataFrame(
        columns=["Factor", "Coded", "Value", "Predicted", "Lower", "Upper"])


#: Points along each factor in the prediction profile.
PROFILE_POINTS = get_constant("fit_model_profile_points", 21)


def _profile(model, data: pd.DataFrame, factors: Sequence[Factor], safe: dict[str, str],
             codes: dict[str, tuple[float, float]], terms: list[Term]) -> pd.DataFrame:
    """The predicted response along each continuous factor still in the model, the others held."""
    used = {name for term in terms for name in term}
    held = {}
    for f in factors:
        column = safe[f.name]
        held[column] = 0.0 if f.kind == CONTINUOUS else data[column].mode().iloc[0]
    grid = np.linspace(-1.0, 1.0, PROFILE_POINTS)
    pieces = []
    for f in factors:
        if f.kind != CONTINUOUS or f.name not in used:
            continue
        new = pd.DataFrame({column: [value] * len(grid) for column, value in held.items()})
        new[safe[f.name]] = grid
        with np.errstate(all="ignore"):
            frame = model.get_prediction(new).summary_frame(alpha=0.05)
        centre, half = codes[f.name]
        pieces.append(pd.DataFrame({
            "Factor": f.name,
            "Coded": grid,
            "Value": centre + grid * half,
            "Predicted": frame["mean"].to_numpy(),
            "Lower": frame["mean_ci_lower"].to_numpy(),
            "Upper": frame["mean_ci_upper"].to_numpy(),
        }))
    columns = ["Factor", "Coded", "Value", "Predicted", "Lower", "Upper"]
    return pd.concat(pieces, ignore_index=True) if pieces else pd.DataFrame(columns=columns)


def _patsy_name(piece_text: str) -> str:
    """The name patsy gives the term *piece_text* (it rewrites ``I(x**2)`` as ``I(x ** 2)``)."""
    from patsy.desc import ModelDesc

    return ModelDesc.from_formula("y ~ " + piece_text).rhs_termlist[-1].name()


def _term_slices(model) -> dict[str, slice]:
    """Each formula term's columns among the estimates.

    Read from the formula's design (``data.design_info``, ``data.model_spec``
    from statsmodels 0.15); rebuilt from the
    formula and its data when a model carries none - a statsmodels build or
    a model path that does not keep it ("'PandasData' object has no
    attribute 'design_info'").
    """
    inner = model.model
    info = (getattr(inner.data, "design_info", None) or getattr(inner.data, "model_spec", None)
            or getattr(inner, "design_info", None))
    if info is None:
        from patsy.highlevel import dmatrix

        formula = str(getattr(inner, "formula", "") or "")
        frame = getattr(inner.data, "frame", None)
        if "~" not in formula or frame is None:
            return {}
        info = cast(Any, dmatrix(formula.split("~", 1)[1], frame, return_type="dataframe")).design_info
    return dict(info.term_name_slices)


def _effect_tests(model, terms: list[Term], piece) -> pd.DataFrame:
    """One F test per term, all its estimates at once (type III, sum contrasts).

    A Wald F test that the term's coefficients are all zero: with sum
    contrasts, the type III test anova_lm(typ=3) makes - computed here so
    it needs no more of the model than its estimates and the term's columns.
    """
    slices = _term_slices(model)
    n_params = len(model.params)
    mse = float(model.mse_resid) if model.df_resid > 0 else math.nan
    rows = []
    for term in terms:
        span = slices.get(_patsy_name(piece(term)))
        width = (span.stop - span.start) if span is not None else 1
        if span is None or model.df_resid <= 0:
            rows.append((term_label(term), width, math.nan, math.nan, math.nan))
            continue
        restriction = np.zeros((width, n_params))
        for row, column in enumerate(range(span.start, span.stop)):
            restriction[row, column] = 1.0
        try:
            test = model.f_test(restriction)
            f_ratio, p_value = float(np.squeeze(test.fvalue)), float(np.squeeze(test.pvalue))
        except Exception:
            f_ratio = p_value = math.nan
        rows.append((term_label(term), width, f_ratio * width * mse, f_ratio, p_value))
    tests = pd.DataFrame(rows, columns=["Term", "DF", "Sum of Squares", "F Ratio", "Prob > F"])
    tests["LogWorth"] = -np.log10(tests["Prob > F"].clip(lower=1e-300))
    return tests


def _estimates(model, terms: list[Term], piece) -> pd.DataFrame:
    """The parameter estimates, named by term (and level, for a nominal factor's)."""
    slices = _term_slices(model)
    names = list(model.params.index)
    labels = {"Intercept": "Intercept"}
    for term in terms:
        span = slices.get(_patsy_name(piece(term)))
        if span is None:
            continue
        for column in names[span]:
            label = term_label(term)
            # A nominal factor's level, as patsy names it: C(x2, Sum)[S.Blue]
            levels = [part.split("[S.", 1)[1].rstrip("]") for part in column.split(":") if "[S." in part]
            if levels:
                label += "[" + ",".join(levels) + "]"
            labels[column] = label
    with np.errstate(all="ignore"):
        table = pd.DataFrame(
            {
                "Term": [labels.get(n, n) for n in names],
                "Estimate": model.params.to_numpy(),
                "Std Error": model.bse.to_numpy() if model.df_resid > 0 else np.nan,
                "t Ratio": model.tvalues.to_numpy() if model.df_resid > 0 else np.nan,
                "Prob > |t|": model.pvalues.to_numpy() if model.df_resid > 0 else np.nan,
            }
        )
    return table


def _whole_model(model, y: pd.Series) -> tuple[pd.DataFrame, dict[str, float]]:
    total = float(((y - y.mean()) ** 2).sum())
    error = float(model.ssr)
    df_model, df_error = int(model.df_model), int(model.df_resid)
    model_ss = total - error
    rows = [("Model", df_model, model_ss), ("Error", df_error, error), ("C. Total", df_model + df_error, total)]
    anova = pd.DataFrame(rows, columns=["Source", "DF", "Sum of Squares"])
    with np.errstate(all="ignore"):
        anova["Mean Square"] = anova["Sum of Squares"] / anova["DF"].replace(0, np.nan)
        f = anova.loc[0, "Mean Square"] / anova.loc[1, "Mean Square"] if df_error > 0 else math.nan
    anova["F Ratio"] = [f, math.nan, math.nan]
    anova["Prob > F"] = [float(model.f_pvalue) if df_error > 0 else math.nan, math.nan, math.nan]
    anova.loc[2, "Mean Square"] = math.nan
    summary = {
        "RSquare": float(model.rsquared),
        "RSquare Adj": float(model.rsquared_adj) if df_error > 0 else math.nan,
        "Root Mean Square Error": math.sqrt(error / df_error) if df_error > 0 else math.nan,
        "Mean of Response": float(y.mean()),
        "Observations": float(len(y)),
    }
    return anova, summary


def _lack_of_fit(model, data: pd.DataFrame, factor_columns: list[str]) -> pd.DataFrame | None:
    """Lack of fit against the pure error of replicated runs; None without replicates."""
    groups = data.groupby(factor_columns, dropna=False, sort=False)["y"]
    pure = float(((data["y"] - groups.transform("mean")) ** 2).sum())
    df_pure = int(len(data) - groups.ngroups)
    df_lack = int(model.df_resid) - df_pure
    if df_pure <= 0 or df_lack <= 0:
        return None
    lack = float(model.ssr) - pure
    f = (lack / df_lack) / (pure / df_pure) if pure > 0 else math.inf
    from scipy import stats

    p = float(stats.f.sf(f, df_lack, df_pure)) if math.isfinite(f) else 0.0
    return pd.DataFrame(
        [
            ("Lack Of Fit", df_lack, lack, lack / df_lack, f, p),
            ("Pure Error", df_pure, pure, pure / df_pure, math.nan, math.nan),
            ("Total Error", df_lack + df_pure, float(model.ssr), float(model.ssr) / (df_lack + df_pure), math.nan, math.nan),
        ],
        columns=["Source", "DF", "Sum of Squares", "Mean Square", "F Ratio", "Prob > F"],
    )


def ranked_effects(effects: pd.DataFrame, column: str) -> pd.DataFrame:
    """The effect tests, the most important first by *column* (LogWorth, or the F ratio's p); missing last."""
    return effects.sort_values(column, ascending=False, na_position="last")


# ----------------------------------------------------------------------
# The model as a function (issue #44)
# ----------------------------------------------------------------------
def prediction_function(fit: ResponseFit, factors: Sequence[Factor], frame: pd.DataFrame,
                        name: str) -> dict[str, str] | None:
    """The first of prediction_functions, or None."""
    found = prediction_functions(fit, factors, frame, name)
    return found[0] if found else None


def prediction_functions(fit: ResponseFit, factors: Sequence[Factor], frame: pd.DataFrame,
                         name: str) -> list[dict[str, str]]:
    """*fit*'s prediction as stored functions - the rows app/data_operations/sympy_store.save takes -, none when
    its formula cannot be written, or would not give the fit's own predictions. One, named *name*, for a
    continuous or a two-level response; for a nominal response of more levels, or an ordinal one, each level's
    probability, named *name*_<level> (issue #44), the first level's first.

    The formula is in the factors' own units, not coded. x is the model's first continuous factor and y its
    second (with none, x is its first factor); every other factor is a parameter named after its column, kept
    where the prediction profile holds it: a continuous one at its centre, a nominal one - its level's number,
    1 for the first in order - at its most frequent level. The estimates give the linear predictor; the
    prediction is it on the scale the fit predicts on (a mean, a count's mean, a probability), whichever of
    them gives the fit's predictions on its own rows.
    """
    import keyword

    import sympy as sp

    from app.functions import library

    if fit.personality in ("cox", "gee", "repeated", "manova"):  # no prediction to keep
        return []
    from app.utils.i18n import _

    kinds = {f.name: f.kind for f in factors}
    used = list(dict.fromkeys(n for term in fit.terms for n in term))
    predicted = fit.predicted.dropna()
    if predicted.empty or "Estimate" not in fit.estimates or any(n not in kinds for n in used):
        return []
    try:
        rows = frame.loc[predicted.index]
        target = predicted.to_numpy(dtype=float)
        continuous = [n for n in used if kinds[n] == CONTINUOUS]
        variables = continuous[:2] or used[:1]
        levels = {n: sorted({str(v) for v in rows[n].astype("string").dropna()})
                  for n in used if kinds[n] != CONTINUOUS}

        # Each factor's symbol, and its value on the fit's rows as the function reads it.
        taken = {"x", "y", "z", *library.GUARDS}
        symbols: dict[str, sp.Symbol] = {}
        values: dict[str, np.ndarray] = {}
        held: dict[str, float] = {}
        for n in used:
            if kinds[n] == CONTINUOUS:
                values[n] = to_numbers(column_of(rows, n)).to_numpy(dtype=float)
            else:
                number = {level: i + 1 for i, level in enumerate(levels[n])}
                values[n] = rows[n].astype("string").map(number).to_numpy(dtype=float)
            if n in variables:
                symbols[n] = sp.Symbol("xy"[variables.index(n)])
                continue
            text = library.identifier(n) or "factor"
            text = f"f_{text}" if text[0].isdigit() else text
            while text in taken or keyword.iskeyword(text) or hasattr(sp, text):
                text += "_"
            taken.add(text)
            symbols[n] = sp.Symbol(text)
            held[text] = (fit.coding[n][0] if kinds[n] == CONTINUOUS
                          else levels[n].index(str(rows[n].astype("string").mode().iloc[0])) + 1)

        def coded(n: str) -> sp.Expr:
            centre, half = fit.coding[n]
            return (symbols[n] - sp.Float(centre)) / sp.Float(half)

        def level(n: str, value: str) -> sp.Expr:
            """The sum-to-zero column of *value*: 1 at its level, -1 at the last one, 0 elsewhere."""
            def at(number: int) -> sp.Expr:
                return sp.Piecewise((1, sp.Abs(symbols[n] - number) < sp.Rational(1, 2)), (0, True))
            return at(levels[n].index(value) + 1) - at(len(levels[n]))

        terms = {term_label(t): t for t in fit.terms}

        def linear(pairs: Sequence[tuple[str, float]]) -> sp.Expr | None:
            """The linear predictor of these estimates (term label, estimate); None for one it cannot read."""
            eta: sp.Expr = sp.Integer(0)
            for label, estimate in pairs:
                if not math.isfinite(estimate):
                    return None
                if label == "Intercept":
                    eta += sp.Float(estimate)
                    continue
                base, _bracket, rest = label.partition("[")
                term = terms.get(base)
                nominal = list(dict.fromkeys(n for n in term or () if kinds[n] != CONTINUOUS))
                chosen = rest[:-1].split(",") if rest.endswith("]") else []
                if term is None or len(chosen) != len(nominal):
                    return None
                piece: sp.Expr = sp.Float(estimate)
                if len(term) == 2 and term[0] == term[1] and kinds[term[0]] == CONTINUOUS:
                    piece *= coded(term[0]) ** 2
                else:
                    for n in dict.fromkeys(term):  # A:A is A, as in the formula
                        piece *= coded(n) if kinds[n] == CONTINUOUS else 1
                    for n, value in zip(nominal, chosen):
                        piece *= level(n, value)
                eta += piece
            return sp.expand(eta)

        names = [str(symbols[n]) for n in used]
        arguments = [values[n] for n in used]
        tolerance = 1e-9 * max(1.0, float(np.max(np.abs(target))))

        def gives_the_fit(code: str) -> bool:
            """Read back as the stored function will be, so what is checked is what is kept."""
            local = library.sympy_locals(list(held), code=code)
            numeric = sp.lambdify([local.get(n, sp.Symbol(n)) for n in names], safe_formula.sympify(code, locals=local),
                                  modules=library.NUMPY_MODULES)
            with np.errstate(all="ignore"):
                got = np.broadcast_to(np.asarray(numeric(*arguments), dtype=float), target.shape)
            return bool(np.allclose(got, target, rtol=1e-6, atol=tolerance))

        def logistic(z: sp.Expr) -> sp.Expr:  # tanh: SymPy takes a number out of exp(a + ...), which can underflow
            return (1 + sp.tanh(z / 2)) / 2

        pairs = [(str(label), float(estimate)) for label, estimate in zip(fit.estimates["Term"],
                                                                          fit.estimates["Estimate"])]
        formulas: list[tuple[str, str]] = []  # (the level whose probability it is, or "", the formula)
        if fit.personality == "ordinal" and fit.levels:
            # P(Y <= k) = F(threshold k - x'b), the thresholds statsmodels' first and then its increments' exp.
            cuts = [estimate for label, estimate in pairs if "/" in label and "[" not in label]
            eta = linear([(label, estimate) for label, estimate in pairs if not ("/" in label and "[" not in label)])
            if eta is None or len(cuts) != len(fit.levels) - 1:
                return []
            thresholds = [sp.Float(cuts[0])]
            for step in cuts[1:]:
                thresholds.append(thresholds[-1] + sp.Float(math.exp(step)))
            below = [logistic(cut - eta) for cut in thresholds]
            pieces = [below[0], *(below[k] - below[k - 1] for k in range(1, len(below))), 1 - below[-1]]
            formulas = [(str(lvl), str(piece)) for lvl, piece in zip(fit.levels, pieces)]
        elif fit.levels and len(fit.levels) > 2:
            # Multinomial: a linear predictor for each level after the first, the first's 0.
            etas = []
            for lvl in fit.levels[1:]:
                suffix = f" [{lvl}]"
                eta = linear([(label[:-len(suffix)], estimate) for label, estimate in pairs
                              if label.endswith(suffix)])
                if eta is None:
                    return []
                etas.append(eta)
            total = 1 + sum(sp.exp(eta) for eta in etas)
            formulas = [(str(fit.levels[0]), str(1 / total)),
                        *((str(lvl), str(sp.exp(eta) / total)) for lvl, eta in zip(fit.levels[1:], etas))]
        else:
            eta = linear(pairs)
            if eta is None:
                return []
            # The scales a fit predicts on: a mean, a log link's, a logit's either way round, an inverse link's.
            for form in (eta, sp.exp(eta), logistic(eta), logistic(-eta), 1 / eta):
                if gives_the_fit(str(form)):
                    formulas = [("", str(form))]
                    break
        # The fit's predictions are its first level's probability for a categorical response.
        if not formulas or not gives_the_fit(formulas[0][1]):
            return []
    except (ArithmeticError, LookupError, TypeError, ValueError, sp.SympifyError):
        return []

    def span(n: str) -> tuple[float, float]:
        if kinds[n] == CONTINUOUS:
            centre, half = fit.coding[n]
            return centre - half, centre + half
        return 1.0, float(len(levels[n]))

    notes = [f"{'xy'[i]} = {n}" for i, n in enumerate(variables)]
    notes += [f"{symbols[n]}: " + ", ".join(f"{i} = {level}" for i, level in enumerate(levels[n], 1))
              for n in used if n in levels]
    x_from, x_to = span(variables[0]) if variables else (0.0, 1.0)
    y_from, y_to = span(variables[1]) if len(variables) > 1 else (0.0, 10.0)
    stored = []
    for response_level, formula in formulas:
        said = (_("Prob({response} = {level}) as Fit Model predicts it").format(response=fit.response,
                                                                             level=response_level)
                if response_level else _("{response} as Fit Model predicts it").format(response=fit.response))
        stored.append({
            "function_name": f"{name}_{library.identifier(response_level) or 'level'}" if response_level else name,
            "source_type": "expression", "symbols": ",".join(held), "code_string": formula,
            "from": str(x_from), "to": str(x_to), "points": "200", "description": "; ".join([said, *notes]),
            "y_from": str(y_from), "y_to": str(y_to), "y_points": "50", "values": json.dumps(held),
            # Not stored: each symbol's column, and a nominal one's levels in their numbers' order (1 the first) -
            # what a query needs to give the function a table's rows (the Fit Model's charts of the rows).
            "arguments": json.dumps([[str(symbols[n]), n, levels.get(n)] for n in used]),
        })
    return stored


# ----------------------------------------------------------------------
# The model kept for later (ID01)
# ----------------------------------------------------------------------
@SavedModel.register
class LinearFormModel(SavedModel):
    """A least-squares model that can score new rows: the statsmodels result (its formula and design as fitted) and
    how each factor was coded - a continuous one centred and scaled to -1..+1, a nominal one by its levels. Gives the
    Prediction and its 95 % prediction interval. A pickled kind: kept in the project, run where it is trusted."""

    KIND = "linear"
    FORM = PICKLED

    def __init__(self, response: str, features: list[Feature], results: Any, safe: dict[str, str],
                 codes: dict[str, tuple[float, float]], *, summary: dict[str, Any], alpha: float = 0.05) -> None:
        super().__init__(response, features, response_kind=CONTINUOUS, summary=summary)
        self.results = results
        self.safe = dict(safe)
        self.codes = {name: (float(c), float(h)) for name, (c, h) in codes.items()}
        self.alpha = float(alpha)

    def predict_matrix(self, frame: pd.DataFrame) -> pd.DataFrame:
        percent = f"{round((1 - self.alpha) * 100):d}%"
        columns = ["Prediction", f"Lower ({percent})", f"Upper ({percent})"]
        if frame.empty:
            return pd.DataFrame(columns=columns)
        data = pd.DataFrame(index=frame.index)
        for feature in self.features:
            if feature.kind == NOMINAL:
                data[self.safe[feature.name]] = frame[feature.name].astype("string")
            else:
                centre, half = self.codes[feature.name]
                data[self.safe[feature.name]] = (pd.to_numeric(frame[feature.name], errors="coerce") - centre) / half
        try:
            table = self.results.get_prediction(data).summary_frame(alpha=self.alpha)
            return pd.DataFrame({columns[0]: table["mean"], columns[1]: table["obs_ci_lower"],
                                 columns[2]: table["obs_ci_upper"]}, index=frame.index)
        except Exception:  # no degrees of freedom left for an interval: the prediction alone
            return pd.DataFrame({columns[0]: self.results.predict(data)}, index=frame.index).reindex(columns=columns)


def _kept_linear(response: str, model: Any, prep: _Prepared, spec: ModelSpec, summary: dict[str, Any]) -> Any:
    """The least-squares *model* as a LinearFormModel, or None for a personality that has none (a plain OLS only)."""
    if spec.personality not in ("standard", "stepwise") and not spec.reduce:
        return None
    import copy

    features = []
    for factor in spec.factors:
        column = prep.safe[factor.name]
        levels = sorted({str(v) for v in prep.data[column].dropna()}) if factor.kind == NOMINAL else []
        features.append(Feature(factor.name, NOMINAL if factor.kind == NOMINAL else CONTINUOUS, levels))
    try:
        kept = copy.deepcopy(model)
        kept.remove_data()  # the rows are not part of a model that scores new ones
    except Exception:
        return None
    return LinearFormModel(response, features, kept, prep.safe, prep.codes,
                           summary={key: value for key, value in summary.items() if isinstance(value, (int, float))},
                           alpha=spec.alpha)
