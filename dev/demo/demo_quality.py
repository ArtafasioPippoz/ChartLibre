"""Demo: a measuring system and a skewed process, judged the way a quality engineer would (AN-06).

Simulated, with the variation built in known, so the answers can be checked:

* Gage R&R - a gauge on 10 parts, 3 operators, 3 repeats each; the parts vary
  much more than the gauge, one operator reads a little high. Drawn on the
  Multi-Vari chart.
* A surface roughness Ra (um), 120 parts in production order, lognormal as
  roughness is: Is it normal? (no - skewed to the right), and so Is it in
  control? flags a high reading - the individuals chart's limits assume a
  normal, the lesson of a skewed process; its Distribution with the best fit by AIC (lognormal), and the
  Control Chart with its capability judged by the percentile method on a
  lognormal, against USL 3.2 um.
* A vortex sampled on a grid - Vector Field: its divergence (none) and curl.

Run ``python -m dev.demo.demo_quality`` to rebuild the file into ``demo/``.
It runs offscreen; the dialogs' remembered settings go to a throwaway
user.json, never to the real one.
"""
from __future__ import annotations

import os
import tempfile
import time
from pathlib import Path

import numpy as np
import pandas as pd

from app.data.demos import DEMO_DIR, DemoProject
from dev.demo.catalogue import DEMO_PROJECTS
from app.data.sqlite_repo import SqliteRepo
from dev.demo.demo_questions import _ask, _ask_figure


def _demo(builder: str = "build_quality_demo") -> DemoProject:
    return next(demo for demo in DEMO_PROJECTS if demo.builder.endswith(f":{builder}"))


def filling_machines() -> pd.DataFrame:
    rng = np.random.default_rng(3)
    hours = pd.date_range("2026-03-02 06:00", periods=40, freq="h").strftime("%Y-%m-%d %H:%M")
    levels = {"A": 500.0, "B": 500.3, "C": 503.0}
    rows = [(hour, machine, round(level + rng.normal(0.0, 1.0) + (9.0 if (machine, i) == ("B", 12) else 0.0), 2))
            for i, hour in enumerate(hours) for machine, level in levels.items()]
    return pd.DataFrame(rows, columns=["hour", "machine", "fill_g"])


def gauge_study() -> pd.DataFrame:
    rng = np.random.default_rng(11)
    parts = rng.normal(0.0, 0.05, 10)
    operators = {"Anna": 0.0, "Bruno": 0.012, "Carla": -0.004}
    rows = [(f"P{p + 1:02d}", name, round(20.0 + parts[p] + bias + rng.normal(0.0, 0.008), 4))
            for p in range(10) for name, bias in operators.items() for _repeat in range(3)]
    return pd.DataFrame(rows, columns=["part", "operator", "diameter_mm"])


def roughness() -> pd.DataFrame:
    rng = np.random.default_rng(5)
    values = rng.lognormal(mean=np.log(1.2), sigma=0.35, size=120)
    days = pd.date_range("2026-03-02", periods=120, freq="D").strftime("%Y-%m-%d")
    return pd.DataFrame({"day": days, "ra_um": np.round(values, 3)})


def vortex() -> pd.DataFrame:
    g = np.linspace(-2.0, 2.0, 17)
    xs, ys = np.meshgrid(g, g, indexing="ij")
    r2 = xs ** 2 + ys ** 2 + 0.3
    return pd.DataFrame({"x": xs.ravel(), "y": ys.ravel(), "u": (-ys / r2).ravel(), "v": (xs / r2).ravel()})


def _control_chart_with_capability(app, repo: SqliteRepo) -> None:
    """Control Chart on the roughness: an individuals chart, capability on a lognormal against USL 3.2."""
    from app.data_operations.quality.control_chart_dialog import SeriesControlChartDialog

    figure = repo.create_figure_descriptor(name="Roughness Ra - control chart")
    axis = repo.create_axis_descriptor(figure_id=figure, axis_index=0, chart_type="Time Series", title="Ra",
                                       x_label="day", y_label="Ra (um)", options={})
    repo.create_series_descriptor(axis_id=axis, series_index=0, name="Ra", sql_query='SELECT day AS x, ra_um AS y '
                                  'FROM "roughness"', roles={"x": "x", "y": "y"}, style={"marker": "o"})
    dialog = SeriesControlChartDialog(repo=repo, figure_id=figure, parent=None)
    try:
        dialog.series_selector.select_all_series()
        dialog._parameter_form_spec.set_values({"usl": "3.2", "distribution": "lognormal"})
        done: list[bool] = []
        dialog.apply(then=done.append)
        deadline = time.monotonic() + 120
        while not done and time.monotonic() < deadline:
            app.processEvents()
            time.sleep(0.01)
        if not done or not done[0]:
            raise RuntimeError("the control chart was not applied")
    finally:
        dialog.close()


def build_quality_demo(directory: Path = DEMO_DIR) -> Path:
    """Write the quality demo into *directory* and return its path."""
    from PySide6.QtWidgets import QApplication

    from app.utils import config

    app = QApplication.instance() or QApplication([])
    real_user_config = config.USER_CONFIG_PATH
    config.USER_CONFIG_PATH = Path(tempfile.mkdtemp(prefix="chartlibre-demo-")) / "user.json"
    try:
        path = Path(directory) / _demo().path_name
        path.parent.mkdir(parents=True, exist_ok=True)
        for suffix in ("", "-wal", "-shm", ".undo.db"):
            Path(f"{path}{suffix}").unlink(missing_ok=True)
        repo = SqliteRepo(db_path=path)
        for table, frame in (("gauge_study", gauge_study()), ("roughness", roughness()), ("vortex", vortex())):
            repo.import_dataframe(frame, table_name=table, normalize_columns=False)
        _ask(app, repo, "app.data_operations.quality.gage_dialog:GageDialog", "gauge_study",
             {"response": ["diameter_mm"], "part": ["part"], "operator": ["operator"]},
             params={"tolerance": "0.4"}, kinds={"part": "nominal", "operator": "nominal"})
        _ask_figure(app, repo, "app.data_operations.in_control_dialog:InControlDialog", "roughness",
                    x="day", y="ra_um")
        _control_chart_with_capability(app, repo)
        _ask(app, repo, "app.data_operations.vector_fields.vector_field_dialog:VectorFieldDialog", "vortex",
             {"x": ["x"], "y": ["y"], "u": ["u"], "v": ["v"]})
        repo.close()
        Path(f"{path}.undo.db").unlink(missing_ok=True)
        return path
    finally:
        config.USER_CONFIG_PATH = real_user_config
        del app


def filling_events() -> pd.DataFrame:
    """What happened on the filling line: washes, cap lots, and the nozzle cleaned after it blocked."""
    rows = [("2026-03-02 09:00", "A", "wash"), ("2026-03-02 17:40", "B", "nozzle cleaning"),
            ("2026-03-02 22:00", "B", "wash"), ("2026-03-03 06:00", "A", "wash"), ("2026-03-03 10:00", "C", "wash"),
            ("2026-03-02 06:00", "", "new cap lot"), ("2026-03-02 20:00", "", "new cap lot"),
            ("2026-03-03 12:00", "", "new cap lot")]
    return pd.DataFrame(rows, columns=["date", "machine", "event"])


def filling_next_day() -> pd.DataFrame:
    """The next day's readings of one head, drifting up by a tenth of a gram an hour: inside the data's own limits,
    beyond the limits Advanced SPC saved."""
    rng = np.random.default_rng(8)
    hours = pd.date_range("2026-03-04 06:00", periods=30, freq="h").strftime("%Y-%m-%d %H:%M")
    return pd.DataFrame({"hour": hours, "fill_g": np.round(500.8 + 0.1 * np.arange(30) + rng.normal(0.0, 0.6, 30), 2)})


def _next_day_against_saved_limits(app, repo: SqliteRepo) -> None:
    """Control Chart on the next day's readings, judged by the limits Advanced SPC kept."""
    from app.data_operations.quality.control_chart_dialog import SeriesControlChartDialog

    figure = repo.create_figure_descriptor(name="Next day - against the saved limits")
    axis = repo.create_axis_descriptor(figure_id=figure, axis_index=0, chart_type="Time Series", title="fill_g",
                                       x_label="hour", y_label="fill_g", options={})
    repo.create_series_descriptor(axis_id=axis, series_index=0, name="fill_g", sql_query='SELECT hour AS x, fill_g AS y '
                                  'FROM "filling next day"', roles={"x": "x", "y": "y"}, style={"marker": "o"})
    dialog = SeriesControlChartDialog(repo=repo, figure_id=figure, parent=None)
    try:
        dialog.series_selector.select_all_series()
        dialog._parameter_form_spec.set_values({"use_saved": True})
        done: list[bool] = []
        dialog.apply(then=done.append)
        deadline = time.monotonic() + 120
        while not done and time.monotonic() < deadline:
            app.processEvents()
            time.sleep(0.01)
        if not done or not done[0]:
            raise RuntimeError("the control chart against the saved limits was not applied")
    finally:
        dialog.close()


def _spc_study(app, repo: SqliteRepo) -> None:
    """Advanced SPC as a person would run it: the outliers found, their cause written, OK."""
    from app.data_operations.quality.spc_study_dialog import SpcStudyDialog

    dialog = SpcStudyDialog(repo=repo, table="filling")
    try:
        dialog.roles_widget.set_casting({"response": ["fill_g"], "machine": ["machine"], "time": ["hour"]})
        dialog._parameter_form_spec.set_values({"period": "shift"})
        dialog.find_outliers()
        if dialog.exclusions.rowCount() != 1:
            raise RuntimeError("the screening did not find the one blocked-nozzle reading")
        dialog.exclusions.item(0, 5).setText("blocked nozzle")
        done: list[bool] = []
        dialog._run_operation(commit=True, then=done.append)
        deadline = time.monotonic() + 120
        while not done and time.monotonic() < deadline:
            app.processEvents()
            time.sleep(0.01)
        if not done or not done[0]:
            raise RuntimeError("Advanced SPC was not applied")
        # The second activity, against the limits just saved.
        dialog._parameter_form_spec.set_values({"activity": "troubleshoot", "limits_from": "saved", "splits": "2"})
        # Only the diagnosis figure: the others are those of the limits, already there.
        for form in dialog.parameter_forms():
            form.set_values({name: False for name in ("as_subgroups", "by_machine", "overlaid", "standardised",
                                                      "intervals")})
        # And what happened on the line, set against the charts.
        dialog.events_table.setCurrentIndex(dialog.events_table.findData("filling events"))
        for row in range(dialog.events_kinds.rowCount()):
            if dialog.events_kinds.item(row, 0).text() == "new cap lot":
                lasts = dialog.events_kinds.cellWidget(row, 1)
                lasts.setCurrentIndex(lasts.findData("next"))
        done.clear()
        dialog._run_operation(commit=True, then=done.append)
        deadline = time.monotonic() + 120
        while not done and time.monotonic() < deadline:
            app.processEvents()
            time.sleep(0.01)
        if not done or not done[0]:
            raise RuntimeError("Advanced SPC troubleshooting was not applied")
    finally:
        dialog.close()


def build_spc_demo(directory: Path = DEMO_DIR) -> Path:
    """Write the Advanced SPC demo into *directory* and return its path."""
    from PySide6.QtWidgets import QApplication

    from app.utils import config

    app = QApplication.instance() or QApplication([])
    real_user_config = config.USER_CONFIG_PATH
    config.USER_CONFIG_PATH = Path(tempfile.mkdtemp(prefix="chartlibre-demo-")) / "user.json"
    try:
        path = Path(directory) / _demo("build_spc_demo").path_name
        path.parent.mkdir(parents=True, exist_ok=True)
        for suffix in ("", "-wal", "-shm", ".undo.db"):
            Path(f"{path}{suffix}").unlink(missing_ok=True)
        repo = SqliteRepo(db_path=path)
        repo.import_dataframe(filling_machines(), table_name="filling", normalize_columns=False)
        repo.import_dataframe(filling_events(), table_name="filling events", normalize_columns=False)
        _spc_study(app, repo)
        repo.import_dataframe(filling_next_day(), table_name="filling next day", normalize_columns=False)
        _next_day_against_saved_limits(app, repo)
        repo.close()
        Path(f"{path}.undo.db").unlink(missing_ok=True)
        return path
    finally:
        config.USER_CONFIG_PATH = real_user_config
        del app


if __name__ == "__main__":
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from dev.demo.build_demos import describe_demo

    for build, name in ((build_quality_demo, "build_quality_demo"), (build_spc_demo, "build_spc_demo")):
        built = build()
        describe_demo(_demo(name), built)
        print(built)
