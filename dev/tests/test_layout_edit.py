"""dev/plans/axis_layout_map_plan.txt, step C: the operations of the layout map, with no Qt - move, swap, span,
rows and columns, sharing - and the one reading of "where is each axis" the renderer and the map share."""
from __future__ import annotations

import random

import pytest
from matplotlib.figure import Figure

from app.data.sqlite_repo import SqliteRepo
from app.plugin_api.charts import layout_edit as le
from app.plugin_api.charts import layout_presets as lp
from app.plugin_api.charts.render_figure import render_figure_from_descriptor


def _layout(nrows: int, ncols: int, *axes: tuple[int, dict] | int) -> le.FigureLayout:
    """Axes 1, 2, ... at the cells given: an index, or (index, options)."""
    found = []
    for axis_id, axis in enumerate(axes, start=1):
        index, options = (axis, {}) if isinstance(axis, int) else axis
        found.append((axis_id, index, options))
    return le.FigureLayout(nrows, ncols, tuple(sorted(found, key=lambda item: item[1])))


def _cells(figure: le.FigureLayout) -> dict[int, tuple[int, int, int, int]]:
    """{axis id: (row, column, rows, columns)} as drawn."""
    return {b.axis_id: (b.row, b.col, b.row_span, b.col_span) for b in le.read_grid(figure).blocks}


def _size(figure: le.FigureLayout) -> tuple[int, int]:
    grid = le.read_grid(figure)
    return grid.nrows, grid.ncols


# Reading --------------------------------------------------------------------------------------------------------
def test_a_layout_that_does_not_fit_is_read_as_the_compact_grid_the_renderer_draws() -> None:
    overlapping = _layout(2, 2, (0, {"col_span": 2}), 1, 2)  # axis 2 sits inside axis 1
    assert not le.read_grid(overlapping).valid
    assert _cells(overlapping) == {1: (0, 0, 1, 1), 2: (0, 1, 1, 1), 3: (1, 0, 1, 1)}
    assert _size(_layout(1, 1, 0, 1, 2)) == (2, 2)  # too small a grid


def test_a_twin_has_no_cell_of_its_own() -> None:
    figure = _layout(1, 2, 0, 1, (2, {"twin_of": 1}))
    assert set(_cells(figure)) == {1, 2}
    assert le.read_grid(figure).twins == {3: 1}


# Move and span --------------------------------------------------------------------------------------------------
def test_a_block_dropped_on_another_swaps_places_and_sizes() -> None:
    figure = _layout(2, 2, (0, {"col_span": 2}), 2, 3)
    after = figure.after(le.move(figure, 1, 1, 1))  # onto axis 3
    assert _cells(after) == {1: (1, 1, 1, 1), 2: (1, 0, 1, 1), 3: (0, 0, 1, 2)}


def test_a_block_dropped_on_an_empty_cell_moves_there_inside_the_grid() -> None:
    figure = _layout(2, 3, 0, 1)
    assert _cells(figure.after(le.move(figure, 1, 1, 2)))[1] == (1, 2, 1, 1)
    wide = _layout(2, 3, (0, {"col_span": 2}), 4)
    after = wide.after(le.move(wide, 1, 1, 2))  # two columns cannot start in the last one
    assert _cells(after) == {1: (1, 1, 1, 2), 2: (0, 0, 1, 1)}  # axis 2 was in the way: the first free cell


def test_a_span_sends_the_axes_in_its_way_to_the_first_free_cells() -> None:
    figure = _layout(2, 3, 0, 1, 3)
    after = figure.after(le.resize(figure, 1, 0, 1))
    assert _cells(after) == {1: (0, 0, 1, 2), 2: (0, 2, 1, 1), 3: (1, 0, 1, 1)}
    assert _size(after) == (2, 3)


def test_a_span_adds_a_row_when_no_cell_is_free_and_shrinks_back_to_one() -> None:
    figure = _layout(2, 2, 0, 1, 2, 3)
    after = figure.after(le.resize(figure, 1, 1, 1))
    assert _size(after) == (4, 2)  # three axes sent below, two to a row
    assert _cells(after) == {1: (0, 0, 2, 2), 2: (2, 0, 1, 1), 3: (2, 1, 1, 1), 4: (3, 0, 1, 1)}
    back = after.after(le.resize(after, 1, -3, -3))  # dragged above and left of itself
    assert _cells(back)[1] == (0, 0, 1, 1)


# Rows and columns -----------------------------------------------------------------------------------------------
def test_a_row_or_a_column_is_added_at_the_end_up_to_the_limit() -> None:
    figure = _layout(1, 2, 0, 1)
    after = figure.after(le.add_column(figure))
    after = after.after(le.add_row(after))
    assert _size(after) == (2, 3) and _cells(after) == {1: (0, 0, 1, 1), 2: (0, 1, 1, 1)}
    full = _layout(le.MAX_GRID, 1, 0)
    with pytest.raises(ValueError):
        le.add_row(full)


def test_a_removed_row_sends_its_axes_to_free_cells_and_cuts_the_spans_that_reached_it() -> None:
    figure = _layout(3, 2, (0, {"row_span": 3}), 1, 5)
    after = figure.after(le.remove_row(figure))
    assert _cells(after) == {1: (0, 0, 2, 1), 2: (0, 1, 1, 1), 3: (1, 1, 1, 1)}


def test_a_span_gives_up_its_cells_when_a_removed_column_leaves_no_other() -> None:
    figure = _layout(2, 2, (0, {"row_span": 2}), 1)
    after = figure.after(le.remove_column(figure))
    assert _size(after) == (2, 1) and _cells(after) == {1: (0, 0, 1, 1), 2: (1, 0, 1, 1)}


def test_a_row_cannot_go_when_the_cells_would_be_fewer_than_the_axes() -> None:
    with pytest.raises(ValueError):
        le.remove_row(_layout(2, 2, 0, 1, 2))
    with pytest.raises(ValueError):
        le.remove_column(_layout(2, 1, 0))


# Sharing and twins ----------------------------------------------------------------------------------------------
def test_a_move_keeps_the_axes_that_shared_sharing() -> None:
    figure = _layout(1, 3, 0, (1, {"sharex": True}), 2)  # axis 1 and 2 on one x
    after = figure.after(le.move(figure, 3, 0, 0))  # axis 3, which shares nothing, goes first
    options = {axis_id: values for axis_id, _index, values in after.axes}
    assert le.sharing_groups([(a, options[a]) for a, _i, _o in after.axes], "sharex") == [{1, 2}]


def test_share_writes_the_option_and_moves_nothing() -> None:
    figure = _layout(1, 3, 0, 1, 2)
    after = figure.after(le.share(figure, 3, "sharey", True))
    assert _cells(after) == _cells(figure)
    assert {a for a, _i, options in after.axes if options.get("sharey")} == {1, 3}


def test_a_change_that_moves_no_axis_leaves_the_share_options_as_they_are() -> None:
    figure = _layout(1, 2, (0, {"sharex": True}), 1)  # ticked on the first axis, nobody else yet
    assert figure.after(le.add_row(figure)).axes[0][2] == {"sharex": True}


def test_a_twin_goes_with_its_target_and_cannot_be_moved_by_itself() -> None:
    figure = _layout(1, 2, 0, 1, (2, {"twin_of": 1}))
    after = figure.after(le.move(figure, 1, 0, 1))
    assert le.read_grid(after).twins == {3: 1}
    indexes = [index for _a, index, _o in after.axes]
    assert len(set(indexes)) == len(indexes)
    with pytest.raises(ValueError):
        le.move(figure, 3, 0, 0)


# Any sequence ---------------------------------------------------------------------------------------------------
def test_no_sequence_of_operations_overlaps_two_axes_or_loses_one() -> None:
    chance = random.Random(7)
    figure = _layout(2, 3, 0, 1, 2, 3, (4, {"sharex": True}), (5, {"twin_of": 2}))
    for _step in range(600):
        grid = le.read_grid(figure)
        block = chance.choice(grid.blocks)
        cell = (chance.randrange(grid.nrows), chance.randrange(grid.ncols))
        operation = chance.choice(("move", "resize", "add_row", "add_column", "remove_row", "remove_column"))
        try:
            plan = (getattr(le, operation)(figure, block.axis_id, *cell) if operation in ("move", "resize")
                    else getattr(le, operation)(figure))
        except ValueError:
            continue
        figure = figure.after(plan)
        grid = le.read_grid(figure)
        assert grid.valid, (operation, figure)
        assert len(grid.blocks) == 5 and grid.twins == {6: 2}
        assert grid.nrows <= le.MAX_GRID and grid.ncols <= le.MAX_GRID


# The same figure, drawn -----------------------------------------------------------------------------------------
def test_the_figure_is_drawn_where_the_operations_say(tmp_path) -> None:
    repo = SqliteRepo(db_path=tmp_path / "edit.dhub")
    try:
        figure_id = repo.create_figure_descriptor(name="edit")
        ids = [repo.create_axis_descriptor(figure_id=figure_id, axis_index=n, chart_type="Scatter Plot",
                                           title=str(n), x_label="", y_label="", options={}) for n in range(3)]
        repo.apply_axis_layout(figure_id=figure_id, nrows=2, ncols=2,
                               placements=[(a, n, {}) for n, a in enumerate(ids)])
        for operation in (lambda f: le.resize(f, ids[0], 1, 1), lambda f: le.move(f, ids[2], 0, 0),
                          le.add_column, lambda f: le.share(f, ids[1], "sharex", True), le.remove_column):
            descriptor = repo.load_figure_descriptor(figure_id)
            assert descriptor is not None
            plan = operation(le.FigureLayout.of(descriptor))
            repo.apply_axis_layout(figure_id=figure_id, nrows=plan.nrows, ncols=plan.ncols,
                                   placements=[(p.axis_id, p.axis_index, p.options) for p in plan.axes])
            descriptor = repo.load_figure_descriptor(figure_id)
            assert descriptor is not None
            figure = Figure()
            render_figure_from_descriptor(figure=figure, descriptor=descriptor, repo=repo)
            drawn = {}
            for ax in figure.axes:
                spec = ax.get_subplotspec()
                assert spec is not None
                drawn[ax._chartlibre_axis_id] = (spec.rowspan.start, spec.colspan.start,  # pyright: ignore[reportAttributeAccessIssue]
                                                 len(spec.rowspan), len(spec.colspan))
            assert drawn == _cells(le.FigureLayout.of(descriptor))
    finally:
        repo.close()


def test_a_preset_s_plan_reads_back_as_itself() -> None:
    figure = _layout(1, 4, 0, 1, 2, 3)
    for preset in lp.PRESETS:
        grid = le.read_grid(figure.after(lp.plan_layout(preset, [1, 2, 3, 4])))
        assert grid.valid, preset
