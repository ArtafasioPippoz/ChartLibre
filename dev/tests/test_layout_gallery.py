"""dev/plans/axis_layout_map_plan.txt, step F: the presets and the saved templates as thumbnails, drawn from what
they would make of the figure, and two new presets."""
from __future__ import annotations

from pathlib import Path

import pytest
from matplotlib.figure import Figure
from PySide6.QtWidgets import QInputDialog

from app.data import figure_templates
from app.data.sqlite_repo import SqliteRepo
from app.plugin_api.charts import layout_presets as lp
from app.plugin_api.charts.layout_edit import FigureLayout, read_grid, same_shape, sharing_groups
from app.plugin_api.charts.render_figure import render_figure_from_descriptor
from app.widgets.chart_properties.figure_properties import FigurePropertiesWidget


def _plain(count: int) -> FigureLayout:
    return FigureLayout(1, count, tuple((n + 1, n, {}) for n in range(count)))


def _cells(figure: FigureLayout) -> dict[int, tuple[int, int, int, int]]:
    return {b.axis_id: (b.row, b.col, b.row_span, b.col_span) for b in read_grid(figure).blocks}


# The two new presets ----------------------------------------------------------------------------------------------
def test_main_on_the_left_stacks_the_others_beside_it() -> None:
    figure = _plain(4).after(lp.plan_layout(lp.MAIN_ON_THE_LEFT, [1, 2, 3, 4]))
    assert read_grid(figure).valid
    assert _cells(figure) == {1: (0, 0, 3, 2), 2: (0, 2, 1, 1), 3: (1, 2, 1, 1), 4: (2, 2, 1, 1)}


@pytest.mark.parametrize("count", [2, 3, 4, 5, 8])
def test_main_with_marginals_fits_and_shares_with_its_marginals(count: int) -> None:
    ids = list(range(1, count + 1))
    figure = _plain(count).after(lp.plan_layout(lp.MAIN_WITH_MARGINALS, ids))
    cells = _cells(figure)
    assert read_grid(figure).valid and set(cells) == set(ids)
    assert cells[1][:2] == (0, 0) and cells[1][3] == 2 and cells[2][:2] == (0, 2)  # the second to the right
    assert sharing_groups(figure.options(), "sharey") == [{1, 2}]
    assert sharing_groups(figure.options(), "sharex") == ([{1, 3}] if count > 2 else [])
    if count > 2:
        assert cells[3] == (2, 0, 1, 2)  # the third underneath


@pytest.mark.parametrize("preset", [lp.MAIN_ON_THE_LEFT, lp.MAIN_WITH_MARGINALS])
def test_picking_a_new_preset_again_moves_no_axis(preset: str) -> None:
    figure = _plain(5).after(lp.plan_layout(preset, [1, 2, 3, 4, 5]))
    order = [axis_id for axis_id, _index, _options in figure.axes]
    assert order == [1, 2, 3, 4, 5] and figure.after(lp.plan_layout(preset, order)) == figure


def test_the_marginals_are_drawn_on_the_main_axis_scales(tmp_path) -> None:
    repo = SqliteRepo(db_path=tmp_path / "m.dhub")
    try:
        figure_id = repo.create_figure_descriptor(name="m")
        ids = [repo.create_axis_descriptor(figure_id=figure_id, axis_index=n, chart_type="Scatter Plot", title="",
                                           x_label="", y_label="", options={}) for n in range(3)]
        plan = lp.plan_layout(lp.MAIN_WITH_MARGINALS, ids)
        repo.apply_axis_layout(figure_id=figure_id, nrows=plan.nrows, ncols=plan.ncols,
                               placements=[(p.axis_id, p.axis_index, p.options) for p in plan.axes])
        figure = Figure()
        descriptor = repo.load_figure_descriptor(figure_id)
        assert descriptor is not None
        render_figure_from_descriptor(figure=figure, descriptor=descriptor, repo=repo)
        main, right, bottom = (next(a for a in figure.axes if a._chartlibre_axis_id == i)  # pyright: ignore[reportAttributeAccessIssue]
                            for i in ids)
        assert main.get_shared_x_axes().joined(main, bottom) and main.get_shared_y_axes().joined(main, right)
        assert not main.get_shared_x_axes().joined(main, right)
    finally:
        repo.close()


# The thumbnails ---------------------------------------------------------------------------------------------------
@pytest.fixture
def connected(qapp, tmp_path):
    repo = SqliteRepo(db_path=tmp_path / "g.dhub")
    figure_id = repo.create_figure_descriptor(name="g")
    repo.set_figure_grid(figure_id, nrows=1, ncols=3)
    for n in range(3):
        repo.create_axis_descriptor(figure_id=figure_id, axis_index=n, chart_type="Scatter Plot", title="",
                                    x_label="", y_label="", options={})
    panel = FigurePropertiesWidget(None)
    panel.set_connected_figure(repo, figure_id, Figure())
    yield repo, figure_id, panel
    panel.close()
    repo.close()


def test_every_preset_has_a_thumbnail_of_what_it_would_make_and_a_click_asks_for_it(connected) -> None:
    repo, figure_id, panel = connected
    gallery = panel._preset_gallery
    base = FigureLayout.of(repo.load_figure_descriptor(figure_id))
    ids = [axis_id for axis_id, _index, _options in base.axes]
    assert [key for _label, key in panel.LAYOUT_PRESETS] and set(lp.PRESETS) == {k for _l, k in panel.LAYOUT_PRESETS}
    asked: list[str] = []
    panel.layout_preset_requested.connect(asked.append)
    for label, preset in panel.LAYOUT_PRESETS:
        thumbnail = gallery.thumbnail(preset)
        assert thumbnail.isEnabled() and label in thumbnail.toolTip() and thumbnail.accessibleName()
        shown = thumbnail.layout_shown()
        assert shown == base.after(lp.plan_layout(preset, ids))
        thumbnail.grab()
        thumbnail.click()
    assert asked == [preset for _label, preset in panel.LAYOUT_PRESETS]


def test_the_thumbnail_of_the_layout_the_figure_has_is_marked(connected) -> None:
    repo, figure_id, panel = connected
    gallery = panel._preset_gallery
    assert not gallery.thumbnail(lp.MAIN_ON_THE_LEFT).is_current()
    ids = [axis_id for axis_id, _index, _title in repo.list_axes_for_figure(figure_id)]
    plan = lp.plan_layout(lp.MAIN_ON_THE_LEFT, ids)
    repo.apply_axis_layout(figure_id=figure_id, nrows=plan.nrows, ncols=plan.ncols,
                           placements=[(p.axis_id, p.axis_index, p.options) for p in plan.axes])
    panel.refresh_layout_map()
    marked = [key for _label, key in panel.LAYOUT_PRESETS if gallery.thumbnail(key).is_current()]
    assert marked == [lp.MAIN_ON_THE_LEFT]
    # It is the shape that is marked: two axes swapped on the map, the figure is still laid out that way.
    repo.swap_axis_indexes(figure_id=figure_id, first_axis_id=ids[1], second_axis_id=ids[2])
    panel.refresh_layout_map()
    assert gallery.thumbnail(lp.MAIN_ON_THE_LEFT).is_current()
    stored = FigureLayout.of(repo.load_figure_descriptor(figure_id))
    assert same_shape(stored, gallery.thumbnail(lp.MAIN_ON_THE_LEFT).layout_shown())
    assert not same_shape(stored, gallery.thumbnail(lp.GRID).layout_shown())


def test_with_one_axis_the_presets_are_shown_but_off(qapp, tmp_path) -> None:
    repo = SqliteRepo(db_path=tmp_path / "one.dhub")
    try:
        figure_id = repo.create_figure_descriptor(name="one")
        repo.create_axis_descriptor(figure_id=figure_id, axis_index=0, chart_type="Scatter Plot", title="",
                                    x_label="", y_label="", options={})
        panel = FigurePropertiesWidget(None)
        panel.set_connected_figure(repo, figure_id, Figure())
        thumbnail = panel._preset_gallery.thumbnail(lp.GRID)
        shown = thumbnail.layout_shown()
        assert not thumbnail.isEnabled() and shown is not None and len(shown.axes) == 4  # a sample to look at
        panel.close()
    finally:
        repo.close()


def test_the_saved_templates_are_listed_with_their_drawing_and_one_can_be_saved(connected, monkeypatch) -> None:
    _repo, _figure_id, panel = connected
    templates = panel._template_list
    shipped = figure_templates.available()
    assert len(shipped) >= 4 and [button.text() for button in templates.buttons()] == [name for name, _p in shipped]
    chosen: list[str] = []
    saved: list[str] = []
    panel.template_requested.connect(chosen.append)
    panel.template_save_requested.connect(saved.append)
    button = templates.buttons()[0]
    shown = button.layout_shown()
    template = figure_templates.load(shipped[0][1])
    assert shown is not None and len(shown.axes) == len(template["axes"]) and read_grid(shown).nrows == template["nrows"]
    button.grab()
    button.click()
    assert chosen == [str(shipped[0][1])] and Path(chosen[0]).is_file()
    monkeypatch.setattr(QInputDialog, "getText", staticmethod(lambda *_a, **_k: ("  Mine  ", True)))
    templates.save_button.click()
    assert saved == ["Mine"]


def test_a_template_s_drawing_follows_its_spans_twins_and_sharing() -> None:
    template = {"version": 1, "nrows": 2, "ncols": 2, "axes": [
        {"position": 0, "options": {"col_span": 2}}, {"position": 2, "options": {"sharex": 0}},
        {"position": 3, "options": {}}, {"position": 4, "options": {"twin_of": 3}}]}
    figure = figure_templates.layout_of(template)
    grid = read_grid(figure)
    assert grid.valid and len(grid.blocks) == 3 and len(grid.twins) == 1
    assert len(sharing_groups(figure.options(), "sharex")) == 1
