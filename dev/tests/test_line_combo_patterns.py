"""The line style combo's named dash patterns: listed, drawn, and found again however they are written."""


def test_named_patterns_are_listed_and_found_however_written(qapp) -> None:
    from app.plugin_api.charts.dashes import to_matplotlib
    from app.widgets.drop_down_controls.line_combo import LineStyleCombo

    combo = LineStyleCombo()
    count = combo.count()
    assert combo.set_current_linestyle("(5, (10, 3))") and combo.currentText() == "Long dash with offset"
    assert to_matplotlib(combo.current_linestyle()) == (5.0, (10.0, 3.0))
    assert combo.set_current_linestyle("(0,(1,10))") and combo.currentText() == "Loosely dotted"
    assert combo.count() == count  # no entry of its own
    combo.deleteLater()
