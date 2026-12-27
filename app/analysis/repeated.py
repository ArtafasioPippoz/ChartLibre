"""Fit Model's personalities for correlated measurements: repeated-measures ANOVA, MANOVA and generalized
estimating equations (GEE). The arithmetic is statsmodels'; the results read as the other personalities' do."""
from __future__ import annotations

import math
import warnings

import numpy as np
import pandas as pd
from scipy import stats

from app.analysis import linear_model as lm
from app.utils.coercion import column_of, to_numbers


def _f_table(rows: list[tuple[str, int, float, float, float]]) -> pd.DataFrame:
    tests = pd.DataFrame(rows, columns=["Term", "DF", "Den DF", "F Ratio", "Prob > F"])
    tests["LogWorth"] = -np.log10(tests["Prob > F"].astype(float).clip(lower=1e-300))
    return tests


def _group(frame: pd.DataFrame, spec: lm.ModelSpec, responses: list[str]) -> pd.Series:
    names = {f.name for f in spec.factors}
    if not spec.group:
        raise ValueError("choose the column that names the subjects (the group)")
    if spec.group in names or spec.group in responses:
        raise ValueError(f"{spec.group}: the subject column cannot be a response or a factor too")
    return column_of(frame, spec.group)


def greenhouse_geisser(cells: np.ndarray, levels: list[int], effect: list[bool]) -> float:
    """Greenhouse and Geisser's epsilon of one within-subject effect, from 1 (spherical) down to 1/DF.

    *cells* is (subjects, combinations), the last factor varying fastest; *levels* each factor's number of
    levels and *effect* which of them the effect crosses.
    """
    contrasts = np.ones((1, 1))
    for count, crossed in zip(levels, effect):
        # The orthonormal contrasts of a factor in the effect; the mean over one that is not.
        basis = np.linalg.qr(np.column_stack([np.ones(count), np.eye(count)[:, :-1]]))[0]
        contrasts = np.kron(contrasts, basis[:, 1:] if crossed else basis[:, :1])
    spread = np.atleast_2d(np.cov(cells @ contrasts, rowvar=False))
    bottom = len(spread) * float((spread ** 2).sum())
    return min(1.0, float(np.trace(spread)) ** 2 / bottom) if bottom > 0 else math.nan


def fit_repeated(frame: pd.DataFrame, spec: lm.ModelSpec, response: str) -> lm.ResponseFit:
    """One row per measurement: every factor is within-subject, every subject seen in every combination.
    Several rows of one subject in one combination are averaged."""
    from statsmodels.stats.anova import AnovaRM

    if any(f.kind == lm.CONTINUOUS for f in spec.factors):
        raise ValueError("the factors of a repeated-measures ANOVA are categories: set their type to Nominal")
    safe = {f.name: f"x{index}" for index, f in enumerate(spec.factors)}
    data = pd.DataFrame({"subject": _group(frame, spec, [response]), "y": to_numbers(column_of(frame, response))})
    for name, alias in safe.items():
        data[alias] = column_of(frame, name)
    data = data.dropna()
    for column in ["subject", *safe.values()]:
        data[column] = data[column].astype(str)
    within = list(safe.values())
    combinations = data.groupby(within).ngroups
    expected = math.prod(data[alias].nunique() for alias in within)
    seen = data.groupby("subject")[within].apply(lambda rows: len(rows.drop_duplicates()))
    if data["subject"].nunique() < 2 or combinations != expected or (seen != expected).any():
        raise ValueError("every subject needs a value in every combination of the factors, and at least two subjects")
    table = AnovaRM(data, "y", "subject", within=within, aggregate_func="mean").fit().anova_table
    names = {alias: name for name, alias in safe.items()}
    tests = _f_table([
        (" * ".join(names[part] for part in str(term).split(":")), int(row["Num DF"]), float(row["Den DF"]),
         float(row["F Value"]), float(row["Pr > F"]))
        for term, row in table.iterrows()
    ])
    per_subject = data.groupby(["subject", *within])["y"].mean().reset_index()
    cells = per_subject.sort_values(["subject", *within])["y"].to_numpy(float).reshape(-1, expected)
    counts = [data[alias].nunique() for alias in within]
    epsilon = np.array([greenhouse_geisser(cells, counts, [alias in str(term).split(":") for alias in within])
                        for term in table.index])
    whole = tests.drop(columns="LogWorth")
    whole["G-G epsilon"] = epsilon
    whole["Prob > F (G-G)"] = stats.f.sf(tests["F Ratio"], epsilon * tests["DF"], epsilon * tests["Den DF"])
    means = per_subject.groupby(within)["y"].agg(["mean", "sem", "count"]).reset_index()
    estimates = pd.DataFrame({
        "Term": [", ".join(f"{names[a]}={row[a]}" for a in within) for _i, row in means.iterrows()],
        "Mean": means["mean"], "Std Error": means["sem"], "Subjects": means["count"],
    })
    fitted = data.groupby(["subject"])["y"].transform("mean") + data.groupby(within)["y"].transform("mean") \
        - data["y"].mean()
    residuals = data["y"] - fitted
    return lm.ResponseFit(
        response=response, terms=[tuple(t) for t in spec.terms], removed=[], estimates=estimates,
        effect_tests=tests, anova=whole,
        summary={"Observations": float(len(data)), "Subjects": float(data["subject"].nunique())},
        lack_of_fit=None, rows=data.index, predicted=fitted, residuals=residuals,
        studentized=pd.Series(np.nan, index=data.index), personality="repeated",
        whole_title="Within-subject effects",
        note="Prob > F assumes sphericity (the differences between any two levels spread alike); the G-G column "
             "corrects for its absence (Greenhouse-Geisser): with an epsilon well below 1, read that one.",
    )


def fit_manova(frame: pd.DataFrame, spec: lm.ModelSpec) -> lm.ResponseFit:
    """All the responses at once: does each effect move them, taken together?"""
    from statsmodels.multivariate.manova import MANOVA

    responses = list(spec.responses)
    if len(responses) < 2:
        raise ValueError("MANOVA needs at least two responses")
    pieces = [lm._prepare(frame, spec, response, categorical=False) for response in responses]
    prep = pieces[0]
    data = prep.data.drop(columns="y")
    for index, piece in enumerate(pieces):
        data[f"y{index}"] = piece.data["y"]
    data = data.dropna()
    terms = [tuple(t) for t in spec.terms]
    formula = " + ".join(f"y{i}" for i in range(len(responses))) + " ~ " + " + ".join(prep.piece(t) for t in terms)
    model = MANOVA.from_formula(formula, data=data)
    if np.linalg.matrix_rank(np.corrcoef(data[[f"y{i}" for i in range(len(responses))]].to_numpy(float),
                                         rowvar=False), tol=1e-8) < len(responses):
        raise ValueError("a response is constant, or a combination of the others: leave it out")
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        results = model.mv_test(skip_intercept_test=False).results
    labels = {lm._patsy_name(prep.piece(t)): lm.term_label(t) for t in terms}
    rows, tests = [], []
    for name, found in results.items():
        if name not in labels:
            continue
        for statistic, row in found["stat"].iterrows():
            values = (int(row["Num DF"]), float(row["Den DF"]), float(row["F Value"]), float(row["Pr > F"]))
            rows.append((labels[name], str(statistic), float(row["Value"]), *values))
            if str(statistic).startswith("Wilks"):
                tests.append((labels[name], *values))
    table = pd.DataFrame(rows, columns=["Term", "Test", "Value", "DF", "Den DF", "F Ratio", "Prob > F"])
    means = data[[f"y{i}" for i in range(len(responses))]].mean()
    estimates = pd.DataFrame({"Response": responses, "Mean": means.to_numpy()})
    empty = pd.Series(np.nan, index=data.index)
    return lm.ResponseFit(
        response=", ".join(responses), terms=terms, removed=[], estimates=estimates, effect_tests=_f_table(tests),
        anova=table, summary={"Observations": float(len(data)), "Responses": float(len(responses))},
        lack_of_fit=None, rows=data.index, predicted=empty, residuals=empty, studentized=empty,
        personality="manova", whole_title="Multivariate tests",
        note="The effect tests are Wilks' lambda's.",
    )


def fit_gee(frame: pd.DataFrame, spec: lm.ModelSpec, response: str) -> lm.ResponseFit:
    """A generalized linear model for rows correlated within a group, with an exchangeable correlation and
    standard errors that hold even if that is not the true one."""
    import statsmodels.api as sm
    from patsy import dmatrix

    families = {"normal": sm.families.Gaussian(), "binomial": sm.families.Binomial(),
                "poisson": sm.families.Poisson(), "gamma": sm.families.Gamma(link=sm.families.links.Log())}
    if spec.family not in families:
        raise ValueError("GEE takes the normal, binomial, Poisson and gamma distributions")
    groups = _group(frame, spec, [response])
    prep = lm._prepare(frame, spec, response, categorical=False)
    groups = groups.reindex(prep.data.index).dropna()
    data = prep.data.loc[groups.index]
    if groups.nunique() < 2:
        raise ValueError("at least two groups are needed")
    lm.check_family(data["y"], spec.family, response)
    terms = [tuple(t) for t in spec.terms]
    design = dmatrix(prep.formula(terms).split("~", 1)[1], data, return_type="dataframe")
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")  # said in the note
        result = sm.GEE(data["y"], design, groups=groups.astype(str), family=families[spec.family],
                        cov_struct=sm.cov_struct.Exchangeable()).fit()
    if not np.isfinite(np.asarray(result.bse, dtype=float)).all():
        raise ValueError("the fit gave no estimates: try fewer effects, or another distribution")
    notes = [] if result.converged else ["The fit did not converge: do not rely on these estimates."]
    if groups.nunique() < 40:
        notes.append("With fewer than about 40 groups the standard errors tend to be too small.")
    beta, errors = result.params.to_numpy(float), result.bse.to_numpy(float)
    covariance = np.asarray(result.cov_params(), dtype=float)
    slices = dict(design.design_info.term_name_slices)
    labels, tests = {"Intercept": "Intercept"}, []
    for term in terms:
        span = slices.get(lm._patsy_name(prep.piece(term)))
        if span is None:
            continue
        for column in design.columns[span]:
            levels = [part.split("[S.", 1)[1].rstrip("]") for part in column.split(":") if "[S." in part]
            labels[column] = lm.term_label(term) + ("[" + ",".join(levels) + "]" if levels else "")
        part = beta[span]
        chi2 = float(part @ np.linalg.solve(covariance[span, span], part))
        tests.append((lm.term_label(term), len(part), chi2, float(stats.chi2.sf(chi2, len(part)))))
    z = beta / errors
    estimates = pd.DataFrame({"Term": [labels.get(c, c) for c in design.columns], "Estimate": beta,
                              "Std Error": errors, "z Ratio": z, "Prob > |z|": 2.0 * stats.norm.sf(np.abs(z))})
    fitted = pd.Series(np.asarray(result.fittedvalues, dtype=float), index=data.index)
    effect_tests = lm._chi_square_table(tests, "Wald Chi-Square")
    return lm.ResponseFit(
        response=response, terms=terms, removed=[], estimates=estimates, effect_tests=effect_tests,
        anova=effect_tests.drop(columns="LogWorth"),
        summary={"Observations": float(len(data)), "Groups": float(groups.nunique()),
                 "Correlation within a group": float(np.atleast_1d(result.cov_struct.dep_params)[0])},
        lack_of_fit=None, rows=data.index, predicted=fitted, residuals=data["y"] - fitted,
        studentized=pd.Series(np.nan, index=data.index), coding=prep.codes, personality="gee",
        whole_title="Effects", p_column="Prob > ChiSq", note=" ".join(notes),
    )
