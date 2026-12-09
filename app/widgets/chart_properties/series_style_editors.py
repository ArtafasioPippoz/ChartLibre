"""A series' line and its markers, each edited by a class of its own: LineStyleEditor and MarkerStyleEditor.

Each is one block of the Series properties: "Default (the axis style)" first - ticked, the block folds to that
one line and the series keeps nothing of its own -, then its fields. Each reads the series' style with load()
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
    QHBoxLayout,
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


class _StyleEditor(QWidget):
    """The shared part: the Default box, a form whose rows fold, the stored-while-untouched values."""

    value_changed = Signal()

    def __init__(self, parent: QWidget | None, *, none_label: str = "") -> None:
        super().__init__(parent)
        self._loading = False
        self._kept: dict[str, tuple[Any, int]] = {}  # key -> (stored value, the combo index it showed as)
        self.form = QFormLayout(self)
        # The fields take the row's width (the macOS default leaves them at their natural size), labels on the left.
        self.form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
        self.form.setLabelAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        # A little room above and below: folded to its check box, the macOS box (with its focus ring) was cut.
        self.form.setContentsMargins(0, 4, 0, 4)
        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Minimum)
        self.form.setVerticalSpacing(10)
        # Said above the fields where the chart does not draw what they set (set_ignored).
        self.ignored_note = QLabel(self)
        self.ignored_note.setWordWrap(True)
        self.ignored_note.setProperty("muted", True)
        self.form.addRow(self.ignored_note)
        self.form.setRowVisible(self.ignored_note, False)
        self.default_check = QCheckBox(_("Default (the axis style)"), self)
        self.default_check.toggled.connect(self._default_toggled)
        # The block turned off in one click - No line, No marker (issue #43) - where the subclass names it: on the
        # Default box's line, the two being one choice or the other.
        self.none_check = QCheckBox(none_label, self)
        self.none_check.toggled.connect(self._none_toggled)
        if none_label:
            choices = QHBoxLayout()
            choices.setContentsMargins(0, 0, 0, 0)
            choices.setSpacing(16)
            choices.addWidget(self.default_check)
            choices.addWidget(self.none_check)
            choices.addStretch(1)
            self.form.addRow(choices)
        else:
            self.form.addRow(self.default_check)
            self.none_check.hide()
        self._fields: list[QWidget] = []

    # -- building
    def _row(self, label: str, widget: QWidget) -> None:
        if isinstance(widget, (QDoubleSpinBox, QSpinBox)) or hasattr(widget, "setCurrentIndex"):
            widget.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.form.addRow(label, widget) if label else self.form.addRow(widget)
        self._fields.append(widget)

    def _emit(self, *_args: Any) -> None:
        if not self._loading:
            self.value_changed.emit()

    # -- what the subclasses say
    def _owns_nothing(self, style: Mapping[str, Any]) -> bool:
        raise NotImplementedError

    def _start_from_drawn(self) -> None:
        """Default unticked: the fields start from what the style drew (else "default" is stored again)."""

    def _is_none(self, style: Mapping[str, Any]) -> bool:
        """Whether *style* says the block draws nothing: its None box ticked."""
        return False

    def _start_from_none(self) -> None:
        """None unticked: the fields start from something drawn (else nothing is stored again)."""

    def _none_value(self, key: str, fresh: str) -> str | None:
        """What None stores under *key*: the "none" the style was loaded with, as it was written ("", "None", or
        absent: None), so an edit of another field leaves it as it was; else *fresh*."""
        kept = self._kept.get(key)
        if kept is not None and kept[0] is None:
            return None
        raw = kept[0] if kept is not None else None
        return raw if isinstance(raw, str) and raw.strip().lower() in ("", "none") else fresh

    def _chosen(self, key: str, value: Any) -> None:
        """*value* picked in the block's box: something drawn turns None off (the box wins)."""
        if not self._loading and self.none_check.isChecked() and not self._is_none({key: value}):
            self._untick(self.none_check)
            self._kept.pop(key, None)
            self.update_fields()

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

    # -- folding
    @staticmethod
    def _untick(box: QCheckBox) -> None:
        box.blockSignals(True)
        box.setChecked(False)
        box.blockSignals(False)

    def _default_toggled(self, on: bool) -> None:
        if on:
            self._untick(self.none_check)  # Default and None are one choice or the other
        if not on and not self._loading:
            self._start_from_drawn()
        self.update_fields()
        self._emit()

    def _none_toggled(self, on: bool) -> None:
        if on:
            self._untick(self.default_check)
        elif not self._loading:
            self._start_from_none()
        self.update_fields()
        self._emit()

    def folded(self) -> bool:
        """On Default or None the block is its check boxes."""
        return self.default_check.isChecked() or self.none_check.isChecked()

    def update_fields(self) -> None:
        """On Default or None the block is its check boxes: the fields are hidden, not greyed."""
        shown = not self.folded()
        for widget in self._fields:
            self.form.setRowVisible(widget, shown)
        self.updateGeometry()  # the card around it takes the new height at once

    def load(self, style: Mapping[str, Any]) -> None:
        self._loading = True
        try:
            self._kept.clear()
            self.default_check.setChecked(self._owns_nothing(style))
            self._load(style)
            self.none_check.setChecked(self._is_none(style))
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
    """The series' line: style (Standard or Custom), width, colour, ends and corners, and a preview of it."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent, none_label=_("No line"))
        self.combo = LineStyleCombo(self)
        _without(self.combo, DEFAULT, "none")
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
        # How a line and its dashes end, and how it turns; Default leaves both to the style.
        self.cap_combo = self._choice((_("Flat"), "butt"), (_("Round"), "round"), (_("Projecting"), "projecting"))
        self.join_combo = self._choice((_("Sharp"), "miter"), (_("Round"), "round"), (_("Bevelled"), "bevel"))
        self.preview = LinePreview(self._drawn, self)
        self._row(_("Style"), self.chooser)
        self._row(_("Width"), self.width_spin)
        self._row(_("Color"), self.colour_combo)
        self._row(_("Ends"), self.cap_combo)
        self._row(_("Corners"), self.join_combo)
        self._row("", self.preview)
        self.combo.currentIndexChanged.connect(lambda: self._chosen("linestyle", self.combo.current_linestyle()))
        self.combo.currentIndexChanged.connect(self._emit)
        self.width_spin.valueChanged.connect(self._emit)
        self.colour_combo.currentIndexChanged.connect(self._emit)
        self.cap_combo.currentIndexChanged.connect(self._emit)
        self.join_combo.currentIndexChanged.connect(self._emit)

    def _choice(self, *entries: tuple[str, str]) -> QComboBox:
        combo = QComboBox(self)
        combo.addItem(_("Default"), "")
        for label, value in entries:
            combo.addItem(label, value)
        return combo

    def _drawn(self) -> tuple[str, float, str, str, str]:
        return (str(self.combo.current_linestyle() or "-"), self.width_spin.value(), self.colour(),
                str(self.cap_combo.currentData() or ""), str(self.join_combo.currentData() or ""))

    def _emit(self, *args: Any) -> None:
        self.preview.update()
        super()._emit(*args)

    def update_fields(self) -> None:
        super().update_fields()
        self.preview.update()

    def _is_none(self, style: Mapping[str, Any]) -> bool:
        raw = style.get("linestyle")  # absent draws no line either,
        # unless the block holds something else (a size, a width): it is not folded away
        if raw is None:
            return self._owns_nothing({**style, "linestyle": DEFAULT})
        return isinstance(raw, str) and raw.strip().lower() in ("", "none")

    def _start_from_none(self) -> None:
        self._kept.pop("linestyle", None)  # the box shows a drawn line already: that is stored

    def _owns_nothing(self, style: Mapping[str, Any]) -> bool:
        return (_is_default(style.get("linestyle")) and not style.get("linewidth") and not style.get("color")
                and not style.get("line_cap") and not style.get("line_join"))

    def _start_from_drawn(self) -> None:
        self._kept.pop("linestyle", None)  # the box shows the style's line already: that is stored

    def _load(self, style: Mapping[str, Any]) -> None:
        # Absent is not Default: absent means "no line" (a scatter's markers only), Default "the style's line".
        raw = style.get("linestyle")
        text = raw.strip() if isinstance(raw, str) else None
        if text is None or text.lower() in ("", "none", DEFAULT):  # the boxes say these: the box a line drawn
            text = _drawn_or(str(rcParams.get("lines.linestyle", "-") or ""), "-")
        if text is not None:
            self.combo.set_current_linestyle(text)  # a pattern of its own gets its entry (charts.dashes)
        index = self.combo.findData(text) if text is not None else -1
        self.combo.setCurrentIndex(index if index >= 0 else 0)
        self._keep("linestyle", raw, self.combo.currentIndex())
        self.chooser.sync()
        self.width_spin.setValue(max(0.0, _number(style.get("linewidth"))))
        colour = style.get("color", "")
        _set_colour(self.colour_combo, str(colour or ""))
        self._keep("color", colour, self.colour_combo.currentIndex())
        for key, combo in (("line_cap", self.cap_combo), ("line_join", self.join_combo)):
            raw_end = style.get(key)
            combo.setCurrentIndex(max(0, combo.findData(str(raw_end or "").strip().lower())))
            self._keep(key, raw_end, combo.currentIndex())

    def colour(self) -> str:
        """The line's colour as chosen ("" for the style's)."""
        return self.colour_combo.current_hex().strip()

    def values(self) -> dict[str, Any]:
        if self.default_check.isChecked():
            return {"linestyle": DEFAULT, "linewidth": None, "color": "", "line_cap": None, "line_join": None}
        colour = self._kept_or("color", self.colour_combo.currentIndex(), self.colour())
        if self.none_check.isChecked():
            return {"linestyle": self._none_value("linestyle", "none"), "linewidth": None,
                    "color": colour if colour is not None else "",
                    "line_cap": None, "line_join": None}
        linestyle = self._kept_or("linestyle", self.combo.currentIndex(), str(self.combo.current_linestyle() or "-"))
        return {"linestyle": linestyle, "linewidth": self.width_spin.value() or None,
                "color": colour if colour is not None else "",
                **{key: self._kept_or(key, combo.currentIndex(), combo.currentData() or None)
                   for key, combo in (("line_cap", self.cap_combo), ("line_join", self.join_combo))}}


class MarkerStyleEditor(_StyleEditor):
    """The series' markers: the marker (the option box, saved ones too), its size, every n-th point, colour and
    edge."""

    def __init__(self, parent: QWidget | None = None, *, repo: Callable[[], Any] | None = None,
                 line_colour: Callable[[], str] | None = None) -> None:
        super().__init__(parent, none_label=_("No marker"))
        self._line_colour = line_colour or (lambda: "")
        self.combo = MarkerStyleCombo(self)
        _without(self.combo, DEFAULT, "")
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
        # The markers' own colour, or the line's (the default).
        self.same_colour_check = QCheckBox(_("Same colour as the line"), self)
        self.same_colour_check.setChecked(True)
        self.colour_combo = _colour_combo(self)
        # The markers' edge: its colour and width in points; Default leaves both to the chart and the style.
        self.edge_combo = _colour_combo(self)
        # Or the colour of the fill, whatever colours the markers (issue #43): stored as matplotlib's "face".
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
        self._row(_("Marker"), self.chooser)
        self._row(_("Size"), self.size_spin)
        self._row(_("Every"), self.every_spin)
        self._row("", self.same_colour_check)
        self._row(_("Color"), self.colour_combo)
        self._row(_("Edge"), self.edge_combo)
        self._row(_("Width"), self.edge_spin)  # the edge's: a longer label cuts the marker's option buttons
        self._row(_("Angle"), self.angle_spin)
        self._row(_("Units"), self.units_combo)
        self._row(_("Zero"), self.zero_combo)
        self.angle_spin.valueChanged.connect(self._emit)
        self.units_combo.currentIndexChanged.connect(self._emit)
        self.zero_combo.currentIndexChanged.connect(self._emit)
        self.edge_combo.currentIndexChanged.connect(self._emit)
        self.edge_spin.valueChanged.connect(self._emit)
        self.combo.currentIndexChanged.connect(lambda: self._chosen("marker", self.combo.current_marker()))
        self.combo.currentIndexChanged.connect(self._emit)
        self.size_spin.valueChanged.connect(self._emit)
        self.every_spin.valueChanged.connect(self._emit)
        self.colour_combo.currentIndexChanged.connect(self._emit)
        self.same_colour_check.toggled.connect(self._same_colour_toggled)

    def _owns_nothing(self, style: Mapping[str, Any]) -> bool:
        return (_is_default(style.get("marker")) and not style.get("markersize") and not style.get("markevery")
                and not style.get("markercolor") and not style.get("markeredgecolor")
                and style.get("markeredgewidth") is None
                and not any(style.get(key) for key in ("marker_rotation", "rotation_units", "rotation_zero")))

    def _start_from_drawn(self) -> None:
        self._kept.pop("marker", None)  # the box shows the style's marker already: that is stored

    def _is_none(self, style: Mapping[str, Any]) -> bool:
        raw = style.get("marker")  # absent draws no marker either (a scatter's shows as Default: _drawn_marker_style),
        # unless the block holds something else (a size, a width): it is not folded away
        if raw is None:
            return self._owns_nothing({**style, "marker": DEFAULT})
        return isinstance(raw, str) and raw.strip().lower() in ("", "none")

    def _start_from_none(self) -> None:
        self._kept.pop("marker", None)  # the box shows a drawn marker already: that is stored

    def _edge(self) -> str | None:
        """The edge stored: with Same colour as the line, the fill's - nothing when none was stored, the chart's
        own edge being the fill's -, else the box's."""
        if self.same_colour_check.isChecked():
            kept = self._kept.get("markeredgecolor")
            return None if kept is not None and kept[0] is None else markers.FACE
        return self._kept_or("markeredgecolor", self.edge_combo.currentIndex(),
                             self.edge_combo.current_hex().strip() or None)

    def _same_colour_toggled(self, same: bool) -> None:
        """Unticked: the colour starts from the line's (or the list's first), so a colour is stored -
        left on Default nothing was, and the box ticked itself back on the next reload."""
        # Ticked: the edge takes the line's colour too - Same as the fill, the fill being the line's colour (issue
        # #43); else an edge chosen before stayed apart from the line.
        if same and not self._loading:
            self.edge_combo.set_current_value(markers.FACE)
        if not same and not self._loading and not self.colour_combo.current_hex().strip():
            line = self._line_colour()
            if not (line and self.colour_combo.set_current_hex(line)):
                self.colour_combo.setCurrentIndex(min(1, self.colour_combo.count() - 1))
        self.update_fields()
        self._emit()

    def set_turnable(self, turnable: bool) -> None:
        """Show the rotation rows: for a chart that turns its markers (it has the "rotation" role)."""
        self._turnable = turnable
        self.update_fields()

    def update_fields(self) -> None:
        super().update_fields()
        self.colour_combo.setEnabled(not self.same_colour_check.isChecked())
        self.edge_combo.setEnabled(not self.same_colour_check.isChecked())  # Same as the fill, the line's colour
        shown = self._turnable and not self.folded()
        for widget in (self.angle_spin, self.units_combo, self.zero_combo):
            self.form.setRowVisible(widget, shown)

    def _load(self, style: Mapping[str, Any]) -> None:
        raw = style.get("marker")
        text = raw.strip() if isinstance(raw, str) else None
        if text is None or text.lower() in ("", "none", DEFAULT):  # the boxes say these: the box a marker drawn
            text = _drawn_or(str(rcParams.get("lines.marker", "") or ""), "o")
        if text is not None:
            self.combo.set_current_marker(text)  # a marker of its own gets its entry (charts.markers)
        index = self.combo.findData(text) if text is not None else -1
        self.combo.setCurrentIndex(index if index >= 0 else 0)
        self._keep("marker", raw, self.combo.currentIndex())
        self.chooser.sync()
        self.size_spin.setValue(max(0.0, _number(style.get("markersize"))))
        self.every_spin.setValue(max(1, int(_number(style.get("markevery"), 1.0))))
        colour = str(style.get("markercolor") or "")
        self.same_colour_check.setChecked(not colour)
        _set_colour(self.colour_combo, colour)
        edge = str(style.get("markeredgecolor") or "")
        if edge.strip().lower() == markers.FACE:
            self.edge_combo.set_current_value(markers.FACE)
        else:
            _set_colour(self.edge_combo, edge)
        self._keep("markeredgecolor", edge or None, self.edge_combo.currentIndex())
        if self.same_colour_check.isChecked():  # the edge follows the line with the fill (issue #43)
            self.edge_combo.set_current_value(markers.FACE)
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
        if self.folded():  # Default: the style's marker; None: none ("")
            return {"marker": DEFAULT if self.default_check.isChecked() else self._none_value("marker", ""),
                    "markersize": None,
                    "markevery": None, "markercolor": None, "markeredgecolor": None, "markeredgewidth": None,
                    "marker_rotation": None, "rotation_units": None, "rotation_zero": None}
        marker = self._kept_or("marker", self.combo.currentIndex(), str(self.combo.current_marker() or ""))
        return {
            "marker": marker,
            "markersize": self.size_spin.value() or None,
            "markevery": self.every_spin.value() if self.every_spin.value() > 1 else None,
            "markercolor": None if self.same_colour_check.isChecked()
            else (self.colour_combo.current_hex().strip() or None),
            "markeredgecolor": self._edge(),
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
