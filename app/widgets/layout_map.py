"""The figure drawn small: its grid, one block an axis (dev/plans/axis_layout_map_plan.txt).

Where each block goes is layout_edit.read_grid's answer, the one the renderer draws. A block carries the axis'
letter - grid order, as the panel letters - and "x" / "y" when it shares that scale; a twin axis is a badge on
its target (Y2, Y3). A click selects an axis, a double click asks to edit it; Space goes to the next one,
Return edits it. The map shows the figure and does not change it.
"""
from __future__ import annotations

import string
from collections.abc import Mapping

from PySide6.QtCore import QEvent, QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QFont, QKeyEvent, QMouseEvent, QPainter, QPaintEvent, QPalette, QPen
from PySide6.QtWidgets import QSizePolicy, QToolTip, QWidget

from app.plugin_api.charts.layout_edit import SHARE_KEYS, FigureLayout, Grid, read_grid, sharing_groups
from app.utils.i18n import _

#: The map's height in the panel; the figure inside keeps its proportions.
MAP_HEIGHT: int = 168
#: The proportions drawn (width / height) stay within these, so a very long figure is still a map.
_ASPECT_RANGE: tuple[float, float] = (0.3, 4.0)
_PADDING: float = 6.0
_GAP: float = 4.0
_BADGE: tuple[float, float] = (22.0, 14.0)


def _letters(number: int) -> str:
    """A, B ... Z, AA, AB ... for the axis at *number* (from 0)."""
    found = ""
    number += 1
    while number:
        number, rest = divmod(number - 1, len(string.ascii_uppercase))
        found = string.ascii_uppercase[rest] + found
    return found


class LayoutMap(QWidget):
    """The grid of a figure as blocks to click."""

    #: An axis chosen here.
    axis_clicked = Signal(int)
    #: An axis to be edited (a double click, or Return).
    axis_activated = Signal(int)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._grid: Grid | None = None
        self._titles: dict[int, str] = {}
        self._letters: dict[int, str] = {}
        self._marks: dict[int, str] = {}
        self._aspect = 4 / 3
        self._selected: int | None = None
        self.setFixedHeight(MAP_HEIGHT)
        self.setMinimumWidth(120)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setAccessibleName(_("Figure layout map"))
        self.setToolTip(_("The figure as it is laid out. Click an axis to select it, double-click to edit it."))

    # ------------------------------------------------------------------
    # What it shows
    # ------------------------------------------------------------------
    def show_layout(self, figure: FigureLayout | None, titles: Mapping[int, str], aspect: float) -> None:
        """Draw *figure* (None: nothing), *aspect* being its width over its height; the selection stays."""
        self._grid = None if figure is None else read_grid(figure)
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

    def set_selected(self, axis_id: int | None) -> None:
        self._selected = axis_id if axis_id in self._letters else None
        self.update()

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
        inner = self.figure_rect().adjusted(_PADDING, _PADDING, -_PADDING, -_PADDING)
        # A grid of many cells has thinner gaps: they never take more than a third of a cell.
        gap = min(_GAP, inner.width() / grid.ncols / 3, inner.height() / grid.nrows / 3)
        width = (inner.width() - gap * (grid.ncols - 1)) / grid.ncols
        height = (inner.height() - gap * (grid.nrows - 1)) / grid.nrows
        return QRectF(inner.left() + block.col * (width + gap), inner.top() + block.row * (height + gap),
                      block.col_span * width + (block.col_span - 1) * gap,
                      block.row_span * height + (block.row_span - 1) * gap)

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

    def mousePressEvent(self, event: QMouseEvent) -> None:  # noqa: N802 - Qt override
        axis_id = self.axis_at(event.position())
        if event.button() != Qt.MouseButton.LeftButton or axis_id is None:
            super().mousePressEvent(event)
            return
        self._choose(axis_id)

    def mouseDoubleClickEvent(self, event: QMouseEvent) -> None:  # noqa: N802 - Qt override
        axis_id = self.axis_at(event.position())
        if event.button() != Qt.MouseButton.LeftButton or axis_id is None:
            super().mouseDoubleClickEvent(event)
            return
        self.set_selected(axis_id)
        self.axis_activated.emit(axis_id)

    def keyPressEvent(self, event: QKeyEvent) -> None:  # noqa: N802 - Qt override
        axes = self.axes()
        if axes and event.key() == Qt.Key.Key_Space:
            current = axes.index(self._selected) if self._selected in axes else -1
            self._choose(axes[(current + 1) % len(axes)])
        elif self._selected is not None and event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self.axis_activated.emit(self._selected)
        else:
            super().keyPressEvent(event)

    def event(self, event: QEvent) -> bool:
        if event.type() == QEvent.Type.ToolTip:
            axis_id = self.axis_at(QPointF(event.pos()))  # pyright: ignore[reportAttributeAccessIssue]
            if axis_id is not None:
                QToolTip.showText(event.globalPos(), self._described(axis_id), self)  # pyright: ignore[reportAttributeAccessIssue]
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
                painter.setPen(QPen(accent if chosen else faded(ink, 90), 1.0))
                if chosen:
                    painter.setBrush(accent)
                else:
                    painter.setBrush(faded(ink, 45 if badge else 18))
                painter.drawRoundedRect(rect, 3.0, 3.0)
                self._write(painter, rect, axis_id, palette.color(QPalette.ColorRole.HighlightedText)
                            if chosen else faded(ink, 230), badge)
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
