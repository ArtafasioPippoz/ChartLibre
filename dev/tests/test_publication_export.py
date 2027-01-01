"""Publication export: graph templates and the project report."""
from __future__ import annotations

import sys
from collections.abc import Iterator
from pathlib import Path

import pandas as pd
import pytest
from PySide6.QtWidgets import QApplication, QFileDialog

from app.data.sqlite_repo import SqliteRepo
from app.utils import graph_templates as gt
from app.utils.project_report import build_project_report, figure_file_stem, write_report_html
from dev.tests._figure_factory import create_renderer_showcase_db


@pytest.fixture(scope="module")
def showcase(tmp_path_factory: pytest.TempPathFactory) -> Iterator[tuple[SqliteRepo, dict[str, int]]]:
    path = tmp_path_factory.mktemp("publication") / "showcase.dhub"
    figure_ids = create_renderer_showcase_db(path, n_points=300)
    repo = SqliteRepo(db_path=path)
    yield repo, figure_ids
    repo.close()


# ----------------------------------------------------------------------
# Graph templates
# ----------------------------------------------------------------------
def _scatter_figure(repo: SqliteRepo, name: str, *, title: str, style: dict, axis_options: dict) -> int:
    figure_id = repo.create_figure_descriptor(name=name, nrows=1, ncols=1, options={})
    axis_id = repo.create_axis_descriptor(
        figure_id=figure_id, axis_index=0, chart_type="Scatter Plot", title=title, x_label="x", y_label="y",
        options={"title": title, **axis_options},
    )
    repo.create_series_descriptor(
        axis_id=axis_id, series_index=0, name="cloud", sql_query="SELECT x, y FROM src_xy", roles={}, style=style,
    )
    return figure_id


def test_a_template_carries_the_look_and_not_the_content(showcase, tmp_path: Path) -> None:
    repo, _ids = showcase
    source = _scatter_figure(
        repo, "source", title="Source title",
        style={"color": "#d62728", "marker": "^", "markersize": 9.0, "generated_fit": True, "source_name": "x"},
        axis_options={"grid": True, "x_scale": "log", "annotations": [{"text": "note"}], "xlim": [1, 10]},
    )
    options = repo.get_figure_options(source)
    options["mpl_style"] = "axes.linewidth: 0.5\n"
    repo.set_figure_options(source, options)
    template = gt.template_from_figure(repo.load_figure_descriptor(figure_id=source))  # pyright: ignore[reportArgumentType]
    axis = template["axes"][0]
    assert axis["chart_type"] == "Scatter Plot"
    assert axis["options"] == {"grid": True, "x_scale": "log"}
    assert axis["series"] == [{"color": "#d62728", "marker": "^", "markersize": 9.0}]
    assert template["figure"] == {"mpl_style": "axes.linewidth: 0.5\n"}

    gt.save_template("Paper look", template, tmp_path)
    assert gt.list_templates(tmp_path) == ["Paper look"]
    loaded = gt.load_template("Paper look", tmp_path)

    target = _scatter_figure(repo, "target", title="Target title", style={"marker": "o", "label": "keep me"},
                             axis_options={"xlim": [5, 6]})
    assert gt.apply_template(repo, target, loaded) == 3
    applied = repo.load_figure_descriptor(figure_id=target)
    assert applied is not None
    assert applied.options["mpl_style"] == "axes.linewidth: 0.5\n"  # pyright: ignore[reportOptionalSubscript]
    axis_options = applied.axes[0].options or {}
    assert axis_options["title"] == "Target title" and axis_options["xlim"] == [5, 6]
    assert axis_options["grid"] is True and "annotations" not in axis_options
    series = applied.axes[0].series[0]
    assert series.options == {"label": "keep me", "color": "#d62728", "marker": "^", "markersize": 9.0}
    assert series.sql_query.startswith("SELECT x, y") and "FROM src_xy" in series.sql_query  # its data kept
    gt.delete_template("Paper look", tmp_path)
    assert gt.list_templates(tmp_path) == []


def test_the_figure_properties_apply_save_and_delete_a_look_and_apply_undoes(qapp, showcase, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """The look templates live in the Figure properties' Look row, not in the chart's menu."""
    from types import SimpleNamespace

    from PySide6.QtWidgets import QInputDialog

    from app.main_window.main_window import MainWindow
    from app.widgets.chart_properties.figure_properties import FigurePropertiesWidget

    repo, _ids = showcase
    source = _scatter_figure(repo, "menu source", title="S", style={"color": "#2ca02c"}, axis_options={"grid": True})
    target = _scatter_figure(repo, "menu target", title="T", style={}, axis_options={})
    monkeypatch.setattr(gt, "TEMPLATES_DIR", tmp_path)
    panel = FigurePropertiesWidget(None)
    panel._repo, panel._figure_id = repo, source
    combo = panel._look_combo
    window = SimpleNamespace(
        _repo=repo, _properties_figure_id=source,
        _snapshot_descriptors=lambda label: repo.snapshot_for_undo(repo.DESCRIPTOR_TABLES, label=label),
        _reload_property_widgets=lambda: None, _redraw_properties_chart=lambda: None,
    )
    panel.look_template_save_requested.connect(lambda name: MainWindow._on_look_template_save_requested(window, name))  # pyright: ignore[reportArgumentType]
    panel.look_template_requested.connect(lambda name: MainWindow._on_look_template_requested(window, name))  # pyright: ignore[reportArgumentType]

    def pick(data: object) -> None:
        index = combo.findData(data)
        assert index > 0
        combo.setCurrentIndex(index)
        combo.activated.emit(index)
        assert combo.currentIndex() == 0

    assert combo.findData(panel.DELETE_LOOK) < 0  # nothing saved yet, nothing to delete
    monkeypatch.setattr(QInputDialog, "getItem", staticmethod(lambda *_a, **_k: ("Green", True)))
    pick(panel.SAVE_LOOK)
    assert gt.list_templates(tmp_path) == ["Green"] and combo.findData("Green") > 0

    panel._figure_id = window._properties_figure_id = target
    pick("Green")
    assert repo.load_figure_descriptor(figure_id=target).axes[0].series[0].options["color"] == "#2ca02c"  # pyright: ignore[reportOptionalMemberAccess]
    assert repo.undo_last() is not None
    assert "color" not in (repo.load_figure_descriptor(figure_id=target).axes[0].series[0].options or {})  # pyright: ignore[reportOptionalMemberAccess]

    pick(panel.DELETE_LOOK)
    assert gt.list_templates(tmp_path) == [] and combo.findData("Green") < 0
    panel.close()


def test_the_chart_menus_no_longer_carry_templates_or_add_annotation(qapp, showcase) -> None:
    from app.widgets.chart_panel import ChartPanel

    repo, ids = showcase
    panel = ChartPanel(repo, next(iter(ids.values())))
    assert not hasattr(panel, "apply_saved_template") and not hasattr(panel, "_add_annotation")
    panel.close()


# ----------------------------------------------------------------------
# The project report
# ----------------------------------------------------------------------
def test_the_report_has_every_figure_and_no_sql(showcase, tmp_path: Path) -> None:
    repo, ids = showcase
    report = build_project_report(repo, include_history=False)
    assert not report.failures
    assert len(report.images) == len(repo.load_figures_from_db()) >= len(ids)
    assert "SELECT" not in report.html
    written = write_report_html(report, tmp_path / "report")
    page = written.read_text(encoding="utf-8")
    # Vector by default: sharp at any zoom.
    assert written.suffix == ".html" and page.count('src="data:image/svg+xml;base64,') == len(report.images)
    assert "src=\"figure-" not in page


def test_the_report_dialog_writes_a_pdf(qapp, showcase, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from PySide6.QtPdf import QPdfDocument

    from app.dialogs.project_report_dialog import ProjectReportDialog

    repo, _ids = showcase
    dialog = ProjectReportDialog(repo)
    dialog._format_combo.setCurrentIndex(1)
    dialog._dpi_spin.setValue(72)
    monkeypatch.setattr(QFileDialog, "getSaveFileName", staticmethod(lambda *_a, **_k: (str(tmp_path / "project.pdf"), "")))
    dialog._export()
    assert dialog.written == tmp_path / "project.pdf"
    document = QPdfDocument()
    document.load(str(dialog.written))
    # A contents page, then a page per figure (at least), then the tables.
    assert document.pageCount() >= len(repo.load_figures_from_db()) + 2


def _pdf_images(path: Path) -> int:
    """How many image objects a PDF holds: Qt writes object dictionaries uncompressed."""
    import re

    return len(re.findall(rb"/Subtype\s*/Image", path.read_bytes()))


def test_the_pdfs_figures_are_vector(qapp, showcase, tmp_path: Path) -> None:
    """The PDF's figures are painted from their SVG: paths, no picture - where the
    same report with PNG holds one; the page is drawn, not left blank."""
    from PySide6.QtCore import QSize
    from PySide6.QtPdf import QPdfDocument

    from app.dialogs.project_report_dialog import write_report_pdf

    repo, ids = showcase
    figure = [ids["Skew-T Log-P"]]
    vector = write_report_pdf(build_project_report(repo, figure_ids=figure), tmp_path / "vector.pdf")
    raster = write_report_pdf(build_project_report(repo, image_format="png", dpi=60, figure_ids=figure),
                              tmp_path / "raster.pdf")
    assert _pdf_images(vector) == 0 and _pdf_images(raster) == 1
    document = QPdfDocument()
    document.load(str(vector))
    page = document.render(0, QSize(595, 842))
    dark = sum(1 for x in range(0, 595, 3) for y in range(150, 500, 3) if page.pixelColor(x, y).lightness() < 128)
    assert dark > 100


def test_an_svg_qt_cannot_draw_goes_in_the_pdf_as_png(qapp, tmp_path: Path) -> None:
    from PySide6.QtCore import QBuffer, QByteArray
    from PySide6.QtGui import QColor, QImage

    from app.dialogs.project_report_dialog import write_report_pdf
    from app.utils.project_report import ProjectReport

    image = QImage(40, 30, QImage.Format.Format_RGB32)
    image.fill(QColor("red"))
    data = QByteArray()
    buffer = QBuffer(data)
    image.save(buffer, "PNG")
    asked: list[str] = []
    svg = b'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 40 30"><filter id="f"/><rect width="40" height="30"/></svg>'
    report = ProjectReport(title="t", html='<p><img src="figure-7.svg" width="620"></p>', images={"figure-7.svg": svg})
    written = write_report_pdf(report, tmp_path / "fallback.pdf", png_fallback=lambda name: asked.append(name) or bytes(data))
    assert asked == ["figure-7.svg"] and _pdf_images(written) == 1


def test_a_wide_table_stays_on_the_pdfs_page(qapp, tmp_path: Path) -> None:
    """A page does not scroll: cells that never wrap lost a table's last columns off its right edge."""
    from PySide6.QtPdf import QPdfDocument

    from app.dialogs.project_report_dialog import write_report_pdf
    from app.utils import report_html
    from app.utils.project_report import ProjectReport

    headers = ("Chart", "Centre line", "Lower control limit", "Upper control limit", "Number of signals")
    rows = [("Moving range of the subgroup means", "0.522871", "0.195281", "1.70822", "0")]
    report = ProjectReport(title="t", html=report_html.table(headers, rows))
    document = QPdfDocument()
    document.load(str(write_report_pdf(report, tmp_path / "wide.pdf")))
    everything = document.getAllText(0)
    # The text comes back a glyph a line: compared without the spaces.
    assert "Numberofsignals" in "".join(everything.text().split())
    assert everything.boundingRectangle().right() < document.pagePointSize(0).width()


def test_the_pdf_can_have_png_figures(qapp, showcase, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from app.dialogs.project_report_dialog import ProjectReportDialog

    repo, ids = showcase
    dialog = ProjectReportDialog(repo, figure_id=ids["Kaplan-Meier"])
    dialog._format_combo.setCurrentIndex(dialog._format_combo.findData("pdf"))
    assert dialog._image_combo.isEnabled() and not dialog._dpi_spin.isEnabled()  # vector: no resolution
    dialog._image_combo.setCurrentIndex(dialog._image_combo.findData("png"))
    assert dialog._dpi_spin.isEnabled()
    dialog._dpi_spin.setValue(72)
    monkeypatch.setattr(QFileDialog, "getSaveFileName", staticmethod(lambda *_a, **_k: (str(tmp_path / "png.pdf"), "")))
    dialog._export()
    assert _pdf_images(tmp_path / "png.pdf") == 1


@pytest.mark.parametrize(("answer", "images"), [(0, 1), (1, 0), (None, None)])
def test_a_figure_with_very_many_points_asks_for_png(
    qapp, showcase, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, answer: int | None, images: int | None,
) -> None:
    """Over HEAVY_FIGURE_ELEMENTS a vector figure would make a heavy PDF: the dialog
    names it and offers PNG for it - or keeps it vector, or cancels."""
    import app.dialogs.project_report_dialog as module

    repo, ids = showcase
    monkeypatch.setattr(module, "HEAVY_FIGURE_ELEMENTS", 100)  # the Kaplan-Meier showcase draws hundreds
    asked: list[dict] = []
    monkeypatch.setattr(module, "choose", lambda _parent, message_id, choices, **fields: asked.append(
        {"id": message_id, **fields}) or answer)
    dialog = module.ProjectReportDialog(repo, figure_id=ids["Kaplan-Meier"])
    dialog._format_combo.setCurrentIndex(dialog._format_combo.findData("pdf"))
    dialog._image_combo.setCurrentIndex(dialog._image_combo.findData("svg"))
    dialog._dpi_spin.setValue(72)
    target = tmp_path / "heavy.pdf"
    monkeypatch.setattr(QFileDialog, "getSaveFileName", staticmethod(lambda *_a, **_k: (str(target), "")))
    dialog._export()
    assert asked and asked[0]["id"] == "report.heavy_vector_figures"
    assert repo.get_figure_title(ids["Kaplan-Meier"]) in asked[0]["figures"] and asked[0]["limit"] == "100"
    if images is None:
        assert not target.exists() and dialog.written is None
    else:
        assert _pdf_images(target) == images


def test_svg_runs_carry_matplotlibs_clips() -> None:
    """QtSvg ignores clip-path: the figure is cut into runs, each with its clip for the painter;
    empty glyphs and their uses go, every <defs> stays."""
    from app.utils.report_svg import split_runs

    svg = b"""<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" viewBox="0 0 100 100">
 <g id="figure_1">
  <path d="M 0 0 L 100 0" />
  <g id="line2d_1"><path d="M 0 50 L 100 50" clip-path="url(#c)"/></g>
  <g id="line2d_2"><path d="M 0 60 L 100 60" clip-path="url(#c)"/><path clip-path="url(#c)"/></g>
  <g id="text_1"><defs><path id="G-41" d="M 0 0 L 1 1"/><path id="G-3"/></defs>
   <use xlink:href="#G-41"/><use xlink:href="#G-3"/></g>
 </g>
 <defs><clipPath id="c"><rect x="40" y="0" width="60" height="100"/></clipPath></defs>
</svg>"""
    runs = split_runs(svg)
    assert [run.clip.rect if run.clip else None for run in runs] == [None, (40.0, 0.0, 60.0, 100.0), None]
    assert runs[1].svg.count(b"M 0 50") == 1 and b"M 0 60" in runs[1].svg and b"clip-path" not in runs[1].svg
    assert b"M 0 50" not in runs[0].svg and b"M 0 50" not in runs[2].svg
    assert all(b'id="G-41"' in run.svg for run in runs) and not any(b"G-3" in run.svg for run in runs)


@pytest.mark.parametrize(("grid", "cells", "height"), [
    ((1, 1), [(0, {})], 4.0),
    ((2, 2), [(0, {}), (1, {}), (2, {})], 4.0),
    ((3, 1), [(0, {}), (1, {}), (2, {})], 6.6),
    ((4, 2), [(index, {}) for index in range(8)], 8.5),
    # A fine grid with spanning charts has two rows of charts, not six.
    ((6, 2), [(0, {"row_span": 3, "col_span": 2}), (6, {"row_span": 3}), (7, {"row_span": 3})], 4.0),
])
def test_report_pictures_grow_with_the_rows_of_charts(grid, cells, height) -> None:
    from app.data.descriptors import AxisDescriptor, FigureDescriptor
    from app.utils.project_report import report_figure_size

    figure = FigureDescriptor(id=1, nrows=grid[0], ncols=grid[1], axes=[
        AxisDescriptor(id=number, index=index, options=options)
        for number, (index, options) in enumerate(cells, start=1)])
    assert report_figure_size(figure) == (6.5, pytest.approx(height))


def test_results_under_a_figure_that_fills_its_page_start_the_next(showcase) -> None:
    repo, _ids = showcase
    notes = "<h3>Result</h3><table><tr><td>1</td></tr></table>"
    new_page = "page-break-before:always;'><div style='margin:0 0 8px 0;'><h3>Result</h3>"
    for rows, expected in ((1, False), (4, True)):
        figure_id = repo.create_figure_descriptor(name=f"{rows} rows", nrows=rows, ncols=1, options={})
        for index in range(rows):
            axis_id = repo.create_axis_descriptor(figure_id=figure_id, axis_index=index, chart_type="Scatter Plot",
                                                  title="a", x_label="x", y_label="y", options={})
            repo.create_series_descriptor(axis_id=axis_id, series_index=0, name="cloud",
                                          sql_query="SELECT x, y FROM src_xy", roles={}, style={})
        repo.set_figure_options(figure_id, {"view": {"notes_html": notes}})
        report = build_project_report(repo, figure_ids=[figure_id], include_history=False, include_tables=False)
        assert (new_page in report.html) is expected


def test_report_pictures_are_sharp_by_default(qapp, showcase) -> None:
    """A PNG picture of a report is drawn at 300 dpi unless asked otherwise, and the
    dialog starts on SVG and 300 dpi; entries saved with the old soft defaults
    (PNG, 150 dpi) are raised once, then the user's own choice stands."""
    from PySide6.QtGui import QImage

    from app.dialogs.project_report_dialog import _SHARP_MARK, _STATE_KEY, ProjectReportDialog
    from app.utils.dialog_state import save_dialog_state, stored_dialog_state
    from app.utils.project_report import REPORT_DPI, REPORT_FIGURE_SIZE_IN, render_figure_bytes

    repo, ids = showcase
    image = QImage.fromData(render_figure_bytes(repo, ids["Kaplan-Meier"]))
    assert REPORT_DPI >= 200 and image.width() == round(REPORT_FIGURE_SIZE_IN[0] * REPORT_DPI)

    dialog = ProjectReportDialog(repo)
    assert dialog._image_combo.currentData() == "svg" and dialog._dpi_spin.value() == REPORT_DPI
    dialog._image_combo.setCurrentIndex(dialog._image_combo.findData("png"))
    dialog._dpi_spin.setValue(150)
    save_dialog_state(dialog, _STATE_KEY)  # as the dialog stored it before
    dialog.close()
    old = ProjectReportDialog(repo)
    assert old._image_combo.currentData() == "svg" and old._dpi_spin.value() == REPORT_DPI
    old._image_combo.setCurrentIndex(old._image_combo.findData("png"))
    old._dpi_spin.setValue(150)
    save_dialog_state(old, _STATE_KEY, {_SHARP_MARK: True})  # as it stores it now
    old.close()
    assert stored_dialog_state(_STATE_KEY)[_SHARP_MARK]
    chosen = ProjectReportDialog(repo)
    assert chosen._image_combo.currentData() == "png" and chosen._dpi_spin.value() == 150
    chosen.close()


def test_no_wait_cursor_anywhere() -> None:
    """QGuiApplication.setOverrideCursor(WaitCursor) crashed the app on macOS 27
    (CGImageCreate refused the cursor's image): the export dialogs say what
    they are doing in their own text instead."""
    app_dir = Path(__file__).resolve().parents[2] / "app"
    offenders = [
        str(path.relative_to(app_dir)) for path in app_dir.rglob("*.py")
        if "setOverrideCursor(" in path.read_text(encoding="utf-8")
    ]
    assert offenders == []


def test_matplotlib_asks_macos_for_native_cursors_only(monkeypatch: pytest.MonkeyPatch) -> None:
    """Its wait cursor (around any draw after a pause) and its pan cursor are
    drawn by Qt from an image on macOS - the same crash, from Matplotlib."""
    from matplotlib.backends import backend_qt

    from app.widgets import mpl_cursors

    monkeypatch.setattr(backend_qt, "cursord", dict(backend_qt.cursord))
    mpl_cursors.use_native_cursors("linux")
    assert backend_qt.cursord[mpl_cursors.Cursors.WAIT] != mpl_cursors.Qt.CursorShape.ArrowCursor or sys.platform == "darwin"
    mpl_cursors.use_native_cursors("darwin")
    assert not set(backend_qt.cursord.values()) & mpl_cursors.IMAGE_CURSORS
    app_dir = Path(__file__).resolve().parents[2] / "app"
    offenders = [
        str(path.relative_to(app_dir)) for path in app_dir.rglob("*.py")
        if path.name != "mpl_cursors.py"
        and any(shape in path.read_text(encoding="utf-8") for shape in ("WaitCursor", "BusyCursor", "SizeAllCursor"))
    ]
    assert offenders == []


def test_a_chart_that_draws_while_it_is_built_is_still_drawn(qapp, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """The Text chart's adjustText draws the figure half-built to measure its
    labels; that draw used to pass for the finished one, and the canvas
    stayed blank."""
    import pandas as pd

    from app.data.sqlite_repo import SqliteRepo
    from app.main_window.main_window import MainWindow
    from app.widgets.chart_panel import ChartPanel

    repo = SqliteRepo(db_path=tmp_path / "t.dhub")
    repo.import_dataframe(pd.DataFrame({"x": [0.0, 1.0, 2.0], "y": [5.0, 7.0, 6.0], "label": ["a", "b", "c"]}),
                          table_name="points", normalize_columns=False)
    for name, chart, roles, sql in (
        ("scatter", "Scatter Plot", {"x": "x", "y": "y"}, "SELECT x, y FROM points"),
        ("labels", "Text", {"x": "x", "y": "y", "text": "label"}, "SELECT x, y, label AS text FROM points"),
    ):
        figure_id = int(repo.create_figure_descriptor(name=name))
        axis_id = int(repo.create_axis_descriptor(figure_id=figure_id, axis_index=0, chart_type=chart, title=name,
                                                  x_label="x", y_label="y", options={}))
        repo.create_series_descriptor(axis_id=axis_id, series_index=0, name=name, sql_query=sql, roles=roles, style={})
    # Every chart draws its figure before it is built, the way adjustText
    # does mid-build - deterministic, where the real case depends on timing.
    from app.widgets.chart_panel import panel as chart_panel_module

    real_render = chart_panel_module.render_figure_from_descriptor

    def render_drawing_first(*, figure, descriptor, repo):
        figure.canvas.draw()
        return real_render(figure=figure, descriptor=descriptor, repo=repo)

    monkeypatch.setattr(chart_panel_module, "render_figure_from_descriptor", render_drawing_first)
    window = MainWindow(repo, tmp_path / "t.dhub")
    window.show()
    for index in range(window._tabs.count()):
        window._tabs.setCurrentIndex(index)
        for _ in range(60):
            qapp.processEvents()
        panel = window._tabs.widget(index)
        assert isinstance(panel, ChartPanel)
        image = panel.canvas.grab().toImage()
        colours = {image.pixel(x, y) for x in range(0, image.width(), 5) for y in range(0, image.height(), 5)}
        assert len(colours) > 2, window._tabs.tabText(index)
    window.close()
    repo.close()


def test_a_charts_own_report_has_that_chart_alone(qapp, showcase, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from app.dialogs.project_report_dialog import ProjectReportDialog
    from app.widgets.chart_panel import ChartPanel

    repo, ids = showcase
    report = build_project_report(repo, image_format="png", dpi=60, figure_ids=[ids["Kaplan-Meier"]])
    assert list(report.images) == [f"figure-{ids['Kaplan-Meier']}.png"]
    assert report.title == "Kaplan-Meier showcase" and "Operation history" not in report.html

    panel = ChartPanel(repo, ids["Kaplan-Meier"])
    exports = [action.text() for action in panel._export_button.menu().actions()]
    assert [text for text in exports if text] == ["Save figure…", "Export report…", "Clone figure", "Clone axis to a new figure",
                                                "Clone axis to this figure", "Copy view data", "Export view as CSV or Excel…"]
    menu_texts = [action.text() for action in panel._build_actions_menu().actions()]
    assert not {text for text in exports if text} & set(menu_texts)  # the exports are in the toolbar button's menu alone
    dialogs: list[ProjectReportDialog] = []
    monkeypatch.setattr(ProjectReportDialog, "exec", lambda self: dialogs.append(self) or 0)
    panel.export_report()
    assert dialogs and dialogs[0]._figure_id == ids["Kaplan-Meier"] and dialogs[0].windowTitle() == "Export report"
    monkeypatch.setattr(QFileDialog, "getSaveFileName", staticmethod(lambda *_a, **_k: (str(tmp_path / "km.html"), "")))
    dialogs[0]._format_combo.setCurrentIndex(0)  # HTML; the dialog remembers the last format
    dialogs[0]._export()
    page = (tmp_path / "km.html").read_text(encoding="utf-8")
    assert page.count("data:image/svg+xml;base64,") == 1  # the dialog's pictures are vector by default
    panel.close()


@pytest.mark.parametrize("x", [
    pytest.param(pd.date_range("2026-01-01", periods=4).to_numpy(), id="dates"),
    pytest.param(["a", "b", "c", "d"], id="categories"),
])
def test_the_view_is_copied_and_saved_with_its_dates_and_names(
    qapp, showcase, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, x
) -> None:
    from app.widgets.chart_panel import ChartPanel

    repo, _ids = showcase
    figure_id = repo.create_figure_descriptor(name="Rate: 2026 / view", nrows=1, ncols=1, options={})
    panel = ChartPanel(repo, figure_id)
    panel.figure.clear()
    axes = panel.figure.add_subplot()
    axes._chartlibre_axis_id = 1
    axes.plot(x, [1.0, 2.0, 3.0, 4.0], label="line")
    axes.invert_yaxis()  # limits the other way round: the rows are still in view
    expected = [pd.Timestamp(value) for value in x] if not isinstance(x, list) else x

    panel.copy_view_data()
    lines = QApplication.clipboard().text().splitlines()
    assert lines[0] == "axis\tseries\tx\ty" and len(lines) == 5
    assert lines[1].split("\t")[2].startswith(str(expected[0])[:10])

    stem = figure_file_stem(repo, figure_id)
    assert stem == "Rate_2026_view"  # the figure's title, safe as a file name
    offered: list[str] = []

    def choose(_parent, _title, name: str, *_a) -> tuple[str, str]:
        offered.append(name)
        return str(tmp_path / "view"), "Excel (*.xlsx)"  # no suffix typed: the filter chosen gives it

    monkeypatch.setattr(QFileDialog, "getSaveFileName", staticmethod(choose))
    panel.export_view()
    assert offered == [f"{stem}_view.csv"]
    saved = pd.read_excel(tmp_path / "view.xlsx")
    assert list(saved["x"]) == list(expected) and list(saved["y"]) == [1.0, 2.0, 3.0, 4.0]
    panel.close()


def test_the_view_has_the_bars_with_their_categories(qapp, tmp_path: Path) -> None:
    from app.widgets.chart_panel import ChartPanel

    path = tmp_path / "bars.dhub"
    ids = create_renderer_showcase_db(path, n_points=60)
    repo = SqliteRepo(db_path=path)
    panel = ChartPanel(repo, ids["Bar Chart"])
    panel.ensure_rendered()
    axes = panel.figure.axes[0]
    every = panel._current_view_rows()
    assert [row["x"] for row in every][:3] == ["alpha", "beta", "gamma"] and all(row["series"] for row in every)
    assert [row["y"] for row in every] == [pytest.approx(patch.get_height()) for patch in axes.patches]
    axes.set_xlim(0.5, 2.5)  # a zoom on the second and third bars
    assert [row["x"] for row in panel._current_view_rows()] == ["beta", "gamma"]
    panel.close()

    panel = ChartPanel(repo, ids["Horizontal Bar Chart"])
    panel.ensure_rendered()
    first = panel._current_view_rows()[0]
    assert first["y"] == "alpha" and first["x"] == pytest.approx(panel.figure.axes[0].patches[0].get_width())

    # Stacked bars give their own lengths; unnamed bars beside others are decoration.
    panel.figure.clear()
    axes = panel.figure.add_subplot()
    axes._chartlibre_axis_id = 1
    axes.bar([1, 2], [3.0, 4.0], label="low")
    axes.bar([1, 2], [5.0, float("nan")], bottom=[3.0, 4.0], label="high")
    axes.bar([1, 2], [20.0, 20.0], zorder=0)
    assert [(row["series"], row["x"], row["y"]) for row in panel._current_view_rows()] == [
        ("low", 1.0, 3.0), ("low", 2.0, 4.0), ("high", 1.0, 5.0)]
    panel.close()
    repo.close()


def test_a_report_page_says_it_is_utf8() -> None:
    """A browser reading the saved HTML without a charset showed "R²" as "RÂ²"."""
    from app.utils import report_html

    page = report_html.document("R²", "α · β")
    assert "<meta charset='utf-8'>" in page and page.count("<html>") == 1
