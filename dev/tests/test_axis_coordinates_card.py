"""Axis properties: sections; one coordinate page shown for the X, Y or Z chosen on the arrows of the axes."""
from __future__ import annotations

from app.plugin_api.charts import axis_options
from app.widgets.chart_properties.axis_properties import AxisPropertiesWidget


def _select(widget: AxisPropertiesWidget, axis: str) -> None:
    widget.show_coordinate(axis)


def test_each_coordinate_tab_edits_its_own_coordinate(qapp) -> None:
    widget = AxisPropertiesWidget()
    widget._load_extended_axis_options({"y_scale": "log", axis_options.grid_key("x", "major"): "on"})
    _select(widget, "x")
    assert widget._targets() == ["x"] and widget._grid_combos["major"].currentData() == "on"

    _select(widget, "y")
    assert widget._scale_combo.currentData() == "log"  # the page shows Y
    widget._coordinate_label.setText("speed")
    assert widget._coordinates["y"]["label"] == "speed" and widget._coordinates["x"]["label"] == ""
    payload = widget._extended_axis_options_payload()
    assert payload["y_scale"] == "log" and payload["x_scale"] == "linear"


def test_copy_gives_x_y_and_z_the_shown_ticks_and_grid(qapp) -> None:
    widget = AxisPropertiesWidget()
    _select(widget, "y")
    widget._grid_combos["minor"].setCurrentIndex(widget._grid_combos["minor"].findData("on"))
    widget._minor_tick_length_spin.setValue(2.0)
    widget._coordinate_label.setText("only y")
    widget._copy_ticks_and_grid()
    payload = widget._extended_axis_options_payload()
    assert {payload[axis_options.grid_key(a, "minor")] for a in "xyz"} == {"on"}
    assert {payload[f"{a}_minor_tick_length"] for a in "xyz"} == {2.0}
    assert widget._coordinates["x"]["label"] == ""  # only ticks and grid are copied


def test_share_is_one_box_per_coordinate_in_properties(qapp) -> None:
    widget = AxisPropertiesWidget()
    assert set(widget._share_checks) == {"x", "y", "z"}


def test_minor_ticks_have_their_own_length_and_rotation(qapp) -> None:
    widget = AxisPropertiesWidget()
    _select(widget, "y")
    widget._minor_tick_length_spin.setValue(1.5)
    widget._tick_rotation_spin.setValue(30)
    payload = widget._extended_axis_options_payload()
    assert payload["y_minor_tick_length"] == 1.5 and payload["y_tick_rotation"] == 30.0
    assert payload["x_minor_tick_length"] is None

    from matplotlib.figure import Figure

    from app.plugin_api.charts.render_figure import _apply_tick_sizes

    ax = Figure().add_subplot()
    ax.minorticks_on()
    _apply_tick_sizes(ax, payload)
    assert ax.yaxis.get_minor_ticks()[0].tick1line.get_markersize() == 1.5


def test_the_scale_box_is_the_base_for_log_and_the_linear_zone_for_symlog(qapp) -> None:
    widget = AxisPropertiesWidget()
    widget._scale_combo.setCurrentIndex(widget._scale_combo.findData("symlog"))
    assert widget._scale_parameter.currentWidget() is widget._linthresh_spin
    widget._scale_combo.setCurrentIndex(widget._scale_combo.findData("log"))
    assert widget._scale_parameter.currentWidget() is widget._scale_base_spin


def test_the_renderer_is_found_by_its_own_name_not_the_translated_one(qapp) -> None:
    """An axis saved with options["renderer"] = "Diagramma di Pareto" still finds its renderer."""
    from types import SimpleNamespace

    widget = AxisPropertiesWidget()
    axis = SimpleNamespace(name="Pareto Chart", id=1, options={"renderer": "Diagramma di Pareto"})
    assert widget._axis_renderer(axis, axis.options) == "Pareto Chart"


def test_z_is_there_on_a_3d_axis_only(qapp) -> None:
    widget = AxisPropertiesWidget()
    picker = widget._coordinate_choice
    _select(widget, "z")
    assert picker.count() == 2 and widget._targets() == ["x"]
    widget._projection_combo.setCurrentIndex(widget._projection_combo.findData("3d"))
    _select(widget, "z")
    assert picker.count() == 3 and widget._targets() == ["z"]
    widget._projection_combo.setCurrentIndex(0)
    assert picker.current_index() == 0 and widget._targets() == ["x"]  # not a Z that is not drawn


def test_a_click_on_a_segment_or_the_arrow_keys_choose_an_axis(qapp) -> None:
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest

    from app.widgets.axis_picker import AxisPicker

    for three in (False, True):
        picker = AxisPicker()
        picker.set_three(three)
        picker.resize(300, picker.sizeHint().height())
        picker.show()
        assert [picker.button(index).isVisible() for index in range(3)] == [True, True, three]
        chosen: list[int] = []
        picker.current_changed.connect(chosen.append)
        for index in reversed(range(picker.count())):
            QTest.mouseClick(picker.button(index), Qt.MouseButton.LeftButton)
            assert picker.current_index() == index
        assert chosen == list(reversed(range(picker.count())))
        QTest.keyClick(picker.button(0), Qt.Key.Key_Right)
        assert picker.current_index() == 1
        QTest.keyClick(picker.button(1), Qt.Key.Key_End)
        QTest.keyClick(picker.button(picker.count() - 1), Qt.Key.Key_Right)
        assert picker.current_index() == picker.count() - 1  # the last: as every segmented control, it stops there
        picker.close()


def test_the_sections_are_of_one_level_and_name_the_axis_they_follow(qapp) -> None:
    from app.widgets.inspector import InspectorSection

    widget = AxisPropertiesWidget()
    sections = widget.findChildren(InspectorSection)
    assert all(section.title() and section._foldable for section in sections)
    assert not any(section.findChildren(InspectorSection) for section in sections)
    _select(widget, "y")
    assert widget._scales_section.title().endswith("- Y") and widget._ticks_section.title().endswith("- Y")


def test_a_ticked_border_is_a_drawn_one(qapp) -> None:
    widget = AxisPropertiesWidget()
    assert all(check.isChecked() for check in widget._spine_checks().values()) and widget._show_axis_check.isChecked()
    widget._load_extended_axis_options({"hide_spine_top": True})
    checks = widget._spine_checks()
    assert not checks["top"].isChecked() and checks["left"].isChecked()
    checks["right"].setChecked(False)
    payload = widget._extended_axis_options_payload()
    assert [payload[f"hide_spine_{name}"] for name in ("top", "right", "bottom", "left")] == [True, True, False, False]
    widget._show_axis_check.setChecked(False)
    assert not checks["left"].isEnabled()
