"""Copy series in the Series panel, Paste series in a chart's menu, and the list's pictures of the series."""
from __future__ import annotations

import pandas as pd
import pytest
from PySide6.QtCore import QPoint

from app.data.sqlite_repo import SqliteRepo
from app.utils import series_clipboard
from app.utils.series_clipboard import CopiedSeries
from app.widgets.chart_panel import ChartPanel
from app.widgets.chart_properties.series_properties import SeriesPropertiesWidget, _drawn_swatch

SQL = 'SELECT x, y FROM data'


@pytest.fixture(autouse=True)
def _nothing_copied():
    series_clipboard.clear()
    yield
    series_clipboard.clear()


def _chart(repo: SqliteRepo, chart_type: str, styles: list[dict], roles=("x", "y")) -> tuple[int, int]:
    figure = repo.create_figure_descriptor(name=chart_type, nrows=1, ncols=1, options={})
    axis = repo.create_axis_descriptor(figure_id=figure, axis_index=0, chart_type=chart_type, title=chart_type,
                                       x_label="", y_label="", options={})
    for index, style in enumerate(styles):
        repo.create_series_descriptor(axis_id=axis, series_index=index, name=f"s{index}", sql_query=SQL,
                                      roles={role: "x" if role.lower() == "x" else "y" for role in roles}, style=style)
    return figure, axis


@pytest.fixture
def repo(tmp_path):
    found = SqliteRepo(db_path=tmp_path / "c.dhub")
    found.import_dataframe(pd.DataFrame({"x": [1.0, 2.0, 3.0], "y": [4.0, 5.0, 6.0]}), table_name="data")
    yield found
    found.close()


def _open(repo: SqliteRepo, figure: int, axis: int) -> tuple[ChartPanel, SeriesPropertiesWidget]:
    panel = ChartPanel(repo, figure)
    panel.resize(600, 400)
    panel.ensure_rendered()
    page = SeriesPropertiesWidget()
    page.set_connected_figure(repo, figure, panel._figure)
    page.set_current_axis_id(axis)
    return panel, page


def _menu(panel: ChartPanel):
    return panel.context_menu_for(QPoint(panel.canvas.width() // 2, panel.canvas.height() // 2))


def _paste(panel: ChartPanel):
    return next((action for action in _menu(panel).actions() if action.text().startswith("Paste series")), None)


def test_a_copied_series_is_pasted_with_its_style_on_another_chart(qapp, repo) -> None:
    figure, axis = _chart(repo, "Time Series", [{"color": "#ff0000", "linestyle": "--"}])
    other, target = _chart(repo, "Scatter Plot", [{}])
    source, page = _open(repo, figure, axis)
    panel, _page = _open(repo, other, target)
    assert _paste(panel) is None
    page._btn_copy.click()
    action = _paste(panel)
    assert action.text() == "Paste series s0" and action.isEnabled()
    action.trigger()
    pasted = repo.load_figure_descriptor(other).axes[0].series
    assert [series.name for series in pasted] == ["s0", "s0 (copy)"]  # a name of its own on the axis
    assert pasted[1].options == {"color": "#ff0000", "linestyle": "--"}
    _paste(panel).trigger()
    assert repo.load_figure_descriptor(other).axes[0].series[2].name == "s0 (copy 2)"
    assert repo.undo_last() is not None
    assert len(repo.load_figure_descriptor(other).axes[0].series) == 2


def test_paste_is_off_without_the_data_or_a_column_the_chart_needs(qapp, repo) -> None:
    figure, axis = _chart(repo, "Scatter Plot", [{}])
    panel, _page = _open(repo, figure, axis)
    for sql, roles, why in (("SELECT x, y FROM gone", {"x": "x", "y": "y"}, "not in this project"),
                            (SQL + " WHERE x > 99", {"x": "x", "y": "y"}, "not in this project"),
                            (SQL, {"value": "y"}, "x, y")):
        series_clipboard.copy_series(CopiedSeries("s", sql, roles, {}))
        action = _paste(panel)
        assert not action.isEnabled() and why in action.toolTip()
        panel.paste_series(axis)
    assert len(repo.load_figure_descriptor(figure).axes[0].series) == 1


def test_a_long_name_is_cut_at_24_characters() -> None:
    assert CopiedSeries("a" * 24, "").short_name == "a" * 24
    assert CopiedSeries("a" * 25, "").short_name == "a" * 24 + "…"


@pytest.mark.parametrize(("chart", "roles", "line", "marker", "filled"), [
    ("Scatter Plot", ("x", "y"), "none", True, False),
    ("Time Series", ("x", "y"), "-.", False, False),
    ("Bar Chart", ("X", "Y"), "-", False, True),
])
def test_the_list_shows_a_series_as_the_chart_draws_it(qapp, repo, chart, roles, line, marker, filled) -> None:
    figure, axis = _chart(repo, chart, [{}, {"color": "#ff0000", "label": "Red"}
                                       | ({"linestyle": line} if chart == "Time Series" else {})], roles)
    if chart == "Bar Chart":
        for series in repo.load_figure_descriptor(figure).axes[0].series:
            repo.update_series_sql_query(series.id, 'SELECT x AS "X", y AS "Y" FROM data')
    _panel, page = _open(repo, figure, axis)
    swatch = _drawn_swatch(page._drawn_handles()["Red"])
    assert (swatch.color, swatch.linestyle, swatch.marker, swatch.filled) == ("#ff0000", line, marker, filled)


def test_moving_a_series_keeps_its_picture(qapp, repo) -> None:
    figure, axis = _chart(repo, "Time Series", [{}, {"color": "#ff0000"}])
    _panel, page = _open(repo, figure, axis)
    before = page._series_combo.itemIcon(0).cacheKey()
    page._move_current_series_down()
    assert page._series_combo.itemText(1) == "s0" and page._series_combo.itemIcon(1).cacheKey() == before


def test_view_is_in_the_charts_menu_and_is_kept_with_the_figure(qapp, repo) -> None:
    figure, _axis = _chart(repo, "Time Series", [{}])
    panel = ChartPanel(repo, figure)
    panel.resize(600, 400)
    panel.ensure_rendered()

    def modes():
        return next(a for a in _menu(panel).actions() if a.text() == "View").menu().actions()

    for index in (2, 1, 0):
        modes()[index].trigger()
        assert [action.isChecked() for action in modes()] == [i == index for i in range(3)]
        assert ChartPanel(repo, figure).resize_mode == panel.resize_mode
