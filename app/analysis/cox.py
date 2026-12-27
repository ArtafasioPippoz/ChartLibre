"""Cox proportional hazards regression: the arithmetic behind Fit Model's Proportional Hazard personality.

Continuous factors enter in their own units and nominal ones against their first level, so a hazard ratio
reads "per unit" or "against the reference". The fit is statsmodels' PHReg with Efron's handling of tied times.
"""
from __future__ import annotations

import math
import re
from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np
import pandas as pd
from scipy import stats

from app.utils.coercion import column_of, to_numbers

#: Curves drawn and their time points at most.
MAX_CURVES = 8


@dataclass(slots=True)
class CoxReport:
    estimates: pd.DataFrame
    #: Term, DF, L-R ChiSquare per term.
    term_tests: list[tuple[str, int, float, float]]
    llf: float
    llnull: float
    df: int
    summary: dict[str, float]
    #: Proportional hazards: Test, Statistic, Prob, Note.
    diagnostics: pd.DataFrame
    rows: pd.Index
    linear_predictor: pd.Series
    martingale: pd.Series
    #: Curve, Time, Survival: the estimated survival at chosen factor values, as steps.
    curves: pd.DataFrame
    note: str = ""


def _concordance(time: np.ndarray, event: np.ndarray, risk: np.ndarray, strata: np.ndarray) -> float:
    """Harrell's C: of the pairs whose order is known, the share where the higher risk failed first."""
    agree = pairs = 0.0
    for i in np.flatnonzero(event == 1):
        later = (strata == strata[i]) & ((time > time[i]) | ((time == time[i]) & (event == 0)))
        pairs += int(later.sum())
        agree += float((risk[i] > risk[later]).sum()) + 0.5 * float((risk[i] == risk[later]).sum())
    return agree / pairs if pairs else math.nan


def _baseline(time: np.ndarray, event: np.ndarray, relative: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Breslow's cumulative hazard at each event time."""
    times = np.unique(time[event == 1])
    steps = [float(((time == t) & (event == 1)).sum()) / float(relative[time >= t].sum()) for t in times]
    return times, np.cumsum(steps)


def fit_cox(frame: pd.DataFrame, time_column: str, event_column: str, factors: Sequence[tuple[str, bool]],
            terms: Sequence[tuple[str, ...]], *, strata_column: str = "") -> CoxReport:
    """Fit the time in *time_column* on *terms*.

    *event_column* holds 1 where the event was seen and 0 where the row is censored ("" for no censoring).
    *factors* is (column, nominal) and *terms* tuples of columns, a repeated one being a square.
    """
    from patsy import dmatrix
    from statsmodels.duration.hazard_regression import PHReg

    nominal = dict(factors)
    safe = {name: f"x{index}" for index, (name, _nominal) in enumerate(factors)}
    data = pd.DataFrame(index=frame.index)
    data["time"] = to_numbers(column_of(frame, time_column))
    data["event"] = to_numbers(column_of(frame, event_column)) if event_column else 1.0
    data["stratum"] = column_of(frame, strata_column).astype("string") if strata_column else "all"
    for name, is_nominal in factors:
        column = column_of(frame, name)
        data[safe[name]] = column.astype("string") if is_nominal else to_numbers(column)
    data = data.dropna()
    if not data["event"].isin((0, 1)).all():
        raise ValueError(f"{event_column}: the event column must hold 1 (seen) and 0 (censored) only")
    if (data["time"] < 0).any():
        raise ValueError(f"{time_column}: a time cannot be negative")
    events = int(data["event"].sum())
    if events < 2:
        raise ValueError("at least two rows must have the event")

    built = dmatrix(_formula(terms, nominal, safe), data, return_type="dataframe")
    info = built.design_info
    design = built.drop(columns="Intercept")
    if design.shape[1] == 0:
        raise ValueError("the factors have a single level: there is nothing to compare")
    if np.linalg.matrix_rank((design - design.mean()).to_numpy(float)) < design.shape[1]:
        raise ValueError("some effects are constant or repeat one another: remove them")
    time, event = data["time"].to_numpy(float), data["event"].to_numpy(float)
    strata = pd.factorize(data["stratum"])[0]

    def fit(matrix: pd.DataFrame):
        model = PHReg(time, matrix.to_numpy(float), status=event, strata=strata, ties="efron")
        return model, model.fit(disp=False)

    model, result = fit(design)
    beta = np.asarray(result.params, dtype=float)
    llf = float(model.loglike(beta))
    llnull = float(model.loglike(np.zeros_like(beta)))

    # The design's columns of each term: patsy orders the terms by degree, so they are found by their factors.
    slices = {frozenset(name.split(":")): info.term_name_slices[name] for name in info.term_names}
    names = {alias: name for name, alias in safe.items()}

    def readable(column: str) -> str:
        text = re.sub(r"C\((x\d+)\)\[T\.(.*?)\]", lambda m: f"{names[m[1]]}[{m[2]}]", column)
        text = re.sub(r"I\((x\d+) \*\* 2\)", lambda m: f"{names[m[1]]}²", text)
        return re.sub(r"(?<![\w\[])x\d+(?![\w\]])", lambda m: names.get(m[0], m[0]), text).replace(":", " * ")

    labels = [readable(str(column)) for column in design.columns]
    term_tests = []
    for term in (tuple(t) for t in terms):
        piece_slice = slices[frozenset(_formula([term], nominal, safe).split(":"))]
        positions = list(range(piece_slice.start - 1, piece_slice.stop - 1))
        label = " * ".join(term)
        rest = design.drop(columns=design.columns[positions])
        reduced = llnull if rest.shape[1] == 0 else float(fit(rest)[1].llf)
        chi2 = max(2.0 * (llf - reduced), 0.0)
        term_tests.append((label, len(positions), chi2, float(stats.chi2.sf(chi2, len(positions)))))

    errors = np.asarray(result.bse, dtype=float)
    z = beta / errors
    half = stats.norm.isf(0.025) * errors
    estimates = pd.DataFrame({
        "Term": labels, "Estimate": beta, "Std Error": errors, "z Ratio": z,
        "Prob > |z|": 2.0 * stats.norm.sf(np.abs(z)), "Hazard Ratio": np.exp(beta),
        "Lower 95%": np.exp(beta - half), "Upper 95%": np.exp(beta + half),
    })

    linear = design.to_numpy(float) @ beta
    centred = design.to_numpy(float) - design.to_numpy(float).mean(axis=0)
    relative = np.exp(centred @ beta)

    cumulative = np.zeros(time.size)
    for level in np.unique(strata):
        here = strata == level
        times, hazard = _baseline(time[here], event[here], relative[here])
        if times.size:
            at = np.searchsorted(times, time[here], side="right") - 1
            cumulative[here] = np.where(at >= 0, hazard[np.clip(at, 0, None)], 0.0) * relative[here]

    # Proportional hazards: a residual that drifts with time says the ratio changes (Grambsch and Therneau).
    schoenfeld = np.asarray(result.schoenfeld_residuals, dtype=float)
    ranks = stats.rankdata(time)
    checks = []
    for position, label in enumerate(labels):
        seen = (event == 1) & np.isfinite(schoenfeld[:, position])
        if seen.sum() < 3 or np.std(schoenfeld[seen, position]) == 0 or np.std(ranks[seen]) == 0:
            continue
        r = float(np.corrcoef(ranks[seen], schoenfeld[seen, position])[0, 1])
        statistic = float(seen.sum()) * r * r
        p = float(stats.chi2.sf(statistic, 1))
        checks.append((f"Proportional hazards: {label}", statistic, p,
                       "The ratio changes with time." if p < 0.05 else "No sign of change with time."))
    diagnostics = pd.DataFrame(checks, columns=["Test", "Statistic", "Prob", "Note"])

    summary = {
        "Observations": float(time.size), "Events": float(events), "Censored": float(time.size - events),
        "-2 LogLikelihood": -2.0 * llf, "AIC": -2.0 * llf + 2.0 * beta.size,
        "Concordance": _concordance(time, event, linear, strata),
    }
    return CoxReport(
        estimates=estimates, term_tests=term_tests, llf=llf, llnull=llnull, df=beta.size, summary=summary,
        diagnostics=diagnostics, rows=data.index, linear_predictor=pd.Series(linear, index=data.index),
        martingale=pd.Series(event - cumulative, index=data.index),
        curves=_curves(data, design, beta, time, event, relative, factors, safe, terms),
        note="" if event_column else "No event column is chosen: every row is taken as an event seen.",
    )


def _curves(data: pd.DataFrame, design: pd.DataFrame, beta: np.ndarray, time: np.ndarray, event: np.ndarray,
            relative: np.ndarray, factors: Sequence[tuple[str, bool]], safe: dict[str, str],
            terms: Sequence[tuple[str, ...]]) -> pd.DataFrame:
    """S(t) for each level of the first nominal factor, else at the quartiles of the first continuous one.

    The other factors are held at their median or commonest level. Strata are pooled into one baseline.
    """
    from patsy import build_design_matrices, dmatrix

    nominal = dict(factors)
    typical = {safe[name]: (data[safe[name]].mode().iloc[0] if is_nominal else float(data[safe[name]].median()))
               for name, is_nominal in factors}
    chosen = next((name for name, is_nominal in factors if is_nominal), factors[0][0])
    column = data[safe[chosen]]
    values = sorted(column.unique())[:MAX_CURVES] if nominal[chosen] else list(np.unique(column.quantile([0.25, 0.5, 0.75])))
    profile = pd.DataFrame([{**typical, safe[chosen]: value} for value in values])
    # The same coding as the fit: the levels come from the data, not from the profile's few rows.
    names = list(design.columns)
    formula_terms = dmatrix(_formula(terms, nominal, safe), data, return_type="dataframe").design_info
    rows = np.asarray(build_design_matrices([formula_terms], profile)[0], dtype=float)[:, 1:len(names) + 1]
    times, hazard = _baseline(time, event, relative)
    shift = np.exp((rows - design.to_numpy(float).mean(axis=0)) @ beta)
    parts = []
    for value, scale in zip(values, shift):
        survival = np.exp(-hazard * scale)
        label = f"{chosen} = {value}" if nominal[chosen] else f"{chosen} = {value:.4g}"
        parts.append(pd.DataFrame({
            "Curve": label,
            "Time": np.concatenate([[0.0], np.repeat(times, 2)]),
            "Survival": np.concatenate([[1.0], np.column_stack([np.r_[1.0, survival[:-1]], survival]).ravel()]),
        }))
    return pd.concat(parts, ignore_index=True)


def _formula(terms: Sequence[tuple[str, ...]], nominal: dict[str, bool], safe: dict[str, str]) -> str:
    def piece(term: tuple[str, ...]) -> str:
        if len(term) == 2 and term[0] == term[1] and not nominal[term[0]]:
            return f"I({safe[term[0]]} ** 2)"
        return ":".join(f"C({safe[name]})" if nominal[name] else safe[name] for name in term)

    return " + ".join(piece(tuple(t)) for t in terms)
