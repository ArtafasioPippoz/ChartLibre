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
from dev.tools import compare_clinical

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


def _model(case: dict[str, Any]):
    """The case's model as f(x, b) and its parameters' names and starts (the expression uses numpy's names)."""
    model = case["model"]
    names = list(model["start"])
    expression = compile(model["python"], case["name"], "eval")

    def f(x, b):
        return eval(expression, {"exp": np.exp, "log": np.log, "sqrt": np.sqrt, "x": x, **dict(zip(names, b))})

    return f, names, np.array([float(model["start"][name]) for name in names])


def _nonlinear(case: dict[str, Any], frame: pd.DataFrame) -> dict[str, float]:
    from app.analysis.fit import fit_curve

    f, names, start = _model(case)
    x, y = frame[case["roles"]["x"]].to_numpy(float), frame[case["roles"]["y"]].to_numpy(float)
    fit = fit_curve(f, x, y, start)
    sse = float(np.sum(fit.residual ** 2))
    found = {"SSE": sse, "RMSE": float(np.sqrt(sse / fit.dof))}
    for name, value, error in zip(names, fit.params, fit.std):
        found[f"estimate: {name}"], found[f"std error: {name}"] = float(value), float(error)
    return found


def _standardised(case: dict[str, Any], frame: pd.DataFrame) -> np.ndarray:
    columns = case["roles"]["columns"]
    return ((frame[columns] - frame[columns].mean()) / frame[columns].std(ddof=1)).to_numpy(float)


def _by_size(labels: np.ndarray, values: np.ndarray) -> dict[str, float]:
    """Each cluster's size and mean of *values*, the clusters named 1, 2, ... largest first."""
    ids, sizes = np.unique(labels, return_counts=True)
    found: dict[str, float] = {}
    for k, i in enumerate(np.argsort(-sizes, kind="stable"), start=1):
        found[f"size {k}"] = float(sizes[i])
        found[f"mean {k}"] = float(values[labels == ids[i]].mean())
    return found


def _hierarchical(case: dict[str, Any], frame: pd.DataFrame) -> dict[str, float]:
    from app.analysis.clustering import cluster_hierarchical

    roles = case["roles"]
    labels, _ = cluster_hierarchical(_standardised(case, frame), scipy_tool="fcluster", clusters=roles["clusters"],
                                     linkage_method="ward", metric="euclidean", criterion="maxclust",
                                     distance_threshold=0)
    return _by_size(np.asarray(labels), frame[roles["summarise"]].to_numpy(float))


def _partition(case: dict[str, Any], frame: pd.DataFrame) -> dict[str, float]:
    from app.analysis.partition import CONTINUOUS as TREE_CONTINUOUS
    from app.analysis.partition import PartitionSpec, partition

    roles = case["roles"]
    kinds = {name: TREE_CONTINUOUS for name in [roles["y"], *roles["factors"]]}
    result = partition(frame, PartitionSpec(roles["y"], list(roles["factors"]), kinds, splits=roles["splits"],
                                            min_leaf=roles["min_leaf"]))
    leaves = result.leaves.sort_values("Mean", kind="stable").reset_index(drop=True)
    found = {"rsquare": float(result.summary["R² (training)"])}
    for k, row in leaves.iterrows():
        found[f"count {k + 1}"], found[f"mean {k + 1}"] = float(row["Count"]), float(row["Mean"])
    return found


def _fit_y_by_x(case: dict[str, Any], frame: pd.DataFrame) -> dict[str, float]:
    """Fit Y by X as its window computes it: every number of its tables, as "table: measure" (a two-column table),
    "test: statistic" and "test: p" (a tests table) or "estimate: term" and "std error: term"."""
    from app.analysis.fit_y_by_x import fit_y_by_x

    y, x = case["roles"]["y"], case["roles"]["x"]
    continuous = {"Bivariate": (True, True), "Contingency": (False, False), "Logistic": (False, True)}
    y_continuous, x_continuous = continuous[case["analysis"]]
    result = fit_y_by_x(frame, y, x, y_continuous=y_continuous, x_continuous=x_continuous)
    found: dict[str, float] = {}
    for title, table in result.tables.items():
        columns = list(table.columns)
        if columns[:2] == ["Measure", "Value"]:
            for _, row in table.iterrows():
                found[f"{title}: {row['Measure']}"] = float(row["Value"])
        elif "test" in columns and "statistic" in columns:
            for _, row in table.iterrows():
                found[f"{row['test']}: statistic"], found[f"{row['test']}: p"] = float(row["statistic"]), float(row["pvalue"])
        elif "Term" in columns and "Estimate" in columns:
            for _, row in table.iterrows():
                found[f"estimate: {row['Term']}"] = float(row["Estimate"])
                found[f"std error: {row['Term']}"] = float(row["Std Error"])
    return found


CHARTLIBRE = {"Distribution": _distribution, "Oneway": _oneway, "Fit Model": _fit_model, "Nonlinear": _nonlinear,
              "Hierarchical Cluster": _hierarchical, "Partition": _partition, "Bivariate": _fit_y_by_x,
              "Contingency": _fit_y_by_x, "Logistic": _fit_y_by_x, **compare_clinical.CHARTLIBRE}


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


def _python_nonlinear(case: dict[str, Any], frame: pd.DataFrame) -> dict[str, float]:
    from scipy.optimize import least_squares

    f, names, start = _model(case)
    x, y = frame[case["roles"]["x"]].to_numpy(float), frame[case["roles"]["y"]].to_numpy(float)
    # Levenberg-Marquardt to the valley, Gauss-Newton to its last digit; errors from the Jacobian there.
    fit = least_squares(lambda b: f(x, b) - y, start, method="lm", xtol=1e-15, ftol=1e-15, gtol=1e-15,
                        max_nfev=100_000, x_scale="jac")
    b = fit.x
    for _ in range(50):  # Gauss-Newton to the bottom of the valley, with a central-difference Jacobian
        steps = np.maximum(np.abs(b), 1e-300) * 1e-6
        jac = np.column_stack([(f(x, b + step * unit) - f(x, b - step * unit)) / (2 * step)
                               for step, unit in zip(steps, np.eye(b.size))])
        move = np.linalg.lstsq(jac, y - f(x, b), rcond=None)[0]
        b = b + move
        if np.all(np.abs(move) <= 1e-16 * np.abs(b)):
            break
    residual = y - f(x, b)
    sse = float(np.sum(residual ** 2))
    dof = x.size - start.size
    covariance = np.linalg.inv(jac.T @ jac) * sse / dof
    found = {"SSE": sse, "RMSE": float(np.sqrt(sse / dof))}
    for name, value, variance in zip(names, b, np.diag(covariance)):
        found[name], found[f"Std Error {name}"] = float(value), float(np.sqrt(variance))
    return found


def _python_hierarchical(case: dict[str, Any], frame: pd.DataFrame) -> dict[str, float]:
    from sklearn.cluster import AgglomerativeClustering

    roles = case["roles"]
    labels = AgglomerativeClustering(n_clusters=roles["clusters"], linkage="ward").fit_predict(_standardised(case, frame))
    found = _by_size(labels, frame[roles["summarise"]].to_numpy(float))
    return {name: found[key] for name, key in _named(case).items()}


def _python_partition(case: dict[str, Any], frame: pd.DataFrame) -> dict[str, float]:
    from sklearn.tree import DecisionTreeRegressor

    roles = case["roles"]
    x, y = frame[roles["factors"]].to_numpy(float), frame[roles["y"]].to_numpy(float)
    tree = DecisionTreeRegressor(max_leaf_nodes=roles["splits"] + 1, min_samples_leaf=roles["min_leaf"]).fit(x, y)
    predicted = tree.predict(x)
    means, counts = np.unique(predicted, return_counts=True)
    found = {"rsquare": float(1 - np.sum((y - predicted) ** 2) / np.sum((y - y.mean()) ** 2))}
    for k, (mean, count) in enumerate(zip(means, counts), start=1):
        found[f"count {k}"], found[f"mean {k}"] = float(count), float(mean)
    return {name: found[key] for name, key in _named(case).items()}


def _python_bivariate(case: dict[str, Any], frame: pd.DataFrame) -> dict[str, float]:
    import statsmodels.api as sm

    y, x = case["roles"]["y"], case["roles"]["x"]
    fit = sm.OLS(frame[y].to_numpy(float), sm.add_constant(frame[x].to_numpy(float))).fit()
    found = {"RSquare": float(fit.rsquared), "RSquare Adj": float(fit.rsquared_adj),
             "Root Mean Square Error": float(np.sqrt(fit.mse_resid)), "Observations": float(fit.nobs)}
    for i, term in enumerate(("Intercept", x)):
        found[f"Estimate {term}"], found[f"Std Error {term}"] = float(fit.params[i]), float(fit.bse[i])
    return found


def _python_contingency(case: dict[str, Any], frame: pd.DataFrame) -> dict[str, float]:
    from scipy.stats import chi2, chi2_contingency

    table = pd.crosstab(frame[case["roles"]["x"]], frame[case["roles"]["y"]]).to_numpy(float)
    pearson = chi2_contingency(table, correction=False)
    expected = pearson.expected_freq
    observed = table > 0
    g = float(2 * np.sum(table[observed] * np.log(table[observed] / expected[observed])))
    return {"Pearson ChiSquare": float(pearson.statistic), "Pearson Prob>ChiSq": float(pearson.pvalue),
            "Likelihood Ratio ChiSquare": g, "Likelihood Ratio Prob>ChiSq": float(chi2.sf(g, pearson.dof))}


def _python_logistic(case: dict[str, Any], frame: pd.DataFrame) -> dict[str, float]:
    import statsmodels.api as sm

    y, x = case["roles"]["y"], case["roles"]["x"]
    second = sorted(frame[y].astype(str).unique())[1]  # JMP gives the log odds of the second level / the first
    outcome = (frame[y].astype(str) == second).to_numpy(float)
    fit = sm.Logit(outcome, sm.add_constant(frame[x].to_numpy(float))).fit(disp=0, method="newton", tol=1e-14,
                                                                            maxiter=200)
    found = {"-LogLikelihood Full": float(-fit.llf), "-LogLikelihood Reduced": float(-fit.llnull),
             "ChiSquare": float(fit.llr), "Prob>ChiSq": float(fit.llr_pvalue)}
    for i, term in enumerate(("Intercept", x)):
        found[f"Estimate {term}"], found[f"Std Error {term}"] = float(fit.params[i]), float(fit.bse[i])
    return found


def _named(case: dict[str, Any]) -> dict[str, str]:
    """The case's names of its numbers, by ChartLibre's keys - for the references that compute the same keys."""
    return {number["name"]: number["chartlibre"] for number in case["numbers"]}


PYTHON_REFERENCE = {"Distribution": _python_distribution, "Oneway": _python_oneway, "Fit Model": _python_fit_model,
                    "Nonlinear": _python_nonlinear, "Hierarchical Cluster": _python_hierarchical,
                    "Partition": _python_partition, "Bivariate": _python_bivariate,
                    "Contingency": _python_contingency, "Logistic": _python_logistic,
                    **compare_clinical.PYTHON_REFERENCE}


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
    """ChartLibre against one program, as text."""
    return report_table([program])


#: The programs a comparison table shows when none are named: the Python reference, and JMP where it has run.
def programs_with_values() -> list[str]:
    return [PYTHON, *sorted(path.name for path in REFERENCE_DIR.iterdir()
                            if path.is_dir() and path.name != "cases" and any(path.glob("*.json")))]


def comparison(case: dict[str, Any], programs: list[str]) -> list[dict[str, Any]]:
    """One row per number: ChartLibre's value, then each program's value and correct digits, and the case's reason
    for a difference."""
    by_program = {program: {row["name"]: row for row in compare(case, program)} for program in programs}
    rows = []
    for name in number_names(case):
        first = by_program[programs[0]][name]
        rows.append({"name": name, "chartlibre": first["chartlibre"], "difference": first["difference"],
                     "programs": {program: (by_program[program][name]["other"], by_program[program][name]["digits"])
                                  for program in programs}})
    return rows


def _value(value: float | None) -> str:
    return "-" if value is None else f"{value:.12g}"


def _digits(digits: float | None) -> str:
    return "" if digits is None else f"{digits:.1f}"


def report_table(programs: list[str] | None = None) -> str:
    """The comparison table as text: per case, each number's value in ChartLibre and in each program, and the
    digits each agrees to (15 = all); a declared difference is marked * and explained under the table."""
    programs = programs or programs_with_values()
    names = {PYTHON: "Python"}
    header = ["Number", "ChartLibre"]
    for program in programs:
        header += [names.get(program, program.upper()), "digits"]
    lines = ["Correct digits: 15 = every digit agrees, 0 = none. * = a difference the case explains.", ""]
    for path in case_paths():
        case = load_case(path)
        rows = comparison(case, programs)
        table = [header]
        notes: list[str] = []
        for row in rows:
            cells = [row["name"] + (" *" if row["difference"] else ""), _value(row["chartlibre"])]
            for program in programs:
                value, digits = row["programs"][program]
                cells += [_value(value), _digits(digits)]
            table.append(cells)
            if row["difference"] and row["difference"] not in notes:
                notes.append(row["difference"])
        widths = [max(len(line[i]) for line in table) for i in range(len(header))]
        lines.append(f"{case['name']} - {case['analysis']}")
        for i, line in enumerate(table):
            lines.append("  " + "  ".join(cell.ljust(width) if j == 0 else cell.rjust(width)
                                          for j, (cell, width) in enumerate(zip(line, widths))))
            if i == 0:
                lines.append("  " + "  ".join("-" * width for width in widths))
        lines += [f"  * {note}" for note in notes] + [""]
    return "\n".join(lines)


# ----------------------------------------------------------------------
# Verdicts, for the pages (this one and nist_report.py's)
# ----------------------------------------------------------------------
OK, FAIR, KO, EXPLAINED = "ok", "fair", "ko", "explained"
#: The mark and the word of each verdict.
VERDICTS = {OK: ("✔", "OK"), FAIR: ("≈", "so-so"), KO: ("✘", "KO"), EXPLAINED: ("i", "explained")}
#: Against another program: from 7 digits the two agree past anything either prints; under 4 they do not agree.
AGREE_DIGITS, CLOSE_DIGITS = 7.0, 4.0

PAGE_CSS = (
    "body{font:14px -apple-system,Segoe UI,sans-serif;margin:24px;color:#222;max-width:1200px}"
    "h1{margin-bottom:4px}h2{margin:28px 0 6px}"
    "table{border-collapse:collapse;margin:8px 0 4px}th,td{padding:4px 10px;border-bottom:1px solid #e3e3e3}"
    "td.n{text-align:right;font-variant-numeric:tabular-nums}th{background:#f3f3f3;text-align:right}"
    "th:first-child,td:first-child{text-align:left}"
    "td.v{text-align:right;font-variant-numeric:tabular-nums;white-space:nowrap;font-weight:600}"
    "td.ok{background:#dafbe1;color:#116329}td.fair{background:#fff3c4;color:#7a5300}"
    "td.ko{background:#ffd7d5;color:#a40e26}td.explained{background:#ddf4ff;color:#0a3069}"
    ".mark{display:inline-block;width:1.3em;text-align:center}"
    ".badge{display:inline-block;padding:3px 10px;border-radius:12px;margin:0 6px 6px 0;font-weight:600}"
    ".badge.ok{background:#dafbe1;color:#116329}.badge.fair{background:#fff3c4;color:#7a5300}"
    ".badge.ko{background:#ffd7d5;color:#a40e26}.badge.explained{background:#ddf4ff;color:#0a3069}"
    ".verdict{font-size:18px;font-weight:700;margin:12px 0}.verdict.ok{color:#116329}"
    ".verdict.fair{color:#7a5300}.verdict.ko{color:#a40e26}"
    ".note{color:#555;font-size:12px;margin:2px 0}.legend td{border:none;padding:2px 10px 2px 0}"
)


def verdict(digits: float | None, good: float, close: float, explained: bool = False) -> str | None:
    """OK from *good* digits, so-so from *close*, KO under it; a difference the case explains is "explained"
    unless it is OK anyway. None when there is no number to judge."""
    if digits is None:
        return None
    if digits >= good:
        return OK
    if explained:
        return EXPLAINED
    return FAIR if digits >= close else KO


def verdict_cell(kind: str | None, text: str, title: str = "") -> str:
    """A table cell showing *text* with the verdict's mark and colour; *title* the tooltip."""
    import html

    if kind is None:
        return f"<td class='v'>{html.escape(text)}</td>"
    mark, word = VERDICTS[kind]
    tip = html.escape(f"{word}: {title}" if title else word, quote=True)
    return f"<td class='v {kind}' title='{tip}'><span class='mark'>{mark}</span>{html.escape(text)}</td>"


def verdict_summary(kinds: list[str | None], what: str = "numbers") -> str:
    """The overall verdict in words and a badge per verdict with how many: the top of a page."""
    counts = {kind: kinds.count(kind) for kind in VERDICTS}
    total = sum(counts.values())
    if counts[KO]:
        line = (KO, f"{VERDICTS[KO][0]} {counts[KO]} of {total} {what} do not agree: see the red cells.")
    elif counts[FAIR]:
        line = (FAIR, f"{VERDICTS[FAIR][0]} No failure, but {counts[FAIR]} of {total} {what} only roughly agree.")
    else:
        line = (OK, f"{VERDICTS[OK][0]} All good: every one of the {total} {what} agrees"
                    + (", or differs for a reason given" if counts[EXPLAINED] else "") + ".")
    badges = "".join(f"<span class='badge {kind}'>{mark} {word}: {counts[kind]}</span>"
                     for kind, (mark, word) in VERDICTS.items())
    return f"<p class='verdict {line[0]}'>{line[1]}</p><p>{badges}</p>"


def verdict_legend(ok: str, fair: str, ko: str, explained: str) -> str:
    rows = zip(VERDICTS, (ok, fair, ko, explained))
    return "<table class='legend'>" + "".join(
        f"<tr><td><span class='badge {kind}'>{VERDICTS[kind][0]} {VERDICTS[kind][1]}</span></td><td>{text}</td></tr>"
        for kind, text in rows) + "</table>"


def report_html(path: Path, programs: list[str] | None = None) -> Path:
    """The comparison table as an HTML page at *path*: a table per case, each program's digits with a verdict -
    OK, so-so, KO, or a difference the case explains - and the verdict of the whole at the top."""
    import html

    programs = programs or programs_with_values()
    names = {PYTHON: "Python"}
    kinds: list[str | None] = []
    sections: list[str] = []
    for case_path in case_paths():
        case = load_case(case_path)
        rows = comparison(case, programs)
        section = [f"<h2>{html.escape(case['name'])} &ndash; {html.escape(case['analysis'])}</h2><table><tr>"
                   "<th>Number</th><th>ChartLibre</th>"
                   + "".join(f"<th>{html.escape(names.get(p, p.upper()))}</th><th>digits</th>" for p in programs)
                   + "</tr>"]
        notes: list[str] = []
        for row in rows:
            mark = " *" if row["difference"] else ""
            cells = f"<td>{html.escape(row['name'])}{mark}</td><td class='n'>{_value(row['chartlibre'])}</td>"
            for program in programs:
                value, digits = row["programs"][program]
                kind = verdict(digits, AGREE_DIGITS, CLOSE_DIGITS, explained=bool(row["difference"]))
                kinds.append(kind)
                cells += f"<td class='n'>{_value(value)}</td>" + verdict_cell(
                    kind, _digits(digits) if digits is not None else "-", row["difference"])
            section.append(f"<tr>{cells}</tr>")
            if row["difference"] and row["difference"] not in notes:
                notes.append(row["difference"])
        section.append("</table>" + "".join(f"<p class='note'>* {html.escape(note)}</p>" for note in notes))
        sections.append("".join(section))
    shown = ", ".join(names.get(p, p.upper()) for p in programs)
    parts = ["<!DOCTYPE html><html><head><meta charset='utf-8'><title>ChartLibre compared</title>",
             f"<style>{PAGE_CSS}</style></head><body>",
             f"<h1>ChartLibre compared with {html.escape(shown)}</h1>",
             verdict_summary(kinds),
             "<p>Each number is computed by ChartLibre and by the other program; <i>digits</i> is how many "
             "significant digits the two have in common (15 = all of them, 0 = none).</p>",
             verdict_legend(f"{AGREE_DIGITS:g} digits or more: the same number, past anything either program prints.",
                            f"{CLOSE_DIGITS:g} to {AGREE_DIGITS:g} digits: close, worth a look.",
                            f"under {CLOSE_DIGITS:g} digits: a different number.",
                            "a different number for a known reason (*), given under the table."),
             *sections, "</body></html>"]
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(parts), encoding="utf-8")
    return path


#: Where the comparison table is written as a page, to open.
HTML_REPORT = PROJECT_DIR / "dev" / "test_results" / "comparison.html"
#: The copy the README and the manual link to: written with JMP in it, kept with the sources.
DOCS_REPORT = PROJECT_DIR / "app" / "docs" / "validation" / "jmp_comparison.html"


def write_pages(programs: list[str] | None = None) -> Path:
    """The page to open, and the copy in app/docs/validation when JMP is among the programs; returns the first."""
    programs = programs or programs_with_values()
    written = report_html(HTML_REPORT, programs)
    if "jmp" in programs:
        DOCS_REPORT.parent.mkdir(parents=True, exist_ok=True)
        DOCS_REPORT.write_text(written.read_text(encoding="utf-8"), encoding="utf-8")
        print(f"Copied for the README and the manual: {DOCS_REPORT}")
    return written

if __name__ == "__main__":
    chosen = sys.argv[1:] or None
    print(report_table(chosen))
    print(f"As a page: {write_pages(chosen)}")
