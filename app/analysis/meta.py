"""Meta-analysis (pooling studies) and simple mediation: the arithmetic behind those Statistics models."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import numpy as np
import pandas as pd
from scipy import stats

#: Bootstrap resamples of the mediation's indirect effect, and their seed: the same data, the same interval.
RESAMPLES = 2000
SEED = 0


@dataclass(slots=True)
class MetaReport:
    #: Study, Estimate, Lower 95%, Upper 95%, Weight (share, random effects).
    studies: pd.DataFrame
    #: Model, Estimate, Lower 95%, Upper 95%, p-value.
    pooled: pd.DataFrame
    #: Q, DF, p-value of Q, I2 (share), tau2.
    heterogeneity: dict[str, float]


def meta_analysis(effect: Any, se: Any, labels: Any = None) -> MetaReport:
    """Pool studies' effects, each with its standard error, by inverse variance: a fixed effect, and random
    effects with DerSimonian and Laird's between-study variance (statsmodels)."""
    from statsmodels.stats.meta_analysis import combine_effects

    effect = np.asarray(pd.to_numeric(pd.Series(effect), errors="coerce"), dtype=float)
    se = np.asarray(pd.to_numeric(pd.Series(se), errors="coerce"), dtype=float)
    names = np.asarray([str(v) for v in labels] if labels is not None else
                       [f"Study {i + 1}" for i in range(effect.size)], dtype=object)
    keep = np.isfinite(effect) & np.isfinite(se) & (se > 0)
    effect, se, names = effect[keep], se[keep], names[keep]
    if effect.size < 2:
        raise ValueError("A meta-analysis needs at least two studies, each with a standard error above zero.")
    found = combine_effects(effect, se ** 2, method_re="dl")
    q = float(found.q)
    df = effect.size - 1
    tau2 = max(float(found.tau2), 0.0)
    weights = 1.0 / (se ** 2 + tau2)
    z = stats.norm.isf(0.025)
    studies = pd.DataFrame({"Study": names, "Estimate": effect, "Lower 95%": effect - z * se,
                            "Upper 95%": effect + z * se, "Weight": weights / weights.sum()})
    rows = []
    for model, extra in (("Fixed effect", 0.0), ("Random effects", tau2)):
        w = 1.0 / (se ** 2 + extra)
        estimate, error = float((w * effect).sum() / w.sum()), float(np.sqrt(1.0 / w.sum()))
        rows.append((model, estimate, estimate - z * error, estimate + z * error,
                     float(2.0 * stats.norm.sf(abs(estimate / error)))))
    pooled = pd.DataFrame(rows, columns=["Model", "Estimate", "Lower 95%", "Upper 95%", "p-value"])
    heterogeneity = {"Q": q, "DF": float(df), "p-value of Q": float(stats.chi2.sf(q, df)),
                     "I2": max(0.0, (q - df) / q) if q > 0 else 0.0, "tau2": tau2}
    return MetaReport(studies, pooled, heterogeneity)


def mediation(x: Any, mediator: Any, y: Any, *, resamples: int = RESAMPLES) -> pd.DataFrame:
    """How much of x's effect on y passes through the mediator, by two least-squares lines: a (mediator on x),
    b (y on the mediator, x held) and c' (x on y, mediator held). Rows: Effect, Estimate, Lower 95%, Upper 95%
    - the intervals by percentile bootstrap."""
    data = pd.DataFrame({"x": x, "m": mediator, "y": y}).apply(pd.to_numeric, errors="coerce").dropna().to_numpy(float)
    n = len(data)
    if n < 5 or np.ptp(data[:, 0]) == 0 or np.ptp(data[:, 1]) == 0:
        raise ValueError("Mediation needs five complete rows and values that vary in x and in the mediator.")
    if abs(np.corrcoef(data[:, 0], data[:, 1])[0, 1]) > 1.0 - 1e-10:
        raise ValueError("x and the mediator are the same line: their effects cannot be told apart.")
    unit = data.std(axis=0)
    unit[unit == 0] = 1.0
    cx, cm, cy = ((data - data.mean(axis=0)) / unit).T
    products = np.column_stack([cx, cm, cy, cx * cx, cx * cm, cx * cy, cm * cm, cm * cy])

    def effects(sums: np.ndarray) -> np.ndarray:
        """The effects from each sample's sums of *products*, (samples, 8): the two lines' normal equations."""
        x_, m_, y_, xx, xm, xy, mm, my = (sums / n).T
        xx, xm, xy, mm, my = xx - x_ * x_, xm - x_ * m_, xy - x_ * y_, mm - m_ * m_, my - m_ * y_
        with np.errstate(all="ignore"):
            det = xx * mm - xm * xm
            det = np.where(det > 1e-12, det, np.nan)
            a = xm / xx * unit[1] / unit[0]
            direct = (xy * mm - my * xm) / det * unit[2] / unit[0]
            b = (my * xx - xy * xm) / det * unit[2] / unit[1]
        return np.column_stack([a, b, a * b, direct, a * b + direct])

    estimate = effects(products.sum(axis=0)[None, :])[0]
    rng = np.random.default_rng(SEED)
    draws = effects(np.array([np.bincount(rng.integers(0, n, n), minlength=n) @ products for _i in range(resamples)]))
    low, high = np.nanquantile(draws, [0.025, 0.975], axis=0)
    return pd.DataFrame({
        "Effect": ["a (x to mediator)", "b (mediator to y)", "Indirect (a × b)", "Direct", "Total"],
        "Estimate": estimate, "Lower 95%": low, "Upper 95%": high,
    })
