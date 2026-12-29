"""The strip above the chart: back/forward arrows and the current chart's name.

It replaces the chart tabs' own bar, the way a recent Mac app's toolbar
does (Xcode's jump bar, Finder's back/forward): the sidebar lists every
chart, and this strip says which one is showing, steps to the one above or
below, and pops up the whole list from the name. On macOS the empty part
of the strip moves the window, as a native toolbar does.
"""
from __future__ import annotations

from app.styles.style import TidyMenu

from collections.abc import Sequence
from typing import TYPE_CHECKING

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import QMouseEvent, QResizeEvent
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QSizePolicy,
    QToolButton,
    QWidget,
)
from shiboken6 import isValid

from app.styles.icons import symbol_icon
from app.styles.style import IS_MACOS, action_presentation
from app.utils.i18n import _ as tr
from app.widgets.capsule import Capsule, menu_button
from app.widgets.sf_widgets import CAPSULE_HEIGHT, TOOLBAR_HEIGHT

if TYPE_CHECKING:
    from app.widgets.chart_panel.zoom_controls import ZoomControls

#: As tall as its capsules ask for. On macOS the capsules' centre is 26 down, on the line of the traffic lights and of the search, whatever else is in it.
JUMP_BAR_HEIGHT: int = TOOLBAR_HEIGHT
#: How short the chart's name is cut before the zoom slider gives it its room.
_TITLE_MIN_WIDTH: int = 160


def jump_arrow(parent: QWidget, action_id: str, callback, *, tooltip: str = "") -> QToolButton:
    """A back or forward arrow as the charts' bar draws it (chart_previous / chart_next's icon, no frame):
    the one look of "the previous one, the next one" wherever the window has it - Column Info too."""
    icon, text, default_tooltip = action_presentation(action_id)
    button = QToolButton(parent)
    button.setObjectName("chartJumpArrow")
    button.setIcon(icon)
    button.setIconSize(QSize(20, 20))
    button.setAutoRaise(True)
    button.setAccessibleName(text)
    button.setToolTip(tooltip or default_tooltip)
    button.setFixedSize(28, 28)
    button.clicked.connect(callback)
    return button


def arrow_pill(parent: QWidget, previous: QToolButton, following: QToolButton) -> QFrame:
    """The two arrows in one capsule, chevrons with a line between: every "previous, next" of the window."""
    pill = Capsule(parent)
    for button, symbol, theme in ((previous, "chevron.left", "go-previous"), (following, "chevron.right", "go-next")):
        icon = symbol_icon(symbol, theme)
        if not icon.isNull():
            button.setIcon(icon)
        button.setIconSize(QSize(16, 16))
    pill.add(previous)
    pill.add_line(gap=0)
    pill.add(following)
    return pill


class AxisStepper(QWidget):
    """‹ › to the previous and the next axis, drawn as the charts' own arrows: on the Axis, Series and Overlays
    pages, whichever is shown moves the axis of all three."""

    step = Signal(int)  # -1 the previous axis, +1 the next

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(2)
        self._previous = jump_arrow(self, "chart_previous", lambda: self.step.emit(-1), tooltip=tr("Previous axis"))
        self._next = jump_arrow(self, "chart_next", lambda: self.step.emit(1), tooltip=tr("Next axis"))
        row.addWidget(arrow_pill(self, self._previous, self._next))
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)

    def set_position(self, index: int, count: int) -> None:
        """Enable only the arrows that have somewhere to go."""
        self._previous.setEnabled(index > 0)
        self._next.setEnabled(0 <= index < count - 1)


class ChartJumpBar(QFrame):
    """‹ › and a menu button naming the current chart."""

    previous_requested = Signal()
    next_requested = Signal()
    chart_chosen = Signal(int)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("chartJumpBar")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setFixedHeight(JUMP_BAR_HEIGHT)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(10, 0, 10, 0)
        layout.setSpacing(2)

        self._leading = QHBoxLayout()
        self._leading.setContentsMargins(0, 0, 0, 0)
        layout.addLayout(self._leading)
        self._previous = self._arrow("chart_previous", self.previous_requested.emit)
        self._next = self._arrow("chart_next", self.next_requested.emit)
        layout.addWidget(arrow_pill(self, self._previous, self._next))  # one capsule, as the tools' under it
        layout.addSpacing(6)

        self._title = menu_button(self, name="chartJumpTitle")
        self._title.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self._title.setMinimumWidth(60)  # a long name is cut, it never widens the window
        self._name = ""
        self._title.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
        self._title.setToolTip(action_presentation("chart_jump")[2])
        self._menu = TidyMenu(self._title)
        self._title.setMenu(self._menu)
        #: "3 / 12", after the name.
        self._place = QLabel(self)
        self._place.setObjectName("chartJumpPlace")
        self._title.setFixedHeight(CAPSULE_HEIGHT)  # as tall as the arrows' capsule and the tools'
        layout.addWidget(self._title, 0)
        layout.addWidget(self._place, 0)
        layout.addStretch(1)
        #: The current chart's zoom, at the right (set_zoom).
        self._zoom: ZoomControls | None = None
        self._zoom_slot = QHBoxLayout()
        self._zoom_slot.setContentsMargins(0, 0, 0, 0)
        layout.addLayout(self._zoom_slot)

        self.set_charts([], -1)

    def set_leading(self, widget: QWidget) -> None:
        """Put *widget* before the arrows: the window's title strip, while nothing is at the left of the chart."""
        self._leading.addWidget(widget, 0, Qt.AlignmentFlag.AlignTop)
        self._leading.setContentsMargins(0, 0, 10, 0)

    def clear_leading(self) -> None:
        """The room of set_leading given back, its widget gone elsewhere."""
        self._leading.setContentsMargins(0, 0, 0, 0)

    def add_trailing(self, button: QToolButton) -> None:
        """Put *button* at the bar's far end, in a capsule of its own (Chart properties' button)."""
        pill = Capsule(self)
        pill.add(button)
        layout = self.layout()
        assert isinstance(layout, QHBoxLayout)
        layout.addWidget(pill)

    def set_zoom(self, controls: ZoomControls | None) -> None:
        """Show *controls*, the current chart's zoom, at the right; the ones shown before go back to their chart."""
        if self._zoom is not None and not isValid(self._zoom):
            self._zoom = None
        if controls is not self._zoom:
            if self._zoom is not None:
                self._zoom_slot.removeWidget(self._zoom)
                if isValid(self._zoom.home):
                    self._zoom.go_home()
                else:  # their chart is gone
                    self._zoom.hide()
                    self._zoom.deleteLater()
            self._zoom = controls
            if controls is not None:
                self._zoom_slot.addWidget(controls, 0, Qt.AlignmentFlag.AlignVCenter)
                controls.refit = self._fit_zoom
        self._fit_zoom()

    def _fit_zoom(self) -> None:
        """Share the bar's width: a long name is cut first, down to a readable piece; then the slider goes."""
        layout = self.layout()
        assert isinstance(layout, QHBoxLayout)
        zoom = self._zoom if self._zoom is not None and isValid(self._zoom) else None
        self._zoom_slot.setContentsMargins(0, 0, 8 if zoom is not None else 0, 0)
        margins = layout.contentsMargins()
        room = self.width() - margins.left() - margins.right() - (8 if zoom is not None else 0)
        for index in range(layout.count()):
            item = layout.itemAt(index)
            if item.layout() is not self._zoom_slot and item.widget() is not self._title:
                room -= item.sizeHint().width()
            room -= layout.spacing()
        self._title.setText(f"{self._name}  " if self._name else "")
        wanted = self._title.sizeHint().width() if self._name else 0
        if zoom is not None:
            slider = room - zoom.width_for(slider=True) >= min(wanted, _TITLE_MIN_WIDTH)
            zoom.show_in(zoom.width_for(slider=slider))
            room -= zoom.width_for(slider=slider)
        if self._name and room < wanted:
            metrics = self._title.fontMetrics()
            around = wanted - metrics.horizontalAdvance(f"{self._name}  ")
            cut = metrics.elidedText(self._name, Qt.TextElideMode.ElideRight, max(room - around - 12, 0))
            self._title.setText(f"{cut}  ")

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        self._fit_zoom()

    def _arrow(self, action_id: str, callback) -> QToolButton:
        return jump_arrow(self, action_id, callback)

    def set_charts(self, names: Sequence[str], current: int) -> None:
        """Show *names* in the menu and *current* as the title."""
        self._menu.clear()
        for index, name in enumerate(names):
            action = self._menu.addAction(name)
            action.setCheckable(True)
            action.setChecked(index == current)
            action.triggered.connect(lambda _checked=False, i=index: self.chart_chosen.emit(i))
        has_current = 0 <= current < len(names)
        self._name = names[current] if has_current else ""
        self._title.setText(f"{self._name}  " if has_current else "")
        self._title.setAccessibleName(self._name)
        self._title.setVisible(has_current)
        self._place.setText(f"{current + 1} / {len(names)}" if has_current else "")
        self._previous.setEnabled(has_current and current > 0)
        self._next.setEnabled(has_current and current < len(names) - 1)
        self._fit_zoom()  # a longer name may take its room

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if IS_MACOS and event.button() == Qt.MouseButton.LeftButton:
            handle = self.window().windowHandle()
            if handle is not None:
                handle.startSystemMove()
                event.accept()
                return
        super().mousePressEvent(event)
