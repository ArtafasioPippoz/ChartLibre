"""ChartLibre's numbers against another program's, case by case, as correct digits.

    python3 dev/tools/compare_results.py            # against the Python reference (scipy, statsmodels)
    python3 dev/tools/compare_results.py jmp        # against the values JMP gave, where a case has them

A case (dev/tests/reference/cases/<case>.json) is plain data: the table, the analysis and its roles, and the
numbers to compare - each with its name in ChartLibre's results and in the other program's report. The values
another program gave go in dev/tests/reference/<program>/<case>.json ({"version", "date", "values": {name: value}}),
so a test can check them without that program. The Python reference is computed on the spot: it costs nothing.

The digits are NIST's log relative error (dev/tests/_nist_strd.lre): 15 means every digit agrees, 0 none. Where
the programs are known to compute something else (a quantile definition, a default), the case says so under
"differences", and the report shows the reason next to the digits instead of hiding the number.
"""
from __future__ import annotations

import json
import sys
import warnings
from pathlib import Path
from typing import Any

PROJECT_DIR = Path(__file__).resolve().parents[2]
if str(PROJECT_DIR) not in sys.path:
    sys.path.insert(0, str(PROJECT_DIR))

import numpy as np
import pandas as pd
import statsmodels.tools.sm_exceptions  # noqa: F401 - its "always" filters, set before ours can override them

from dev.tests._nist_strd import lre

REFERENCE_DIR = PROJECT_DIR / "dev" / "tests" / "reference"
CASES_DIR = REFERENCE_DIR / "cases"
PYTHON = "python"


# ----------------------------------------------------------------------
# Cases
# ----------------------------------------------------------------------
def case_paths() -> list[Path]:
    return sorted(CASES_DIR.glob("*.json"))


def load_case(path: Path) -> dict[str, Any]:
    case = json.loads(Path(path).read_text(encoding="utf-8"))
    case.setdefault("name", Path(path).stem)
    case.setdefault("differences", {})
    return case


def case_table(case: dict[str, Any]) -> pd.DataFrame:
    """The rows the case analyses: the table, and only its complete rows when the case says so (both programs
    are then given the same rows, whatever each does with a missing value)."""
    frame = pd.read_csv(PROJECT_DIR / case["table"])
    if case.get("complete_rows"):
        frame = frame.dropna().reset_index(drop=True)
    return frame


def number_names(case: dict[str, Any]) -> list[str]:
    return [number["name"] for number in case["numbers"]]


# ----------------------------------------------------------------------
# ChartLibre's numbers: the computing code the analyses' windows call
# ----------------------------------------------------------------------
def _distribution(case: dict[str, Any], frame: pd.DataFrame) -> dict[str, float]:
    from app.analysis.statistics import describe

    return {key: float(value) for key, value in describe(frame[case["roles"]["y"]].to_numpy(float)).items()
            if isinstance(value, (int, float, np.floating, np.integer))}


def _oneway(case: dict[str, Any], frame: pd.DataFrame) -> dict[str, float]:
    from app.analysis.statistics import group_tests

    y, x = case["roles"]["y"], case["roles"]["x"]
    groups = {str(level): values.to_numpy(float) for level, values in frame.groupby(x, sort=True)[y]}
    found: dict[str, float] = {}
    for row in group_tests(groups):
        found[f"{row['test']}: statistic"] = float(row["statistic"])
        found[f"{row['test']}: p"] = float(row["pvalue"])
    return found


def _fit_model(case: dict[str, Any], frame: pd.DataFrame) -> dict[str, float]:
    from app.analysis import linear_model as lm

    roles = case["roles"]
    factors = [lm.Factor(name, lm.CONTINUOUS, -1.0, 1.0) if kind == "continuous" else lm.Factor(name, kind)
               for name, kind in roles["factors"].items()]
    spec = lm.ModelSpec(factors=factors, responses=[roles["y"]], terms=[(name,) for name in roles["factors"]],
                        alpha=0.05, personality="standard", family="normal", penalty="lasso", direction="backward")
    fit = lm.fit_models(frame, spec)[0]
    found = {f"summary: {key}": float(value) for key, value in fit.summary.items()}
    for _, row in fit.estimates.iterrows():
        found[f"estimate: {row['Term']}"] = float(row["Estimate"])
        found[f"std error: {row['Term']}"] = float(row["Std Error"])
    for _, row in fit.effect_tests.iterrows():
        found[f"effect F: {row['Term']}"] = float(row["F Ratio"])
        found[f"effect p: {row['Term']}"] = float(row["Prob > F"])
    return found


CHARTLIBRE = {"Distribution": _distribution, "Oneway": _oneway, "Fit Model": _fit_model}


def chartlibre_values(case: dict[str, Any]) -> dict[str, float]:
    """The case's numbers as ChartLibre computes them, by the case's names."""
    found = CHARTLIBRE[case["analysis"]](case, case_table(case))
    return {number["name"]: found[number["chartlibre"]] for number in case["numbers"]}


# ----------------------------------------------------------------------
# The Python reference: scipy and statsmodels called directly, as JMP defines each number
# ----------------------------------------------------------------------
def _python_distribution(case: dict[str, Any], frame: pd.DataFrame) -> dict[str, float]:
    from scipy import stats

    x = frame[case["roles"]["y"]].to_numpy(float)
    n, mean, sd = x.size, float(np.mean(x)), float(np.std(x, ddof=1))
    sem = float(sd / np.sqrt(n))
    t = float(stats.t.ppf(0.975, n - 1))
    # JMP's quantiles: the (n + 1)p-th value, interpolated (numpy's "weibull").
    q = {p: float(np.quantile(x, p, method="weibull")) for p in (0.25, 0.5, 0.75)}
    return {"N": float(n), "Mean": mean, "Std Dev": sd, "Std Err Mean": sem,
            "Upper 95% Mean": mean + t * sem, "Lower 95% Mean": mean - t * sem,
            "Skewness": float(stats.skew(x, bias=False)), "Kurtosis": float(stats.kurtosis(x, bias=False)),
            "Minimum": float(x.min()), "Maximum": float(x.max()),
            "Quartile 25%": q[0.25], "Median": q[0.5], "Quartile 75%": q[0.75]}


def _python_oneway(case: dict[str, Any], frame: pd.DataFrame) -> dict[str, float]:
    from scipy import stats
    from statsmodels.stats.oneway import anova_oneway

    y, x = case["roles"]["y"], case["roles"]["x"]
    samples = [values.to_numpy(float) for _, values in frame.groupby(x, sort=True)[y]]
    anova = stats.f_oneway(*samples)
    welch = anova_oneway(samples, use_var="unequal")
    levene = stats.levene(*samples, center="median")
    return {"F Ratio": float(anova.statistic), "Prob > F": float(anova.pvalue),
            "Welch F Ratio": float(welch.statistic), "Welch Prob > F": float(welch.pvalue),
            "Brown-Forsythe F Ratio": float(levene.statistic), "Brown-Forsythe Prob > F": float(levene.pvalue)}


def _python_fit_model(case: dict[str, Any], frame: pd.DataFrame) -> dict[str, float]:
    import statsmodels.formula.api as smf
    from statsmodels.stats.anova import anova_lm

    roles = case["roles"]
    y = roles["y"]
    nominal = [name for name, kind in roles["factors"].items() if kind != "continuous"]
    terms = [f"C(Q('{name}'), Sum)" if name in nominal else f"Q('{name}')" for name in roles["factors"]]
    fit = smf.ols(f"Q('{y}') ~ " + " + ".join(terms), data=frame).fit()
    found = {"RSquare": float(fit.rsquared), "RSquare Adj": float(fit.rsquared_adj),
             "Root Mean Square Error": float(np.sqrt(fit.mse_resid)), "Observations": float(fit.nobs)}
    names: dict[str, str] = {"Intercept": "Intercept"}
    for name, term in zip(roles["factors"], terms):
        if name in nominal:
            # Sum coding (JMP's): one estimate per level but the last, named as JMP names it.
            levels = sorted(frame[name].astype(str).unique())
            for i, level in enumerate(levels[:-1]):
                names[f"{term}[S.{level}]"] = f"{name}[{level}]"
        else:
            names[term] = name
    for key, label in names.items():
        found[f"Estimate {label}"] = float(fit.params[key])
        found[f"Std Error {label}"] = float(fit.bse[key])
    effects = anova_lm(fit, typ=3)
    for name, term in zip(roles["factors"], terms):
        found[f"F Ratio {name}"] = float(effects.loc[term, "F"])
        found[f"Prob > F {name}"] = float(effects.loc[term, "PR(>F)"])
    return found


PYTHON_REFERENCE = {"Distribution": _python_distribution, "Oneway": _python_oneway, "Fit Model": _python_fit_model}


def reference_values(case: dict[str, Any], program: str = PYTHON) -> dict[str, float]:
    """The case's numbers as *program* gave them: the Python reference computed now, another program's as kept
    in dev/tests/reference/<program>/<case>.json (empty when it has not been run yet)."""
    if program == PYTHON:
        return PYTHON_REFERENCE[case["analysis"]](case, case_table(case))
    path = REFERENCE_DIR / program / f"{case['name']}.json"
    if not path.exists():
        return {}
    return {name: float(value) for name, value in json.loads(path.read_text(encoding="utf-8"))["values"].items()}


# ----------------------------------------------------------------------
# The comparison
# ----------------------------------------------------------------------
def compare(case: dict[str, Any], program: str = PYTHON) -> list[dict[str, Any]]:
    """One row per number: both values, the correct digits, and the reason the case gives for a difference."""
    with warnings.catch_warnings():  # statsmodels' notes on the diagnostics ChartLibre also computes
        warnings.simplefilter("ignore")
        ours = chartlibre_values(case)
        theirs = reference_values(case, program)
    rows = []
    for name in number_names(case):
        other = theirs.get(name)
        rows.append({"name": name, "chartlibre": ours[name], "other": other,
                     "digits": None if other is None else lre(ours[name], other),
                     "difference": case["differences"].get(name, "")})
    return rows


def report(program: str = PYTHON) -> str:
    lines = [f"ChartLibre against {program}: correct digits (15 = all)"]
    for path in case_paths():
        case = load_case(path)
        lines.append(f"\n{case['name']} - {case['analysis']} ({case['table']})")
        for row in compare(case, program):
            other = "not run" if row["other"] is None else f"{row['other']:.10g}"
            digits = "" if row["digits"] is None else f"{row['digits']:5.1f}"
            note = f"  [{row['difference']}]" if row["difference"] else ""
            lines.append(f"  {row['name']:28}{row['chartlibre']:>20.10g}{other:>20}{digits:>7}{note}")
    return "\n".join(lines)


if __name__ == "__main__":
    print(report(sys.argv[1] if len(sys.argv) > 1 else PYTHON))
