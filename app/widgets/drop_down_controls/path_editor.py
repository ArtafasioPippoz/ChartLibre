"""A marker's path: corners placed on a pad (click to add, drag to move), or SVG path data typed or pasted.

The pad shows the path as the chart fills it, and a cross where the data point will be: the middle of the path's
bounding box. A path with curves or several outlines is shown there and edited as text.
"""
from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QKeyEvent, QMouseEvent, QPainter, QPaintEvent, QPalette, QPen, QTransform
from PySide6.QtWidgets import QCheckBox, QHBoxLayout, QLineEdit, QPushButton, QSizePolicy, QVBoxLayout, QWidget

from app.plugin_api.charts import svg_path
from app.utils.i18n import _

#: A navigation arrow: what the pad starts with.
DEFAULT_PATH = "M50,5 L85,95 L50,75 L15,95 Z"
_VIEW = QRectF(0.0, 0.0, 100.0, 100.0)
_SIDE = 180
_REACH = 8.0  # pixels within which a click takes hold of a corner


class PathPad(QWidget):
    """The drawing square. *edited* says the corners changed: on releasing the mouse, not while dragging."""

    edited = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.points: list[tuple[float, float]] = []
        self.closed = True
        self.editable = True
        self._text = ""  # the path shown when it cannot be edited by its corners
        self._view = QRectF(_VIEW)
        self._drag: int | None = None
        self.setFixedHeight(_SIDE)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self._explain()

    def sizeHint(self) -> QSize:  # noqa: N802 - Qt override
        return QSize(_SIDE, _SIDE)

    def load(self, text: str) -> bool:
        """Show the path *text*; False, and nothing changed, when it cannot be read."""
        path = svg_path.parse(text)
        if path is None:
            return False
        found = svg_path.points_of(text)
        self.editable = found is not None
        self.points, self.closed = found if found is not None else ([], self.closed)
        self._text = "" if self.editable else text
        box = path.get_extents()
        if box.x0 >= 0 and box.y0 >= 0 and box.x1 <= 100 and box.y1 <= 100 and max(box.width, box.height) >= 20:
            self._view = QRectF(_VIEW)
        else:  # fitted once, on loading: it stays still while corners are moved
            side = max(box.width, box.height) * 1.25
            self._view = QRectF((box.x0 + box.x1 - side) / 2, (box.y0 + box.y1 - side) / 2, side, side)
        self._drag = None
        self._explain()
        self.update()
        return True

    def clear(self) -> None:
        self.points, self.editable, self._text, self._view, self._drag = [], True, "", QRectF(_VIEW), None
        self._explain()
        self.update()

    def text(self) -> str:
        return svg_path.text_of(self.points, self.closed) if self.editable else self._text

    def area(self) -> QRectF:
        side = min(self.width(), self.height()) - 2
        return QRectF((self.width() - side) / 2, (self.height() - side) / 2, side, side)

    def to_widget(self, x: float, y: float) -> QPointF:
        area, scale = self.area(), self.area().width() / self._view.width()
        return QPointF(area.x() + (x - self._view.x()) * scale, area.y() + (y - self._view.y()) * scale)

    def _to_view(self, position: QPointF) -> tuple[float, float]:
        """The view's coordinates under *position*, kept inside the pad and rounded to a half step in 100."""
        area, view = self.area(), self._view
        step = view.width() / 200

        def one(pixel: float, start: float, low: float, side: float) -> float:
            value = low + (pixel - start) / side * view.width()
            return round(round(min(max(value, low), low + view.width()) / step) * step, 3)

        return (one(position.x(), area.x(), view.x(), area.width()),
                one(position.y(), area.y(), view.y(), area.height()))

    def _near(self, position: QPointF) -> int | None:
        found = [((self.to_widget(*point) - position).manhattanLength(), index) for index, point in
                 enumerate(self.points)]
        distance, index = min(found, default=(None, None))
        return index if distance is not None and distance <= _REACH * 1.5 else None

    def mousePressEvent(self, event: QMouseEvent) -> None:  # noqa: N802 - Qt override
        if not self.editable:
            return
        at = self._near(event.position())
        if event.button() == Qt.MouseButton.RightButton:
            if at is not None:
                self._remove(at)
        elif event.button() == Qt.MouseButton.LeftButton:
            if at is None:
                self.points.append(self._to_view(event.position()))
                at = len(self.points) - 1
            self._drag = at
            self.update()

    def mouseMoveEvent(self, event: QMouseEvent) -> None:  # noqa: N802 - Qt override
        if self._drag is not None:
            self.points[self._drag] = self._to_view(event.position())
            self.update()

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:  # noqa: N802 - Qt override
        if self._drag is not None and event.button() == Qt.MouseButton.LeftButton:
            self._drag = None
            self.edited.emit()

    def keyPressEvent(self, event: QKeyEvent) -> None:  # noqa: N802 - Qt override
        if event.key() in (Qt.Key.Key_Backspace, Qt.Key.Key_Delete) and self.editable and self.points:
            self._remove(len(self.points) - 1)
            return
        super().keyPressEvent(event)

    def _remove(self, index: int) -> None:
        del self.points[index]
        self._drag = None
        self.update()
        self.edited.emit()

    def _explain(self) -> None:
        self.setToolTip(
            _("Click to add a point, drag one to move it, right-click it to remove it. The cross is where the data "
              "point will be.") if self.editable
            else _("A path with curves or several outlines is edited as text. Clear draws a new one by points."))

    def paintEvent(self, _event: QPaintEvent) -> None:  # noqa: N802 - Qt override
        from app.widgets.drop_down_controls.marker_combo import qt_path

        palette, area = self.palette(), self.area()
        ink = palette.color(QPalette.ColorRole.Text)
        faint = QColor(ink)
        faint.setAlpha(30)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.fillRect(area, palette.color(QPalette.ColorRole.Base))
        painter.setPen(QPen(faint, 1.0))
        for step in range(11):
            x, y = area.x() + area.width() * step / 10, area.y() + area.height() * step / 10
            painter.drawLine(QPointF(x, area.y()), QPointF(x, area.bottom()))
            painter.drawLine(QPointF(area.x(), y), QPointF(area.right(), y))
        painter.setClipRect(area)
        path = svg_path.parse(self.text())
        if path is not None:
            scale = area.width() / self._view.width()
            place = QTransform()
            place.translate(area.x(), area.y())
            place.scale(scale, scale)
            place.translate(-self._view.x(), -self._view.y())
            shape = place.map(qt_path(path))
            fill = QColor(palette.color(QPalette.ColorRole.Highlight))
            fill.setAlpha(80)
            painter.setPen(QPen(ink, 1.4))
            painter.setBrush(fill)
            painter.drawPath(shape)
            centre = shape.boundingRect().center()
            painter.setPen(QPen(QColor("#dc2626"), 1.2))
            painter.drawLine(centre + QPointF(-5, 0), centre + QPointF(5, 0))
            painter.drawLine(centre + QPointF(0, -5), centre + QPointF(0, 5))
        elif not self.points:
            painter.setPen(palette.color(QPalette.ColorRole.PlaceholderText))
            painter.drawText(area, Qt.AlignmentFlag.AlignCenter, _("Click to add points"))
        painter.setPen(QPen(palette.color(QPalette.ColorRole.Highlight), 1.5))
        painter.setBrush(palette.color(QPalette.ColorRole.Base))
        for point in self.points:
            painter.drawEllipse(self.to_widget(*point), 3.5, 3.5)


class PathEditor(QWidget):
    """The pad, the path as text, Closed and Clear. *changed* gives the text of a path that can be drawn."""

    changed = Signal(str)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        column = QVBoxLayout(self)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(4)
        self.pad = PathPad(self)
        self.line = QLineEdit(self)
        self.line.setPlaceholderText(_("SVG path, e.g. M0,0 L10,0 L5,8 Z"))
        self.line.setToolTip(_("SVG path data, as in the \"d\" of an SVG file"))
        self.line.setMaxLength(svg_path.MAX_LENGTH)
        self.closed = QCheckBox(_("Closed"), self)
        self.clear = QPushButton(_("Clear"), self)
        row = QHBoxLayout()
        row.addWidget(self.closed, 1)
        row.addWidget(self.clear)
        column.addWidget(self.pad)
        column.addWidget(self.line)
        column.addLayout(row)
        self._typing = QTimer(self)
        self._typing.setSingleShot(True)
        self._typing.setInterval(500)
        self._typing.timeout.connect(self._typed)
        self.line.textEdited.connect(lambda _t: self._typing.start())
        self.line.editingFinished.connect(self._typed)
        self.pad.edited.connect(self._drawn)
        self.closed.toggled.connect(self._close_toggled)
        self.clear.clicked.connect(self._clear)
        self._value = ""
        self.set_text(DEFAULT_PATH)

    def text(self) -> str:
        """The last path that could be drawn ("" after Clear, until there are points enough)."""
        return self._value

    def apply_typed(self) -> None:
        """Take what is in the text field now, without waiting for the pause after typing."""
        self._typed()

    def set_text(self, text: str) -> None:
        """Show *text* without saying it changed; the same text again, or one that cannot be read, changes nothing."""
        text = text.strip()
        if text == self._value or not self.pad.load(text):
            return
        self._typing.stop()
        self._value = text
        self._show_text(text)
        self._follow_pad()

    def _show_text(self, text: str) -> None:
        self.line.setText(text)
        self.line.setCursorPosition(0)
        self.line.setStyleSheet("")

    def _follow_pad(self) -> None:
        self.closed.blockSignals(True)
        self.closed.setChecked(self.pad.closed)
        self.closed.blockSignals(False)
        self.closed.setEnabled(self.pad.editable)

    def _drawn(self) -> None:
        text = self.pad.text()
        self._typing.stop()
        self._show_text(text)
        drawable = svg_path.parse(text) is not None
        self._value = text if drawable else ""
        if drawable:
            self.changed.emit(text)

    def _typed(self) -> None:
        self._typing.stop()
        text = self.line.text().strip()
        if not text or text == self._value:
            return
        if not self.pad.load(text):
            self.line.setStyleSheet("color:#dc2626;")  # not drawable: kept typed, not applied
            return
        self.line.setStyleSheet("")
        self._value = text
        self._follow_pad()
        self.changed.emit(text)

    def _close_toggled(self, closed: bool) -> None:
        self.pad.closed = closed
        self.pad.update()
        self._drawn()

    def _clear(self) -> None:
        self._typing.stop()
        self.pad.clear()
        self._value = ""
        self._show_text("")
        self._follow_pad()
