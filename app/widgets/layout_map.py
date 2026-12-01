"""The figure drawn small: its grid, one block an axis, to arrange by hand (dev/plans/axis_layout_map_plan.txt).

Where each block goes is layout_edit.read_grid's answer, the one the renderer draws. A block carries the axis'
letter - grid order, as the panel letters - and "x" / "y" when it shares that scale; a twin axis is a badge on
its target (Y2, Y3). A click selects an axis, a double click asks to edit it; Space goes to the next one,
Return edits it.

A block dragged onto another swaps with it, onto an empty cell moves there; the handle at the selected block's
corner spans the cells dragged over. The arrows move the selected axis, Shift and the arrows change its span.
An axis without series is drawn dashed; the Delete key, or its menu, asks for it to be deleted
(``delete_requested``). The figure's only axis is not.

While dragging only the map changes: the release (or the key) asks for the layout, once, as a
layout_presets.LayoutPlan (``layout_requested``). The map writes nothing itself. GridStepper (rows, columns)
and ShareChecks ask the same way, through the map.

The spacing is drawn too (Spacing): under Manual the margins and gaps are to scale and have handles; the gap
between axes attached by a shared scale has one in both modes. A handle asks at the release for the one value
it set (``spacing_changed``). Matplotlib has one column gap and one row gap, so every gap of a kind moves.
"""
from __future__ import annotations

import string
from collections.abc import Callable, Collection, Mapping
from dataclasses import dataclass, replace

from PySide6.QtCore import QEvent, QPointF, QRectF, Qt, Signal
from PySide6.QtGui import (
    QColor,
    QContextMenuEvent,
    QFont,
    QKeyEvent,
    QMouseEvent,
    QPainter,
    QPaintEvent,
    QPalette,
    QPen,
    QPolygonF,
)
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QHBoxLayout,
    QLabel,
    QMenu,
    QPushButton,
    QSizePolicy,
    QToolTip,
    QWidget,
)

from app.plugin_api.charts import layout_edit
from app.plugin_api.charts.layout_edit import (
    SHARE_KEYS,
    FigureLayout,
    Grid,
    all_neighbours_share,
    read_grid,
    sharing_groups,
)
from app.plugin_api.charts.layout_presets import LayoutPlan
from app.styles.style import TidyMenu, keep_check_box_whole
from app.utils.i18n import _

#: The map's height in the panel; the figure inside keeps its proportions.
MAP_HEIGHT: int = 168
#: The proportions drawn (width / height) stay within these, so a very long figure is still a map.
_ASPECT_RANGE: tuple[float, float] = (0.3, 4.0)
_PADDING: float = 6.0
_GAP: float = 4.0
_BADGE: tuple[float, float] = (22.0, 14.0)
_HANDLE: float = 14.0
#: Arrow key -> (rows, columns).
_ARROWS: dict[int, tuple[int, int]] = {
    Qt.Key.Key_Up: (-1, 0), Qt.Key.Key_Down: (1, 0), Qt.Key.Key_Left: (0, -1), Qt.Key.Key_Right: (0, 1),
}

#: A change of layout, from the figure as it is: one of layout_edit's operations with its arguments.
Operation = Callable[[FigureLayout], LayoutPlan]


def _letters(number: int) -> str:
    """A, B ... Z, AA, AB ... for the axis at *number* (from 0)."""
    found = ""
    number += 1
    while number:
        number, rest = divmod(number - 1, len(string.ascii_uppercase))
        found = string.ascii_uppercase[rest] + found
    return found


@dataclass(frozen=True, slots=True)
class Spacing:
    """How the figure is spaced: the Manual margins and gaps (the renderer's own defaults), and the gap between
    attached axes, which both modes have. The names are the ones ``spacing_changed`` uses."""

    manual: bool = False
    left: float = 0.04
    right: float = 0.99
    bottom: float = 0.06
    top: float = 0.97
    wspace: float = 0.08
    hspace: float = 0.08
    shared_v: float = 0.0
    shared_h: float = 0.0


#: The least room between two opposite margins, as a fraction of the figure.
_LEAST_ROOM: float = 0.1


@dataclass(slots=True)
class _SpacingDrag:
    """A spacing handle held: the value it sets, and how things were when it was taken."""

    name: str
    start: QPointF
    before: Spacing
    cell: tuple[float, float]  # one cell's width and height
    after: Spacing | None = None


def _seen(figure: FigureLayout) -> tuple:
    """What a person can see of a layout: two that differ only in how they are stored are the same."""
    grid = read_grid(figure)
    rest = {axis_id: {key: value for key, value in options.items()
                      if key not in ("row_span", "col_span") and value not in (None, False)}
            for axis_id, options in figure.options()}
    return grid.nrows, grid.ncols, frozenset(grid.blocks), rest


@dataclass(slots=True)
class _Drag:
    """A press on a block or on its handle, a drag once the pointer has gone far enough."""

    axis_id: int
    resizing: bool
    start: QPointF
    grid: Grid  # as it was: the pointer's cell is read on it, whatever the preview shows
    offset: tuple[int, int] = (0, 0)  # the cell taken, from the block's first one
    moving: bool = False
    plan: LayoutPlan | None = None


class LayoutMap(QWidget):
    """The grid of a figure as blocks to click and drag."""

    #: An axis chosen here.
    axis_clicked = Signal(int)
    #: An axis to be edited (a double click, or Return).
    axis_activated = Signal(int)
    #: An axis without series to be deleted.
    delete_requested = Signal(int)
    #: A LayoutPlan asked for by a drag, a key, or the controls beside the map.
    layout_requested = Signal(object)
    #: The figure shown, or the axis selected, has changed.
    state_changed = Signal()
    #: {name of a Spacing value: value} set with a handle.
    spacing_changed = Signal(object)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._figure: FigureLayout | None = None
        self._grid: Grid | None = None  # drawn: the figure's, or the preview of a drag
        self._drag: _Drag | None = None
        self._spacing = Spacing()
        self._spacing_drag: _SpacingDrag | None = None
        #: Whether the row gap, and the column gap, of the grid drawn are the shared ones.
        self._attached = (False, False)
        self._titles: dict[int, str] = {}
        self._empty: frozenset[int] = frozenset()  # the axes without series
        self._letters: dict[int, str] = {}
        self._marks: dict[int, str] = {}
        self._aspect = 4 / 3
        self._selected: int | None = None
        self.setFixedHeight(MAP_HEIGHT)
        self.setMinimumWidth(120)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setMouseTracking(True)  # the pointer says what a press would do
        self.setAccessibleName(_("Figure layout map"))
        self.setToolTip(_("The figure as it is laid out. Click an axis to select it, double-click to edit it; "
                          "drag it to move it, drag its corner to span more cells."))

    # ------------------------------------------------------------------
    # What it shows
    # ------------------------------------------------------------------
    def show_layout(self, figure: FigureLayout | None, titles: Mapping[int, str], aspect: float,
                    spacing: Spacing | None = None, *, empty: Collection[int] = ()) -> None:
        """Draw *figure* (None: nothing), *aspect* being its width over its height; the selection stays."""
        self._figure, self._drag, self._spacing_drag = figure, None, None
        self._spacing = spacing or Spacing()
        self._empty = frozenset(empty)
        self._read(figure)
        self._titles = dict(titles)
        self._aspect = min(max(aspect, _ASPECT_RANGE[0]), _ASPECT_RANGE[1]) if aspect > 0 else 4 / 3
        self._letters, self._marks = {}, {}
        if figure is not None and self._grid is not None:
            ordered = sorted(self._grid.blocks, key=lambda block: (block.row, block.col))
            self._letters = {block.axis_id: _letters(n) for n, block in enumerate(ordered)}
            for number, twin in enumerate(self._grid.twins):
                target = self._grid.twins[twin]
                before = sum(1 for other in list(self._grid.twins)[:number] if self._grid.twins[other] == target)
                self._letters[twin] = f"Y{before + 2}"
            for key in SHARE_KEYS:
                for group in sharing_groups(figure.options(), key):
                    for axis_id in group:
                        self._marks[axis_id] = f"{self._marks.get(axis_id, '')} {key[-1]}".strip()
        if self._selected not in self._letters:
            self._selected = None
        self.setAccessibleDescription("; ".join(self._described(axis_id) for axis_id in self.axes()))
        self.update()
        self.state_changed.emit()

    def layout_shown(self) -> FigureLayout | None:
        """The figure's layout as given to show_layout (not a drag's preview)."""
        return self._figure

    def axes(self) -> list[int]:
        """The axes shown, in letter order, the twins after them."""
        if self._grid is None:
            return []
        ordered = sorted(self._grid.blocks, key=lambda block: (block.row, block.col))
        return [block.axis_id for block in ordered] + list(self._grid.twins)

    def letter(self, axis_id: int) -> str:
        return self._letters.get(axis_id, "")

    def marks(self, axis_id: int) -> str:
        """"x", "y" or "x y": the scales the axis shares with another."""
        return self._marks.get(axis_id, "")

    def selected(self) -> int | None:
        return self._selected

    def is_empty(self, axis_id: int) -> bool:
        """Whether the axis has no series."""
        return axis_id in self._empty and axis_id in self._letters

    def _deletable(self, axis_id: int | None) -> bool:
        return axis_id is not None and self.is_empty(axis_id) and len(self._letters) > 1

    def tooltip_for(self, axis_id: int) -> str:
        """What the pointer over an axis says."""
        text = self._described(axis_id)
        if self._deletable(axis_id):
            text += "\n" + _("Empty: the Delete key removes it.")
        return text

    def menu_for(self, axis_id: int | None) -> QMenu | None:
        """The right-click menu of an axis: only an empty one has something to offer."""
        if axis_id is None or not self._deletable(axis_id):
            return None
        menu = TidyMenu(self)
        action = menu.addAction(_("Delete"))
        action.triggered.connect(lambda _checked=False, chosen=axis_id: self.delete_requested.emit(chosen))
        return menu

    def contextMenuEvent(self, event: QContextMenuEvent) -> None:  # noqa: N802 - Qt override
        menu = self.menu_for(self.axis_at(QPointF(event.pos())))
        if menu is None:
            super().contextMenuEvent(event)
            return
        menu.exec(event.globalPos())

    def set_selected(self, axis_id: int | None) -> None:
        self._selected = axis_id if axis_id in self._letters else None
        self.update()
        self.state_changed.emit()

    def _described(self, axis_id: int) -> str:
        title = self._titles.get(axis_id, "")
        return f"{self.letter(axis_id)} · {title}" if title else self.letter(axis_id)

    # ------------------------------------------------------------------
    # Geometry
    # ------------------------------------------------------------------
    def figure_rect(self) -> QRectF:
        """The figure inside the widget: as large as it fits, centred, with its own proportions."""
        room = QRectF(self.rect()).adjusted(1.0, 1.0, -1.0, -1.0)
        width = min(room.width(), room.height() * self._aspect)
        height = width / self._aspect
        return QRectF(room.center().x() - width / 2, room.center().y() - height / 2, width, height)

    def block_rect(self, axis_id: int) -> QRectF:
        """Where *axis_id* is drawn; a twin's badge. Empty for an axis not shown."""
        grid = self._grid
        if grid is None:
            return QRectF()
        if axis_id in grid.twins:
            target = grid.twins[axis_id]
            mine = [twin for twin in grid.twins if grid.twins[twin] == target]
            block = self.block_rect(target)
            width, height = min(_BADGE[0], block.width() / len(mine)), min(_BADGE[1], block.height() / 2)
            left = block.right() - (mine.index(axis_id) + 1) * width - 1.0
            return QRectF(left, block.top() + 1.0, width, height)
        block = next((block for block in grid.blocks if block.axis_id == axis_id), None)
        if block is None:
            return QRectF()
        first = self.cell_rect(block.row, block.col)
        return first.united(self.cell_rect(block.row + block.row_span - 1, block.col + block.col_span - 1))

    def _read(self, figure: FigureLayout | None) -> None:
        """The grid to draw: *figure*'s (the one shown, or a drag's preview)."""
        self._grid = None if figure is None else read_grid(figure)
        self._attached = (False, False)
        if figure is not None and self._grid is not None:
            self._attached = (all_neighbours_share(figure, self._grid, along_rows=True),
                              all_neighbours_share(figure, self._grid, along_rows=False))

    def _cells(self, grid: Grid) -> tuple[QRectF, float, float, float, float]:
        """The room of the cells, one cell's width and height, and the column and row gaps."""
        figure = self.figure_rect()
        spacing = self._spacing if self._spacing_drag is None or self._spacing_drag.after is None \
            else self._spacing_drag.after
        rows_attached, cols_attached = self._attached
        if spacing.manual:  # to scale, as subplots_adjust counts them
            inner = QRectF(figure.left() + spacing.left * figure.width(),
                           figure.top() + (1.0 - spacing.top) * figure.height(),
                           max(spacing.right - spacing.left, _LEAST_ROOM) * figure.width(),
                           max(spacing.top - spacing.bottom, _LEAST_ROOM) * figure.height())
        else:
            inner = figure.adjusted(_PADDING, _PADDING, -_PADDING, -_PADDING)

        def one(room: float, count: int, attached: bool, shared: float, manual: float) -> tuple[float, float]:
            share = shared if attached else manual if spacing.manual else None
            if share is None:  # automatic: a small gap, never more than a third of a cell
                gap = min(_GAP, room / count / 3)
                return (room - gap * (count - 1)) / count, gap
            cell = room / (count + (count - 1) * share)
            return cell, cell * share

        width, gap_x = one(inner.width(), grid.ncols, cols_attached, spacing.shared_h, spacing.wspace)
        height, gap_y = one(inner.height(), grid.nrows, rows_attached, spacing.shared_v, spacing.hspace)
        return inner, width, height, gap_x, gap_y

    def spacing_handles(self) -> dict[str, QRectF]:
        """Where each spacing value is taken hold of: {name of a Spacing value: its handle}."""
        grid = self._grid
        if grid is None:
            return {}
        inner, width, height, gap_x, gap_y = self._cells(grid)
        rows_attached, cols_attached = self._attached
        found: dict[str, QRectF] = {}

        def handle(x: float, y: float, upright: bool) -> QRectF:
            size = (7.0, 18.0) if upright else (18.0, 7.0)
            return QRectF(x - size[0] / 2, y - size[1] / 2, *size)

        if self._spacing.manual:
            found["left"] = handle(inner.left(), inner.center().y(), True)
            found["right"] = handle(inner.right(), inner.center().y(), True)
            found["top"] = handle(inner.center().x(), inner.top(), False)
            found["bottom"] = handle(inner.center().x(), inner.bottom(), False)
        if grid.ncols > 1 and (cols_attached or self._spacing.manual):
            name = "shared_h" if cols_attached else "wspace"
            found[name] = handle(inner.left() + width + gap_x / 2, inner.top() + height / 2, True)
        if grid.nrows > 1 and (rows_attached or self._spacing.manual):
            name = "shared_v" if rows_attached else "hspace"
            found[name] = handle(inner.left() + width / 2, inner.top() + height + gap_y / 2, False)
        return found

    def _handle_at(self, position: QPointF) -> str | None:
        return next((name for name, rect in self.spacing_handles().items()
                     if rect.adjusted(-2.0, -2.0, 2.0, 2.0).contains(position)), None)

    def _spaced(self, drag: _SpacingDrag, position: QPointF) -> Spacing:
        """*drag*'s spacing with the pointer at *position*."""
        figure, before = self.figure_rect(), drag.before
        across = (position.x() - figure.left()) / figure.width()
        up = 1.0 - (position.y() - figure.top()) / figure.height()
        if drag.name == "left":
            value = min(max(across, 0.0), before.right - _LEAST_ROOM)
        elif drag.name == "right":
            value = min(max(across, before.left + _LEAST_ROOM), 1.0)
        elif drag.name == "bottom":
            value = min(max(up, 0.0), before.top - _LEAST_ROOM)
        elif drag.name == "top":
            value = min(max(up, before.bottom + _LEAST_ROOM), 1.0)
        else:  # a gap: the pointer's way from where it started, in cells
            upright = drag.name in ("wspace", "shared_h")
            moved = position.x() - drag.start.x() if upright else position.y() - drag.start.y()
            cell = drag.cell[0] if upright else drag.cell[1]
            value = min(max(getattr(before, drag.name) + moved / max(cell, 1.0), 0.0), 2.0)
        return replace(before, **{drag.name: round(value, 3)})

    def cell_rect(self, row: int, col: int) -> QRectF:
        """Where the cell (*row*, *col*) of the grid drawn is."""
        if self._grid is None:
            return QRectF()
        inner, width, height, gap_x, gap_y = self._cells(self._grid)
        return QRectF(inner.left() + col * (width + gap_x), inner.top() + row * (height + gap_y), width, height)

    def _cell_at(self, position: QPointF, grid: Grid) -> tuple[int, int]:
        """The cell of *grid* under *position*, the nearest one when it is outside."""
        inner, width, height, gap_x, gap_y = self._cells(grid)
        row = int((position.y() - inner.top()) // (height + gap_y))
        col = int((position.x() - inner.left()) // (width + gap_x))
        return min(max(row, 0), grid.nrows - 1), min(max(col, 0), grid.ncols - 1)

    def handle_rect(self) -> QRectF:
        """The corner of the selected block that is dragged to span it; empty without one (a twin has none)."""
        if self._grid is None or self._selected is None or self._selected in self._grid.twins:
            return QRectF()
        block = self.block_rect(self._selected)
        side = min(_HANDLE, block.width() / 2, block.height() / 2)
        return QRectF(block.right() - side, block.bottom() - side, side, side)

    def axis_at(self, position: QPointF) -> int | None:
        """The axis under *position*: a badge first, as it lies on its target."""
        grid = self._grid
        if grid is None:
            return None
        for axis_id in [*grid.twins, *(block.axis_id for block in grid.blocks)]:
            if self.block_rect(axis_id).contains(position):
                return axis_id
        return None

    # ------------------------------------------------------------------
    # Mouse and keyboard
    # ------------------------------------------------------------------
    def _choose(self, axis_id: int) -> None:
        self.set_selected(axis_id)
        self.axis_clicked.emit(axis_id)

    # ------------------------------------------------------------------
    # Changes asked for
    # ------------------------------------------------------------------
    def _plan(self, operation: Operation) -> LayoutPlan | None:
        """What *operation* would write; None when it is refused or would change nothing to be seen."""
        if self._figure is None:
            return None
        try:
            plan = operation(self._figure)
        except ValueError:
            return None
        return plan if _seen(self._figure.after(plan)) != _seen(self._figure) else None

    def can(self, operation: Operation) -> bool:
        return self._plan(operation) is not None

    def request(self, operation: Operation) -> None:
        """Ask for *operation*'s layout, if it changes anything."""
        plan = self._plan(operation)
        if plan is not None:
            self.layout_requested.emit(plan)

    def _preview(self, plan: LayoutPlan | None) -> None:
        if self._figure is not None:
            self._read(self._figure if plan is None else self._figure.after(plan))
            self.update()

    def _end_drag(self) -> LayoutPlan | None:
        """Forget the drag and draw the figure as it is; the plan it had reached."""
        drag, self._drag = self._drag, None
        if drag is None:
            return None
        self._preview(None)
        self.unsetCursor()
        return drag.plan if drag.moving else None

    # ------------------------------------------------------------------
    # Mouse and keyboard
    # ------------------------------------------------------------------
    def mousePressEvent(self, event: QMouseEvent) -> None:  # noqa: N802 - Qt override
        position = event.position()
        resizing = self.handle_rect().contains(position)
        name = None if resizing else self._handle_at(position)
        if event.button() == Qt.MouseButton.LeftButton and name is not None and self._grid is not None:
            _inner, width, height, _gap_x, _gap_y = self._cells(self._grid)
            self._spacing_drag = _SpacingDrag(name, position, self._spacing, (width, height))
            return
        axis_id = self._selected if resizing else self.axis_at(position)
        if event.button() != Qt.MouseButton.LeftButton or axis_id is None:
            super().mousePressEvent(event)
            return
        if not resizing:
            self._choose(axis_id)
        grid = self._grid
        if grid is None or axis_id in grid.twins:  # a twin goes where its target goes
            return
        block, cell = grid.block(axis_id), self._cell_at(position, grid)
        self._drag = _Drag(axis_id, resizing, position, grid, (cell[0] - block.row, cell[1] - block.col))

    def mouseMoveEvent(self, event: QMouseEvent) -> None:  # noqa: N802 - Qt override
        drag, position = self._drag, event.position()
        held = bool(event.buttons() & Qt.MouseButton.LeftButton)
        if self._spacing_drag is not None and held:
            spacing = self._spaced(self._spacing_drag, position)
            self._spacing_drag.after = spacing
            QToolTip.showText(event.globalPosition().toPoint(),
                              f"{getattr(spacing, self._spacing_drag.name):.3f}", self)
            self.update()
            return
        if drag is None or not held:
            self._point(position)
            return
        if not drag.moving and (position - drag.start).manhattanLength() < QApplication.startDragDistance():
            return
        drag.moving = True
        self.setCursor(Qt.CursorShape.SizeFDiagCursor if drag.resizing else Qt.CursorShape.ClosedHandCursor)
        row, col = self._cell_at(position, drag.grid)
        if drag.resizing:
            drag.plan = self._plan(lambda f: layout_edit.resize(f, drag.axis_id, row, col))
        else:
            other = drag.grid.at(row, col)
            if other is not None and other.axis_id != drag.axis_id:
                drag.plan = self._plan(lambda f: layout_edit.move(f, drag.axis_id, row, col))
            else:  # an empty cell: the cell taken stays under the pointer
                top, left = max(row - drag.offset[0], 0), max(col - drag.offset[1], 0)
                drag.plan = self._plan(lambda f: layout_edit.move(f, drag.axis_id, top, left, swap=False))
        self._preview(drag.plan)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:  # noqa: N802 - Qt override
        if event.button() != Qt.MouseButton.LeftButton:
            super().mouseReleaseEvent(event)
            return
        held, self._spacing_drag = self._spacing_drag, None
        if held is not None:
            QToolTip.hideText()
            self.update()
            if held.after is not None and held.after != held.before:
                self._spacing = held.after
                self.spacing_changed.emit({held.name: getattr(held.after, held.name)})
            return
        plan = self._end_drag()
        if plan is not None:
            self.layout_requested.emit(plan)

    def _point(self, position: QPointF) -> None:
        """The pointer for what a press at *position* would do."""
        axis_id = self.axis_at(position)
        name = self._handle_at(position)
        if self.handle_rect().contains(position):
            self.setCursor(Qt.CursorShape.SizeFDiagCursor)
        elif name is not None:
            upright = name in ("left", "right", "wspace", "shared_h")
            self.setCursor(Qt.CursorShape.SizeHorCursor if upright else Qt.CursorShape.SizeVerCursor)
        elif axis_id is not None and self._grid is not None and axis_id not in self._grid.twins:
            self.setCursor(Qt.CursorShape.OpenHandCursor)
        else:
            self.unsetCursor()

    def mouseDoubleClickEvent(self, event: QMouseEvent) -> None:  # noqa: N802 - Qt override
        axis_id = self.axis_at(event.position())
        if event.button() != Qt.MouseButton.LeftButton or axis_id is None:
            super().mouseDoubleClickEvent(event)
            return
        self.set_selected(axis_id)
        self.axis_activated.emit(axis_id)

    def keyPressEvent(self, event: QKeyEvent) -> None:  # noqa: N802 - Qt override
        axes = self.axes()
        step = _ARROWS.get(event.key())
        if (self._drag is not None or self._spacing_drag is not None) and event.key() == Qt.Key.Key_Escape:
            self._spacing_drag = None
            self._end_drag()
            QToolTip.hideText()
            self.update()
        elif step is not None and self._grid is not None and self._selected in {b.axis_id for b in self._grid.blocks}:
            self._step(self._selected, step, bool(event.modifiers() & Qt.KeyboardModifier.ShiftModifier))
        elif event.key() in (Qt.Key.Key_Delete, Qt.Key.Key_Backspace) and self._selected is not None \
                and self._deletable(self._selected):
            self.delete_requested.emit(self._selected)
        elif axes and event.key() == Qt.Key.Key_Space:
            current = axes.index(self._selected) if self._selected in axes else -1
            self._choose(axes[(current + 1) % len(axes)])
        elif self._selected is not None and event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self.axis_activated.emit(self._selected)
        else:
            super().keyPressEvent(event)

    def _step(self, axis_id: int, step: tuple[int, int], spanning: bool) -> None:
        """An arrow on the selected axis: one cell that way, or its span one cell longer or shorter."""
        assert self._grid is not None
        block, (rows, cols) = self._grid.block(axis_id), step
        if spanning:
            row, col = block.row + block.row_span - 1 + rows, block.col + block.col_span - 1 + cols
            self.request(lambda f: layout_edit.resize(f, axis_id, row, col))
        else:
            self.request(lambda f: layout_edit.move(f, axis_id, block.row + rows, block.col + cols))

    def event(self, event: QEvent) -> bool:
        if event.type() == QEvent.Type.ToolTip:
            axis_id = self.axis_at(QPointF(event.pos()))  # pyright: ignore[reportAttributeAccessIssue]
            if axis_id is not None:
                QToolTip.showText(event.globalPos(), self.tooltip_for(axis_id), self)  # pyright: ignore[reportAttributeAccessIssue]
                return True
        return super().event(event)

    # ------------------------------------------------------------------
    # Drawing
    # ------------------------------------------------------------------
    def paintEvent(self, _event: QPaintEvent) -> None:  # noqa: N802 - Qt override
        palette = self.palette()
        ink = palette.color(QPalette.ColorRole.WindowText)
        accent = palette.color(QPalette.ColorRole.Highlight)

        def faded(colour: QColor, alpha: int) -> QColor:
            found = QColor(colour)
            found.setAlpha(alpha if self.isEnabled() else alpha // 2)
            return found

        painter = QPainter(self)
        try:
            painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
            painter.setPen(QPen(accent if self.hasFocus() else faded(ink, 70), 1.0))
            painter.setBrush(palette.color(QPalette.ColorRole.Base))
            painter.drawRoundedRect(self.figure_rect(), 4.0, 4.0)
            for axis_id in self.axes():
                rect = self.block_rect(axis_id)
                chosen = axis_id == self._selected
                badge = self._grid is not None and axis_id in self._grid.twins
                empty = self.is_empty(axis_id)
                outline = QPen(accent if chosen else faded(ink, 150 if empty else 90), 1.0)
                if empty and not chosen:
                    outline.setStyle(Qt.PenStyle.DashLine)
                painter.setPen(outline)
                if chosen:
                    painter.setBrush(accent)
                elif empty:
                    painter.setBrush(Qt.BrushStyle.NoBrush)
                else:
                    painter.setBrush(faded(ink, 45 if badge else 18))
                painter.drawRoundedRect(rect, 3.0, 3.0)
                handle = self.handle_rect() if chosen and self.isEnabled() else QRectF()
                if not handle.isEmpty():
                    corner = handle.adjusted(2.0, 2.0, -2.0, -2.0)
                    painter.setPen(Qt.PenStyle.NoPen)
                    painter.setBrush(palette.color(QPalette.ColorRole.HighlightedText))
                    painter.drawPolygon(QPolygonF([corner.topRight(), corner.bottomRight(), corner.bottomLeft()]))
                self._write(painter, rect, axis_id, palette.color(QPalette.ColorRole.HighlightedText)
                            if chosen else faded(ink, 230), badge)
            if self.isEnabled():  # the spacing handles, over the blocks' edges
                painter.setPen(QPen(palette.color(QPalette.ColorRole.Base), 1.0))
                painter.setBrush(faded(ink, 170))
                for rect in self.spacing_handles().values():
                    painter.drawRoundedRect(rect.adjusted(1.5, 1.5, -1.5, -1.5), 2.0, 2.0)
        finally:
            painter.end()

    def _write(self, painter: QPainter, rect: QRectF, axis_id: int, colour: QColor, badge: bool) -> None:
        """The letter, with the shared scales under it, as far as the block has room."""
        font = QFont(self.font())
        if badge:
            font.setPointSizeF(max(6.0, font.pointSizeF() * 0.75))
        painter.setFont(font)
        metrics = painter.fontMetrics()
        letter, marks = self.letter(axis_id), self.marks(axis_id)
        if rect.width() < metrics.horizontalAdvance(letter) or rect.height() < metrics.ascent():
            return
        painter.setPen(colour)
        if marks and rect.height() >= 2 * metrics.height():
            text = f"{letter}\n{marks}"
        elif marks and rect.width() >= metrics.horizontalAdvance(f"{letter} · {marks}") + 4:
            text = f"{letter} · {marks}"
        else:
            text = letter
        painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, text)


class GridStepper(QWidget):
    """The rows, or the columns, of the map's figure: a number between - and +."""

    def __init__(self, layout_map: LayoutMap, add: Operation, remove: Operation, count: Callable[[Grid], int],
                 add_tip: str, remove_tip: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._map, self._add, self._remove, self._count = layout_map, add, remove, count
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(6)
        # Push buttons, as the page's other buttons: a tool button is drawn square beside them on macOS.
        self.remove_button, self.add_button = QPushButton(self), QPushButton(self)
        self._number = QLabel(self)
        self._number.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._number.setMinimumWidth(24)
        for button, text, tip, operation in ((self.remove_button, "\u2212", remove_tip, remove),
                                             (self.add_button, "+", add_tip, add)):
            button.setText(text)
            button.setToolTip(tip)
            button.setAccessibleName(tip)
            button.setFixedWidth(34)
            button.clicked.connect(lambda _checked=False, change=operation: self._map.request(change))
        for widget in (self.remove_button, self._number, self.add_button):
            row.addWidget(widget)
        row.addStretch(1)
        layout_map.state_changed.connect(self.refresh)
        self.refresh()

    def count(self) -> int:
        """The number shown: 0 without a figure."""
        figure = self._map.layout_shown()
        return 0 if figure is None else self._count(read_grid(figure))

    def refresh(self) -> None:
        self._number.setText(str(self.count() or ""))
        for button, operation in ((self.remove_button, self._remove), (self.add_button, self._add)):
            allowed = self._map.can(operation)
            button.setEnabled(allowed)
            button.setToolTip(button.accessibleName() if allowed else self._refusal(button is self.add_button))

    def _refusal(self, adding: bool) -> str:
        """Why - or + is off."""
        figure = self._map.layout_shown()
        if figure is None:
            return ""
        if adding:
            return _("A grid has at most {count} rows or columns.").format(count=layout_edit.MAX_GRID)
        if self.count() <= 1:
            return _("A figure has at least one row and one column.")
        blocks = read_grid(figure).blocks
        text = _("The figure's {count} axes need these cells: delete an axis first.").format(count=len(blocks))
        if any(self._map.is_empty(block.axis_id) for block in blocks):
            text += "\n" + _("An empty axis, dashed on the map, is deleted with the Delete key.")
        return text


class ShareChecks(QWidget):
    """Whether the axis selected on the map shares its x and its y scale."""

    def __init__(self, layout_map: LayoutMap, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._map = layout_map
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(14)
        # Laid out by their whole rectangle: by macOS' own, the second box lay against the first one's word.
        self.x = keep_check_box_whole(QCheckBox("x", self))
        self.y = keep_check_box_whole(QCheckBox("y", self))
        for key, check in zip(SHARE_KEYS, (self.x, self.y)):
            check.setToolTip(_("Share the {axis} range with the other axes that share it.").format(axis=key[-1].upper()))
            check.clicked.connect(lambda on, share_key=key: self._share(share_key, on))
            row.addWidget(check)
        row.addStretch(1)
        layout_map.state_changed.connect(self.refresh)
        self.refresh()

    def _share(self, key: str, on: bool) -> None:
        axis_id = self._map.selected()
        if axis_id is not None:
            self._map.request(lambda f: layout_edit.share(f, axis_id, key, on))
        self.refresh()  # as the figure says, whether or not the change was written

    def refresh(self) -> None:
        figure, axis_id = self._map.layout_shown(), self._map.selected()
        blocks = read_grid(figure).blocks if figure is not None else ()
        usable = len(blocks) > 1 and any(block.axis_id == axis_id for block in blocks)
        for key, check in zip(SHARE_KEYS, (self.x, self.y)):
            check.setEnabled(usable)
            check.setChecked(usable and figure is not None and axis_id is not None
                             and layout_edit.shares(figure.options(), key, axis_id))
