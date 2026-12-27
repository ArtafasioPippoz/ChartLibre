"""Figure and Axis properties: View on its own above Style, no Default
style button, the Grid card folds, Border draws a line round the figure, the axis title takes two lines."""
from __future__ import annotations

from types import SimpleNamespace

from matplotlib import rcParams
from matplotlib.colors import to_hex
from matplotlib.figure import Figure
from PySide6.QtCore import QPoint

from app.data.sqlite_repo import SqliteRepo
from app.plugin_api.charts.render_figure import _apply_figure_options
from app.widgets.inspector import InspectorForm, InspectorSection, filter_page
from app.widgets.chart_properties.axis_properties import AxisPropertiesWidget
from app.widgets.chart_properties.figure_properties import FigurePropertiesWidget


def test_size_comes_before_style_and_layout_folds(qapp) -> None:
    panel = FigurePropertiesWidget(None)
    titles = [section.title().lower() for section in panel.findChildren(InspectorSection)]
    assert titles.index("size") < titles.index("style") < titles.index("layout")
    assert "view" not in titles and "panel letters" not in titles
    assert not hasattr(panel, "_btn_default")
    grid = next(section for section in panel.findChildren(InspectorSection) if section.title().lower() == "layout")
    grid.set_open(False)
    assert not grid.is_open()  # the Layout section folds
    grid.set_open(True)  # user.json is the real one: leave it as it was


def _section_of(widget) -> InspectorSection:
    parent = widget.parentWidget()
    while not isinstance(parent, InspectorSection):
        parent = parent.parentWidget()
    return parent


def test_size_is_how_big_style_is_the_look_and_layout_has_the_spacing(qapp) -> None:
    panel = FigurePropertiesWidget(None)
    expected = {
        "Size": (panel._fig_width_cm, panel._fig_height_cm, panel._fig_dpi,
                 panel._journal_combo),
        "Style": (panel._style_edit, panel._look_combo, panel._font_scale, panel._text_effect, panel._sketch_combo,
                  panel._background_combo, panel._transparent_check, panel._fig_frameon, panel._border_color_combo,
                  panel._border_style_combo),
        "Layout": (panel._preset_gallery, panel._layout_map, panel._rows_stepper, panel._columns_stepper, panel._share_checks),
        "Spacing": (panel._spacing_mode, panel._fig_layout_mode),
        "Letters and legend": (panel._panel_labels_combo, panel._panel_position_combo, panel._figure_legend_combo,
                               panel._shared_colorbar_check),
    }
    for title, widgets in expected.items():
        assert [_section_of(widget).title() for widget in widgets] == [title] * len(widgets)
    size = _section_of(panel._fig_dpi).findChild(InspectorForm)
    assert [label.text().rstrip(":") for label, _control in size.rows] == [
        "Dimensions (cm)", "DPI", "Standard publication"]
    margins = _section_of(panel._margin_spins["left"])
    assert margins.objectName() == "figureMarginsCard" and _section_of(margins).title() == "Spacing"
    assert margins.title() == "Exact values"
    assert _section_of(panel._shared_vspace) is margins is _section_of(panel._shared_hspace)


def test_every_control_of_the_figure_page_starts_at_the_same_place(qapp) -> None:
    panel = FigurePropertiesWidget(None)
    for section in panel.findChildren(InspectorSection):
        section.body.setVisible(True)  # shown without touching user.json, which remembers what is open
    panel.resize(320, 1600)
    panel.show()
    qapp.processEvents()
    starts = {widget.mapTo(panel, QPoint(0, 0)).x() for widget in (
        panel._journal_combo, panel._look_combo, panel._rows_stepper, panel._margin_spins["left"])}
    panel.close()
    assert len(starts) == 1


def test_the_filter_finds_a_margin_inside_the_layout_section(qapp) -> None:
    panel = FigurePropertiesWidget(None)
    assert filter_page(panel, "bottom edge") == 1
    margins = _section_of(panel._margin_spins["bottom"])
    assert not margins.isHidden() and not _section_of(margins).isHidden()
    assert _section_of(panel._fig_dpi).isHidden()
    filter_page(panel, "")


def test_border_draws_a_line_round_the_figure() -> None:
    for border in (True, False):
        figure = Figure()
        figure.patch.set_linewidth(0.0)
        _apply_figure_options(figure, SimpleNamespace(options={"border": border}))
        assert (figure.patch.get_linewidth() > 0) == border


def test_the_border_takes_its_colour_and_line_and_goes_when_unchecked() -> None:
    figure = Figure()
    options = {"border": True, "border_color": "#d62728", "border_style": "--"}
    _apply_figure_options(figure, SimpleNamespace(options=options))
    assert to_hex(figure.patch.get_edgecolor()) == "#d62728" and figure.patch.get_linestyle() in ("--", "dashed")
    _apply_figure_options(figure, SimpleNamespace(options={"border": True, "border_style": "..--"}))
    assert figure.patch.get_linestyle() not in ("-", "solid", "--", "dashed")  # a pattern of its own
    _apply_figure_options(figure, SimpleNamespace(options={"border": True, "border_color": "no such colour"}))
    assert figure.patch.get_linestyle() in ("-", "solid")
    assert to_hex(figure.patch.get_edgecolor()) == to_hex(rcParams["axes.edgecolor"])
    _apply_figure_options(figure, SimpleNamespace(options={}))
    assert figure.patch.get_linewidth() == 0  # the same Figure is drawn again: nothing is left of the border


def test_the_panel_shows_and_sends_the_border_colour_and_line(qapp, tmp_path) -> None:
    repo = SqliteRepo(db_path=tmp_path / "border.dhub")
    try:
        figure_id = repo.create_figure_descriptor(name="border")
        repo.set_figure_options(figure_id, {"border": True, "border_color": "#123456", "border_style": ":"})
        panel = FigurePropertiesWidget(None)
        sent: list[dict] = []
        panel.figure_options_requested.connect(sent.append)
        panel.set_connected_figure(repo, figure_id, Figure())
        assert panel._border_color_combo.isEnabled() and panel._border_style_combo.isEnabled()
        panel._apply_all()  # a colour that has no name of its own is shown and kept
        assert (sent[-1]["border_color"], sent[-1]["border_style"]) == ("#123456", ":")
        panel._border_color_combo.setCurrentIndex(0)
        panel._border_style_combo.set_current_linestyle("default")
        panel._fig_frameon.setChecked(False)
        assert not panel._border_color_combo.isEnabled() and not panel._border_style_combo.isEnabled()
        panel._apply_all()
        assert (sent[-1]["border_color"], sent[-1]["border_style"]) == (None, None)  # Default stores nothing
        panel.close()
    finally:
        repo.close()


def test_a_two_line_title_is_stored_with_a_typed_line_break(qapp) -> None:
    panel = AxisPropertiesWidget(None)
    sent: list[dict] = []
    panel.axis_options_requested.connect(sent.append)
    panel._current_axis_id = 1
    panel._axis_label_edit.setPlainText("Time\n(s)")
    panel._emit_axis_options_requested()
    assert sent and sent[-1]["label"] == "Time\\n(s)"


def test_a_journal_column_sets_the_width_and_keeps_the_proportions(qapp) -> None:
    panel = FigurePropertiesWidget(None)
    panel._fig_width_cm.setValue(16.0)
    panel._fig_height_cm.setValue(12.0)
    panel._set_enabled_state(True)
    assert panel._fig_width_cm.isEnabled() and panel._journal_combo.currentText() == "Custom"
    panel._journal_combo.setCurrentIndex(panel._journal_combo.findData("Nature - one column (8.9 cm)"))
    panel._on_journal_width_selected(panel._journal_combo.currentIndex())
    assert panel._fig_width_cm.value() == 8.9 and abs(panel._fig_height_cm.value() - 6.68) < 0.01
    assert not panel._fig_width_cm.isEnabled() and not panel._fig_height_cm.isEnabled()
    sent: list[dict] = []
    panel.figure_options_requested.connect(sent.append)
    panel._save_figure_options()
    kept = sent[-1]
    assert kept["publication"] == "Nature - one column (8.9 cm)"
    panel._load_metrics_into_spins(kept)  # shown again: still that one, still held
    assert panel._journal_combo.currentIndex() == 1 and not panel._fig_width_cm.isEnabled()
    panel._load_metrics_into_spins({**kept, "figure_width_cm": 12.0})  # resized elsewhere: a size of its own
    assert panel._journal_combo.currentIndex() == 0 and panel._fig_width_cm.isEnabled()
    panel._load_metrics_into_spins(kept)
    panel._journal_combo.setCurrentIndex(0)
    panel._on_journal_width_selected(0)
    assert panel._fig_width_cm.isEnabled() and panel._fig_width_cm.value() == 8.9
    panel._save_figure_options()
    assert sent[-1]["publication"] is None


def test_hiding_spines_on_a_polar_or_3d_axes_is_skipped_not_an_error(caplog) -> None:
    import logging

    from app.plugin_api.charts.render_figure import _apply_spines

    figure = Figure()
    options = {f"hide_spine_{name}": True for name in ("top", "right", "bottom", "left")}
    with caplog.at_level(logging.ERROR):
        _apply_spines(figure.add_subplot(1, 2, 1, projection="polar"), options)
        _apply_spines(figure.add_subplot(1, 2, 2, projection="3d"), options)
    assert not [record for record in caplog.records if record.levelno >= logging.ERROR]
    plain = Figure().add_subplot()
    _apply_spines(plain, {"hide_spine_top": True})
    assert not plain.spines["top"].get_visible()


def test_ticks_off_remove_the_marks_of_a_3d_axes_too() -> None:
    from app.plugin_api.charts import axis_options
    from app.plugin_api.charts.render_figure import _apply_ticks

    ax = Figure().add_subplot(projection="3d")
    options = {axis_options.tick_key(axis, "major"): axis_options.OFF for axis in axis_options.AXES}
    _apply_ticks(ax, options)
    for axis in ("xaxis", "yaxis", "zaxis"):
        tick = getattr(ax, axis)._axinfo["tick"]
        assert tick["inward_factor"] == 0.0 and tick["outward_factor"] == 0.0
    untouched = Figure().add_subplot(projection="3d")
    assert untouched.xaxis._axinfo["tick"]["outward_factor"] > 0.0  # only what is set to Off


def test_the_figure_page_begins_with_its_name_and_does_not_fold_it(qapp) -> None:
    panel = FigurePropertiesWidget(None)
    assert panel._figure_title.text() == "Figure"
    panel._name_edit.setText("Temperature")
    assert panel._figure_title.text() == "Figure: Temperature"
    parent = panel._name_edit.parentWidget()
    while parent is not panel:
        assert not isinstance(parent, InspectorSection)
        parent = parent.parentWidget()
    assert panel._fig_width_cm.parentWidget() is panel._fig_height_cm.parentWidget()  # one row


def test_the_figure_and_its_data_area_take_their_own_background(qapp, tmp_path) -> None:
    import io

    import pandas as pd
    from matplotlib.colors import to_hex
    from PIL import Image

    from app.data.sqlite_repo import SqliteRepo
    from app.plugin_api.charts.render_figure import render_figure_from_descriptor
    from app.utils.project_report import render_figure_bytes

    repo = SqliteRepo(db_path=tmp_path / "b.dhub")
    try:
        repo.import_dataframe(pd.DataFrame({"x": [1.0, 2.0], "y": [1.0, 2.0]}), table_name="data")
        figure_id = repo.create_figure_descriptor(name="f", nrows=1, ncols=1, options={})
        axis = repo.create_axis_descriptor(figure_id=figure_id, axis_index=0, chart_type="Time Series", title="",
                                           x_label="", y_label="", options={})
        repo.create_series_descriptor(axis_id=axis, series_index=0, name="s", sql_query="SELECT x, y FROM data",
                                      roles={"x": "x", "y": "y"}, style={})
        drawn = Figure()

        def draw(options):
            repo.set_figure_options(figure_id, options)
            render_figure_from_descriptor(figure=drawn, descriptor=repo.load_figure_descriptor(figure_id), repo=repo)
            return to_hex(drawn.get_facecolor(), True), to_hex(drawn.axes[0].get_facecolor(), True)

        plain = draw({})
        assert draw({"background_color": "#112233", "axes_background_color": "#445566"}) == ("#112233ff", "#445566ff")
        report = Image.open(io.BytesIO(render_figure_bytes(repo, figure_id))).convert("RGB")
        assert report.getpixel((1, 1)) == (0x11, 0x22, 0x33)
        assert draw({"transparent_background": True, "background_color": "#112233"}) == ("#00000000", "#00000000")
        saved = io.BytesIO()
        drawn.savefig(saved, format="png")
        assert Image.open(saved).convert("RGBA").getpixel((1, 1))[3] == 0
        assert draw({}) == plain  # the same Figure again: nothing kept of the earlier draws

        panel = FigurePropertiesWidget(None)
        repo.set_figure_options(figure_id, {"background_color": "#112233", "transparent_background": True})
        panel.set_connected_figure(repo, figure_id, drawn)
        assert panel._background_combo.current_hex() == "#112233" and not panel._background_combo.isEnabled()
        panel._transparent_check.setChecked(False)
        assert panel._background_combo.isEnabled()
        sent: list[dict] = []
        panel.figure_options_requested.connect(sent.append)
        panel._save_figure_options()
        assert sent[-1]["background_color"] == "#112233" and sent[-1]["transparent_background"] is None
        assert sent[-1]["axes_background_color"] is None
    finally:
        repo.close()
