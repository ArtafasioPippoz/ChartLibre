"""Series properties: the Marker size field reads and writes the series' markersize."""
from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest

from app.widgets.chart_properties.series_properties import SeriesPropertiesWidget


@pytest.fixture
def widget(qapp: Any) -> SeriesPropertiesWidget:
    return SeriesPropertiesWidget()


def _payload(widget: SeriesPropertiesWidget) -> dict[str, Any]:
    seen: list[dict[str, Any]] = []
    widget.series_options_requested.connect(seen.append)
    widget._emit_series_options_requested()
    return seen[-1]


def test_the_field_shows_the_series_markersize(widget: SeriesPropertiesWidget) -> None:
    widget._load_series_descriptor(SimpleNamespace(id=1, options={"markersize": 6.5}, sql_query=""))
    assert widget._marker_editor.size_spin.value() == 6.5
    assert _payload(widget)["markersize"] == 6.5


def test_a_series_without_one_shows_default_and_stores_nothing(widget: SeriesPropertiesWidget) -> None:
    widget._load_series_descriptor(SimpleNamespace(id=1, options={}, sql_query=""))
    assert widget._marker_editor.size_spin.value() == 0.0
    assert widget._marker_editor.size_spin.text() == "Default"
    assert _payload(widget)["markersize"] is None  # None removes the key from the style


def test_changing_it_applies_the_series_style(widget: SeriesPropertiesWidget) -> None:
    widget._load_series_descriptor(SimpleNamespace(id=1, options={}, sql_query=""))
    assert widget._draw_as.currentData() == "nothing"  # no line, no marker of its own
    _draw_as(widget, "markers")
    widget._marker_editor.size_spin.setValue(9.0)
    assert _payload(widget)["markersize"] == 9.0


def test_marker_every_is_read_and_written(widget: SeriesPropertiesWidget) -> None:
    widget._load_series_descriptor(SimpleNamespace(id=1, options={"markevery": 5}, sql_query=""))
    assert widget._marker_editor.every_spin.value() == 5 and _payload(widget)["markevery"] == 5
    widget._marker_editor.every_spin.setValue(1)
    assert _payload(widget)["markevery"] is None


def test_sort_by_x_is_the_querys_order_by() -> None:
    from app.widgets.chart_properties.series_properties import is_sorted, with_sort, without_sort

    sql = 'SELECT a AS x, b AS y FROM t WHERE a IN (SELECT a FROM u ORDER BY a)'
    assert not is_sorted(sql)
    sorted_sql = with_sort(sql, "x")
    assert sorted_sql.endswith('ORDER BY "x"') and is_sorted(sorted_sql)
    assert without_sort(sorted_sql) == sql


def test_the_sort_box_edits_the_query_and_the_marker_colour(widget: SeriesPropertiesWidget) -> None:
    widget._load_series_descriptor(SimpleNamespace(id=1, options={"markercolor": "#ff0000"},
                                                   sql_query="SELECT a AS x FROM t", roles={"x": "x"}))
    assert widget._marker_editor.colour_combo.currentIndex() > 0
    assert _payload(widget)["markercolor"].lower() == "#ff0000"
    widget._sort_x_check.setChecked(True)
    assert widget._sql_query_edit.toPlainText().endswith('ORDER BY "x"')
    widget._marker_editor.colour_combo.setCurrentIndex(0)  # Same as the series
    assert _payload(widget)["markercolor"] is None


def test_default_groups_and_line_width(widget: SeriesPropertiesWidget) -> None:
    widget._load_series_descriptor(SimpleNamespace(id=1, options={"linestyle": "default", "marker": "default"},
                                                   sql_query=""))
    widget._set_editing_enabled(True) if hasattr(widget, "_set_editing_enabled") else None
    assert widget._draw_as.currentData() == "default"
    payload = _payload(widget)
    assert payload["linestyle"] == "default" and payload["marker"] == "default" and payload["linewidth"] is None
    widget._line_editor.width_spin.setValue(2.5)  # a width of its own, the line still the style's
    assert _payload(widget)["linewidth"] == 2.5


def test_unticking_default_stores_a_style_of_its_own(widget: SeriesPropertiesWidget) -> None:
    widget._load_series_descriptor(SimpleNamespace(id=1, options={"linestyle": "default", "marker": "default"},
                                                   sql_query=""))
    _draw_as(widget, "both")
    payload = _payload(widget)
    assert payload["linestyle"] not in ("default", "") and payload["marker"] not in ("default", "")


def test_a_fill_of_its_own_stores_a_colour(widget: SeriesPropertiesWidget) -> None:
    widget._load_series_descriptor(SimpleNamespace(id=1, options={"marker": "o"}, sql_query=""))
    assert _payload(widget)["markercolor"] is None  # Same as the series
    widget._marker_editor.colour_combo.setCurrentIndex(2)
    assert _payload(widget)["markercolor"]


def test_draw_as_shows_the_blocks_drawn(widget: SeriesPropertiesWidget) -> None:
    """Issue #43: Draw as shows the Line and Marker blocks of what is drawn; the style's line, with markers of
    the series' own, is Line and markers, the line kept as the style's while it is not touched."""
    widget._load_series_descriptor(SimpleNamespace(id=1, options={"linestyle": "default", "marker": "o"}, sql_query=""))
    widget.show()
    assert widget._draw_as.currentData() == "both" and _payload(widget)["linestyle"] == "default"
    assert not widget._group_card("line").isHidden() and not widget._group_card("marker").isHidden()
    _draw_as(widget, "markers")
    assert widget._group_card("line").isHidden() and _payload(widget)["linestyle"] == "none"
    _draw_as(widget, "nothing")
    assert widget._group_card("marker").isHidden() and _payload(widget)["marker"] == "none"  # nothing, wherever
    _draw_as(widget, "default")
    assert not widget._group_card("line").isHidden() and widget._line_editor.chooser.isHidden()
    assert (_payload(widget)["linestyle"], _payload(widget)["marker"]) == ("default", "default")
    widget.hide()


def test_an_unset_style_an_interaction_plot_draws_reads_as_default(widget: SeriesPropertiesWidget,
                                                                     monkeypatch) -> None:
    """An Interaction Plot draws the style's line and markers when the series leaves them unset (absent, ""):
    Draw as reads Default, an edit elsewhere leaves them unset, Nothing writes "none" - "" drew them still."""
    monkeypatch.setattr(type(widget), "_chart_type_of", lambda self, series_id: "Interaction Plot")
    widget._load_series_descriptor(SimpleNamespace(id=1, options={"marker": ""}, sql_query=""))
    widget.show()
    assert widget._draw_as.currentData() == "default"
    payload = _payload(widget)
    assert payload.get("linestyle") is None and payload["marker"] == ""  # left as they were
    _draw_as(widget, "line")
    assert (_payload(widget)["linestyle"], _payload(widget)["marker"]) == ("-", "none")  # the box's line
    _draw_as(widget, "nothing")
    assert (_payload(widget)["linestyle"], _payload(widget)["marker"]) == ("none", "none")
    widget.hide()


def _draw_as(widget: SeriesPropertiesWidget, key: str) -> None:
    widget._draw_as.setCurrentIndex(widget._draw_as.findData(key))
