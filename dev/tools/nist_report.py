"""Print how many digits ChartLibre gets right on the NIST reference datasets.

    python3 dev/tools/nist_report.py

The table behind dev/tests/test_nist_validation.py: for every
dataset, the correct significant digits (LRE) of what ChartLibre computes
against the certified values NIST publishes. 15 (11 for the nonlinear
problems) means every digit certified; 0 means none. The same as a page, each number marked OK, so-so or KO
against the floor the test asks: dev/test_results/nist_report.html, and its copy in app/docs/validation/
that the README and the manual link to.
"""
from __future__ import annotations

import sys
import warnings
from pathlib import Path

PROJECT_DIR = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PROJECT_DIR))

import numpy as np

from app.analysis.fit import fit_curve
from app.analysis.interpolation import (
    MODEL_POLYNOMIAL,
    InterpolationSettings,
    interpolate,
)
from app.analysis.statistics import describe, group_tests
from app.plugin_api.functions.optimizers import DOGBOX, LEVENBERG, TRUST_REGION
from dev.tests import _nist_strd as nist
from dev.tests import test_nist_validation as floors
from dev.tools import compare_results as cr
from dev.tests._nist_models import LOG_RESPONSE, MODELS

#: The local least-squares methods; the global ones finish with trust region.
LEAST_SQUARES = [TRUST_REGION, DOGBOX, LEVENBERG]


#: Where the page is written, to open.
HTML_REPORT = PROJECT_DIR / "dev" / "test_results" / "nist_report.html"
#: The copy the README and the manual link to, kept with the sources.
DOCS_REPORT = PROJECT_DIR / "app" / "docs" / "validation" / "nist_report.html"
#: Under the test's floor by up to this many digits is so-so; further down, KO.
SO_SO = 2.0
#: The test's floors (dev/tests/test_nist_validation.py).
NONLINEAR_FLOOR = 6.0
POLYNOMIAL_FLOORS = dict(floors._CASES_THE_INTERPOLATION_POLYNOMIAL_REPRODUCES_THE_CERTIFIED_COEFFICIENTS)
MEAN_FLOOR, STD_FLOOR = 14.0, 8.0
ANOVA_FLOORS = dict(floors._CASES_THE_ANOVA_REPRODUCES_THE_CERTIFIED_F_STATISTIC)
#: Methods the test checks; dogbox is offered by the Fit but not tested.
TESTED = (TRUST_REGION, LEVENBERG)
#: Cells known to fall short, and why (the test leaves them out or treats them apart).
KNOWN = {
    ("MGH17", 1, TRUST_REGION): "needs more than 800 evaluations from NIST's far start; with 5000 (as the test "
                                "gives it) it reaches 8 digits",
    ("BoxBOD", 1, LEVENBERG): "Levenberg-Marquardt ignores bounds and goes to another valley from the far start; "
                              "trust region from the same start finds the answer",
}
EXACT_FIT_NOTE = ("Lanczos1 is generated without noise: its residuals are rounding error, so the standard errors "
                  "cannot be reproduced; the parameters are right")
ANOVA_LIMIT_NOTE = ("the data cannot be stored in double precision to more than about four digits of F: no "
                    "program does better")


def _floor_verdict(digits: float, floor: float, known: str = "") -> str:
    return cr.verdict(digits, floor, floor - SO_SO, explained=bool(known)) or cr.KO


def nonlinear(budget: int) -> list[dict]:
    print(f"Nonlinear least squares (Fit), budget {budget} evaluations: parameters / standard errors")
    header = "".join(f"{key[:12] + ' ' + str(start):>18}" for key in LEAST_SQUARES for start in (1, 2))
    print(f"{'dataset':10}{'difficulty':11}{header}")
    rows = []
    for name, model in MODELS.items():
        data = nist.nonlinear(name)
        target = np.log(data.y) if name in LOG_RESPONSE else data.y
        cells, results = [], []
        for key in LEAST_SQUARES:
            for number, start in ((1, data.start1), (2, data.start2)):
                fit = fit_curve(model, data.x, target, start, optimizer=key, max_nfev=budget)
                params = min(nist.lre(a, c, nist.NONLINEAR_DIGITS) for a, c in zip(fit.params, data.params))
                std = min(nist.lre(a, c, nist.NONLINEAR_DIGITS) for a, c in zip(fit.std, data.std))
                cells.append(f"{params:5.1f} / {std:4.1f}")
                results.append({"method": key, "start": number, "params": params, "std": std})
        print(f"{name:10}{data.difficulty:11}" + "".join(f"{cell:>18}" for cell in cells))
        rows.append({"name": name, "difficulty": data.difficulty, "results": results})
    return rows


def linear() -> list[dict]:
    print("\nPolynomials (Interpolation, NumPy polyfit): coefficients")
    rows = []
    for name in ("Norris", "Pontius", "Filip", "Wampler1", "Wampler2", "Wampler3", "Wampler4", "Wampler5"):
        data = nist.linear(name)
        degree = data.params.size - 1
        order = np.argsort(data.x, kind="stable")
        fitted = interpolate(
            MODEL_POLYNOMIAL, data.x[order], data.y[order], data.x[order], InterpolationSettings(degree=degree)
        )
        coefficients = [fitted.params[f"c{i}"] for i in range(degree + 1)][::-1]
        digits = min(nist.lre(a, c) for a, c in zip(coefficients, data.params))
        print(f"  {name:10} degree {degree:2}  {digits:5.1f}")
        rows.append({"name": name, "degree": degree, "digits": digits})
    return rows


def univariate() -> list[dict]:
    print("\nSummary statistics (Statistics): mean / standard deviation")
    rows = []
    for name in ("PiDigits", "Lottery", "Lew", "Mavro", "Michelso", "NumAcc1", "NumAcc2", "NumAcc3", "NumAcc4"):
        data = nist.univariate(name)
        summary = describe(data.values)
        mean, std = nist.lre(summary['mean'], data.mean), nist.lre(summary['std'], data.std)
        print(f"  {name:10} {mean:5.1f} / {std:4.1f}")
        rows.append({"name": name, "mean": mean, "std": std})
    return rows


def anova() -> list[dict]:
    print("\nOne-way ANOVA (Statistics): F")
    rows = []
    for name in ANOVA_FLOORS:
        data = nist.anova(name)
        statistic = float(group_tests(data.groups)[0]["statistic"])
        digits = nist.lre(statistic, data.f_statistic)
        print(f"  {name:10} {digits:5.1f}")
        rows.append({"name": name, "digits": digits})
    return rows


def _cell(kind: str, text: str, title: str) -> str:
    return cr.verdict_cell(kind, text, title)


def page(budget: int, fits: list[dict], polynomials: list[dict], summaries: list[dict], anovas: list[dict]) -> str:
    kinds: list[str | None] = []

    def judged(digits: float, floor: float, known: str = "", what: str = "") -> str:
        kind = _floor_verdict(digits, floor, known)
        kinds.append(kind)
        return _cell(kind, f"{digits:.1f}", known or f"{what}needs {floor:g} digits")

    names = {TRUST_REGION: "trust region", DOGBOX: "dogbox", LEVENBERG: "Levenberg-Marquardt"}
    fit_head = "".join(f"<th colspan='2'>{names.get(key, key)} &middot; start {start}"
                       + ("" if key in TESTED else " <sup>&dagger;</sup>") + "</th>"
                       for key in LEAST_SQUARES for start in (1, 2))
    sub_head = "<tr><th></th><th></th>" + "<th>par.</th><th>s.e.</th>" * (2 * len(LEAST_SQUARES)) + "</tr>"
    fit_rows = []
    for row in fits:
        cells = f"<td>{row['name']}</td><td>{row['difficulty']}</td>"
        for result in row["results"]:
            known = KNOWN.get((row["name"], result["start"], result["method"]), "")
            if result["method"] not in TESTED and not known:
                known_params = known_std = ""
            else:
                known_params = known_std = known
            if row["name"] == "Lanczos1":
                known_std = EXACT_FIT_NOTE
            if result["method"] in TESTED:
                cells += judged(result["params"], NONLINEAR_FLOOR, known_params, "parameters: ")
                cells += judged(result["std"], NONLINEAR_FLOOR, known_std, "standard errors: ")
            else:  # shown as they are, not counted against the test
                for value, note in ((result["params"], known_params), (result["std"], known_std)):
                    kind = _floor_verdict(value, NONLINEAR_FLOOR, note)
                    cells += _cell(kind, f"{value:.1f}", note or "not checked by the test")
        fit_rows.append(f"<tr>{cells}</tr>")
    polynomial_rows = [f"<tr><td>{r['name']}</td><td class='n'>{r['degree']}</td>"
                       + judged(r["digits"], POLYNOMIAL_FLOORS[r["name"]]) + "</tr>" for r in polynomials]
    summary_rows = [f"<tr><td>{r['name']}</td>" + judged(r["mean"], MEAN_FLOOR, what="mean: ")
                    + judged(r["std"], STD_FLOOR, what="standard deviation: ") + "</tr>" for r in summaries]
    anova_rows = [f"<tr><td>{r['name']}</td>"
                  + judged(r["digits"], ANOVA_FLOORS[r["name"]],
                           what=(ANOVA_LIMIT_NOTE + "; " if ANOVA_FLOORS[r["name"]] < 5 else "")) + "</tr>"
                  for r in anovas]
    dogbox_fails = [f"{row['name']}" for row in fits for result in row["results"]
                    if result["method"] == DOGBOX and result["start"] == 1
                    and min(result["params"], 99.0 if row["name"] == "Lanczos1" else result["std"])
                    < NONLINEAR_FLOOR - SO_SO]
    return "\n".join([
        "<!DOCTYPE html><html><head><meta charset='utf-8'><title>ChartLibre on NIST's reference data</title>",
        f"<style>{cr.PAGE_CSS}</style></head><body>",
        "<h1>ChartLibre on NIST's reference datasets</h1>",
        cr.verdict_summary(kinds, "results the test checks"),
        "<p>NIST publishes datasets with certified answers. Each number is how many significant digits of "
        "ChartLibre's answer are right: 15 is every digit (11 for the nonlinear fits, as many as NIST certifies), "
        "0 none. Each is judged against the floor <code>dev/tests/test_nist_validation.py</code> asks for it; "
        "hover a cell for its floor or the reason.</p>",
        cr.verdict_legend("at or above the test's floor.",
                          f"up to {SO_SO:g} digits under the floor.",
                          f"more than {SO_SO:g} digits under the floor: a wrong answer.",
                          "under the floor for a known reason (hover the cell)."),
        f"<h2>Nonlinear least squares (Fit), {budget} evaluations</h2>",
        "<p class='note'>par. = the worst parameter, s.e. = the worst standard error. Start 1 is NIST's far "
        "starting point, start 2 the near one.</p>",
        f"<table><tr><th>dataset</th><th>difficulty</th>{fit_head}</tr>{sub_head}", *fit_rows, "</table>",
        "<p class='note'>&dagger; dogbox is offered by the Fit but not checked by the test: its cells are not "
        "counted above."
        + (f" From the far start it does not reach the answer on {', '.join(dogbox_fails)}; from the near "
           "start it does." if dogbox_fails else "") + "</p>",
        "<h2>Polynomials (Interpolation, NumPy polyfit): coefficients</h2>",
        "<table><tr><th>dataset</th><th>degree</th><th>digits</th></tr>", *polynomial_rows, "</table>",
        "<h2>Summary statistics (Statistics)</h2>",
        "<table><tr><th>dataset</th><th>mean</th><th>std. deviation</th></tr>", *summary_rows, "</table>",
        "<h2>One-way ANOVA (Statistics): F</h2>",
        "<table><tr><th>dataset</th><th>F</th></tr>", *anova_rows, "</table>",
        f"<p class='note'>SmLs07&ndash;09: {ANOVA_LIMIT_NOTE}.</p>",
        "</body></html>"])


def main() -> None:
    warnings.simplefilter("ignore")
    budget = 800
    with np.errstate(all="ignore"):
        fits = nonlinear(budget)
        polynomials = linear()
        summaries = univariate()
        anovas = anova()
    text = page(budget, fits, polynomials, summaries, anovas)
    for path in (HTML_REPORT, DOCS_REPORT):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    print(f"\nAs a page: {HTML_REPORT}\nCopied for the README and the manual: {DOCS_REPORT}")


if __name__ == "__main__":
    main()
