"""A series' line and its markers, each edited by a class of its own: LineStyleEditor and MarkerStyleEditor.

Each is one block of the Series properties, shown as the series' Draw as says (set_mode): with the style's
shape (Default: the shape's row hidden), with the one chosen, or not at all. Each reads the series' style with load()
and gives back what to store with values(); a value is None when the key is to be removed. value_changed is
emitted on every edit, so the panel applies it as it does for its other controls.

A stored value the lists cannot show ("dashed", "C0", a value written elsewhere) is kept and given back for as
long as its field is left as it was loaded: writing the field's own reading back on an edit of another field
changed the series (issue #6).
"""
from __future__ import annotations

from collections.abc import Callable, Mapping
from typing import Any

from matplotlib import rcParams
from matplotlib.colors import to_hex
from PySide6.QtCore import QPointF, Qt, Signal
from PySide6.QtGui import QColor, QIcon, QPainter, QPaintEvent, QPen, QPolygonF
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QFormLayout,
    QLabel,
    QSizePolicy,
    QSpinBox,
    QWidget,
)

from app.plugin_api.charts import dashes, markers
from app.plugin_api.charts.kwarg_spec import DEFAULT
from app.plugin_api.charts.marker_rotation import RADIANS, SCALED, UP
from app.utils.i18n import _
from app.widgets.drop_down_controls.color_combo import (
    DEFAULT_COLOR_LABEL,
    MatplotlibColorCombo,
)
from app.widgets.drop_down_controls.line_combo import LineStyleCombo
from app.widgets.drop_down_controls.marker_combo import MarkerStyleCombo
from app.widgets.drop_down_controls.style_chooser import SYMBOLS, StyleChooser


def _is_default(value: Any) -> bool:
    return isinstance(value, str) and value.strip().lower() == DEFAULT


def _unset(value: Any) -> bool:
    """Absent or "": what a series' style leaves to the chart."""
    return value is None or (isinstance(value, str) and not value.strip())


def _without(combo: QComboBox, *values: str) -> None:
    """Take *values*' entries out of *combo*: the block's Default and None boxes say them (issue #43), and
    Default picked in the box turned the whole block to Default."""
    for value in values:
        index = combo.findData(value)
        if index >= 0:
            combo.removeItem(index)


def _drawn_or(value: str, fallback: str) -> str:
    """*value* (an rcParam), or *fallback* when it draws nothing."""
    return value if value.strip().lower() not in ("", "none") else fallback


def _tenths(value: float) -> int:
    """A one-decimal spin box's value as the number its stored value is kept against (_StyleEditor._keep)."""
    return round(value * 10)


def _number(value: Any, fallback: float = 0.0) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return fallback


def _colour_combo(parent: QWidget) -> MatplotlibColorCombo:
    return MatplotlibColorCombo(parent, include_none=True, none_label=DEFAULT_COLOR_LABEL)  # untranslated, as the combos beside it


def _set_colour(combo: MatplotlibColorCombo, value: str) -> None:
    if not (value and (combo.set_current_hex(value) or combo.set_current_name(value))):
        combo.setCurrentIndex(0)


#: How a block draws, as Series properties' Draw as sets it (issue #43): the style's own shape (Default), the one
#: chosen in its box, or none - the block then hidden.
DRAWN, NONE = "drawn", "none"


class _StyleEditor(QWidget):
    """The shared part: how the block draws (DEFAULT, DRAWN or NONE, set by Draw as), a form whose rows show for
    it, the stored-while-untouched values."""

    value_changed = Signal()
    #: The key of the block's shape: "linestyle", "marker".
    SHAPE = ""

    def __init__(self, parent: QWidget | None) -> None:
        super().__init__(parent)
        self._loading = False
        self._kept: dict[str, tuple[Any, int]] = {}  # key -> (stored value, the combo index it showed as)
        self.mode = DRAWN
        #: The chart draws the style's shape when the series leaves it unset (absent or ""): read as Default, and
        #: kept so; nothing drawn is "none" (SeriesStylesUnsetDrawn - an Interaction Plot, a Box Plot).
        self.unset_drawn = False
        self.form = QFormLayout(self)
        # The fields take the row's width (the macOS default leaves them at their natural size), labels on the left.
        self.form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
        self.form.setLabelAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        self.form.setContentsMargins(0, 4, 0, 4)
        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Minimum)
        self.form.setVerticalSpacing(10)
        # Said above the fields where the chart does not draw what they set (set_ignored).
        self.ignored_note = QLabel(self)
        self.ignored_note.setWordWrap(True)
        self.ignored_note.setProperty("muted", True)
        self.form.addRow(self.ignored_note)
        self.form.setRowVisible(self.ignored_note, False)
        self._fields: list[QWidget] = []
        self._shape_row: QWidget | None = None  # the shape's chooser: shown only for a shape of its own

    # -- building
    def _row(self, label: str, widget: QWidget) -> None:
        if isinstance(widget, (QDoubleSpinBox, QSpinBox)) or hasattr(widget, "setCurrentIndex"):
            widget.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.form.addRow(label, widget) if label else self.form.addRow(widget)
        self._fields.append(widget)

    def _emit(self, *_args: Any) -> None:
        if not self._loading:
            self.value_changed.emit()

    # -- kept values
    def _keep(self, key: str, raw: Any, index: int) -> None:
        self._kept[key] = (raw, index)

    def _kept_or(self, key: str, index: int, current: Any) -> Any:
        kept = self._kept.get(key)
        return kept[0] if kept is not None and index == kept[1] else current

    def set_ignored(self, note: str) -> None:
        """Show *note*, saying the chart does not draw what the editor sets; "" for a chart that does."""
        self.ignored_note.setText(note)
        self.form.setRowVisible(self.ignored_note, bool(note))
        self.updateGeometry()

    # -- how it draws
    def mode_of(self, style: Mapping[str, Any]) -> str:
        """DEFAULT, NONE (absent, "" or "none": nothing drawn) or DRAWN, as *style* has the block's shape."""
        raw = style.get(self.SHAPE)
        if _is_default(raw) or (self.unset_drawn and _unset(raw)):
            return DEFAULT
        if raw is None or (isinstance(raw, str) and raw.strip().lower() in ("", "none")):
            return NONE
        return DRAWN

    def set_mode(self, mode: str, *, chosen: bool = True) -> None:
        """Draw as *mode*. *chosen* (Draw as picked): the shape is the one the block shows now - else a stored one
        is kept as long as the block was not touched."""
        if mode == self.mode:
            return
        self.mode = mode
        if chosen:
            self._kept.pop(self.SHAPE, None)
        self.update_fields()
        if chosen:
            self._emit()

    def _shape(self, none: str, current: Any) -> Any:
        """The shape to store: Default's, none - as it was written when it was loaded so ("", "None", absent) -,
        else the box's."""
        kept = self._kept.get(self.SHAPE)
        if self.mode == DEFAULT:
            # Unset where that draws the style's shape: left unset.
            return kept[0] if kept is not None and self.unset_drawn and _unset(kept[0]) else DEFAULT
        if self.mode == NONE:
            raw = kept[0] if kept is not None else none
            if self.unset_drawn and _unset(raw):
                return none  # unset draws there
            return raw if raw is None or (isinstance(raw, str) and raw.strip().lower() in ("", "none")) else none
        return self._kept_or(self.SHAPE, self.combo.currentIndex(), current)

    def update_fields(self) -> None:
        """NONE hides the block's rows, DEFAULT its shape's (the style says it)."""
        for widget in self._fields:
            self.form.setRowVisible(widget, self.mode != NONE)
        if self._shape_row is not None:
            self.form.setRowVisible(self._shape_row, self.mode == DRAWN)
        self.updateGeometry()  # the card around it takes the new height at once

    def load(self, style: Mapping[str, Any]) -> None:
        self._loading = True
        try:
            self._kept.clear()
            self._load(style)
            self.mode = self.mode_of(style)
            self.update_fields()
        finally:
            self._loading = False

    def clear(self) -> None:
        self.load({})

    def _load(self, style: Mapping[str, Any]) -> None:
        raise NotImplementedError

    def values(self) -> dict[str, Any]:
        raise NotImplementedError


class LinePreview(QWidget):
    """A short line with two corners, drawn as the series' line will be: pattern, width, colour, ends, corners.

    *read* gives the five as the editor stores them; what is left empty is drawn as the style sheet has it.
    """

    _CAPS = {"butt": Qt.PenCapStyle.FlatCap, "round": Qt.PenCapStyle.RoundCap,
             "projecting": Qt.PenCapStyle.SquareCap}
    _JOINS = {"miter": Qt.PenJoinStyle.MiterJoin, "round": Qt.PenJoinStyle.RoundJoin,
              "bevel": Qt.PenJoinStyle.BevelJoin}

    def __init__(self, read: Callable[[], tuple[str, float, str, str, str]], parent: QWidget) -> None:
        super().__init__(parent)
        self._read = read
        self.setObjectName("linePreview")
        self.setFixedHeight(48)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setAccessibleName(_("Preview of the line"))

    def pen(self) -> QPen | None:
        """The pen the preview draws with; None when the series has no line."""
        style, width, colour, cap, join = self._read()
        pattern = dashes.on_off(style)
        if pattern is None:
            return None
        if not colour:  # the first colour of the style's cycle
            colour = rcParams["axes.prop_cycle"].by_key().get("color", ["C0"])[0]
        points = width or float(rcParams["lines.linewidth"])
        pen = QPen(QColor(to_hex(colour)))
        # Points on a 96 dpi screen, twice as large: a thin line's ends and corners can be told apart; capped.
        pen.setWidthF(min(16.0, max(1.0, 2 * points * 96 / 72)))
        kind = "dash" if pattern else "solid"
        cap = cap or str(getattr(rcParams[f"lines.{kind}_capstyle"], "value", rcParams[f"lines.{kind}_capstyle"]))
        join = join or str(getattr(rcParams[f"lines.{kind}_joinstyle"], "value", rcParams[f"lines.{kind}_joinstyle"]))
        pen.setCapStyle(self._CAPS.get(cap, Qt.PenCapStyle.FlatCap))
        pen.setJoinStyle(self._JOINS.get(join, Qt.PenJoinStyle.RoundJoin))
        pen.setMiterLimit(10)
        if pattern:
            pen.setDashPattern([max(0.01, step) for step in pattern])
        return pen

    def paintEvent(self, _event: QPaintEvent) -> None:  # noqa: N802 - Qt override
        pen = self.pen()
        if pen is None:
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(pen)
        # A step: its two right-angled corners show the Corners choice (an open bend drew Sharp and Round alike),
        # its two ends the Ends one.
        width, low, high, middle = self.width(), self.height() - 12, 12, self.width() * 0.5
        painter.drawPolyline(QPolygonF([QPointF(14, low), QPointF(middle, low), QPointF(middle, high),
                                        QPointF(width - 14, high)]))
        painter.end()


class LineStyleEditor(_StyleEditor):
    """The series' line: style (Standard or Custom), width, ends and corners, and a preview of it. Its colour, the
    series', is shown by Series properties beside Draw as: colour_combo, not a row of this form."""

    SHAPE = "linestyle"

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.combo = LineStyleCombo(self)
        _without(self.combo, DEFAULT, "none")  # Draw as says them
        self.chooser = StyleChooser(self.combo, is_custom=dashes.is_custom, select=self.combo.set_current_linestyle,
                                    hint=_("e.g. ..--  or  -- . --  or  (0, (5, 2, 1, 2))"), parent=self)
        # Line width in points; the minimum is "Default" (the style's), stored as nothing.
        self.width_spin = QDoubleSpinBox(self)
        self.width_spin.setRange(0.0, 50.0)
        self.width_spin.setDecimals(1)
        self.width_spin.setSingleStep(0.25)
        self.width_spin.setSpecialValueText(_("Default"))
        self.width_spin.setToolTip(_("Line width in points. Default leaves it to the style."))
        self.colour_combo = _colour_combo(self)
        self.colour_combo.setToolTip(_("The series' colour, of its line and its markers. Default takes the "
                                       "palette's colour of its place."))
        # How a line and its dashes end, and how it turns; Default leaves both to the style.
        self.cap_combo = self._choice((_("Flat"), "butt"), (_("Round"), "round"), (_("Projecting"), "projecting"))
        self.join_combo = self._choice((_("Sharp"), "miter"), (_("Round"), "round"), (_("Bevelled"), "bevel"))
        # Joined by steps: where each step rises, before, in the middle of or after the interval.
        self.step_combo = self._choice((_("Before"), "steps-pre"), (_("In the middle"), "steps-mid"),
                                       (_("After"), "steps-post"))
        self.fill_check = QCheckBox(_("Closed and filled"), self)
        self.fill_check.setToolTip(_("Fill the shape the points draw, in the order of the rows, closed."))
        self.preview = LinePreview(self._drawn, self)
        self._row(_("Style"), self.chooser)
        self._shape_row = self.chooser
        self._row(_("Width"), self.width_spin)
        self._row(_("Ends"), self.cap_combo)
        self._row(_("Corners"), self.join_combo)
        self._row(_("Steps"), self.step_combo)
        self._row(_("Shape"), self.fill_check)
        self._row("", self.preview)
        self.combo.currentIndexChanged.connect(self._emit)
        self.width_spin.valueChanged.connect(self._emit)
        self.colour_combo.currentIndexChanged.connect(self._emit)
        self.cap_combo.currentIndexChanged.connect(self._emit)
        self.join_combo.currentIndexChanged.connect(self._emit)
        self.step_combo.currentIndexChanged.connect(self._emit)
        self.fill_check.toggled.connect(self._emit)

    def _choice(self, *entries: tuple[str, str]) -> QComboBox:
        combo = QComboBox(self)
        combo.addItem(_("Default"), "")
        for label, value in entries:
            combo.addItem(label, value)
        return combo

    def _drawn(self) -> tuple[str, float, str, str, str]:
        style = (str(rcParams["lines.linestyle"]) if self.mode == DEFAULT
                 else str(self.combo.current_linestyle() or "-"))
        return (style, self.width_spin.value(), self.colour(),
                str(self.cap_combo.currentData() or ""), str(self.join_combo.currentData() or ""))

    def _emit(self, *args: Any) -> None:
        self.preview.update()
        super()._emit(*args)

    def update_fields(self) -> None:
        super().update_fields()
        self.preview.update()

    def _load(self, style: Mapping[str, Any]) -> None:
        # Absent is not Default: absent means "no line" (a scatter's markers only), Default "the style's line".
        raw = style.get("linestyle")
        text = raw.strip() if isinstance(raw, str) else None
        if text is None or text.lower() in ("", "none", DEFAULT):  # Draw as says these: the box a line drawn
            text = _drawn_or(str(rcParams.get("lines.linestyle", "-") or ""), "-")
        self.combo.set_current_linestyle(text)  # a pattern of its own gets its entry (charts.dashes)
        index = self.combo.findData(text)
        self.combo.setCurrentIndex(index if index >= 0 else 0)
        self._keep("linestyle", raw, self.combo.currentIndex())
        self.chooser.sync()
        self.width_spin.setValue(max(0.0, _number(style.get("linewidth"))))
        colour = style.get("color", "")
        _set_colour(self.colour_combo, str(colour or ""))
        self._keep("color", colour, self.colour_combo.currentIndex())
        for key, combo in (("line_cap", self.cap_combo), ("line_join", self.join_combo), ("drawstyle", self.step_combo)):
            raw_end = style.get(key)
            combo.setCurrentIndex(max(0, combo.findData(str(raw_end or "").strip().lower())))
            self._keep(key, raw_end, combo.currentIndex())
        self.fill_check.setChecked(bool(style.get("fill_shape")))

    def colour(self) -> str:
        """The series' colour as chosen ("" for the palette's)."""
        return self.colour_combo.current_hex().strip()

    def values(self) -> dict[str, Any]:
        colour = self._kept_or("color", self.colour_combo.currentIndex(), self.colour())
        return {"linestyle": self._shape("none", str(self.combo.current_linestyle() or "-")),
                "linewidth": self.width_spin.value() or None,
                "color": colour if colour is not None else "",
                "fill_shape": self.fill_check.isChecked() or None,
                **{key: self._kept_or(key, combo.currentIndex(), combo.currentData() or None)
                   for key, combo in (("line_cap", self.cap_combo), ("line_join", self.join_combo),
                                      ("drawstyle", self.step_combo))}}


class MarkerStyleEditor(_StyleEditor):
    """The series' markers: their type (the marker, saved ones too), size, every n-th point, fill and edge."""

    SHAPE = "marker"

    def __init__(self, parent: QWidget | None = None, *, repo: Callable[[], Any] | None = None) -> None:
        super().__init__(parent)
        self.combo = MarkerStyleCombo(self)
        _without(self.combo, DEFAULT, "")  # Draw as says them
        self.chooser = StyleChooser(self.combo, is_custom=markers.is_custom, select=self.combo.set_current_marker,
                                    hint=_("e.g. ★  or  $\\clubsuit$  or  (5, 1, 0)"), symbols=SYMBOLS,
                                    pictures=repo, shapes=True, paths=True, library=repo, parent=self)
        # Points, as matplotlib's markersize; the minimum is "Default" (the style's), stored as nothing.
        self.size_spin = QDoubleSpinBox(self)
        self.size_spin.setRange(0.0, 1000.0)
        self.size_spin.setDecimals(1)
        self.size_spin.setSingleStep(0.5)
        self.size_spin.setSpecialValueText(_("Default"))
        self.size_spin.setToolTip(_("Marker size in points. Default leaves it to the style."))
        # A marker on every n-th point only (matplotlib's markevery): dense lines stay readable.
        self.every_spin = QSpinBox(self)
        self.every_spin.setRange(1, 100000)
        self.every_spin.setSpecialValueText(_("Every point"))
        self.every_spin.setSuffix(_(" points"))
        self.every_spin.setToolTip(_("Draw a marker on every n-th point only; the line still joins them all."))
        # The markers' fill: the series' colour (stored as nothing), or one of their own.
        self.colour_combo = MatplotlibColorCombo(self, include_none=True, none_label=_("Same as the series"))
        # The markers' edge: Default leaves it to the chart and the style; Same as the fill follows the fill, whatever
        # colours it (issue #43), stored as matplotlib's "face"; or a colour; and its width in points.
        self.edge_combo = _colour_combo(self)
        self.edge_combo.insertItem(1, QIcon(), _("Same as the fill"), markers.FACE)
        self.edge_spin = QDoubleSpinBox(self)
        self.edge_spin.setRange(-0.25, 50.0)  # the minimum is "Default"; 0 draws no edge
        self.edge_spin.setDecimals(2)
        self.edge_spin.setSingleStep(0.25)
        self.edge_spin.setSpecialValueText(_("Default"))
        self.edge_spin.setValue(self.edge_spin.minimum())
        self.edge_spin.setToolTip(_("Width of the markers' edge in points: 0 draws none. Default leaves it to "
                                    "the style."))
        # Markers turned by an angle (charts.marker_rotation): only where the chart turns them (set_turnable).
        self.angle_spin = QDoubleSpinBox(self)
        self.angle_spin.setRange(-360.0, 360.0)
        self.angle_spin.setDecimals(1)
        self.angle_spin.setSingleStep(15.0)
        self.angle_spin.setToolTip(_("Turn every marker by this angle; a column in the \"rotation\" role takes its "
                                     "place."))
        self.units_combo = QComboBox(self)
        for key, label in (("", _("Degrees")), (RADIANS, _("Radians")), (SCALED, _("Scaled"))):
            self.units_combo.addItem(label, key)
        self.units_combo.setToolTip(_("How the angles read. Scaled: the column's lowest to highest value over one "
                                      "full turn."))
        self.zero_combo = QComboBox(self)
        for key, label in (("", _("Right ↺")), (UP, _("Up ↻"))):
            self.zero_combo.addItem(label, key)
        self.zero_combo.setToolTip(_("Where an angle of 0 points: right, counting counterclockwise, or up, counting "
                                     "clockwise as a compass does."))
        self._turnable = False
        self._row(_("Type"), self.chooser)
        self._shape_row = self.chooser
        self._row(_("Size"), self.size_spin)
        self._row(_("Mark every"), self.every_spin)
        self._row(_("Fill"), self.colour_combo)
        self._row(_("Edge"), self.edge_combo)
        self._row(_("Width"), self.edge_spin)  # the edge's
        self._row(_("Angle"), self.angle_spin)
        self._row(_("Units"), self.units_combo)
        self._row(_("Zero"), self.zero_combo)
        for signal in (self.angle_spin.valueChanged, self.units_combo.currentIndexChanged,
                       self.zero_combo.currentIndexChanged, self.edge_combo.currentIndexChanged,
                       self.edge_spin.valueChanged, self.combo.currentIndexChanged, self.size_spin.valueChanged,
                       self.every_spin.valueChanged, self.colour_combo.currentIndexChanged):
            signal.connect(self._emit)

    def set_turnable(self, turnable: bool) -> None:
        """Show the rotation rows: for a chart that turns its markers (it has the "rotation" role)."""
        self._turnable = turnable
        self.update_fields()

    def update_fields(self) -> None:
        super().update_fields()
        shown = self._turnable and self.mode != NONE
        for widget in (self.angle_spin, self.units_combo, self.zero_combo):
            self.form.setRowVisible(widget, shown)

    def _load(self, style: Mapping[str, Any]) -> None:
        raw = style.get("marker")
        text = raw.strip() if isinstance(raw, str) else None
        if text is None or text.lower() in ("", "none", DEFAULT):  # Draw as says these: the box a marker drawn
            text = _drawn_or(str(rcParams.get("lines.marker", "") or ""), "o")
        self.combo.set_current_marker(text)  # a marker of its own gets its entry (charts.markers)
        index = self.combo.findData(text)
        self.combo.setCurrentIndex(index if index >= 0 else 0)
        self._keep("marker", raw, self.combo.currentIndex())
        self.chooser.sync()
        self.size_spin.setValue(max(0.0, _number(style.get("markersize"))))
        self.every_spin.setValue(max(1, int(_number(style.get("markevery"), 1.0))))
        colour = str(style.get("markercolor") or "")
        _set_colour(self.colour_combo, colour)
        self._keep("markercolor", colour or None, self.colour_combo.currentIndex())
        edge = str(style.get("markeredgecolor") or "")
        if edge.strip().lower() == markers.FACE:
            self.edge_combo.set_current_value(markers.FACE)
        else:
            _set_colour(self.edge_combo, edge)
        self._keep("markeredgecolor", edge or None, self.edge_combo.currentIndex())
        width = style.get("markeredgewidth")
        self.edge_spin.setValue(self.edge_spin.minimum() if width is None else max(0.0, _number(width)))
        angle = style.get("marker_rotation")
        self.angle_spin.setValue(_number(angle))
        self._keep("marker_rotation", angle, _tenths(self.angle_spin.value()))
        for key, combo in (("rotation_units", self.units_combo), ("rotation_zero", self.zero_combo)):
            stored = style.get(key)
            combo.setCurrentIndex(max(0, combo.findData(str(stored or "").strip().lower())))
            self._keep(key, stored, combo.currentIndex())

    def values(self) -> dict[str, Any]:
        return {
            "marker": self._shape("none", str(self.combo.current_marker() or "")),
            "markersize": self.size_spin.value() or None,
            "markevery": self.every_spin.value() if self.every_spin.value() > 1 else None,
            "markercolor": self._kept_or("markercolor", self.colour_combo.currentIndex(),
                                         self.colour_combo.current_hex().strip() or None),
            "markeredgecolor": self._kept_or("markeredgecolor", self.edge_combo.currentIndex(),
                                             self.edge_combo.current_hex().strip() or None),
            "markeredgewidth": self.edge_spin.value() if self.edge_spin.value() >= 0 else None,
            # An angle left as it was shown keeps its stored value (more decimals, or past a turn).
            "marker_rotation": self._kept_or("marker_rotation", _tenths(self.angle_spin.value()),
                                             self.angle_spin.value() or None),
            **{key: self._kept_or(key, combo.currentIndex(), combo.currentData() or None)
               for key, combo in (("rotation_units", self.units_combo), ("rotation_zero", self.zero_combo))},
        }


class BarPictureEditor(QWidget):
    """A bar series drawn as a picture of the project: which one, and the unit of a pictogram.

    "None" keeps the plain bars. With a picture and a unit of 0 it is stretched over each bar; a unit N makes a
    pictogram, one picture standing for N. Stored as the series' bar_picture and picture_unit (picture_markers.draw_bars).
    """

    value_changed = Signal()

    def __init__(self, parent: QWidget | None = None, *, repo: Callable[[], Any] | None = None) -> None:
        super().__init__(parent)
        self._repo = repo or (lambda: None)
        self._loading = False
        form = QFormLayout(self)
        form.setContentsMargins(0, 4, 0, 4)
        form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
        self.picture = QComboBox(self)
        self.picture.setToolTip(_("A picture of the project (Project > Pictures) drawn instead of the plain bars."))
        self.unit = QDoubleSpinBox(self)
        self.unit.setRange(0.0, 1e12)
        self.unit.setDecimals(4)
        self.unit.setSpecialValueText(_("Stretched"))
        self.unit.setToolTip(_("Stretched: one picture over each bar. A number N: a pictogram, one picture "
                               "stands for N and the last is cut to the fraction."))
        form.addRow(_("Picture"), self.picture)
        form.addRow(_("One picture ="), self.unit)
        self.picture.currentIndexChanged.connect(self._changed)
        self.unit.valueChanged.connect(self._changed)

    def _changed(self, *_args: Any) -> None:
        if not self._loading:
            self.unit.setEnabled(bool(self.picture.currentData()))
            self.value_changed.emit()

    def load(self, style: Mapping[str, Any]) -> None:
        self._loading = True
        try:
            names = []
            repo = self._repo()
            if repo is not None and hasattr(repo, "image_names"):
                names = list(repo.image_names())
            chosen = str(style.get("bar_picture", "") or "")
            if chosen and chosen not in names:
                names.append(chosen)  # a name the project no longer has stays shown, so it is not lost silently
            self.picture.clear()
            self.picture.addItem(_("None"), "")
            for name in names:
                self.picture.addItem(name, name)
            self.picture.setCurrentIndex(max(0, self.picture.findData(chosen)))
            try:
                self.unit.setValue(float(style.get("picture_unit", 0.0) or 0.0))
            except (TypeError, ValueError):
                self.unit.setValue(0.0)
            self.unit.setEnabled(bool(chosen))
        finally:
            self._loading = False

    def clear(self) -> None:
        self.load({})

    def values(self) -> dict[str, Any]:
        """The keys to store; None removes one."""
        chosen = str(self.picture.currentData() or "")
        return {"bar_picture": chosen or None,
                "picture_unit": float(self.unit.value()) if chosen and self.unit.value() > 0 else None}
