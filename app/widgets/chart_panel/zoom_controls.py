"""A chart's view - fit, proportional or fixed size - and, at a fixed size, its zoom: fit button, slider, percentage.

Each chart panel makes its own. The window shows the current chart's in the bar that names the chart
(ChartJumpBar.set_zoom); a panel on its own keeps them at the end of its tools' row.
"""
from __future__ import annotations

from collections.abc import Callable

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QActionGroup
from PySide6.QtWidgets import QLabel, QSizePolicy, QSlider, QToolButton, QWidget

from app.styles.style import TidyMenu
from app.styles.widgets import create_toolbar_button
from app.utils.i18n import _
from app.widgets.capsule import Capsule, menu_button
from app.widgets.chart_panel.constants import RESIZE_MODE_CHOICES


class ZoomControls(Capsule):
    """The view's pop-up, then fit, slider, percentage, in a capsule."""

    def __init__(self, parent: QWidget, home: QWidget, on_mode: Callable[[str], None],
                 on_fit: Callable[..., None], range_: tuple[int, int], percent: int) -> None:
        super().__init__(parent, spacing=6)
        #: The chart panel they belong to, and return to when another chart is shown.
        self.home = home
        #: False where the chart has no zoom of its own (it fills the panel): the view's pop-up alone is shown.
        self._fixed: bool = True
        #: Set by the bar that shows them: called when their width changes.
        self.refit: Callable[[], None] | None = None
        #: A control of the window's, first in the capsule while it is in the bar (set_extra).
        self._extra: QWidget | None = None
        row = self.row
        self.mode_button = menu_button(self, name="chartViewMode")
        self.mode_button.setToolTip(_("View"))
        self.mode_button.setAccessibleName(_("View"))
        menu = TidyMenu(self.mode_button)
        choices = QActionGroup(menu)
        self._modes = {}
        for mode, label, tooltip in RESIZE_MODE_CHOICES:
            action = menu.addAction(_(label))
            action.setToolTip(_(tooltip))
            action.setCheckable(True)
            action.triggered.connect(lambda _checked=False, chosen=mode: on_mode(chosen))
            choices.addAction(action)
            self._modes[mode] = action
        self.mode_button.setMenu(menu)
        row.addWidget(self.mode_button)
        self.fit_button: QToolButton = create_toolbar_button(self, "zoom_fit", on_fit, row)
        self.fit_button.setCheckable(True)
        self.fit_button.setObjectName("chartToolButton")
        self.fit_button.setFixedSize(28, 28)
        self.fit_button.setIconSize(QSize(18, 18))
        self.slider = QSlider(Qt.Orientation.Horizontal, self)
        self.slider.setObjectName("chartZoomSlider")
        self.slider.setAccessibleName(_("Zoom"))
        self.slider.setRange(*range_)
        self.slider.setValue(percent)
        self.slider.setSingleStep(5)
        self.slider.setPageStep(25)
        self.slider.setFixedWidth(110)
        self.slider.setTracking(False)
        self.label = QLabel(f"{percent}%", self)
        self.label.setObjectName("chartZoomLabel")
        self.label.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self.label.setMinimumWidth(self.label.fontMetrics().horizontalAdvance(f"{range_[1]}%"))
        row.addWidget(self.slider)
        row.addWidget(self.label)
        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)

    def set_extra(self, widget: QWidget | None) -> None:
        """Put *widget* first in the capsule; None: the one there is taken out (the caller keeps it)."""
        if self._extra is not None:
            self.row.removeWidget(self._extra)
        self._extra = widget
        if widget is not None:
            self.row.insertWidget(0, widget)
            widget.show()

    def set_mode(self, mode: str) -> None:
        """Name the view in use, and tick it in the pop-up."""
        action = self._modes[mode]
        action.setChecked(True)
        self.mode_button.setText(action.text())
        self._fixed = mode == "FIXED"

    def width_for(self, *, slider: bool) -> int:
        """The width asked for, with the slider and its percentage or without."""
        shown: list[int] = [self.mode_button.sizeHint().width()]
        if self._fixed:
            shown.append(self.fit_button.sizeHint().expandedTo(self.fit_button.minimumSize()).width())
            if slider:
                shown += [self.slider.width(), max(self.label.minimumWidth(), self.label.sizeHint().width())]
        margins = 3 + (12 if self._fixed and slider else 3)
        if self._extra is not None:
            shown.append(self._extra.sizeHint().width())
            margins += 7  # its words off the capsule's rounded end
        return sum(shown) + margins + self.row.spacing() * (len(shown) - 1)

    def show_in(self, room: int) -> None:
        """Show what *room* holds: all, or the pop-up and the fit button (the wheel still zooms)."""
        roomy = self._fixed and room >= self.width_for(slider=True)
        self.fit_button.setVisible(self._fixed)
        self.slider.setVisible(roomy)
        self.label.setVisible(roomy)
        self.row.setContentsMargins(10 if self._extra is not None else 3, 2, 12 if roomy else 3, 2)
        self.show()

    def minimumSizeHint(self) -> QSize:
        # Without the slider: it never keeps the window from narrowing.
        return QSize(self.width_for(slider=False), super().minimumSizeHint().height())

    def go_home(self) -> None:
        """Out of the bar, unseen, kept by their panel."""
        self.refit = None
        self.hide()
        self.setParent(self.home)
