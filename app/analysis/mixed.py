"""Linear mixed models: the arithmetic behind Fit Model's Mixed Model personality.

One grouping column gives each of its values a random intercept, optionally a random slope on one column of the
fixed design. The fit is statsmodels' MixedLM, by restricted maximum likelihood (REML).
"""
from __future__ import annotations

import math
import warnings
from dataclasses import dataclass

import numpy as np
import pandas as pd
from scipy import stats


@dataclass(slots=True)
class MixedReport:
    #: The fixed effects: Estimate, Std Error, z and p, by the design's column names.
    params: pd.Series
    errors: pd.Series
    covariance: np.ndarray
    #: Component, Variance, Std Dev, Share of total.
    components: pd.DataFrame
    #: Test, Chi-Square, DF, Prob > ChiSq: the likelihood-ratio tests of the random effects.
    tests: pd.DataFrame
    #: Group, Intercept (and Slope): each group's predicted departure from the fixed effects.
    random_effects: pd.DataFrame
    #: Fixed effects plus the group's own, and what is left.
    fitted: pd.Series
    residuals: pd.Series
    summary: dict[str, float]
    note: str = ""


def restricted_loglike(y: np.ndarray, design: np.ndarray) -> float:
    """The REML log-likelihood of the model with no random effect (ordinary least squares)."""
    beta = np.linalg.lstsq(design, y, rcond=None)[0]
    rss = float(((y - design @ beta) ** 2).sum())
    free = len(y) - design.shape[1]
    return -0.5 * (free * (math.log(2.0 * math.pi * rss / free) + 1.0)
                   + float(np.linalg.slogdet(design.T @ design)[1]))


def _fit(y: np.ndarray, design: pd.DataFrame, groups: np.ndarray, random: np.ndarray):
    """(results, whether it converged)."""
    from statsmodels.regression.mixed_linear_model import MixedLM

    model = MixedLM(y, design, groups=groups, exog_re=random)
    with warnings.catch_warnings():
        # A variance on the boundary and a slow optimizer are reported from the result, not as warnings.
        warnings.simplefilter("ignore")
        result = model.fit(reml=True, method=["bfgs", "lbfgs", "powell"])
    return result, bool(result.converged) and math.isfinite(float(result.llf))


def _boundary_p(chi2: float, low: int) -> float:
    """A variance tested against zero lies on the boundary: the statistic is an equal mixture of
    chi-squares with *low* and *low* + 1 degrees of freedom (Self and Liang; Stram and Lee)."""
    upper = float(stats.chi2.sf(chi2, low + 1))
    lower = float(stats.chi2.sf(chi2, low)) if low else (1.0 if chi2 <= 0 else 0.0)
    return 0.5 * (lower + upper)


def fit_mixed(y: pd.Series, design: pd.DataFrame, groups: pd.Series, slope: str = "") -> MixedReport:
    """Fit *y* on the fixed *design* (with its intercept column), a random intercept for each value of
    *groups* and, when *slope* names a column of the design, a random slope on it. The rows are complete."""
    values = y.to_numpy(float)
    labels = groups.astype(str).to_numpy()
    names, codes = np.unique(labels, return_inverse=True)
    if len(names) < 2:
        raise ValueError("the random effect needs at least two groups")
    if len(names) >= len(values):
        raise ValueError("every row is its own group: there is nothing to tell the group from the residual")
    matrix = design.to_numpy(float)
    if np.linalg.matrix_rank(matrix) < matrix.shape[1]:
        raise ValueError("some effects are constant or repeat one another: remove them")
    if len(values) <= matrix.shape[1]:
        raise ValueError("not enough rows for these effects")

    intercept = np.ones((len(values), 1))
    random = np.column_stack([intercept, design[slope].to_numpy(float)]) if slope else intercept
    result, converged = _fit(values, design, labels, random)
    scale = float(result.scale)
    cov = np.atleast_2d(np.asarray(result.cov_re, dtype=float))

    null = restricted_loglike(values, matrix)
    tests = []
    if slope:
        single, single_converged = _fit(values, design, labels, intercept)
        converged = converged and single_converged
        chi2 = max(2.0 * (float(single.llf) - null), 0.0)
        tests.append(("Random intercept", chi2, 1, _boundary_p(chi2, 0)))
        chi2 = max(2.0 * (float(result.llf) - float(single.llf)), 0.0)
        tests.append(("Random slope", chi2, 2, _boundary_p(chi2, 1)))
    else:
        chi2 = max(2.0 * (float(result.llf) - null), 0.0)
        tests.append(("Random intercept", chi2, 1, _boundary_p(chi2, 0)))

    total = float(cov[0, 0]) + scale
    rows = [("Intercept", float(cov[0, 0]), float(cov[0, 0]) / total)]
    if slope:
        rows.append(("Slope", float(cov[1, 1]), math.nan))
    rows.append(("Residual", scale, scale / total))
    components = pd.DataFrame(rows, columns=["Component", "Variance", "Share of total"])
    components.insert(2, "Std Dev", np.sqrt(components["Variance"].clip(lower=0.0)))

    # The groups' predictions (BLUPs): D Z' V^-1 (y - X beta), group by group, written as D (Z'Z D + s I)^-1 Z' r
    # so that a large group needs no matrix of its rows.
    beta = np.asarray(result.fe_params, dtype=float)
    marginal = values - matrix @ beta
    effects = np.zeros((len(names), random.shape[1]))
    for index in range(len(names)):
        here = codes == index
        z = random[here]
        effects[index] = cov @ np.linalg.solve(z.T @ z @ cov + scale * np.eye(z.shape[1]), z.T @ marginal[here])
    fitted = matrix @ beta + (random * effects[codes]).sum(axis=1)
    random_effects = pd.DataFrame({"Group": names, "Intercept": effects[:, 0]})

    summary = {
        "Observations": float(len(values)), "Groups": float(len(names)),
        "Root Mean Square Error": math.sqrt(scale), "-2 Residual LogLikelihood": -2.0 * float(result.llf),
        "ICC": float(cov[0, 0]) / total,
    }
    notes = []
    if not converged:
        notes.append("The fit did not converge: do not rely on these estimates.")
    if np.linalg.eigvalsh(cov).min() <= 1e-8 * scale:
        notes.append("A variance of the random effects is estimated as zero, or their correlation as 1: "
                     "the data do not support so many random effects.")
    if slope:
        random_effects["Slope"] = effects[:, 1]
        spread = math.sqrt(max(cov[0, 0] * cov[1, 1], 0.0))
        summary["Intercept-slope correlation"] = float(cov[0, 1]) / spread if spread else math.nan
        notes.append("With a random slope the intercept's share and the ICC hold at the centre of its factor.")

    p = len(beta)
    covariance = np.asarray(result.cov_params(), dtype=float)[:p, :p]
    columns = design.columns
    return MixedReport(
        params=pd.Series(beta, index=columns), errors=pd.Series(np.sqrt(np.diag(covariance)), index=columns),
        covariance=covariance, components=components,
        tests=pd.DataFrame(tests, columns=["Test", "Chi-Square", "DF", "Prob > ChiSq"]),
        random_effects=random_effects, fitted=pd.Series(fitted, index=y.index),
        residuals=pd.Series(values - fitted, index=y.index), summary=summary, note=" ".join(notes),
    )
