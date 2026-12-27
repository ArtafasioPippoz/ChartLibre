"""The Wafer Map demo: four wafers, each measured or inspected, each run through Wafer Map for real.

- A 300 mm wafer's film thickness at 49 sites (a centre and three rings - the usual pattern): a bowl and a
  tilt, binned against the limits - the contour, the die means, the die bins and the yield.
- A 150 mm wafer with its flat, its sheet resistance read with the flat on the right: rotated -90° so the flat
  is at the bottom where the map draws it.
- A 200 mm wafer's particle scan: a scratch, a cluster and a scatter of loose particles - the defects per die,
  the density and the Poisson yield.
- A 100 mm wafer on an 11 x 11 site grid, a site on each 9 mm die: a hot spot binned high.

A second file, the wafer test demo, has the tester's bins: a lot of six wafers and a retested one.

    python -m dev.demo.demo_wafer
"""
from __future__ import annotations

import os
import tempfile
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from app.data.demos import DEMO_DIR, DemoProject
from dev.demo.catalogue import DEMO_PROJECTS
from app.data.sqlite_repo import SqliteRepo
from app.utils.logger import applogger
from dev.demo.build_demos import demo_style
from dev.demo.demo_operations import (
    OperationDemo,
    _create_source_figure,
    _run_operation,
    _store_report,
)

#: Declared with the others in app.data.demos (the application lists them); found here by its builder.
WAFER_DEMO: DemoProject = next(demo for demo in DEMO_PROJECTS if demo.builder.endswith(":build_wafer_demo"))

#: The demo of the tester's bins.
TEST_DEMO: DemoProject = next(demo for demo in DEMO_PROJECTS if demo.builder.endswith(":build_wafer_test_demo"))

#: The demo of part average testing.
PAT_DEMO: DemoProject = next(demo for demo in DEMO_PROJECTS if demo.builder.endswith(":build_pat_demo"))

_SITES = {"x": "x", "y": "y", "z": "z"}


def _thickness() -> pd.DataFrame:
    """49 sites: the centre, then rings of 8, 16 and 24 at a third, two thirds and nearly the edge."""
    rng = np.random.default_rng(11)
    x, y = [0.0], [0.0]
    for count, radius in ((8, 49.0), (16, 98.0), (24, 145.0)):
        angle = np.linspace(0.0, 2 * np.pi, count, endpoint=False) + np.pi / count
        x += list(radius * np.cos(angle))
        y += list(radius * np.sin(angle))
    x, y = np.array(x), np.array(y)
    nm = 1000.0 + 0.0022 * (x ** 2 + y ** 2) + 0.12 * x + rng.normal(0.0, 1.5, x.size)  # a bowl and a tilt
    return pd.DataFrame({"x_mm": x.round(2), "y_mm": y.round(2), "thickness_nm": nm.round(1)})


def _resistance() -> pd.DataFrame:
    """A 150 mm wafer read with its flat on the right (+x): high towards the flat, as an implant drifts."""
    rng = np.random.default_rng(12)
    axis = np.arange(-60.0, 61.0, 15.0)
    gx, gy = np.meshgrid(axis, axis)
    keep = np.hypot(gx, gy) <= 66
    x, y = gx[keep], gy[keep]
    ohms = 52.0 + 0.045 * x + 0.0006 * (x ** 2 + y ** 2) + rng.normal(0.0, 0.25, x.size)
    return pd.DataFrame({"x_mm": x, "y_mm": y, "rs_ohm_sq": ohms.round(2)})


def _particles() -> pd.DataFrame:
    """A scratch from the centre out, a cluster near the edge, and loose particles all over."""
    rng = np.random.default_rng(13)
    t = rng.uniform(0.0, 1.0, 70)
    scratch = np.column_stack((-20 + 75 * t + rng.normal(0, 0.6, 70), 10 + 40 * t + rng.normal(0, 0.6, 70)))
    cluster = rng.normal((-55.0, -60.0), 4.0, size=(45, 2))
    radius, angle = 98 * np.sqrt(rng.uniform(0, 1, 120)), rng.uniform(0, 2 * np.pi, 120)
    loose = np.column_stack((radius * np.cos(angle), radius * np.sin(angle)))
    points = np.vstack((scratch, cluster, loose))
    return pd.DataFrame({"x_mm": points[:, 0].round(2), "y_mm": points[:, 1].round(2)})


def _dense() -> pd.DataFrame:
    """11 x 11 sites on a 100 mm wafer: flat but for a hot spot off centre."""
    rng = np.random.default_rng(14)
    axis = np.linspace(-45.0, 45.0, 11)
    gx, gy = np.meshgrid(axis, axis)
    keep = np.hypot(gx, gy) <= 47
    x, y = gx[keep], gy[keep]
    value = 20.0 + 6.0 * np.exp(-((x - 15) ** 2 + (y - 10) ** 2) / (2 * 9.0 ** 2)) + rng.normal(0, 0.3, x.size)
    return pd.DataFrame({"x_mm": x, "y_mm": y, "line_width_nm": value.round(2)})


#: Every wafer sets all of these: the dialog remembers the last run's, and a rotation left from the one before
#: would turn the next wafer too.
_DEFAULTS: dict[str, Any] = {"value_is": "measurement", "positions": "mm", "stack_bin": "", "rotation": 0.0, "lower": "", "upper": "", "die_offset_x": 0.0, "die_offset_y": 0.0}


def _setup(values: dict[str, Any]):
    def setup(dialog: Any) -> None:
        dialog._parameter_form_spec.set_values({**_DEFAULTS, **values})
    return setup


TABLES = {"film_thickness": _thickness, "sheet_resistance": _resistance, "particle_scan": _particles,
          "line_width": _dense}

OPERATIONS: tuple[OperationDemo, ...] = (
    OperationDemo(
        "Film thickness - a 300 mm wafer, 49 sites", "Film thickness (nm)", "film_thickness",
        "SELECT x_mm AS x, y_mm AS y, thickness_nm AS z FROM film_thickness", _SITES, "x (mm)", "y (mm)",
        "semiconductors.wafer_map_dialog:WaferMapDialog",
        style={"marker": "o", "markersize": 5, "linestyle": ""},
        setup=_setup({"diameter": "300", "mark": "notch", "mark_angle": "270", "edge_exclusion": 3.0,
                      "die_width": 26.0, "die_height": 33.0, "lower": "1005", "upper": "1040"})),
    OperationDemo(
        "Sheet resistance - a 150 mm wafer with its flat, rotated", "Sheet resistance (ohm/sq)", "sheet_resistance",
        "SELECT x_mm AS x, y_mm AS y, rs_ohm_sq AS z FROM sheet_resistance", _SITES, "x (mm)", "y (mm)",
        "semiconductors.wafer_map_dialog:WaferMapDialog",
        style={"marker": "s", "markersize": 5, "linestyle": ""},
        # Read with the flat on the right: a quarter turn clockwise brings it to the bottom.
        setup=_setup({"diameter": "150", "mark": "flat", "mark_angle": "270", "rotation": -90.0,
                      "edge_exclusion": 5.0, "die_width": 15.0, "die_height": 15.0, "lower": "49", "upper": "56"})),
    OperationDemo(
        "Particle scan - a 200 mm wafer's defects", "Particles", "particle_scan",
        "SELECT x_mm AS x, y_mm AS y FROM particle_scan", {"x": "x", "y": "y"}, "x (mm)", "y (mm)",
        "semiconductors.wafer_map_dialog:WaferMapDialog",
        style={"marker": "o", "markersize": 3, "linestyle": ""},
        setup=_setup({"diameter": "200", "mark": "notch", "mark_angle": "270", "edge_exclusion": 2.0,
                      "die_width": 12.0, "die_height": 12.0})),
    OperationDemo(
        "Line width - a 100 mm wafer, a site per die", "Line width (nm)", "line_width",
        "SELECT x_mm AS x, y_mm AS y, line_width_nm AS z FROM line_width", _SITES, "x (mm)", "y (mm)",
        "semiconductors.wafer_map_dialog:WaferMapDialog",
        style={"marker": "o", "markersize": 4, "linestyle": ""},
        setup=_setup({"diameter": "100", "mark": "flat", "mark_angle": "270", "edge_exclusion": 3.0,
                      "die_width": 9.0, "die_height": 9.0, "upper": "23"})),
)


# -- the tester's bins -----------------------------------------------------

#: Good, then the failing ones: a parametric fail, leakage, a short, a functional fail.
_GOOD, _PARAMETRIC, _LEAKAGE, _SHORT, _FUNCTIONAL = 1, 3, 4, 5, 6
#: The die at the wafer's centre has index (15, 15): 300 mm wafers of 10 mm dies.
_CENTRE, _DIE = 15, 10.0


def _tested_dies() -> tuple[np.ndarray, np.ndarray]:
    """The column and row of every whole die inside the edge exclusion."""
    column, row = (a.ravel() for a in np.meshgrid(np.arange(31), np.arange(31)))
    corner = np.hypot((np.abs(column - _CENTRE) + 0.5) * _DIE, (np.abs(row - _CENTRE) + 0.5) * _DIE)
    return column[corner <= 147], row[corner <= 147]


def _wafer_bins(seed: int, pattern: str) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    column, row = _tested_dies()
    x, y = (column - _CENTRE) * _DIE, (row - _CENTRE) * _DIE
    bins = np.full(column.size, _GOOD)
    loose = rng.random(column.size)
    bins[loose < 0.04] = _FUNCTIONAL
    bins[loose < 0.02] = _PARAMETRIC
    if pattern == "ring":
        bins[(np.hypot(x, y) > 125) & (rng.random(column.size) < 0.8)] = _LEAKAGE
    elif pattern == "scratch":
        along = (x + 90) / 180
        bins[(along >= 0) & (along <= 1) & (np.abs(y - (-60 + 130 * along + 25 * np.sin(np.pi * along))) < 8)] = _SHORT
    elif pattern == "cluster":
        bins[(np.hypot(x - 60, y + 55) < 35) & (rng.random(column.size) < 0.85)] = _PARAMETRIC
    # A handling mark: the same four dies fail on every wafer, what only the stacked lot shows.
    bins[np.isin(column, (6, 7)) & np.isin(row, (20, 21))] = _SHORT
    return pd.DataFrame({"die_x": column, "die_y": row, "bin": bins})


def _retested() -> pd.DataFrame:
    """Every failing die tested again: half of them pass the second time, some as the second grade (bin 2)."""
    first = _wafer_bins(31, "ring")
    rng = np.random.default_rng(32)
    good = rng.random(len(first)) < 0.15
    first.loc[good & (first["bin"] == _GOOD), "bin"] = 2
    again = first[~first["bin"].isin((_GOOD, 2))].copy()
    again.loc[rng.random(len(again)) < 0.5, "bin"] = _GOOD
    return pd.concat([first, again], ignore_index=True)


LOT = (("W01", "ring"), ("W02", "scratch"), ("W03", "cluster"), ("W04", "loose"), ("W05", "loose"), ("W06", "loose"))

#: Each figure: its name, the (series, table) pairs and the passing bins.
TEST_FIGURES = (
    ("Lot A17 - six wafers, stacked, and the Pareto of the lot",
     tuple((f"Wafer {name}", f"lot_A17_{name}") for name, _pattern in LOT), "1"),
    ("A retested wafer - two good grades, the last result counts", (("Wafer W07", "retest_W07"),), "1, 2"),
)


def build_wafer_test_demo(directory: Path = DEMO_DIR) -> Path:
    """Write the wafer test demo into *directory* and return its path."""
    tables = {f"lot_A17_{name}": _wafer_bins(21 + index, pattern) for index, (name, pattern) in enumerate(LOT)}
    tables["retest_W07"] = _retested()

    def fill(repo: SqliteRepo) -> None:
        for table, frame in tables.items():
            repo.import_dataframe(frame, table_name=table, normalize_columns=False)
        for figure_name, series, passing in TEST_FIGURES:
            first = OperationDemo(
                figure_name, figure_name, series[0][1],
                f"SELECT die_x AS x, die_y AS y, bin AS z FROM {series[0][1]}", _SITES, "die column", "die row",
                "semiconductors.wafer_map_dialog:WaferMapDialog",
                style={"marker": "s", "markersize": 3, "linestyle": ""},
                setup=_setup({"value_is": "bin", "positions": "index", "pass_bins": passing,
                              "centre_x": str(_CENTRE), "centre_y": str(_CENTRE), "diameter": "300",
                              "mark": "notch", "mark_angle": "270", "edge_exclusion": 3.0,
                              "die_width": _DIE, "die_height": _DIE}))
            figure_id = int(repo.create_figure_descriptor(
                name=figure_name, nrows=1, ncols=1,
                options={"mpl_style": demo_style(), "layout_mode": "constrained"}))
            axis_id = int(repo.create_axis_descriptor(
                figure_id=figure_id, axis_index=0, chart_type=first.chart_type, title=figure_name,
                x_label=first.x_label, y_label=first.y_label, options={"title": figure_name}))
            # One series for each wafer: the operation reads them all.
            for index, (name, table) in enumerate(series):
                repo.create_series_descriptor(
                    axis_id=axis_id, series_index=index, name=name, roles=_SITES, style=dict(first.style),
                    sql_query=f"SELECT die_x AS x, die_y AS y, bin AS z FROM {table}")
            try:
                _store_report(repo, figure_id, _run_operation(repo, figure_id, first))
            except Exception:
                applogger.exception("Demo: %s failed.", figure_name)

    return _write(Path(directory) / TEST_DEMO.path_name, fill)


def build_pat_demo(directory: Path = DEMO_DIR) -> Path:
    """The sample STDF lot imported and screened; return the project's path."""
    from app.utils import data_sources
    from dev.demo.demo_operations import _dialog_class, _wait_for_background
    from dev.demo.make_wafer_samples import main as make_samples

    lot = str(make_samples(Path(tempfile.mkdtemp(prefix="chartlibre-wafer-"))) / "lot_A17.stdf")

    def fill(repo: SqliteRepo) -> None:
        repo.import_dataframe(data_sources.read_any_file(lot), table_name="lot_A17", normalize_columns=False)
        repo.import_dataframe(data_sources.read_imported(lot, "Tests").frame, table_name="lot_A17_tests",
                              normalize_columns=False)
        dialog = _dialog_class("semiconductors.pat_dialog:PatDialog")(repo=repo, table="lot_A17", parent=None)
        try:
            dialog._parameter_form_spec.set_values({"specification": "lot_A17_tests", "limits": "dynamic"})
            dialog.ok()
            _wait_for_background(dialog)
            if not dialog.created_figure_ids:
                applogger.error("Demo: part average testing drew nothing.")
        finally:
            dialog.close()

    return _write(Path(directory) / PAT_DEMO.path_name, fill)


def build_wafer_demo(directory: Path = DEMO_DIR) -> Path:
    """Write the Wafer Map demo into *directory* and return its path."""

    def fill(repo: SqliteRepo) -> None:
        for table, make in TABLES.items():
            repo.import_dataframe(make(), table_name=table, normalize_columns=False)
        for demo in OPERATIONS:
            figure_id = _create_source_figure(repo, demo)
            try:
                _store_report(repo, figure_id, _run_operation(repo, figure_id, demo))
            except Exception:
                applogger.exception("Demo: %s failed.", demo.name)

    return _write(Path(directory) / WAFER_DEMO.path_name, fill)


def _write(path: Path, fill: Any) -> Path:
    """A new project at *path*, filled by *fill*, with a throwaway user.json and no message box."""
    from PySide6.QtWidgets import QApplication, QMessageBox

    from app.utils import config

    app = QApplication.instance() or QApplication([])
    real_exec = QMessageBox.exec
    QMessageBox.exec = lambda box, *a, **k: (  # type: ignore[method-assign]
        applogger.warning("Demo: message not shown: %s", box.text()) or QMessageBox.StandardButton.Yes
    )
    real_user_config = config.USER_CONFIG_PATH
    config.USER_CONFIG_PATH = Path(tempfile.mkdtemp(prefix="chartlibre-demo-")) / "user.json"
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        for suffix in ("", "-wal", "-shm", ".undo.db"):
            Path(f"{path}{suffix}").unlink(missing_ok=True)
        repo = SqliteRepo(db_path=path)
        fill(repo)
        repo.close()
        Path(f"{path}.undo.db").unlink(missing_ok=True)
        return path
    finally:
        config.USER_CONFIG_PATH = real_user_config
        QMessageBox.exec = real_exec  # type: ignore[method-assign]
        del app


if __name__ == "__main__":
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    print(build_wafer_demo())
    print(build_wafer_test_demo())
    print(build_pat_demo())
