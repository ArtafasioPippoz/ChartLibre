"""Panel letters and stacked/side-by-side presets."""
from __future__ import annotations

from matplotlib.figure import Figure

from app.plugin_api.charts import layout_presets, panel_labels


def test_panel_label_styles_and_beyond_z() -> None:
    assert [panel_labels.label_text("a", i) for i in range(3)] == ["a", "b", "c"]
    assert panel_labels.label_text("(A)", 2) == "(C)"
    assert panel_labels.label_text("a)", 1) == "b)"
    assert panel_labels.label_text("A.", 25) == "Z."
    assert panel_labels.label_text("a", 26) == "aa"
    assert panel_labels.label_text("", 0) == ""


def test_letters_are_written_on_each_axes_in_the_order_given() -> None:
    figure = Figure()
    axes = [figure.add_subplot(1, 3, n + 1) for n in range(3)]
    panel_labels.apply_panel_labels(axes, {"panel_labels": "(a)"})
    assert [ax.texts[0].get_text() for ax in axes] == ["(a)", "(b)", "(c)"]
    other = Figure().add_subplot()
    panel_labels.apply_panel_labels([other], {"panel_labels": "", })
    assert not other.texts


def test_stacked_and_side_by_side_share_the_first_axes_scale() -> None:
    stacked = layout_presets.plan_layout(layout_presets.STACKED_SHARED_X, [7, 8, 9])
    assert (stacked.nrows, stacked.ncols) == (3, 1)
    assert [p.options["sharex"] for p in stacked.axes] == [None, True, True]
    side = layout_presets.plan_layout(layout_presets.SIDE_BY_SIDE_SHARED_Y, [7, 8])
    assert (side.nrows, side.ncols) == (1, 2)
    assert side.axes[1].options["sharey"] is True
