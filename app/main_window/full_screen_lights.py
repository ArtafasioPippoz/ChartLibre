"""The window's three buttons in full screen, where macOS hides its own until the pointer is at the top edge."""
from __future__ import annotations

from collections.abc import Callable

from PySide6.QtCore import QEvent, QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPaintEvent, QPen
from PySide6.QtWidgets import QAbstractButton, QWidget

from app.utils.i18n import _

#: AppKit's own measures in a window with a toolbar: a 14 point circle every 23, the first 19 from the edge.
LIGHT_SIZE, LIGHT_STEP, LIGHTS_LEFT = 14, 23, 19


class _Light(QAbstractButton):
    def __init__(self, parent: QWidget, kind: str, colour: str, name: str) -> None:
        super().__init__(parent)
        self._kind, self._colour = kind, colour
        self.setFixedSize(LIGHT_SIZE, LIGHT_SIZE)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setCursor(Qt.CursorShape.ArrowCursor)
        self.setAccessibleName(name)

    def paintEvent(self, event: QPaintEvent) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        colour = QColor(self._colour) if self.isEnabled() else QColor(128, 128, 128, 90)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(colour.darker(120) if self.isDown() else colour)
        painter.drawEllipse(QRectF(self.rect()))
        if not (self.isEnabled() and self.parentWidget().underMouse()):
            return
        painter.setPen(QPen(QColor(0, 0, 0, 150), 1.5, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        if self._kind == "close":
            painter.drawLine(QPointF(4.5, 4.5), QPointF(9.5, 9.5))
            painter.drawLine(QPointF(9.5, 4.5), QPointF(4.5, 9.5))
        else:  # two corners pointing at each other: back to a window
            painter.drawPolyline([QPointF(3.6, 6.2), QPointF(6.2, 6.2), QPointF(6.2, 3.6)])
            painter.drawPolyline([QPointF(10.4, 7.8), QPointF(7.8, 7.8), QPointF(7.8, 10.4)])


class FullScreenLights(QWidget):
    """Close, minimize (off, as macOS has it in full screen) and back to a window."""

    def __init__(self, parent: QWidget, on_close: Callable[[], object], on_leave: Callable[[], object]) -> None:
        super().__init__(parent)
        self.setFixedSize(LIGHT_SIZE + 2 * LIGHT_STEP, LIGHT_SIZE)
        self.close_light = _Light(self, "close", "#ff5f57", _("Close"))
        self.minimize_light = _Light(self, "minimize", "#febc2e", _("Minimize"))
        self.minimize_light.setEnabled(False)
        self.leave_light = _Light(self, "leave", "#28c840", _("Maximize"))
        for place, light in enumerate((self.close_light, self.minimize_light, self.leave_light)):
            light.move(place * LIGHT_STEP, 0)
        self.close_light.clicked.connect(lambda: on_close())
        self.leave_light.clicked.connect(lambda: on_leave())
        self.hide()

    def event(self, event: QEvent) -> bool:
        if event.type() in (QEvent.Type.Enter, QEvent.Type.Leave):  # the glyphs come with the pointer, on all three
            for light in (self.close_light, self.minimize_light, self.leave_light):
                light.update()
        return super().event(event)
