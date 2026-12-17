"""Demo: control charts that go wrong, each for a known reason (Advanced SPC and the attribute charts).

Simulated, so what the analyses should find is known:

* four ovens, a film thickness every hour for ten days - one steady, one that
  starts drifting on the sixth day, one with a daily cycle, and one whose level
  jumps with a new resin lot; an events table says when lots and maintenance came;
* the share of pieces failing inspection each day (p chart): a new supplier
  lifts it from the 18th day, and one day is a bad one;
* particles on wafers (c chart): the chamber gets dirtier until it is cleaned,
  and the particle map shows the ring they gather in at the edge.

Run ``python -m dev.demo.demo_spc_troubleshooting`` to rebuild the file into ``demo/``.
"""
from __future__ import annotations

import os
import tempfile
import time
from pathlib import Path

import numpy as np
import pandas as pd

from app.data.demos import DEMO_DIR, DemoProject
from app.data.sqlite_repo import SqliteRepo
from dev.demo.catalogue import DEMO_PROJECTS

STEADY, DRIFT, CYCLE, JUMP = "1 steady", "2 drifting", "3 daily cycle", "4 new lot"


def oven_thickness() -> pd.DataFrame:
    rng = np.random.default_rng(21)
    hours = pd.date_range("2026-04-06 00:00", periods=240, freq="h")
    level = {
        STEADY: np.zeros(240),
        DRIFT: np.r_[np.zeros(120), np.linspace(0, 7, 120)],
        CYCLE: 3.0 * np.sin(2 * np.pi * (np.arange(240) - 8) / 24),
        JUMP: np.r_[np.zeros(150), np.full(90, 4.0)],
    }
    values = {oven: 100 + shift + rng.normal(0.0, 1.0, 240) for oven, shift in level.items()}
    return pd.DataFrame([(str(t)[:16], oven, round(float(values[oven][i]), 2))
                         for i, t in enumerate(hours) for oven in level], columns=["time", "oven", "thickness_nm"])


def oven_events() -> pd.DataFrame:
    rows = [("2026-04-06 00:00", JUMP, "new resin lot"), ("2026-04-12 06:00", JUMP, "new resin lot")]
    rows += [(f"2026-04-{day:02d} 07:00", "", "maintenance") for day in (7, 9, 11, 13, 15)]
    return pd.DataFrame(rows, columns=["date", "oven", "event"])


def inspections() -> pd.DataFrame:
    rng = np.random.default_rng(22)
    days = pd.date_range("2026-04-01", periods=30, freq="D").strftime("%Y-%m-%d")
    inspected = rng.integers(380, 620, 30)
    share = np.r_[np.full(17, 0.030), np.full(13, 0.055)]
    share[8] = 0.11
    failed = rng.binomial(inspected, share)
    return pd.DataFrame({"day": days, "inspected": inspected, "failed": failed,
                         "failed_percent": np.round(100 * failed / inspected, 2)})


def wafers() -> pd.DataFrame:
    rng = np.random.default_rng(23)
    since_cleaning = np.arange(60) % 25  # cleaned after wafer 25 and after wafer 50
    particles = rng.poisson(6 + 0.6 * since_cleaning)
    return pd.DataFrame({"wafer": np.arange(1, 61), "particles": particles})


def particle_positions(counts: pd.DataFrame) -> pd.DataFrame:
    """Where each particle lies on a 300 mm wafer: most anywhere, the growing part in a ring near the edge."""
    rng = np.random.default_rng(24)
    rows = []
    for wafer, count in zip(counts["wafer"], counts["particles"]):
        for i in range(int(count)):
            ring = i >= 6
            radius = rng.normal(135, 6) if ring else 147 * np.sqrt(rng.random())
            angle = rng.random() * 2 * np.pi
            radius = min(radius, 149.0)
            rows.append((int(wafer), round(float(radius * np.cos(angle)), 1), round(float(radius * np.sin(angle)), 1)))
    return pd.DataFrame(rows, columns=["wafer", "x_mm", "y_mm"])


def _wait(app, done: list[bool], what: str) -> None:
    deadline = time.monotonic() + 180
    while not done and time.monotonic() < deadline:
        app.processEvents()
        time.sleep(0.01)
    if not done or not done[0]:
        raise RuntimeError(f"{what} was not applied")


def _troubleshoot(app, repo: SqliteRepo) -> None:
    from app.data_operations.quality.spc_study_dialog import SpcStudyDialog

    dialog = SpcStudyDialog(repo=repo, table="oven thickness")
    try:
        dialog.roles_widget.set_casting({"response": ["thickness_nm"], "machine": ["oven"], "time": ["time"]})
        dialog._parameter_form_spec.set_values({"activity": "troubleshoot", "period": "day"})
        dialog.events_table.setCurrentIndex(dialog.events_table.findData("oven events"))
        for row in range(dialog.events_kinds.rowCount()):
            lasts = dialog.events_kinds.cellWidget(row, 1)
            state = dialog.events_kinds.item(row, 0).text() == "new resin lot"
            lasts.setCurrentIndex(lasts.findData("next" if state else "t28800"))
        done: list[bool] = []
        dialog._run_operation(commit=True, then=done.append)
        _wait(app, done, "Advanced SPC")
    finally:
        dialog.close()


def _attribute_chart(app, repo: SqliteRepo, *, name: str, sql: str, chart: str, x_label: str, y_label: str,
                     size_column: str = "") -> None:
    from app.data_operations.quality.control_chart_dialog import SeriesControlChartDialog

    figure = repo.create_figure_descriptor(name=name)
    axis = repo.create_axis_descriptor(figure_id=figure, axis_index=0, chart_type="Time Series", title=name,
                                       x_label=x_label, y_label=y_label, options={"show_rolling": False})
    repo.create_series_descriptor(axis_id=axis, series_index=0, name=y_label, sql_query=sql,
                                  roles={"x": "x", "y": "y"}, style={"marker": "o"})
    dialog = SeriesControlChartDialog(repo=repo, figure_id=figure, parent=None)
    try:
        dialog.series_selector.select_all_series()
        dialog.model_combo.setCurrentIndex(dialog.model_combo.findText(chart))
        if size_column:
            dialog._size_column_combo.setCurrentIndex(dialog._size_column_combo.findText(size_column))
        done: list[bool] = []
        dialog.apply(then=done.append)
        _wait(app, done, name)
    finally:
        dialog.close()


def _particle_map(repo: SqliteRepo) -> None:
    figure = repo.create_figure_descriptor(name="Particles on the wafers - map")
    axis = repo.create_axis_descriptor(figure_id=figure, axis_index=0, chart_type="Scatter Plot",
                                       title="All particles of 60 wafers", x_label="x (mm)", y_label="y (mm)",
                                       options={"aspect": "equal"})
    repo.create_series_descriptor(axis_id=axis, series_index=0, name="particle",
                                  sql_query='SELECT x_mm AS x, y_mm AS y FROM "particle positions"',
                                  roles={"x": "x", "y": "y"}, style={"s": 4, "alpha": 0.4})


def build_spc_troubleshooting_demo(directory: Path = DEMO_DIR) -> Path:
    """Write the demo into *directory* and return its path."""
    from PySide6.QtWidgets import QApplication

    from app.analysis.control_charts import CHART_C, CHART_P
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
        counts = wafers()
        for table, frame in (("oven thickness", oven_thickness()), ("oven events", oven_events()),
                             ("inspections", inspections()), ("wafers", counts),
                             ("particle positions", particle_positions(counts))):
            repo.import_dataframe(frame, table_name=table, normalize_columns=False)
        _attribute_chart(app, repo, name="Failed pieces - p chart", chart=CHART_P, size_column="inspected",
                         sql='SELECT day AS x, failed AS y, inspected FROM "inspections" ORDER BY day',
                         x_label="day", y_label="pieces failed")
        _attribute_chart(app, repo, name="Particles per wafer - c chart", chart=CHART_C,
                         sql='SELECT wafer AS x, particles AS y FROM "wafers" ORDER BY wafer',
                         x_label="wafer", y_label="particles")
        _particle_map(repo)
        _troubleshoot(app, repo)
        repo.close()
        Path(f"{path}.undo.db").unlink(missing_ok=True)
        return path
    finally:
        config.USER_CONFIG_PATH = real_user_config
        del app


def _demo() -> DemoProject:
    return next(demo for demo in DEMO_PROJECTS if demo.builder.endswith(":build_spc_troubleshooting_demo"))


if __name__ == "__main__":
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from dev.demo.build_demos import describe_demo

    built = build_spc_troubleshooting_demo()
    describe_demo(_demo(), built)
    print(built)
