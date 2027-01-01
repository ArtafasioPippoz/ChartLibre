"""The lithography demo: a real line width, 30 cassettes of 3 wafers with 5 sites each, on control charts.

The data are NIST's (user/Sample Files/semiconductors/SOURCES.txt). An X-bar and R chart with a wafer as the
subgroup takes its limits from the five sites of a wafer, and signals all over: cassettes differ from one another
for reasons of their own. I-MR-R/S with the cassette (15 values) as the subgroup charts the cassette means
against their own moving range and the spread inside a cassette apart.

On x each cassette has its number, its three wafers side by side (cassette - 0.25, cassette, cassette + 0.25):
both charts read in cassettes, and the mean of a cassette's 15 x values is its number.

    python -m dev.demo.demo_lithography
"""
from __future__ import annotations

import os
import tempfile
from pathlib import Path
from typing import Any

import pandas as pd
from PySide6.QtWidgets import QApplication

from app.analysis.control_charts import CHART_BETWEEN_WITHIN, CHART_XBAR_R
from app.data.demos import DEMO_DIR, DemoProject
from app.data.sqlite_repo import SqliteRepo
from app.utils import config
from app.utils.logger import applogger
from dev.demo.build_demos import SAMPLE_DATA_DIR, describe_demo
from dev.demo.catalogue import DEMO_PROJECTS
from dev.demo.demo_operations import (
    OperationDemo,
    _create_source_figure,
    _dialog_class,
    _store_report,
    _wait_for_background,
)
from dev.demo.demo_wafer import _write

LITHOGRAPHY_DEMO: DemoProject = next(
    demo for demo in DEMO_PROJECTS if demo.builder.endswith(":build_lithography_demo"))

_SOURCE = OperationDemo(
    "Line width - 450 sites, wafer by wafer", "Line width", "lithography",
    "SELECT cassette + (wafer - 2) / 4.0 AS x, line_width_um AS y FROM lithography", {"x": "x", "y": "y"},
    "Cassette (its three wafers side by side)", "Line width (um)",
    "quality.control_chart_dialog:SeriesControlChartDialog")

#: Each chart of the study: its type, the subgroup, the figure's name and the labels its axes lack.
_CHARTS = (
    (CHART_XBAR_R, 5, "X-bar and R - a wafer as the subgroup",
     {"title": "Wafer means", "x_label": "Cassette", "y_label": "Line width (um)"}),
    (CHART_BETWEEN_WITHIN, 15, "I-MR-R/S - a cassette as the subgroup", {"x_label": "Cassette"}),
)


def _chart(repo: SqliteRepo, figure_id: int, chart: str, subgroup: int, name: str, labels: dict[str, str]) -> None:
    """Run Control Chart on the source figure, into a figure of its own with the report in its notes."""
    reports: list[str] = []
    dialog: Any = _dialog_class(_SOURCE.dialog)(repo=repo, figure_id=figure_id, parent=None)
    try:
        dialog.results_published.connect(reports.append)
        dialog.series_selector.select_all_series()
        dialog.model_combo.setCurrentIndex(dialog.model_combo.findText(chart))
        dialog._parameter_form_spec.set_values({"subgroup": subgroup})
        dialog.destination_combo.setCurrentIndex(dialog.destination_combo.findData(dialog.DEST_NEW_FIGURE))
        before = len(repo.load_figures_from_db())
        dialog.ok()
        _wait_for_background(dialog)
    finally:
        dialog.close()
    figures = repo.load_figures_from_db()
    if len(figures) == before:
        applogger.error("Demo: %s drew nothing.", chart)
        return
    new = figures[-1][0]
    _store_report(repo, new, "<hr>".join(reports))
    drawn = repo.load_figure_descriptor(figure_id=new)
    repo.set_figure_properties(new, drawn.nrows, drawn.ncols, name, repo.get_figure_options(new))
    for axis in drawn.axes:
        repo.update_axis_descriptor(axis_id=axis.id, **labels)


def build_lithography_demo(directory: Path = DEMO_DIR) -> Path:
    """Write the lithography demo into *directory* and return its path."""

    def fill(repo: SqliteRepo) -> None:
        data = pd.read_csv(SAMPLE_DATA_DIR / "semiconductors" / "lithography_line_width.csv")
        repo.import_dataframe(data, table_name="lithography", normalize_columns=False)
        source = _create_source_figure(repo, _SOURCE)
        for chart, subgroup, name, labels in _CHARTS:
            _chart(repo, source, chart, subgroup, name, labels)

    return _write(Path(directory) / LITHOGRAPHY_DEMO.path_name, fill)


def main() -> None:
    """Write this demo alone, described as the build of the whole set describes it."""
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    app = QApplication.instance() or QApplication([])
    with tempfile.TemporaryDirectory(prefix="chartlibre-demo-") as scratch:
        real_user_config = config.USER_CONFIG_PATH
        config.USER_CONFIG_PATH = Path(scratch) / "user.json"  # not the developer's settings
        try:
            path = build_lithography_demo()
            describe_demo(LITHOGRAPHY_DEMO, path)
        finally:
            config.USER_CONFIG_PATH = real_user_config
    print(path)
    del app


if __name__ == "__main__":
    main()
