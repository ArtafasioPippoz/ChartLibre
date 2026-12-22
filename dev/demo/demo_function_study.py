"""The study of functions demo: three exam themes - a real function of one variable, of two, and a complex one.

Each is the classical "studia la funzione" of a calculus or complex analysis exam, with its answer written in
a table of the project (domain, limits, asymptotes, critical points, residues; computed here with SymPy, so
the numbers are exact) and drawn:

* f(x) = x e^(1/x): domain x != 0, a vertical asymptote on the right of 0, the oblique asymptote y = x + 1, a
  minimum at x = 1, convex for x > 0 and concave for x < 0 - the graph, then f, f' and f'' one under the other;
* f(x, y) = x^3 + y^3 - 3xy: critical points by the Hessian (a saddle at the origin, a minimum at (1, 1)), as
  level curves and as a surface;
* f(z) = (z^2 - 1) / (z^2 + 1): zeros at +-1, simple poles at +-i, the residues, and the argument principle -
  domain colouring, and circles around a zero and around both poles with their images.

    python -m dev.demo.demo_function_study
"""
from __future__ import annotations

import html
import os
import re
import tempfile
from pathlib import Path

import numpy as np
import pandas as pd
import sympy as sp

from app.data.demos import DEMO_DIR, DemoProject
from app.data.repo.function_sql import GridRange, function_sql
from app.data.sqlite_repo import SqliteRepo
from app.data_operations import sympy_store
from app.utils import report_html
from dev.demo.build_demos import demo_style
from dev.demo.catalogue import DEMO_PROJECTS
from dev.demo.demo_operations import _store_report

x, y, z = sp.symbols("x y z")

#: Stored as functions of the project: name, formula, its symbols' range.
_REAL = (("f", "x*exp(1/x)"), ("f1", "exp(1/x)*(1 - 1/x)"), ("f2", "exp(1/x)/x**3"), ("asymptote", "x + 1"))
_LINE = {"linewidth": 1.7, "linestyle": "-", "marker": ""}
_GREY = {"linewidth": 1.1, "linestyle": "--", "marker": "", "color": "#7f7f7f"}


def _store(repo: SqliteRepo) -> None:
    for name, code in _REAL:
        sympy_store.save(repo, {
            "function_name": name, "source_type": "expression", "symbols": "", "code_string": code, "from": "-6",
            "to": "6", "points": "300", "description": f"{name}(x), x != 0", "values": {}})
    sympy_store.save(repo, {
        "function_name": "cubic2d", "source_type": "expression", "symbols": "", "code_string": "x**3 + y**3 - 3*x*y",
        "from": "-2", "to": "2", "points": "41", "y_from": "-2", "y_to": "2", "y_points": "41",
        "description": "f(x, y) = x^3 + y^3 - 3xy", "values": {}})


def _branches(name: str, left: float = -6.0, right: float = 6.0, gap: float = 0.02) -> list[tuple[str, str]]:
    """The two branches of a function undefined at 0, so the curve is not joined across it."""
    return [(f"{name}(x)", function_sql(name, {}, GridRange(left, -gap, 240))),
            (f"{name}(x), x > 0", function_sql(name, {}, GridRange(gap, right, 240)))]


def _figure(repo: SqliteRepo, name: str, nrows: int = 1, ncols: int = 1) -> int:
    return int(repo.create_figure_descriptor(
        name=name, nrows=nrows, ncols=ncols, options={"mpl_style": demo_style(), "layout_mode": "constrained"}))


def _axis(repo: SqliteRepo, figure: int, index: int, chart: str, title: str, x_label: str, y_label: str,
          **options) -> int:
    return int(repo.create_axis_descriptor(figure_id=figure, axis_index=index, chart_type=chart, title=title,
                                           x_label=x_label, y_label=y_label,
                                           options={"title": title, "legend": True, **options}))


def _line(repo: SqliteRepo, axis: int, index: int, name: str, sql: str, style: dict, roles: dict | None = None) -> None:
    repo.create_series_descriptor(axis_id=axis, series_index=index, name=name, roles=roles or {"x": "x", "y": "y"},
                                  sql_query=sql, style=style)


def _analysis(title: str, study: pd.DataFrame) -> str:
    """The study as the HTML analysis shown beside a figure: each question of the exam and its answer."""
    def signs(value: object) -> str:
        return re.sub(r"\boo\b", "∞", str(value)).replace("!=", "≠")

    rows = [[html.escape(signs(value)) for value in row] for row in study.itertuples(index=False)]
    headers = [html.escape(str(column)) for column in study.columns]
    return report_html.document(title, "", report_html.section("Analysis", report_html.table(headers, rows)))


def _report(repo: SqliteRepo, figure: int, title: str, study: pd.DataFrame) -> None:
    _store_report(repo, figure, _analysis(title, study))


# --------------------------------------------------------------------------------------------------------------
# 1. One real variable
# --------------------------------------------------------------------------------------------------------------
def _real_study() -> pd.DataFrame:
    """f(x) = x exp(1/x) studied with SymPy: the answers an exam asks for."""
    f = x * sp.exp(1 / x)
    d1, d2 = sp.simplify(sp.diff(f, x)), sp.simplify(sp.diff(f, x, 2))
    slope = sp.limit(f / x, x, sp.oo)
    offset = sp.limit(f - slope * x, x, sp.oo)
    minimum = sp.solve(sp.Eq(d1, 0), x)
    rows = [
        ("Function", "f(x) = x e^(1/x)"),
        ("Domain", "x != 0: (-oo, 0) and (0, +oo)"),
        ("Sign", "f has the sign of x: negative for x < 0, positive for x > 0"),
        ("Limit at 0 from the left", str(sp.limit(f, x, 0, "-")) + ": the curve reaches the origin"),
        ("Limit at 0 from the right", "+" + str(sp.limit(f, x, 0, "+")) + ": the line x = 0 is a vertical asymptote"),
        ("Limit at +-infinity", f"+{sp.limit(f, x, sp.oo)} and {sp.limit(f, x, -sp.oo)}"),
        ("Oblique asymptote", f"y = {'x' if slope == 1 else f'{slope}x'} + {offset}, at both ends"),
        ("First derivative", f"f'(x) = {d1} = e^(1/x) (x - 1) / x"),
        ("Monotonicity", "f' > 0 for x < 0 and for x > 1; f' < 0 for 0 < x < 1"),
        ("Extrema", f"x = {minimum[0]}: a minimum, f({minimum[0]}) = {sp.simplify(f.subs(x, minimum[0]))} (about "
                    f"{float(f.subs(x, minimum[0])):.4f}); no maximum"),
        ("Second derivative", f"f''(x) = {d2}"),
        ("Convexity", "f'' < 0 for x < 0 (concave), f'' > 0 for x > 0 (convex); no inflection points"),
    ]
    return pd.DataFrame(rows, columns=["Question", "Answer"])


def _real_figures(repo: SqliteRepo) -> None:
    study = _real_study()
    fig = _figure(repo, "f(x) = x e^(1/x) - graph and asymptotes")
    _report(repo, fig, "Study of f(x) = x e^(1/x)", study)
    axis = _axis(repo, fig, 0, "Scatter Plot", "f(x) = x e^(1/x)", "x", "f(x)", ylim=[-5.0, 9.0], xlim=[-6.0, 6.0])
    for i, (name, sql) in enumerate(_branches("f")):
        _line(repo, axis, i, name, sql, {**_LINE, "color": "#1f77b4", "show_in_legend": i == 0})
    _line(repo, axis, 2, "oblique asymptote y = x + 1", function_sql("asymptote", {}, GridRange(-6.0, 6.0, 60)), _GREY)
    _line(repo, axis, 3, "vertical asymptote x = 0", "SELECT 0.0 AS x, -5.0 AS y UNION ALL SELECT 0.0, 9.0", _GREY)
    _line(repo, axis, 4, "minimum (1, e)", f"SELECT 1.0 AS x, {float(np.e)} AS y",
          {"linestyle": "", "marker": "o", "markersize": 8, "color": "#d62728"})

    fig = _figure(repo, "f, f' and f'' - sign, monotonicity and convexity", nrows=3)
    _report(repo, fig, "Study of f(x) = x e^(1/x)", study)
    for index, (name, title, label, limit) in enumerate((
            ("f", "f(x)", "f", [-5.0, 9.0]), ("f1", "f'(x): negative only between 0 and 1", "f'", [-3.0, 5.0]),
            ("f2", "f''(x): the sign of x", "f''", [-3.0, 5.0]))):
        axis = _axis(repo, fig, index, "Scatter Plot", title, "x", label, ylim=limit, xlim=[-6.0, 6.0])
        for i, (branch, sql) in enumerate(_branches(name)):
            _line(repo, axis, i, branch, sql, {**_LINE, "color": "#1f77b4", "show_in_legend": False})
        _line(repo, axis, 2, "zero", "SELECT -6.0 AS x, 0.0 AS y UNION ALL SELECT 6.0, 0.0", _GREY)


# --------------------------------------------------------------------------------------------------------------
# 2. Two variables
# --------------------------------------------------------------------------------------------------------------
def _critical_points() -> pd.DataFrame:
    """The critical points of f(x, y) = x^3 + y^3 - 3xy and what the Hessian says of each."""
    f = x**3 + y**3 - 3 * x * y
    gradient = [sp.diff(f, v) for v in (x, y)]
    hessian = sp.hessian(f, (x, y))
    rows = []
    for point in sp.solve(gradient, (x, y), dict=True):
        if not all(value.is_real for value in point.values()):
            continue
        h = hessian.subs(point)
        det, fxx = h.det(), h[0, 0]
        kind = ("saddle point" if det < 0 else "local minimum" if fxx > 0 else "local maximum") if det != 0 else "?"
        rows.append((f"({point[x]}, {point[y]})", str(sp.simplify(f.subs(point))), str(fxx), str(det), kind))
    return pd.DataFrame(rows, columns=["Point", "f", "f_xx", "det Hessian", "Kind"])


def _plane_figures(repo: SqliteRepo) -> None:
    grid = GridRange(-2.0, 2.0, 41)
    fig = _figure(repo, "f(x, y) = x³ + y³ − 3xy - level curves and surface", ncols=2)
    _report(repo, fig, "Critical points of f(x, y) = x³ + y³ − 3xy", _critical_points())
    flat = _axis(repo, fig, 0, "Contour Plot", "Level curves: a saddle at (0, 0), a minimum at (1, 1)", "x", "y",
                 levels=24, filled=True, cmap="RdYlBu_r", colorbar=True, legend=False)
    _line(repo, flat, 0, "f", function_sql("cubic2d", {}, grid, grid), {}, {"x": "x", "y": "y", "z": "z"})
    solid = _axis(repo, fig, 1, "Surface Plot", "f(x, y)", "x", "y", projection="3d", cmap="RdYlBu_r", legend=False)
    _line(repo, solid, 0, "f", function_sql("cubic2d", {}, grid, grid), {}, {"x": "x", "y": "y", "z": "z"})


# --------------------------------------------------------------------------------------------------------------
# 3. A complex function
# --------------------------------------------------------------------------------------------------------------
def _complex_study() -> pd.DataFrame:
    f = (z**2 - 1) / (z**2 + 1)
    rows = [("Function", "f(z) = (z² − 1) / (z² + 1)"),
            ("Zeros", "z = 1 and z = −1, both simple"),
            ("Singularities", "z = i and z = −i: simple poles (the denominator has simple zeros, the numerator does not "
                              "vanish there)")]
    for pole in (sp.I, -sp.I):
        rows.append((f"Residue at {str(pole).replace('I', 'i')}", str(sp.simplify(sp.residue(f, z, pole))).replace("I", "i")))
    rows += [("Limit at infinity", f"{sp.limit(f, z, sp.oo)}: f is regular at infinity, f(∞) = 1"),
             ("Integral on |z| = 2", f"2πi (sum of the residues) = {sp.simplify(2 * sp.pi * sp.I * sum(sp.residue(f, z, p) for p in (sp.I, -sp.I)))}"),
             ("Argument principle", "the image of a circle winds around 0 as many times as it holds zeros minus poles: "
                                    "once for the circle around z = 1, once the other way (−1) for the one around "
                                    "the pole z = i, and 2 − 2 = 0 times for |z| = 2, with both zeros and both poles inside")]
    return pd.DataFrame(rows, columns=["Question", "Answer"])


def _circles() -> pd.DataFrame:
    t = np.linspace(0.0, 2 * np.pi, 241)
    frames = []
    for name, centre, radius in (("around z = 1", 1.0, 0.5), ("around z = i", 1j, 0.5), ("|z| = 2", 0.0, 2.0)):
        point = centre + radius * np.exp(1j * t)
        frames.append(pd.DataFrame({"curve": name, "x": point.real, "y": point.imag, "t": t}))
    return pd.concat(frames, ignore_index=True)


def _complex_figures(repo: SqliteRepo) -> None:
    study = _complex_study()
    fig = _figure(repo, "f(z) = (z² − 1)/(z² + 1) - zeros and poles by domain colouring")
    _report(repo, fig, "Study of f(z) = (z² − 1)/(z² + 1)", study)
    axis = _axis(repo, fig, 0, "Domain Colouring", "Zeros at ±1, poles at ±i", "Re z", "Im z",
                 function="(z^2 - 1) / (z^2 + 1)", modulus="rings", phase_lines=12, legend=False)
    _line(repo, axis, 0, "Region", "SELECT x, y FROM complex_region", {})

    fig = _figure(repo, "The argument principle - three circles and their images under f", ncols=2)
    _report(repo, fig, "Study of f(z) = (z² − 1)/(z² + 1)", study)
    for index, (title, options) in enumerate((("z(t): three circles", {}),
                                              ("f(z(t)): once around 0, once the other way, and not at all",
                                               {"function": "(z^2 - 1) / (z^2 + 1)"}))):
        axis = _axis(repo, fig, index, "Complex Path", title, "Re z" if index == 0 else "Re f",
                     "Im z" if index == 0 else "Im f", grid=True, **options)
        for i, name in enumerate(("around z = 1", "around z = i", "|z| = 2")):
            _line(repo, axis, i, name, f"SELECT x, y, t FROM complex_circles WHERE curve = '{name}'", {},
                  {"x": "x", "y": "y", "t": "t"})


# --------------------------------------------------------------------------------------------------------------
# More real exercises, of the kinds of the YouMath sheets: rational, logarithm, absolute value
# --------------------------------------------------------------------------------------------------------------
#: key, formula of f, its derivative, the x ranges drawn (the branches), the y limits, the asymptote lines
#: (name, formula or None for a vertical line at x0), the special points (label, x, y) and the answers.
_EXERCISES = (
    {"key": "a", "title": "(x² + 1)/(x − 1)", "f": "(x**2 + 1)/(x - 1)", "f1": "(x**2 - 2*x - 1)/(x - 1)**2",
     "branches": ((-6.0, 0.97), (1.03, 8.0)), "xlim": (-6.0, 8.0), "ylim": (-8.0, 14.0),
     "verticals": (1.0,), "obliques": (("oblique asymptote y = x + 1", "x + 1"),),
     "points": (("maximum", 1 - 2**0.5, 2 - 2 * 2**0.5), ("minimum", 1 + 2**0.5, 2 + 2 * 2**0.5)),
     "answers": (
         ("Domain", "x != 1"),
         ("Limits at 1", "−oo from the left, +oo from the right: x = 1 is a vertical asymptote"),
         ("Oblique asymptote", "y = x + 1 at both ends: (x² + 1)/(x − 1) = x + 1 + 2/(x − 1)"),
         ("First derivative", "f'(x) = (x² − 2x − 1)/(x − 1)², zero at x = 1 ± √2"),
         ("Monotonicity", "increasing for x < 1 − √2 and x > 1 + √2, decreasing between them (except at 1)"),
         ("Extrema", "maximum at x = 1 − √2 (f = 2 − 2√2 ≈ −0.83), minimum at x = 1 + √2 (f = 2 + 2√2 ≈ 4.83)"),
         ("Convexity", "f''(x) = 4/(x − 1)³: concave for x < 1, convex for x > 1; no inflection points"))},
    {"key": "b", "title": "ln(x² − 4x + 3)", "f": "log(x**2 - 4*x + 3)", "f1": "(2*x - 4)/(x**2 - 4*x + 3)",
     "branches": ((-4.0, 0.99), (3.01, 8.0)), "xlim": (-4.0, 8.0), "ylim": (-5.0, 6.0),
     "verticals": (1.0, 3.0), "obliques": (), "points": (),
     "answers": (
         ("Domain", "x² − 4x + 3 = (x − 1)(x − 3) > 0: x < 1 or x > 3"),
         ("Limits at the ends of the domain", "−oo at 1 and at 3 (vertical asymptotes x = 1 and x = 3); +oo at ±oo, "
                                              "like 2 ln|x|: no oblique asymptote"),
         ("First derivative", "f'(x) = (2x − 4)/(x² − 4x + 3); its zero x = 2 is outside the domain: no extrema"),
         ("Monotonicity", "decreasing on x < 1 (f' < 0), increasing on x > 3 (f' > 0)"),
         ("Second derivative", "f''(x) = −2(x² − 4x + 5)/(x² − 4x + 3)² < 0 always (x² − 4x + 5 has no real root)"),
         ("Convexity", "concave on both intervals; no inflection points"))},
    {"key": "c", "title": "|x| e^(−x)", "f": "Abs(x)*exp(-x)", "f1": "sign(x)*exp(-x)*(1 - x)", "branches": ((-3.0, 8.0),), "xlim": (-3.0, 8.0), "ylim": (-0.5, 8.0),
     "verticals": (), "obliques": (("horizontal asymptote y = 0 (right)", "0*x"),),
     "points": (("angular point, minimum", 0.0, 0.0), ("maximum", 1.0, 1 / 2.718281828459045),
                ("inflection", 2.0, 2 / 2.718281828459045**2)),
     "answers": (
         ("Domain", "all of R; f(x) = −x e^(−x) for x < 0 and x e^(−x) for x ≥ 0"),
         ("Limits", "+oo at −oo (faster than any line: no oblique asymptote); 0 at +oo: y = 0 is a horizontal "
                    "asymptote on the right"),
         ("Derivative", "f'(x) = (x − 1) e^(−x) for x < 0 and (1 − x) e^(−x) for x > 0; at 0 the left derivative is "
                        "−1 and the right one +1: an angular point"),
         ("Monotonicity", "decreasing on x < 0, increasing on 0 < x < 1, decreasing on x > 1"),
         ("Extrema", "absolute minimum f(0) = 0 at the angular point; maximum at x = 1, f(1) = 1/e ≈ 0.368"),
         ("Convexity", "convex for x < 0 (f'' = (2 − x) e^(−x) > 0), concave for 0 < x < 2 and convex for x > 2 "
                       "(f'' = (x − 2) e^(−x)): an inflection at x = 2, f(2) = 2/e² ≈ 0.271"))},
)


def _more_figures(repo: SqliteRepo) -> None:
    for exercise in _EXERCISES:
        key = exercise["key"]
        for name, code in ((f"f_{key}", exercise["f"]), (f"f1_{key}", exercise["f1"])):
            sympy_store.save(repo, {"function_name": name, "source_type": "expression", "symbols": "",
                                    "code_string": code, "from": "-6", "to": "8", "points": "300",
                                    "description": name, "values": {}})
        for i, (label, formula) in enumerate(exercise["obliques"]):
            sympy_store.save(repo, {"function_name": f"line_{key}{i}", "source_type": "expression", "symbols": "",
                                    "code_string": formula, "from": "-6", "to": "8", "points": "40",
                                    "description": label, "values": {}})
        fig = _figure(repo, f"f(x) = {exercise['title']} - graph and derivative", nrows=2)
        _report(repo, fig, f"Study of f(x) = {exercise['title']}", _answers_table(exercise).iloc[1:])
        xlim, ylim = list(exercise["xlim"]), list(exercise["ylim"])
        graph = _axis(repo, fig, 0, "Scatter Plot", f"f(x) = {exercise['title']}", "x", "f(x)", xlim=xlim, ylim=ylim)
        for i, (start, stop) in enumerate(exercise["branches"]):
            _line(repo, graph, i, "f(x)", function_sql(f"f_{key}", {}, GridRange(start, stop, 300)),
                  {**_LINE, "color": "#1f77b4", "show_in_legend": i == 0})
        n = len(exercise["branches"])
        for i, (label, _formula) in enumerate(exercise["obliques"]):
            _line(repo, graph, n + i, label, function_sql(f"line_{key}{i}", {}, GridRange(xlim[0], xlim[1], 40)), _GREY)
        n += len(exercise["obliques"])
        for i, at in enumerate(exercise["verticals"]):
            _line(repo, graph, n + i, f"vertical asymptote x = {at:g}",
                  f"SELECT {at} AS x, {ylim[0]} AS y UNION ALL SELECT {at}, {ylim[1]}", _GREY)
        n += len(exercise["verticals"])
        for i, (label, px, py) in enumerate(exercise["points"]):
            _line(repo, graph, n + i, f"{label} ({px:.3g}, {py:.3g})", f"SELECT {px} AS x, {py} AS y",
                  {"linestyle": "", "marker": "o", "markersize": 7})
        slope = _axis(repo, fig, 1, "Scatter Plot", "f'(x): its sign is the monotonicity of f", "x", "f'", xlim=xlim,
                      ylim=[-6.0, 6.0])
        for i, (start, stop) in enumerate(exercise["branches"]):
            _line(repo, slope, i, "f'(x)", function_sql(f"f1_{key}", {}, GridRange(start, stop, 300)),
                  {**_LINE, "color": "#2ca02c", "show_in_legend": False})
        _line(repo, slope, 9, "zero", f"SELECT {xlim[0]} AS x, 0.0 AS y UNION ALL SELECT {xlim[1]}, 0.0", _GREY)


FUNCTION_STUDY_DEMO: DemoProject = next(
    demo for demo in DEMO_PROJECTS if demo.builder.endswith(":build_function_study_demo"))


FUNCTION_STUDY_MORE_DEMO: DemoProject = next(
    demo for demo in DEMO_PROJECTS if demo.builder.endswith(":build_function_study_more_demo"))


def _answers_table(exercise: dict) -> pd.DataFrame:
    return pd.DataFrame([(f"f(x) = {exercise['title']}", "")] + list(exercise["answers"]),
                        columns=["Question", "Answer"])


def build_function_study_more_demo(directory: Path = DEMO_DIR) -> Path:
    """Write the second study of functions demo (rational, logarithm, absolute value) and return its path."""
    from PySide6.QtWidgets import QApplication

    from app.utils import config

    app = QApplication.instance() or QApplication([])
    real_user_config = config.USER_CONFIG_PATH
    config.USER_CONFIG_PATH = Path(tempfile.mkdtemp(prefix="chartlibre-demo-")) / "user.json"
    try:
        path = Path(directory) / FUNCTION_STUDY_MORE_DEMO.path_name
        path.parent.mkdir(parents=True, exist_ok=True)
        for suffix in ("", "-wal", "-shm", ".undo.db"):
            Path(f"{path}{suffix}").unlink(missing_ok=True)
        repo = SqliteRepo(db_path=path)
        for exercise in _EXERCISES:
            repo.import_dataframe(_answers_table(exercise), table_name=f"study of {exercise['title']}",
                                  normalize_columns=False)
        _more_figures(repo)
        repo.close()
        Path(f"{path}.undo.db").unlink(missing_ok=True)
        return path
    finally:
        config.USER_CONFIG_PATH = real_user_config
        del app


def build_function_study_demo(directory: Path = DEMO_DIR) -> Path:
    """Write the study of functions demo into *directory* and return its path."""
    from PySide6.QtWidgets import QApplication

    from app.utils import config

    app = QApplication.instance() or QApplication([])
    real_user_config = config.USER_CONFIG_PATH
    config.USER_CONFIG_PATH = Path(tempfile.mkdtemp(prefix="chartlibre-demo-")) / "user.json"
    try:
        path = Path(directory) / FUNCTION_STUDY_DEMO.path_name
        path.parent.mkdir(parents=True, exist_ok=True)
        for suffix in ("", "-wal", "-shm", ".undo.db"):
            Path(f"{path}{suffix}").unlink(missing_ok=True)
        repo = SqliteRepo(db_path=path)
        _store(repo)
        for name, frame in (("study of f(x)", _real_study()), ("critical points of f(x, y)", _critical_points()),
                            ("study of f(z)", _complex_study()),
                            ("complex_region", pd.DataFrame({"x": [-3.0, 3.0], "y": [-3.0, 3.0]})),
                            ("complex_circles", _circles())):
            repo.import_dataframe(frame, table_name=name, normalize_columns=False)
        _real_figures(repo)
        _plane_figures(repo)
        _complex_figures(repo)
        repo.close()
        Path(f"{path}.undo.db").unlink(missing_ok=True)
        return path
    finally:
        config.USER_CONFIG_PATH = real_user_config
        del app


if __name__ == "__main__":
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from dev.demo.build_demos import describe_demo

    for build, demo in ((build_function_study_demo, FUNCTION_STUDY_DEMO),
                        (build_function_study_more_demo, FUNCTION_STUDY_MORE_DEMO)):
        built = build()
        describe_demo(demo, built)
        print(built)
