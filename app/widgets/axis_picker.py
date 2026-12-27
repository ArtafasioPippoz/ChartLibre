"""The X, Y and Z axes of a chart as a segmented control, each with a small drawing of the axes, its own in blue.

The Axis properties panel has it over the fields of one coordinate: X and Y for a 2D chart, all three for a 3D one.
It is the inspector's own SegmentedControl, so the sheet draws it as the row of pages above it.
"""
from __future__ import annotations

import math

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPalette, QPen
from PySide6.QtWidgets import QWidget

from app.utils.i18n import _
from app.widgets.inspector import SegmentedControl, _Segment

AXES = ("x", "y", "z")
OWN = QColor("#0a84ff")
#: Where each axis ends, from the origin the drawing's axes share; Z leaves it at 45 degrees.
_ENDS = {"x": QPointF(14, 0), "y": QPointF(0, -14), "z": QPointF(9.5, -9.5)}
_LETTER = 18.0  # the width of the letter's box, _GAP after the drawing
_GAP = 4.0


class _AxisSegment(_Segment):
    """An axis' drawing and its letter."""

    def __init__(self, axis: str, parent: AxisPicker) -> None:
        super().__init__(axis.upper(), parent, icon="axis")
        self._axis = axis
        self._picker = parent

    def paint_icon(self, painter: QPainter) -> None:
        text = self.palette().color(QPalette.ColorRole.WindowText)
        grey = QColor(text)
        grey.setAlphaF(0.4)
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        if not self.isEnabled():
            painter.setOpacity(0.4)
        size = _ENDS["x"].x()
        left = (self.width() - size - _GAP - _LETTER) / 2
        origin = QPointF(left, (self.height() + size) / 2)
        for axis in sorted(AXES[:self._picker.count()], key=lambda name: name == self._axis):  # its own on top
            own = axis == self._axis
            end = _ENDS[axis]
            tip, angle = origin + end, math.atan2(end.y(), end.x())
            head = [tip - QPointF(math.cos(angle + turn), math.sin(angle + turn)) * 4 for turn in (0.6, -0.6)]
            painter.setPen(QPen(OWN if own else grey, 1.9 if own else 1.2, Qt.PenStyle.SolidLine,
                                Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
            painter.drawPolyline([origin, tip])
            painter.drawPolyline([head[0], tip, head[1]])
        painter.setPen(text)
        painter.drawText(QRectF(left + size + _GAP, 0, _LETTER, self.height()), Qt.AlignmentFlag.AlignCenter,
                         self._axis.upper())
        painter.restore()


class AxisPicker(SegmentedControl):
    """One of the axes chosen, by a click, or by the arrow keys; emits its index in AXES."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._three = True
        for axis in AXES:
            self.add_segment(axis.upper(), _("Axis: {name}").format(name=axis.upper()),
                             segment=_AxisSegment(axis, self))
        self.set_three(False)

    def count(self) -> int:
        return 3 if self._three else 2

    def set_current_index(self, index: int) -> None:
        """Choose AXES[index]; nothing for one that is not drawn (Z of a 2D chart)."""
        if 0 <= index < self.count():
            super().set_current_index(index)

    def set_three(self, three: bool) -> None:
        """Show the axes of a 3D chart, or of a 2D one: Z chosen gives way to X there."""
        if three == self._three:
            return
        self._three = three
        if self.current_index() >= self.count():
            self.set_current_index(0)
        z = self.button(2)
        if z is not None:
            z.setVisible(three)
        self.update()
