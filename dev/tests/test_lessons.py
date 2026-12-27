"""The lessons: their files, the checks of a step, and each lesson done from first to last step in the window."""
from __future__ import annotations

import html
import json
import math
import re
import time
from collections import Counter
from collections.abc import Callable
from itertools import combinations
from pathlib import Path

import numpy as np
import pytest
from scipy.stats import ttest_ind

from app.data.sqlite_repo import SqliteRepo
from app.utils import lessons
from app.utils.lessons import Progress

#: The source of the pack Lessons, not the installed copy.
FOLDER = Path(__file__).resolve().parents[2] / "dev" / "packs" / "lessons" / "lessons"
LESSONS = lessons.lessons(FOLDER)


@pytest.fixture(autouse=True)
def _own_progress(monkeypatch) -> dict:
    """The progress kept here, never in the developer's user.json."""
    kept: dict = {}
    monkeypatch.setattr(lessons, "get_value", lambda name, default=None: kept.get(name, default))
    monkeypatch.setattr(lessons, "set_value", kept.__setitem__)
    return kept


def _anscombe() -> lessons.Lesson:
    return next(lesson for lesson in LESSONS if lesson.id == "anscombe")


def test_every_lesson_file_is_read_and_asks_only_what_the_application_has() -> None:
    from app.scanners.axis_renderer_scanner import get_renderer
    from app.scanners.data_operation_scanner import data_operations

    assert len(LESSONS) == len(list(FOLDER.glob("*.json"))) == len({lesson.id for lesson in LESSONS})
    installed = {entry["value"] for entry in data_operations}
    for lesson in LESSONS:
        for action in (step.action for step in lesson.steps if step.action):
            if "function" in action:
                assert action["function"] in lesson.functions
                assert action.get("analysis", next(iter(installed))) in installed
                continue
            table = lesson.tables[action.get("table") or action["hide"]]
            if "analysis" in action:
                assert action["analysis"] in installed
                columns = {column for columns in (*action["roles"].values(), *action.get("effects", ()))
                           for column in columns}
                # Typed too: a table of the same name analysed before would lend its columns' types.
                assert columns <= set(table) and set(action["kinds"]) == columns
            elif "chart" in action:
                assert get_renderer(action["chart"]) and set(action["roles"].values()) <= set(table)
            else:
                assert max(action["rows"]) <= len(next(iter(table.values())))
    assert "Three correlations" in lessons.texts(FOLDER) and "" not in lessons.texts(FOLDER)


@pytest.mark.parametrize("change", [{"steps": []}, {"title": None}, {"steps": [{"title": "a", "text": "b", "do": "c"}]},
                                    {"steps": [{"title": "a", "text": "b", "do": "c", "action": {"dance": 1}}]}])
def test_a_file_that_is_no_lesson_is_left_out(tmp_path: Path, change: dict) -> None:
    data = json.loads((FOLDER / "anscombe.json").read_text(encoding="utf-8")) | change
    data = {key: value for key, value in data.items() if value is not None}
    (tmp_path / "x.json").write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(ValueError, match="x.json"):
        lessons.load(tmp_path / "x.json")
    assert lessons.lessons(tmp_path) == []


def test_a_lesson_may_start_from_a_copy_of_a_demo_whose_analyses_are_no_step_done(qapp, tmp_path: Path) -> None:
    from app.data.demos import DEMO_DIR
    from app.widgets.lessons_panel import LessonsPanel

    name = "Process - four gauges measuring the same standard"
    before = (DEMO_DIR / f"{name}.dhub").read_bytes()
    data = json.loads((FOLDER / "anscombe.json").read_text(encoding="utf-8"))
    (tmp_path / "x.json").write_text(json.dumps({**data, "demo": name}), encoding="utf-8")
    lesson = lessons.load(tmp_path / "x.json")
    path = tmp_path / f"{lesson.project_name}.dhub"
    lessons.write_project(lesson, path)
    lessons.write_project(lesson, path)  # started again: a new copy
    repo = SqliteRepo(db_path=path)
    panel = LessonsPanel(repo=lambda: repo, project=lambda: path)
    try:
        assert len(list(repo.load_figures_from_db())) > 0  # the demo's charts
        assert "anscombe" in set(repo.list_user_tables()["Table"]) and len(repo.list_user_tables()) > 1
        first = lesson.steps[0].action
        repo.record_operation(operation=first["analysis"], dialog="", parameters={}, entries={}, results=[],
                              sources=[{"table": first["table"], "roles": first["roles"]}], app_version="")
        panel.begin(lesson, restart=True)
        assert not panel.next_button.isEnabled()
    finally:
        panel.deleteLater()
        repo.close()
    assert (DEMO_DIR / f"{name}.dhub").read_bytes() == before
    for wrong in ({"demo": "none of them"}, {"tables": {}}):
        (tmp_path / "x.json").write_text(json.dumps({**data, **wrong}), encoding="utf-8")
        with pytest.raises(ValueError, match="demo"):
            lessons.load(tmp_path / "x.json")


def test_an_analysis_counts_only_with_its_columns_and_after_the_step_began(tmp_path: Path) -> None:
    lesson = _anscombe()
    lessons.write_project(lesson, tmp_path / "a.dhub")
    repo = SqliteRepo(db_path=tmp_path / "a.dhub")
    step = lesson.steps[1]
    try:
        def record(**roles: list[str]) -> int:
            return repo.record_operation(operation="Fit Y by X", dialog="", parameters={}, entries={}, results=[],
                                         sources=[{"table": "anscombe", "roles": roles}], app_version="")

        record(response=["y2"], factor=["x"])
        assert not lessons.is_done(step, repo)
        done = record(response=["y1"], factor=["x"])
        assert lessons.is_done(step, repo) and lessons.last_operation(repo) == done
        assert not lessons.is_done(step, repo, since=done)
    finally:
        repo.close()


def test_a_series_analysis_counts_when_one_of_its_series_reads_the_column(tmp_path: Path) -> None:
    lesson = next(lesson for lesson in LESSONS if lesson.id == "centre_and_spread")
    lessons.write_project(lesson, tmp_path / "a.dhub")
    repo = SqliteRepo(db_path=tmp_path / "a.dhub")
    late = lesson.steps[3]
    try:
        def record(*columns: str, table: str = "commute") -> None:
            repo.record_operation(operation="Distribution", dialog="", parameters={}, entries={}, results=[],
                                  sources=[{"name": column, "roles": {"x": "x", "y": "y"},
                                            "sql_query": f'SELECT rowid AS x, "{column}" AS y FROM "{table}"'}
                                           for column in columns], app_version="")

        record("bus")
        record("bus_late", table="other")
        assert not lessons.is_done(late, repo)
        record("bus", "bus_late")
        assert lessons.is_done(late, repo)
    finally:
        repo.close()


def test_a_model_counts_only_with_the_effects_asked_for(tmp_path: Path) -> None:
    lesson = next(lesson for lesson in LESSONS if lesson.id == "residuals")
    lessons.write_project(lesson, tmp_path / "a.dhub")
    repo = SqliteRepo(db_path=tmp_path / "a.dhub")
    line, curve = lesson.steps[1], lesson.steps[2]
    try:
        for terms, done in (([["height"]], (True, False)), ([["height", "height"], ["height"]], (False, True)),
                            ([["height"], ["weight"]], (False, False)), ([], (False, False))):
            since = lessons.last_operation(repo)
            repo.record_operation(operation="Fit Model", dialog="", parameters={"terms": terms}, entries={},
                                  results=[], sources=[{"table": "women", "roles": {"response": ["weight"]}}],
                                  app_version="")
            assert (lessons.is_done(line, repo, since), lessons.is_done(curve, repo, since)) == done
    finally:
        repo.close()


def test_an_analysis_counts_only_with_the_parameters_asked_for(tmp_path: Path) -> None:
    lesson = next(lesson for lesson in LESSONS if lesson.id == "overfitting")
    lessons.write_project(lesson, tmp_path / "a.dhub")
    repo = SqliteRepo(db_path=tmp_path / "a.dhub")
    twelve, automatic = lesson.steps[2], lesson.steps[3]
    try:
        for parameters, done in (({"splits": 12, "auto": False}, (True, False)), ({"splits": 3}, (False, False)),
                                 ({"splits": 6, "auto": True}, (False, True))):
            since = lessons.last_operation(repo)
            repo.record_operation(operation="Partition", dialog="", parameters=parameters, entries={}, results=[],
                                  sources=[{"table": "gentoo", "roles": twelve.action["roles"]}], app_version="")
            assert (lessons.is_done(twelve, repo, since), lessons.is_done(automatic, repo, since)) == done
    finally:
        repo.close()


@pytest.mark.parametrize("from_lesson", [True, False])
def test_an_analysis_opened_on_a_table_reads_it_though_it_was_left_on_a_chart(
        qapp, tmp_path: Path, monkeypatch, from_lesson: bool) -> None:
    from app.main_window import main_window
    from app.plugin_api.data_operations.dialog_base import DataOperationDialogBase
    from app.plugin_api.data_operations.next_steps import NextStep
    from app.utils import dialog_state

    left = {"source_table_radio": False, "source_chart_radio": True, "table_combo": "weight by height",
            "@parameters": {"chart_residual": False}}
    monkeypatch.setattr(dialog_state, "get_section", lambda _name: {"FitModelDialog": left})
    opened: list[tuple] = []
    monkeypatch.setattr(DataOperationDialogBase, "exec", lambda dialog: opened.append(
        (dialog.reads_chart(), dialog.table, dialog.columns("response"), dialog._terms, "residual" in dialog.charts())))
    lesson = next(lesson for lesson in LESSONS if lesson.id == "residuals")
    lessons.write_project(lesson, tmp_path / "a.dhub")
    window = main_window.MainWindow(SqliteRepo(db_path=tmp_path / "a.dhub"), tmp_path / "a.dhub")
    try:
        if from_lesson:
            window._on_lesson_show_me(lesson.steps[2].action)
            # The window's own choices, too: the residuals it speaks of are drawn.
            assert opened == [(False, "women", ["weight"], [("height",), ("height", "height")], True)]
        else:  # a "What next?" link
            window._open_next_step(NextStep("", "Fit Model", "women", {"response": ["weight"], "_x": ["height"]}))
            assert opened == [(False, "women", ["weight"], [("height",)], False)]
    finally:
        window.close()
        window._repo.close()


def test_a_chart_analysis_opens_on_the_lesson_s_table_with_its_parameters_and_no_remembered_ones(
        qapp, tmp_path: Path, monkeypatch) -> None:
    from app.main_window import main_window
    from app.plugin_api.data_operations.dialog_base import DataOperationDialogBase
    from app.plugin_api.data_operations.next_steps import NextStep
    from app.utils import dialog_state

    left = {"model_combo": "EWMA (small shifts)", "@parameters": {"sigma_limit": 2.0, "usl": "600", "draw_limits": False}}
    monkeypatch.setattr(dialog_state, "get_section", lambda _name: {"SeriesControlChartDialog": left})
    opened: list[tuple] = []
    monkeypatch.setattr(DataOperationDialogBase, "exec", lambda dialog: opened.append(
        (dialog.reads_table(), dialog.table_source.spec(), dialog.current_model(),
         {name: dialog.parameter_values()[name] for name in ("sigma_limit", "lsl", "usl", "draw_limits")})))
    lesson = next(lesson for lesson in LESSONS if lesson.id == "control_charts")
    lessons.write_project(lesson, tmp_path / "a.dhub")
    window = main_window.MainWindow(SqliteRepo(db_path=tmp_path / "a.dhub"), tmp_path / "a.dhub")
    try:
        action = lesson.steps[6].action
        window._open_next_step(NextStep("", "Control Chart", "ovens", action["roles"]))  # a "What next?" link
        window._on_lesson_show_me(action)
        source = ("ovens", "morning", ("first_oven",))
        assert opened == [
            (True, source, "EWMA (small shifts)", {"sigma_limit": 2.0, "lsl": "", "usl": "600", "draw_limits": False}),
            (True, source, "Individuals (I-MR)", {"sigma_limit": 3.0, "lsl": "490", "usl": "", "draw_limits": True})]
    finally:
        window.close()
        window._repo.close()


def _plain(report: str) -> str:
    """A report's words and numbers, a space between them."""
    return " ".join(html.unescape(re.sub(r"<style.*?</style>|<[^>]+>", " ", report, flags=re.S)).split())


def _check_anscombe(reports: list[str]) -> None:
    assert "0.816" in reports[0]
    assert all("67% of how much" in report for report in reports[1:5]) and "100% of how much" in reports[5]
    assert "Oneway" not in "".join(reports)  # x and x4 are read as numbers, not as groups


def _check_centre_and_spread(reports: list[str]) -> None:
    said = [("30", "1.73205", "30", "29", "31", "33"), ("30", "7.4", "30", "24", "36", "42"),
            ("35", "17.6352", "30", "29", "31", "88"), ("29.7", "1.49443", "30", "28.75", "31", "32")]
    assert len(reports) == len(said)
    for report, (mean, sd, median, low, high, top) in zip(reports, said, strict=True):
        assert f"Mean {mean} Std Dev {sd}" in report
        assert f"75% quartile {high} 50% median {median} 25% quartile {low} " in report and f"maximum {top} " in report


def _check_samples(reports: list[str]) -> None:
    said = [("150", "148", "152"), ("138.9", "127", "151"), ("160.3", "146", "174"), ("152.7", "146", "159")]
    assert len(reports) == len(said)
    for report, (mean, low, high) in zip(reports, said, strict=True):
        assert f"Mean {mean}" in report and f": {low} to {high}." in report
    lesson = next(lesson for lesson in LESSONS if lesson.id == "samples_and_confidence")
    crop = Counter(lesson.tables["crop"]["weight"])
    drawn = lesson.tables["ten_apples"] | {"forty": lesson.tables["forty_apples"]["weight"]}
    assert all(Counter(sample) <= crop for sample in drawn.values())  # real samples of the crop
    for name, missing in (("samples_of_10", [7]), ("samples_of_40", [2])):
        rows = lesson.tables[name]
        assert [number for number, (low, high) in enumerate(zip(rows["low"], rows["high"], strict=True), 1)
                if not low <= 150 <= high] == missing


def _check_p_value(reports: list[str]) -> None:
    said = {0: ("5 62 ", "5 60 ", ".5443"), 2: ("500 62 ", "500 60 ", "<.0001"), 3: ("500 60.7 ", "500 60 ", ".0271")}
    assert len(reports) == 4
    for number, (new, old, p_value) in said.items():
        assert f" new {new}" in reports[number] and f" old {old}" in reports[number]
        assert re.search(rf"One-way ANOVA \d+ [\d.]+ {re.escape(p_value)} ", reports[number])
    assert "75% quartile 2.15 " in reports[1] and "25% quartile -2.15 " in reports[1]
    lesson = next(lesson for lesson in LESSONS if lesson.id == "p_value")
    plants = lesson.tables["ten_plants"]
    total = sum(plants["height"])
    splits = [round((2 * sum(five) - total) / 5, 2) for five in combinations(plants["height"], 5)]
    assert Counter(splits) == Counter(lesson.tables["shuffled"]["difference"])  # every split of those ten plants
    assert len(splits) == 252 and sum(abs(difference) >= 2 for difference in splits) == 136
    trials = lesson.tables["twenty_trials"]
    for name, missing in (("p_value", [p < 0.05 for p in trials["p_value"]]),
                          ("interval", [not low <= 0 <= high
                                        for low, high in zip(trials["low"], trials["high"], strict=True)])):
        assert [number for number, wrong in enumerate(missing, 1) if wrong] == [12], name


def _check_groups(reports: list[str]) -> None:
    two, three, dealt = reports
    assert "Adelie 151 3700.66 " in two and "Chinstrap 68 3733.09 " in two
    assert "One-way ANOVA 219 0.258152 .6119 " in two and "Tukey" not in two
    assert "Gentoo 123 5076.02 504.116 " in three and " 384.335 " in three
    assert "One-way ANOVA 342 343.626 <.0001 " in three and "Levene equal variances 342 5.12025 .0064 " in three
    tukey, games_howell = (three.split(title)[1] for title in ("Tukey HSD", "Games-Howell"))
    for pairs, p_value in ((tukey, ".8807"), (games_howell, ".8502")):
        assert re.search(rf"Adelie - Chinstrap -32.426 {re.escape(p_value)} ", pairs)
        assert re.search(r"Adelie - Gentoo -1375.35 <.0001 .*?Chinstrap - Gentoo -1342.93 <.0001 ", pairs)
    assert re.search(r"One-way ANOVA 151 [\d.]+ .2933 ", dealt)
    assert "C - D 310 .1632 -63.1" in dealt.split("Tukey HSD")[1]
    tables = next(lesson for lesson in LESSONS if lesson.id == "comparing_groups").tables
    species, weights = tables["penguins"]["species"], tables["penguins"]["body_mass_g"]
    assert tables["dealt"]["body_mass_g"] == [
        weight for name, weight in zip(species, weights, strict=True) if name == "Adelie"]
    pairs = tables["pairs"]
    groups: dict[str, list[float]] = {}
    for group, weight in zip(tables["dealt"]["letter"], tables["dealt"]["body_mass_g"], strict=True):
        groups.setdefault(group, []).append(weight)
    assert pairs["pair"] == [f"{a} - {b}" for a, b in combinations(sorted(groups), 2)]
    for pair, p_value in zip(pairs["pair"], pairs["p_value"], strict=True):
        a, b = pair.split(" - ")
        assert ttest_ind(groups[a], groups[b]).pvalue == pytest.approx(p_value, abs=6e-4)
    assert [pair for pair, p_value in zip(pairs["pair"], pairs["p_value"], strict=True) if p_value < 0.05] == ["C - D"]
    assert [pair for pair, low, high in zip(pairs["pair"], pairs["low"], pairs["high"], strict=True)
            if not low <= 0 <= high] == ["C - D"]


def _check_residuals(reports: list[str]) -> None:
    by_x, line, curve, gentoo, households = reports
    assert "RSquare 0.990614 " in by_x and "RSquare 0.990614 " in line and "RSquare 0.999429 " in curve
    assert "Root Mean Square Error 0.70599 " in line and "Root Mean Square Error 0.181303 " in curve
    assert "RSquare 0.49374 " in gentoo and "Observations 123 " in gentoo
    assert "Root Mean Square Error 114.11 " in households and "Observations 235 " in households
    for report, p_value in ((line, "<.0001"), (curve, ".0038"), (gentoo, ".3887")):
        assert re.search(rf"Ramsey RESET \(functional form\) [\d.]+ {re.escape(p_value)} ", report)
    assert re.search(r"Breusch-Pagan \(equal variances\) [\d.]+ <.0001 ", households)
    tables = next(lesson for lesson in LESSONS if lesson.id == "residuals").tables

    def left(table: str, x: str, y: str, degree: int = 1) -> tuple[np.ndarray, np.ndarray]:
        xs, ys = np.array(tables[table][x]), np.array(tables[table][y])
        return xs, ys - np.polyval(np.polyfit(xs, ys, degree), xs)

    _heights, errors = left("women", "height", "weight")
    assert errors[0] > 1 and errors[-1] > 1 and (errors[4:12] < 0).all()  # the U
    assert np.abs(left("women", "height", "weight", 2)[1]).max() < 0.3
    income, errors = left("households", "income", "food")
    poorest, richest = income <= np.quantile(income, 0.25), income > np.quantile(income, 0.75)
    typical = [round(float(np.sqrt(np.mean(errors[rows] ** 2)))) for rows in (poorest, richest)]
    assert typical == [57, 191] and round(errors[income.argmax()]) == -726


def _check_overfitting(reports: list[str]) -> None:
    alone, dice, twelve, automatic = reports
    assert "Splits 15 " in alone and "R² (training) 0.39942 " in alone and "R² (validation)" not in alone
    assert "sleep_hours < 5.3 & coffees ≥ 1.5 5 10 " in alone
    assert "Rows (training) 100 Rows (validation) 50 Splits 15 " in dice
    assert "R² (training) 0.494079 " in dice and "R² (validation) -0.318153 " in dice
    assert "Rows (training) 82 Rows (validation) 41 Splits 12 " in twelve and " Splits 6 Leaves 7 " in automatic
    assert "R² (training) 0.826869 " in twelve and "R² (validation) 0.42574 " in twelve
    assert "R² (training) 0.784068 " in automatic and "R² (validation) 0.532297 " in automatic
    history = twelve.split("Split history Splits R² (training) R² (validation) ")[1].split(" Permutation")[0].split()
    training, validation = ([float(value) for value in history[start::3]] for start in (1, 2))
    assert len(validation) == 12 and validation[:6] == sorted(validation[:6]) and training == sorted(training)
    assert validation[5:] == sorted(validation[5:], reverse=True)


def _check_control_charts(reports: list[str]) -> None:
    tables = next(lesson for lesson in LESSONS if lesson.id == "control_charts").tables
    ovens, nile = tables["ovens"], tables["nile"]
    quiet, corrected, one_day, moved, river, after, capable = reports
    assert "Yes: first_oven is in control" in quiet and "(484.4 to 514.7)" in quiet
    assert max(ovens["first_oven"]) == ovens["first_oven"][36] == 511
    # Each correction undoes the loaf before, on top of the ones already made.
    loaves, others = ovens["first_oven"], ovens["first_oven_corrected"]
    assert others == [loaves[0]] + [500 + now - before for before, now in zip(loaves, loaves[1:], strict=False)]
    assert "Yes: first_oven_corrected is in control" in corrected and "(473.6 to 526.2)" in corrected
    assert [sum(weight < 490 for weight in oven) for oven in (loaves, others)] == [1, 4]
    assert "one point signals a special cause. At 26 (477): beyond the control limits." in one_day
    assert "2 points signal a special cause. At 29 (506): nine in a row on one side of the centre. At 30 " in moved
    assert min(ovens["third_oven"][20:30]) > 503.4 > ovens["third_oven"][19]
    assert max(ovens["third_oven"]) < 521 and min(ovens["third_oven"]) > 485.5
    assert "9 points signal a special cause" in river and "centre 91.93" in river
    flow = np.array(nile["flow"])
    assert nile["year"][28] == 1899 and ((flow[:28] > 91.93).sum(), (flow[28:] < 91.93).sum()) == (26, 55)
    low, high = flow.mean() - 3 * flow.std(ddof=1), flow.mean() + 3 * flow.std(ddof=1)
    assert (round(low), round(high)) == (41, 143) and low < flow.min() and flow.max() < high
    assert "one point signals a special cause. At 1913 (45.6): beyond the control limits." in after
    assert "Limits 51.1 to 119 around 85" in after
    assert "LSL 490 " in capable and "Cpk = 0.631" in capable and "Below LSL 2.5 2.92156 " in capable
    assert "is in statistical control" in capable


def _check_time_series(reports: list[str]) -> None:
    tables = next(lesson for lesson in LESSONS if lesson.id == "time_series").tables
    parts, ahead, coin = reports
    assert "Season length 12 " in parts and "Forecast" not in parts
    co2 = dict(zip(tables["air"]["month"], tables["air"]["co2"], strict=True))
    assert [co2[month] for month in ("1997-05-01", "1997-09-01", "1996-09-01")] == [366.7, 360.2, 359.4]
    assert "Model ETS (A, A, A) " in ahead and "1998-01-01 365 364.47 365.53 " in ahead
    assert "1999-12-01 366.85 365.33 368.37 " in ahead and "naive 0.232" in ahead
    came = {line: np.array(tables["what_came"]["co2"][start:start + 24])
            for start, line in zip(range(0, 96, 24), ("measured", "forecast", "lower", "upper"), strict=True)}
    # The band drawn beside what came is the one the report gives.
    assert (came["forecast"][0], came["lower"][0], came["upper"][0]) == (365.0, 364.47, 365.53)
    assert (came["forecast"][23], came["lower"][23], came["upper"][23]) == (366.85, 365.33, 368.37)
    over = came["measured"] > came["upper"]
    assert list(np.flatnonzero(over)) == list(range(5, 16)) and not (came["measured"] < came["lower"]).any()
    assert (came["measured"] > came["forecast"]).all()
    score = tables["tosses"]["score"]
    assert (score[103], max(score), score[-1]) == (16, 16, -8) and set(np.abs(np.diff(score))) == {1}
    assert "Model ETS (A, A, N) " in coin and "naive 0.991521" in coin and "Season length none" in coin
    assert "224 -13.294 -26.45 " in coin


def _check_derivative(reports: list[str]) -> None:
    formula, study, race = reports[-3:]
    tables = next(lesson for lesson in LESSONS if lesson.id == "derivative").tables
    assert "dy/dx 15 - 10·x" in formula
    assert "f′′(x) -10" in study and "Maximum 1.5 11.25" in study and "Derivative (finite difference)" in race

    def height(x):
        return 15 * x - 5 * x**2

    step, speed = (np.array(tables["averages"][name]) for name in ("step", "speed"))
    np.testing.assert_allclose((height(1 + step) - height(1)) / step, speed)
    seconds, metres = (np.array(tables["race"][name], dtype=float) for name in ("seconds", "metres"))
    slope = np.gradient(metres, seconds)
    assert [round(value, 1) for value in slope[3:5]] == [12.2, 12.2] and slope[:3].max() < 12
    assert round(100 / 9.58, 1) == 10.4 and int(slope.max() * 3.6) == 44


def _check_maxima(reports: list[str]) -> None:
    box, car, can = reports[-3:]
    assert "f′(x) 12·(x - 15)·(x - 5)" in box and "Maximum 5 2000 Minimum 15 0" in box
    assert "Stationary 2 8 Inflections x f(x) 2 8" in car
    assert "Minimum 3.74494 264.357" in can
    assert 4 * (30 - 2 * 4)**2 == 1936

    def metal(radius: float) -> float:
        return 2 * np.pi * radius**2 + 660 / radius

    assert round(metal(3.3), 1) == 268.4 and round(metal(3.3) / 264.357, 3) == 1.015
    assert round(metal(2.5) / 264.357, 2) == 1.15 and 330 / np.pi / 3.74494**2 == pytest.approx(2 * 3.74494, rel=1e-4)
    calculus = [lesson.id for lesson in LESSONS if lesson.topic == "Calculus"]
    assert calculus == ["derivative", "maxima", "integral", "function_study", "taylor"]


def _check_integral(reports: list[str]) -> None:
    car, ball, day = reports[-3:]
    assert "speed Analytic integral, antiderivative (SymPy) 301 200 " in car and "x^2·(30 - x)/10" in car
    assert "ball_speed Analytic integral, antiderivative (SymPy) 301 0 " in ball and "5·x·(3 - x)" in ball
    assert "Integral (total area) 2 18.4 " in day
    strips = next(lesson for lesson in LESSONS if lesson.id == "integral").tables["strips"]
    half = len(strips["width"]) // 2
    for width, low, high in zip(strips["width"], strips["metres"][:half], strips["metres"][half:]):
        ends = np.linspace(0, 10, round(10 / width) + 1)
        speed = 6 * ends - 0.3 * ends**2
        assert (low, high) == pytest.approx((speed[:-1].sum() * width, speed[1:].sum() * width), abs=1e-3)
    assert (round(low, 1), round(high, 1)) == (198.5, 201.5)


def _check_function_study(reports: list[str]) -> None:
    pieces, bell, dose = reports[-3:]
    assert "Domain (−∞, 2) ∪ (2, ∞)" in pieces and "Maximum 1 2 Minimum 3 6" in pieces
    assert "Oblique y = x + 2" in pieces and "Vertical x = 2" in pieces
    assert round((100**2 - 3) / 98, 2) == 102.01
    assert "Even" in bell and "Zeros None" in bell and "Maximum 0 1 Inflections x f(x) -1 0.606531 1 0.606531" in bell
    assert "Maximum 2 7.35759 Inflections x f(x) 4 5.41341" in dose and "Horizontal y = 0 x → +∞" in dose
    assert round(120 * np.exp(-6), 1) == 0.3


def _check_taylor(reports: list[str]) -> None:
    assert "x^4/24 - x^2/2 + 1" in reports[-1]
    tables = next(lesson for lesson in LESSONS if lesson.id == "taylor").tables

    def sine(degree: int, x: float) -> float:
        return sum((-1)**k * x**(2 * k + 1) / math.factorial(2 * k + 1) for k in range((degree + 1) // 2))

    def hill(degree: int, x: float) -> float:
        return sum((-1)**k * x**(2 * k) for k in range(degree // 2 + 1))

    for table, whole, polynomial in (("tangent", math.sin, sine), ("powers", math.sin, sine),
                                     ("limited", lambda x: 1 / (1 + x * x), hill)):
        for x, y, curve in zip(*(tables[table][name] for name in ("x", "y", "curve"))):
            wanted = polynomial(int(curve.split()[1]), x) if curve.startswith("degree") else whole(x)
            assert y == pytest.approx(wanted, abs=1e-4)
    assert [round(100 * (x / math.sin(x) - 1), 1) for x in (0.1, 0.5, 1)] == [0.2, 4.3, 18.8]
    assert [round(sine(5, x) - math.sin(x), 4) for x in (1, 2, 3)] == [0.0002, 0.024, 0.3839]
    assert [round(x**7 / 5040, 4) for x in (1, 2, 3)] == [0.0002, 0.0254, 0.4339]
    assert abs(hill(16, 0.5) - 0.8) < 1e-5 and [round(hill(n, 1.2), 1) for n in (4, 16)] == [1.6, 11.3]
    assert [round(100 * (math.radians(a) / math.sin(math.radians(a)) - 1), 1) for a in (10, 30)] == [0.5, 4.7]


#: By lesson: that what it says of the numbers is what the reports say.
CHECKS: dict[str, Callable[[list[str]], None]] = {
    "anscombe": _check_anscombe, "centre_and_spread": _check_centre_and_spread,
    "samples_and_confidence": _check_samples, "p_value": _check_p_value,
    "comparing_groups": _check_groups, "residuals": _check_residuals,
    "overfitting": _check_overfitting, "control_charts": _check_control_charts,
    "time_series": _check_time_series, "derivative": _check_derivative,
    "maxima": _check_maxima, "integral": _check_integral,
    "function_study": _check_function_study, "taylor": _check_taylor}


@pytest.mark.parametrize("lesson", LESSONS, ids=lambda lesson: lesson.id)
def test_a_lesson_is_done_from_first_to_last_step_in_the_window(
        qapp, tmp_path: Path, monkeypatch, lesson: lessons.Lesson) -> None:
    from app.main_window import main_window
    from app.plugin_api.data_operations.dialog_base import DataOperationDialogBase

    reports: list[str] = []

    def press_ok(dialog) -> int:
        dialog.apply_button.click()
        until = time.monotonic() + 20
        while dialog.job_running and time.monotonic() < until:
            qapp.processEvents()
        reports.append(_plain(dialog._repo.operations()[-1].report))
        return 1

    monkeypatch.setattr(DataOperationDialogBase, "exec", press_ok)
    monkeypatch.setattr(main_window, "PROJECTS_DIR", tmp_path / "projects")
    monkeypatch.setattr(main_window, "set_last_database", lambda _path: None)
    window = main_window.MainWindow(SqliteRepo(db_path=tmp_path / "mine.dhub"), tmp_path / "mine.dhub")
    try:
        panel = window._lessons_panel
        panel._on_chosen(lesson)
        assert window._db_path == tmp_path / "projects" / f"Lesson - {lesson.title}.dhub"
        for number, step in enumerate(lesson.steps):
            assert panel._shown == number and panel.next_button.isEnabled() == (not step.action)
            panel.answer_button.click()
            assert not panel._answer.isHidden()
            if step.action:
                panel.show_button.click()
                if "hide" not in step.action:  # what it made is the chart in sight
                    figures = [int(figure_id) for figure_id, _name in window._repo.load_figures_from_db()]
                    beside = "analysis" in step.action and "function" in step.action and "draw_on" not in step.action
                    expected = lessons.figure_of(step.action["function"], window._repo) if beside else max(figures)
                    assert int(window._current_chart_panel().figure_id) == expected, step.title
                if "analysis" in step.action:  # with its report under it
                    assert window._current_chart_panel().notes_html(), step.title
                if "hide" in step.action:  # found in Tables: the user hides it
                    assert window._preview._selected_block()[0] == [row - 1 for row in step.action["rows"]]
                    window._preview._set_selected_rows_hidden(True)
                assert panel.next_button.isEnabled(), step.title
            panel.next_button.click()
        assert lessons.progress(lesson).done and panel._lesson is None
        CHECKS[lesson.id](reports)
    finally:
        window.close()
        window._repo.close()


def test_a_step_whose_pack_is_off_says_which_pack_it_needs(qapp, tmp_path: Path, monkeypatch) -> None:
    from app.scanners import data_operation_scanner
    from app.utils import packs
    from app.widgets.lessons_panel import LessonsPanel

    lesson = next(lesson for lesson in LESSONS if lesson.id == "overfitting")
    assert not any(lessons.missing(step) for each in LESSONS for step in each.steps)
    monkeypatch.setattr(data_operation_scanner, "data_operations", [])
    monkeypatch.setattr(packs, "is_enabled", lambda pack: pack.id != "modelling")
    path = tmp_path / f"{lesson.project_name}.dhub"
    lessons.write_project(lesson, path)
    repo = SqliteRepo(db_path=path)
    panel = LessonsPanel(repo=lambda: repo, project=lambda: path)
    try:
        panel.begin(lesson, restart=True)
        assert "Predictive modelling" in panel._state.text() and not panel.show_button.isEnabled()
        assert not panel.next_button.isEnabled()
    finally:
        panel.deleteLater()
        repo.close()


def test_a_lesson_left_half_way_goes_on_and_another_project_shows_the_list(qapp, tmp_path: Path) -> None:
    from app.widgets.lessons_panel import LessonsPanel

    lesson = _anscombe()
    path = tmp_path / f"{lesson.project_name}.dhub"
    lessons.write_project(lesson, path)
    repo, project = SqliteRepo(db_path=path), [path]
    panel = LessonsPanel(repo=lambda: repo, project=lambda: project[0])
    asked: list[bool] = []
    panel.lesson_requested.connect(lambda _lesson, restart: asked.append(restart))
    try:
        panel._on_chosen(lesson)
        lessons.set_progress(lesson, Progress(step=5))
        panel._on_chosen(lesson)
        assert asked == [True, False]
        panel.begin(lesson, restart=False)
        assert panel._shown == 5 and not panel.next_button.isEnabled()
        panel.back_button.click()
        assert panel._shown == 4 and panel.next_button.isEnabled()  # done already: read again
        project[0] = tmp_path / "mine.dhub"
        panel.refresh()
        assert panel._lesson is None and lessons.progress(lesson).step == 5
    finally:
        panel.deleteLater()
        repo.close()


def test_without_lessons_the_panel_says_where_they_are(qapp):
    from PySide6.QtWidgets import QLabel

    from app.widgets.lessons_panel import LessonsPanel

    panel = LessonsPanel(repo=lambda: None, project=lambda: None, found=[])
    try:
        assert any("Settings &gt; Packages" in label.text() for label in panel.findChildren(QLabel))
    finally:
        panel.deleteLater()


@pytest.mark.parametrize("width", [280, 320, 400, 600])
def test_the_list_ends_with_its_last_line_at_any_width(qapp, width: int) -> None:
    from PySide6.QtWidgets import QScrollArea

    from app.widgets.lessons_panel import LessonsPanel

    panel = LessonsPanel(repo=lambda: None, project=lambda: None)
    try:
        panel.resize(width, 700)
        panel.show()
        for _turn in range(5):
            qapp.processEvents()
        page = panel.findChild(QScrollArea).widget()
        assert page.height() == max(page.heightForWidth(page.width()), page.parentWidget().height())
    finally:
        panel.close()
        panel.deleteLater()
