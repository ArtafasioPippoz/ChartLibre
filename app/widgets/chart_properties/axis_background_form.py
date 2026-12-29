"""The Axis panel's Background: what fills the axis behind its data, and a hatch over it (charts.axis_background)."""
from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from matplotlib import rcParams
from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QComboBox,
    QFileDialog,
    QHBoxLayout,
    QMessageBox,
    QPushButton,
    QSpinBox,
    QWidget,
)

from app.plugin_api.charts import axis_background, watermark
from app.utils.i18n import _
from app.utils.logger import applogger
from app.widgets.drop_down_controls.color_combo import MatplotlibColorCombo, color_preview_icon
from app.widgets.drop_down_controls.hatch_combo import HatchStyleCombo
from app.widgets.sf_widgets import PanelCombo
from app.widgets.inspector import InspectorForm


class AxisBackgroundForm(InspectorForm):
    """Fill, and the rows of the fill chosen; Hatch, and its colour when there is one."""

    #: A picture chosen or removed: it has no field of its own to watch.
    picture_changed = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._picture = ""
        self.fill = self._choices(axis_background.FILLS)
        self.fill.setToolTip(_("What is behind the data of this axis. Default leaves the figure's."))
        self.colour, self.colour2, self.hatch_colour = (MatplotlibColorCombo(self) for _each in range(3))
        self.direction = self._choices(axis_background.DIRECTIONS)
        picture = QWidget(self)
        layout = QHBoxLayout(picture)
        layout.setContentsMargins(0, 0, 0, 0)
        self.choose = QPushButton(_("Choose…"), picture)
        self.choose.setToolTip(_("A picture from a file. It is stored in the project."))
        self.choose.clicked.connect(self._choose_picture)
        self.remove = QPushButton(_("Remove"), picture)
        self.remove.clicked.connect(lambda: self.set_picture(""))
        layout.addWidget(self.choose)
        layout.addWidget(self.remove)
        layout.addStretch(1)
        self.fit = self._choices(axis_background.FITS)
        self.opacity = QSpinBox(self)
        self.opacity.setRange(0, 100)
        self.opacity.setSuffix(" %")
        self.opacity.setValue(100)
        self.hatch = HatchStyleCombo(self)
        self.hatch.setToolTip(_("Lines or dots over the background: / \\ | - + x o O . *, repeated for denser."))
        self._row_of: dict[str, int] = {}
        for name, label, control in (
            ("fill", _("Fill"), self.fill), ("color", _("Color"), self.colour), ("color2", _("Second color"), self.colour2),
            ("direction", _("Direction"), self.direction), ("picture", _("Picture"), picture), ("fit", _("Picture fit"), self.fit),
            ("opacity", _("Opacity"), self.opacity), ("hatch", _("Hatch"), self.hatch),
            ("hatch_color", _("Hatch color"), self.hatch_colour),
        ):
            self._row_of[name] = len(self.rows)
            self.add_row(label, control)
        for control in self.fields():  # the longest colour name would widen the panel
            if isinstance(control, QComboBox):
                control.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
                control.setMinimumContentsLength(10)
        self.fill.currentIndexChanged.connect(self._show_rows)
        self.hatch.currentTextChanged.connect(self._show_rows)
        self.load({})

    def _choices(self, entries: Sequence[tuple[str, str]]) -> QComboBox:
        combo = PanelCombo(self)
        for value, label in entries:
            combo.addItem(_(label), value)
        return combo

    def fields(self) -> tuple[QWidget, ...]:
        """The controls an edit of which is applied."""
        return (self.fill, self.colour, self.colour2, self.direction, self.fit, self.opacity, self.hatch,
                self.hatch_colour)

    def _show_rows(self, *_args: Any) -> None:
        """Only what the fill chosen uses."""
        fill = str(self.fill.currentData() or "")
        shown = {"color": fill in ("color", "gradient"), "color2": fill == "gradient", "direction": fill == "gradient",
                 "picture": fill == "image", "fit": fill == "image", "opacity": fill in ("color", "gradient", "image"),
                 "hatch_color": bool(self.hatch.current_hatch())}
        for name, visible in shown.items():
            self.set_row_visible(self._row_of[name], visible)
        self.remove.setEnabled(bool(self._picture))

    def _choose_picture(self) -> None:
        path, _unused = QFileDialog.getOpenFileName(
            self, _("Choose a picture"), "", _("Pictures (*.png *.jpg *.jpeg *.bmp *.gif *.tif *.tiff)"))
        if not path:
            return
        try:
            picture = watermark.encode_picture(path)
        except (OSError, ValueError) as error:
            applogger.warning("Cannot read the picture %s: %s", path, error)
            QMessageBox.warning(self, _("Background"), _("This file cannot be read as a picture."))
            return
        self.set_picture(picture)

    def set_picture(self, picture: str) -> None:
        self._picture = picture
        self._show_rows()
        self.picture_changed.emit()

    @staticmethod
    def _show_colour(combo: MatplotlibColorCombo, stored: Any, fallback: str) -> None:
        colour = str(stored or fallback)
        if not (combo.set_current_hex(colour) or combo.set_current_name(colour)):
            combo.addItem(color_preview_icon(colour), colour, colour)  # one of its own: listed, so it is kept
            combo.setCurrentIndex(combo.count() - 1)

    def load(self, options: dict[str, Any]) -> None:
        for combo, key in ((self.fill, "backdrop_fill"), (self.direction, "backdrop_direction"),
                           (self.fit, "backdrop_fit")):
            combo.setCurrentIndex(max(0, combo.findData(str(options.get(key) or ""))))
        face = str(rcParams["axes.facecolor"])
        self._show_colour(self.colour, options.get("backdrop_color"), "white" if face == "none" else face)
        self._show_colour(self.colour2, options.get("backdrop_color2"), "lightsteelblue")
        self._show_colour(self.hatch_colour, options.get("backdrop_hatch_color"), "lightgray")
        alpha = options.get("backdrop_alpha")
        self.opacity.setValue(100 if alpha is None else round(100 * float(alpha)))
        self.hatch.set_current_hatch(str(options.get("backdrop_hatch") or ""))
        self._picture = str(options.get("backdrop_image") or "")
        self._show_rows()

    def values(self) -> dict[str, Any]:
        """The options to store; None removes one, so an axis left at Default stores nothing. The picture stays
        stored while another fill is tried."""
        fill = str(self.fill.currentData() or "")
        hatch = self.hatch.current_hatch()
        coloured, blended = fill in ("color", "gradient"), fill == "gradient"
        return {
            "backdrop_fill": fill or None,
            "backdrop_color": self.colour.current_hex() if coloured else None,
            "backdrop_color2": self.colour2.current_hex() if blended else None,
            "backdrop_direction": self.direction.currentData() if blended else None,
            "backdrop_image": self._picture or None,
            "backdrop_fit": self.fit.currentData() if fill == "image" else None,
            "backdrop_alpha": self.opacity.value() / 100 if fill not in ("", "none") and self.opacity.value() < 100 else None,
            "backdrop_hatch": hatch or None,
            "backdrop_hatch_color": self.hatch_colour.current_hex() if hatch else None,
        }
