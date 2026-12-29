"""The navigation pill on a narrow chart: it scrolls instead of piling its buttons on each other."""

from __future__ import annotations

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QResizeEvent, QWheelEvent
from PySide6.QtWidgets import QHBoxLayout, QScrollArea, QSizePolicy, QToolButton, QWidget

from app.utils.i18n import _

#: How far one press of an arrow moves the strip: two buttons.
_ARROW_STEP = 56


class _PillArea(QScrollArea):
    """A frameless, bar-less area where the wheel, either way, moves sideways."""

    def wheelEvent(self, event: QWheelEvent) -> None:
        delta = event.pixelDelta() if not event.pixelDelta().isNull() else event.angleDelta() / 4
        step = delta.x() if abs(delta.x()) > abs(delta.y()) else delta.y()
        bar = self.horizontalScrollBar()
        bar.setValue(bar.value() - step)
        event.accept()


class NavigationStrip(QWidget):
    """Holds the pill at its full width; when there is less room, arrows at the ends scroll it."""

    def __init__(self, pill: QWidget, parent: QWidget) -> None:
        super().__init__(parent)
        self._pill = pill
        self._area = _PillArea(self)
        self._area.setFrameShape(QScrollArea.Shape.NoFrame)
        self._area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._area.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._area.setWidget(pill)
        # setWidget() makes both paint a background, which would square off the pill.
        self._area.viewport().setAutoFillBackground(False)
        pill.setAutoFillBackground(False)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        self._back = self._arrow(Qt.ArrowType.LeftArrow, -_ARROW_STEP)
        self._forward = self._arrow(Qt.ArrowType.RightArrow, _ARROW_STEP)
        self._back.setAccessibleName(_("Scroll left"))
        self._forward.setAccessibleName(_("Scroll right"))
        layout.addWidget(self._back)
        layout.addWidget(self._area, 1)
        layout.addWidget(self._forward)

        bar = self._area.horizontalScrollBar()
        bar.valueChanged.connect(self._update_arrows)
        bar.rangeChanged.connect(self._update_arrows)
        self.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed)
        self._update_arrows()

    def _arrow(self, direction: Qt.ArrowType, step: int) -> QToolButton:
        button = QToolButton(self)
        button.setArrowType(direction)
        button.setAutoRaise(True)
        button.setFixedWidth(16)
        button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        button.clicked.connect(
            lambda _checked=False: self._area.horizontalScrollBar().setValue(
                self._area.horizontalScrollBar().value() + step
            )
        )
        return button

    def sizeHint(self) -> QSize:
        # A height set on the pill counts: its hint alone does not know it.
        return self._pill.sizeHint().expandedTo(self._pill.minimumSize())

    def minimumSizeHint(self) -> QSize:
        # The two arrows and two buttons.
        return QSize(88, self.sizeHint().height())

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        self._pill.resize(self._pill.sizeHint().width(), self.height())
        overflowing = self.width() < self._pill.sizeHint().width()
        self._back.setVisible(overflowing)
        self._forward.setVisible(overflowing)
        self._update_arrows()

    def _update_arrows(self, *_args: int) -> None:
        bar = self._area.horizontalScrollBar()
        self._back.setEnabled(bar.value() > bar.minimum())
        self._forward.setEnabled(bar.value() < bar.maximum())
