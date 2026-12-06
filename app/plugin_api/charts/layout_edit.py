"""Where each axis of a figure is, and the changes the layout map makes to it - with no Qt and no database.

Reading. ``read_grid`` is the one answer to "which cells does each axis take": render_figure draws it and the
layout map shows it. A stored layout that does not fit (two axes in one cell, an index outside the grid) is
read as the compact grid, one cell an axis. A twin (``twin_of``) takes no cell: it is drawn over its target.

Changing. ``move``, ``resize``, ``add_row`` ... take a ``FigureLayout`` and return the
``layout_presets.LayoutPlan`` that ``SqliteRepo.apply_axis_layout`` writes. Rows and columns are counted from 0.

Sharing a scale is stored on each axis (``sharex``, ``sharey``) in the two forms render_figure reads: ``True``
shares with the first axis of the grid, an axis id shares with that axis. ``True`` alone cannot follow an axis
that moves - whatever is first takes its place - so every move, delete or check goes through here: the groups
are read, changed, and written back in the form the new order needs.

Everywhere, *axes* is ``(axis_id, options)`` for every axis of the figure, in grid order.
"""
from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from typing import Any

from app.plugin_api.charts.layout_presets import AxisPlacement, LayoutPlan, compact_grid

#: The most rows, and columns, the map adds. A preset or a typed mosaic can make more.
MAX_GRID: int = 12

#: The options that say which axes are drawn on one scale. ``sharez`` is not one: the renderer reads it apart.
SHARE_KEYS: tuple[str, ...] = ("sharex", "sharey")

Axes = Sequence[tuple[int, Mapping[str, Any]]]


def _axis_id(value: object) -> int | None:
    """*value* as the id of an axis; a boolean (which Python counts as an integer) is not one."""
    return value if isinstance(value, int) and not isinstance(value, bool) else None


def twin_targets(axes: Axes) -> dict[int, int]:
    """{twin axis id: target axis id} for every ``twin_of`` that can be drawn.

    A target has to be another axis of the figure, which rules out the id of a deleted one, and must not be a
    twin itself, which ``ax.twinx()`` cannot express: such an axis is drawn on the grid as any other.
    """
    ids = {int(axis_id) for axis_id, _options in axes}
    targets: dict[int, int] = {}
    for axis_id, options in axes:
        raw = options.get("twin_of")
        if raw is None or isinstance(raw, bool):
            continue
        try:
            target = int(raw)
        except (TypeError, ValueError):
            continue
        if target != int(axis_id) and target in ids:
            targets[int(axis_id)] = target
    return {axis_id: target for axis_id, target in targets.items() if target not in targets}


def _grid_order(axes: Axes) -> list[int]:
    """The ids that have a grid cell of their own: a twin is drawn over its target and shares nothing itself."""
    twins = twin_targets(axes)
    return [int(axis_id) for axis_id, _options in axes if int(axis_id) not in twins]


def sharing_groups(axes: Axes, key: str) -> list[set[int]]:
    """The groups of two or more axes drawn on one *key* scale, in grid order of their first axis."""
    options = {int(axis_id): values for axis_id, values in axes}
    order = _grid_order(axes)
    groups: list[set[int]] = []
    for axis_id in order:
        value = options[axis_id].get(key)
        source = order[0] if value is True else _axis_id(value)
        if source not in order or source == axis_id:
            continue
        joined = {axis_id, source}
        for group in [group for group in groups if group & joined]:
            joined |= group
            groups.remove(group)
        groups.append(joined)
    return sorted(groups, key=lambda group: min(order.index(axis_id) for axis_id in group))


def _values_for(order: Sequence[int], groups: Sequence[set[int]]) -> dict[int, bool | int]:
    """What each member of *groups* stores when the axes are in *order*."""
    values: dict[int, bool | int] = {}
    for group in groups:
        members = [axis_id for axis_id in order if axis_id in group]
        if len(members) < 2:
            continue
        shared = True if order[0] in group else members[0]
        values.update({axis_id: shared for axis_id in members})
    return values


def _differences(axes: Axes, key: str, wanted: Mapping[int, bool | int | None]) -> dict[int, bool | int | None]:
    options = {int(axis_id): values for axis_id, values in axes}
    return {axis_id: value for axis_id, value in wanted.items()
            if axis_id in options and (type(options[axis_id].get(key)), options[axis_id].get(key)) != (type(value), value)}


def keep_sharing(before: Axes, after: Axes) -> dict[int, dict[str, bool | int | None]]:
    """The share options to write so the axes of *after* share what they shared *before*.

    *after* is the same figure with its axes moved, or some of them gone. Returns {axis id: {key: value}}
    for the axes whose options must change, None removing the key.
    """
    changes: dict[int, dict[str, bool | int | None]] = {}
    for key in SHARE_KEYS:
        groups = sharing_groups(before, key)
        stored = {int(axis_id) for axis_id, values in before if values.get(key)}
        # An axis that said "share" with nobody to share with must not find somebody by moving.
        wanted: dict[int, bool | int | None] = dict.fromkeys(stored.union(*groups))
        wanted.update(_values_for(_grid_order(after), groups))
        for axis_id, value in _differences(after, key, wanted).items():
            changes.setdefault(axis_id, {})[key] = value
    return changes


def shares(axes: Axes, key: str, axis_id: int) -> bool:
    """Whether the axis' *key* box is ticked: it says so, or others are on its scale (the first axis of a True)."""
    stored = any(int(other) == axis_id and values.get(key) for other, values in axes)
    return stored or any(axis_id in group for group in sharing_groups(axes, key))


def set_sharing(axes: Axes, key: str, axis_id: int, on: bool) -> dict[int, bool | int | None]:
    """The *key* values to write when *axis_id* is made to share (*on*) or to stop sharing.

    It joins the figure's first group, or starts one with the first axis. Returns {axis id: value} for the
    axes whose value changes, None removing the key.
    """
    order = _grid_order(axes)
    groups = sharing_groups(axes, key)
    touched = {axis_id}.union(*groups)
    if on:
        if not groups:
            if not order or order[0] == axis_id:
                return _differences(axes, key, {axis_id: True})
            groups = [{order[0]}]
        if not any(axis_id in group for group in groups):
            groups[0].add(axis_id)
        touched = touched.union(*groups)
    else:
        groups = [group - {axis_id} for group in groups]
    wanted: dict[int, bool | int | None] = dict.fromkeys(touched)
    wanted.update(_values_for(order, groups))
    return _differences(axes, key, wanted)


# ----------------------------------------------------------------------
# Where each axis is
# ----------------------------------------------------------------------
@dataclass(frozen=True, slots=True)
class FigureLayout:
    """A figure's grid as stored: its size, and ``(axis_id, axis_index, options)`` for every axis, in order."""

    nrows: int
    ncols: int
    axes: tuple[tuple[int, int, Mapping[str, Any]], ...]

    @classmethod
    def of(cls, descriptor: Any) -> FigureLayout:
        """The layout of a ``FigureDescriptor``."""
        return cls(
            max(1, int(descriptor.nrows or 1)), max(1, int(descriptor.ncols or 1)),
            tuple((int(axis.id), int(axis.index), axis.options if isinstance(axis.options, dict) else {})
                  for axis in descriptor.axes or ()),
        )

    def options(self) -> list[tuple[int, Mapping[str, Any]]]:
        return [(axis_id, options) for axis_id, _index, options in self.axes]

    def after(self, plan: LayoutPlan) -> FigureLayout:
        """The layout once *plan* is written, as ``apply_axis_layout`` writes it."""
        options = {axis_id: dict(values) for axis_id, values in self.options()}
        for placement in plan.axes:
            for key, value in placement.options.items():
                if value is None:
                    options[placement.axis_id].pop(key, None)
                else:
                    options[placement.axis_id][key] = value
        indexes = {axis_id: index for axis_id, index, _options in self.axes}
        indexes.update({placement.axis_id: placement.axis_index for placement in plan.axes})
        return FigureLayout(plan.nrows, plan.ncols, tuple(
            (axis_id, indexes[axis_id], options[axis_id]) for axis_id in sorted(options, key=indexes.__getitem__)))


@dataclass(frozen=True, slots=True)
class Block:
    """The rectangle of cells one axis takes."""

    axis_id: int
    row: int
    col: int
    row_span: int = 1
    col_span: int = 1

    def cells(self) -> set[tuple[int, int]]:
        return {(row, col) for row in range(self.row, self.row + self.row_span)
                for col in range(self.col, self.col + self.col_span)}


@dataclass(frozen=True, slots=True)
class Grid:
    """A figure's grid as drawn. *valid* is False when the stored one did not fit and this is the compact one."""

    nrows: int
    ncols: int
    blocks: tuple[Block, ...]
    twins: Mapping[int, int]
    valid: bool = True

    def block(self, axis_id: int) -> Block:
        for block in self.blocks:
            if block.axis_id == axis_id:
                return block
        raise ValueError(f"Axis {axis_id} has no cell of its own.")

    def at(self, row: int, col: int) -> Block | None:
        return next((block for block in self.blocks if (row, col) in block.cells()), None)


def span(options: Mapping[str, Any]) -> tuple[int, int]:
    """(row_span, col_span) of one axis' options, at least 1 x 1."""
    found = []
    for key in ("row_span", "col_span"):
        try:
            found.append(max(1, int(options.get(key, 1))))
        except (TypeError, ValueError):
            found.append(1)
    return found[0], found[1]


def read_grid(figure: FigureLayout) -> Grid:
    """The cells every axis takes, in the order they are drawn."""
    twins = twin_targets(figure.options())
    axes = [axis for axis in figure.axes if axis[0] not in twins]
    nrows, ncols = max(1, figure.nrows), max(1, figure.ncols)
    if nrows * ncols < len(axes):
        nrows, ncols = compact_grid(len(axes))

    blocks: list[Block] = []
    used: set[tuple[int, int]] = set()
    for axis_id, index, options in axes:
        if not 0 <= index < nrows * ncols:
            break
        block = Block(axis_id, index // ncols, index % ncols, *span(options))
        if block.row + block.row_span > nrows or block.col + block.col_span > ncols or block.cells() & used:
            break
        used |= block.cells()
        blocks.append(block)
    else:
        return Grid(nrows, ncols, tuple(blocks), twins)

    nrows, ncols = compact_grid(len(axes))
    ordered = sorted(axes, key=lambda axis: (axis[1], axis[0]))
    return Grid(nrows, ncols, tuple(Block(axis[0], n // ncols, n % ncols) for n, axis in enumerate(ordered)),
                twins, valid=False)


def all_neighbours_share(figure: FigureLayout, grid: Grid, *, along_rows: bool) -> bool:
    """Whether every two blocks on top of one another share x (*along_rows*), or every two side by side share y:
    what makes the renderer close the row gap, or the column gap, to the shared one."""
    groups = sharing_groups(figure.options(), "sharex" if along_rows else "sharey")
    group_of = {axis_id: number for number, group in enumerate(groups) for axis_id in group}
    down, right = (1, 0) if along_rows else (0, 1)
    owner = {cell: block.axis_id for block in grid.blocks for cell in block.cells()}
    pairs = {(first, owner[row + down, col + right]) for (row, col), first in owner.items()
             if owner.get((row + down, col + right), first) != first}
    return bool(pairs) and all(first in group_of and group_of[first] == group_of.get(second) for first, second in pairs)


def same_shape(first: FigureLayout, second: FigureLayout) -> bool:
    """Whether the two draw alike, whichever axis is where: the same blocks, with twins over the same ones and
    scales shared between the same ones."""
    def drawn(figure: FigureLayout) -> tuple:
        grid = read_grid(figure)
        cells = {block.axis_id: (block.row, block.col, block.row_span, block.col_span) for block in grid.blocks}
        groups = tuple(
            sorted(sorted(cells[axis_id] for axis_id in group) for group in sharing_groups(figure.options(), key))
            for key in SHARE_KEYS)
        return grid.nrows, grid.ncols, sorted(cells.values()), sorted(cells[t] for t in grid.twins.values()), groups

    return drawn(first) == drawn(second)


# ----------------------------------------------------------------------
# Changes
# ----------------------------------------------------------------------
def _plan(figure: FigureLayout, grid: Grid, nrows: int, ncols: int, blocks: Sequence[Block]) -> LayoutPlan:
    """The plan that puts *blocks* on an *nrows* x *ncols* grid, the twins kept and the sharing too."""
    ordered = sorted(blocks, key=lambda block: (block.row, block.col))
    options = dict(figure.options())
    # Each twin needs an index of its own, past every cell of the grid.
    twins = [axis_id for axis_id, _options in figure.options() if axis_id in grid.twins]
    order = [(block.axis_id, options[block.axis_id]) for block in ordered]
    order += [(axis_id, options[axis_id]) for axis_id in twins]
    # Only a new order can change who shares with whom; without one the stored options stay as they are.
    moved = [axis_id for axis_id, _options in order[:len(ordered)]] != _grid_order(figure.options())
    shared = keep_sharing(figure.options(), order) if moved else {}
    placements = [
        AxisPlacement(block.axis_id, block.row * ncols + block.col, {
            "row_span": block.row_span if block.row_span > 1 else None,
            "col_span": block.col_span if block.col_span > 1 else None,
            **shared.get(block.axis_id, {}),
        })
        for block in ordered
    ]
    placements += [AxisPlacement(axis_id, nrows * ncols + n, dict(shared.get(axis_id, {})))
                   for n, axis_id in enumerate(twins)]
    return LayoutPlan(nrows, ncols, tuple(placements))


def _free_cell(nrows: int, ncols: int, used: set[tuple[int, int]]) -> tuple[int, int] | None:
    return next(((row, col) for row in range(nrows) for col in range(ncols) if (row, col) not in used), None)


def _settle(blocks: Sequence[Block], first: Block, nrows: int, ncols: int) -> tuple[list[Block], int]:
    """*first* where it is, the others where they were if still free, else one cell each in the first free ones.

    Rows are added when none is free. Returns the blocks and the number of rows.
    """
    settled, used, displaced = [first], first.cells(), []
    for block in blocks:
        if block.axis_id == first.axis_id:
            continue
        if block.cells() & used:
            displaced.append(block)
        else:
            settled.append(block)
            used |= block.cells()
    for block in displaced:
        cell = _free_cell(nrows, ncols, used)
        if cell is None:
            if nrows >= MAX_GRID:
                raise ValueError("No cell is left for the axes in the way.")
            cell, nrows = (nrows, 0), nrows + 1
        settled.append(Block(block.axis_id, *cell))
        used.add(cell)
    return settled, nrows


def move(figure: FigureLayout, axis_id: int, row: int, col: int, *, swap: bool = True) -> LayoutPlan:
    """Drop the axis on the cell (*row*, *col*).

    On another axis, the two swap places and sizes. On a free cell, or one of its own, the axis moves there with
    its size, kept inside the grid. Without *swap*, (*row*, *col*) is where its first cell goes whatever is
    there, and the axes in the way make room.
    """
    grid = read_grid(figure)
    block = grid.block(axis_id)
    row, col = min(max(row, 0), grid.nrows - 1), min(max(col, 0), grid.ncols - 1)
    other = grid.at(row, col) if swap else None
    if other is not None and other.axis_id != axis_id:
        swapped = {axis_id: replace(other, axis_id=axis_id), other.axis_id: replace(block, axis_id=other.axis_id)}
        return _plan(figure, grid, grid.nrows, grid.ncols, [swapped.get(b.axis_id, b) for b in grid.blocks])
    moved = replace(block, row=min(row, grid.nrows - block.row_span), col=min(col, grid.ncols - block.col_span))
    blocks, nrows = _settle(grid.blocks, moved, grid.nrows, grid.ncols)
    return _plan(figure, grid, nrows, grid.ncols, blocks)


def resize(figure: FigureLayout, axis_id: int, row: int, col: int) -> LayoutPlan:
    """Span the axis from its first cell to (*row*, *col*), one cell at least; the axes in the way make room."""
    grid = read_grid(figure)
    block = grid.block(axis_id)
    last_row, last_col = min(max(row, block.row), grid.nrows - 1), min(max(col, block.col), grid.ncols - 1)
    sized = replace(block, row_span=last_row - block.row + 1, col_span=last_col - block.col + 1)
    blocks, nrows = _settle(grid.blocks, sized, grid.nrows, grid.ncols)
    return _plan(figure, grid, nrows, grid.ncols, blocks)


def add_row(figure: FigureLayout) -> LayoutPlan:
    grid = read_grid(figure)
    if grid.nrows >= MAX_GRID:
        raise ValueError(f"A grid has at most {MAX_GRID} rows.")
    return _plan(figure, grid, grid.nrows + 1, grid.ncols, grid.blocks)


def add_column(figure: FigureLayout) -> LayoutPlan:
    grid = read_grid(figure)
    if grid.ncols >= MAX_GRID:
        raise ValueError(f"A grid has at most {MAX_GRID} columns.")
    return _plan(figure, grid, grid.nrows, grid.ncols + 1, grid.blocks)


def remove_row(figure: FigureLayout) -> LayoutPlan:
    """Take away the last row."""
    grid = read_grid(figure)
    return _shrink(figure, grid, grid.nrows - 1, grid.ncols)


def remove_column(figure: FigureLayout) -> LayoutPlan:
    """Take away the last column."""
    grid = read_grid(figure)
    return _shrink(figure, grid, grid.nrows, grid.ncols - 1)


def _shrink(figure: FigureLayout, grid: Grid, nrows: int, ncols: int) -> LayoutPlan:
    """The grid cut to *nrows* x *ncols*: spans end at its edge, the axes left outside take free cells.

    When no cell is free, the widest span gives up all but its first one. Refused when there are more axes
    than cells.
    """
    if nrows < 1 or ncols < 1 or nrows * ncols < len(grid.blocks):
        raise ValueError("The grid would have fewer cells than the figure has axes.")
    inside = [replace(b, row_span=min(b.row_span, nrows - b.row), col_span=min(b.col_span, ncols - b.col))
              for b in grid.blocks if b.row < nrows and b.col < ncols]
    outside = [b.axis_id for b in grid.blocks if b.row >= nrows or b.col >= ncols]
    used = set().union(*(b.cells() for b in inside))
    for axis_id in outside:
        cell = _free_cell(nrows, ncols, used)
        while cell is None:
            widest = max(range(len(inside)), key=lambda n: inside[n].row_span * inside[n].col_span)
            used -= inside[widest].cells()
            inside[widest] = replace(inside[widest], row_span=1, col_span=1)
            used |= inside[widest].cells()
            cell = _free_cell(nrows, ncols, used)
        inside.append(Block(axis_id, *cell))
        used.add(cell)
    return _plan(figure, grid, nrows, ncols, inside)


def share(figure: FigureLayout, axis_id: int, key: str, on: bool) -> LayoutPlan:
    """Make the axis share its *key* scale ("sharex" or "sharey"), or stop; nothing moves."""
    grid = read_grid(figure)
    changes = set_sharing(figure.options(), key, axis_id, on)
    current = _plan(figure, grid, grid.nrows, grid.ncols, grid.blocks)
    return LayoutPlan(current.nrows, current.ncols, tuple(
        replace(p, options={**p.options, key: changes[p.axis_id]}) if p.axis_id in changes else p
        for p in current.axes))


def place_beside(figure: FigureLayout, axis_id: int, beside_id: int, side: str) -> LayoutPlan:
    """Put the axis *axis_id* on one *side* ("above", "below", "left", "right") of the axis *beside_id*.

    *axis_id* is a new axis: where it is now does not count. The cell on that side is taken when it is free;
    when it is taken, or outside the grid, a row (above, below) or a column (left, right) is added there, the
    axes past it moved one along and an axis spanning across it one cell longer. A twin stands for its target.
    """
    if side not in ("above", "below", "left", "right"):
        raise ValueError(f"No side named {side!r}.")
    others = FigureLayout(figure.nrows, figure.ncols, tuple(axis for axis in figure.axes if axis[0] != axis_id))
    grid = read_grid(others)
    beside = grid.block(grid.twins.get(beside_id, beside_id))
    row, col = {"below": (beside.row + beside.row_span, beside.col), "above": (beside.row - 1, beside.col),
                "right": (beside.row, beside.col + beside.col_span), "left": (beside.row, beside.col - 1)}[side]
    if 0 <= row < grid.nrows and 0 <= col < grid.ncols and grid.at(row, col) is None:
        return _plan(figure, grid, grid.nrows, grid.ncols, [*grid.blocks, Block(axis_id, row, col)])
    blocks: list[Block] = []
    if side in ("above", "below"):
        if grid.nrows >= MAX_GRID:
            raise ValueError(f"A grid has at most {MAX_GRID} rows.")
        at = beside.row if side == "above" else row
        for block in grid.blocks:
            if block.row >= at:
                block = replace(block, row=block.row + 1)
            elif block.row + block.row_span > at:
                block = replace(block, row_span=block.row_span + 1)
            blocks.append(block)
        blocks.append(Block(axis_id, at, beside.col))
        return _plan(figure, grid, grid.nrows + 1, grid.ncols, blocks)
    if grid.ncols >= MAX_GRID:
        raise ValueError(f"A grid has at most {MAX_GRID} columns.")
    at = beside.col if side == "left" else col
    for block in grid.blocks:
        if block.col >= at:
            block = replace(block, col=block.col + 1)
        elif block.col + block.col_span > at:
            block = replace(block, col_span=block.col_span + 1)
        blocks.append(block)
    blocks.append(Block(axis_id, beside.row, at))
    return _plan(figure, grid, grid.nrows, grid.ncols + 1, blocks)
