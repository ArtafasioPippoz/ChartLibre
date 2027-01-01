"""The bar over the chart: the chart's name, its place among the others, and the arrows that have somewhere to go."""
from __future__ import annotations

from app.widgets import chart_jump_bar


def test_the_bar_names_the_chart_and_enables_the_arrows(qapp):
    bar = chart_jump_bar.ChartJumpBar()
    seen: list[str] = []
    bar.previous_requested.connect(lambda: seen.append("previous"))
    bar.set_charts(["One", "Two", "Three"], 2)
    assert bar._title.text().strip() == "Three"
    assert not bar._place.isHidden() and bar._place.text() == "3 / 3"
    assert bar._previous.isEnabled() and not bar._next.isEnabled()
    bar._previous.click()
    assert seen == ["previous"]
    bar.set_charts([], -1)
    assert bar._title.isHidden() and bar._place.text() == "" and not bar._previous.isEnabled()


def test_fast_sits_in_the_shown_charts_zoom_and_outlives_it(qapp):
    from PySide6.QtWidgets import QWidget

    from app.widgets.chart_panel.zoom_controls import ZoomControls

    bar, home = chart_jump_bar.ChartJumpBar(), QWidget()
    one, two = (ZoomControls(home, home, lambda *_: None, lambda *_: None, (10, 400), 100) for _ in range(2))
    for controls in (one, two):
        controls.set_mode("FIXED")
        bar.set_zoom(controls)
        assert bar.fast_check.parent() is controls and not bar.fast_check.isHidden()
    bar.set_zoom(None)
    assert bar.fast_check.parent() is bar and bar.fast_check.isHidden()
