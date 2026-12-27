"""The Overlay properties panel: an axis's annotations and reference lines.

Both are stored in the axis descriptor's options (``annotations`` and
``lines``) and drawn by ``BaseAxisRenderer.apply_annotations`` after the
series. This panel follows whichever axis the Axis properties panel has
selected and edits the two lists in a table each.

No Apply button: every edit queues an auto-apply through
``BaseProperties``, like the Figure/Axis/Series panels. ``color``,
``linestyle`` and the annotation ``fontfamily``/``fontsize`` each get a
real widget in their own column; whatever those do not cover stays in the
``Kwargs JSON`` column, and the widgets win over the JSON for their keys.
A value a widget cannot represent (an arbitrary hex, ``fontsize="small"``)
is left in the JSON cell rather than dropped. Named colours normalise to
hex, as the Series colour combo already does.
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any, Final, TypeVar, cast

from PySide6.QtCore import QItemSelectionModel, Qt, Signal
from PySide6.QtGui import QFontDatabase
from PySide6.QtWidgets import (
    QComboBox,
    QHBoxLayout,
    QAbstractItemView,
    QHeaderView,
    QLabel,
    QLineEdit,
    QPushButton,
    QSizePolicy,
    QStackedWidget,
    QDoubleSpinBox,
    QSpinBox,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from app.utils.logger import applogger
from app.plugin_api.charts import axis_options
from app.plugin_api.charts.kwarg_spec import DEFAULT
from app.styles.style import (
    MARGIN_PANEL,
    mark_destructive_button,
    mark_editor_panel,
    stdSizeAndlayout,
)
from app.utils.config import get_constant
from app.utils.i18n import _
from app.widgets.chart_jump_bar import AxisStepper
from app.widgets.inspector import InspectorForm, InspectorSection, SegmentedControl
from app.widgets.chart_properties.base_properties import BaseProperties
from app.widgets.drop_down_controls.color_combo import MatplotlibColorCombo
from app.widgets.drop_down_controls.line_combo import LineStyleCombo
from app.widgets.drop_down_controls.path_effect_combo import PathEffectCombo

#: The shapes ``BaseAxisRenderer.apply_annotation`` can draw.
ANNOTATION_TYPES: Final[tuple[str, ...]] = ("arrow", "text", "boxed text", "angle")

#: (label, stored value) for the reference-line orientation combo.
LINE_ORIENTATIONS: Final[tuple[tuple[str, str], ...]] = (
    ("Vertical", "vertical"),
    ("Horizontal", "horizontal"),
    ("Sloped", "sloped"),
)

#: Qt's own "no maximum" for a widget's width.
_UNBOUNDED: Final[int] = 16777215

TABLE_MIN_HEIGHT: Final[int] = get_constant("overlay_table_min_height", 120)
#: Fixed width for the combo/spin columns - a colour combo sized to its
#: content is either far too wide or, capped, too narrow to read.
WIDGET_COLUMN_WIDTH: Final[int] = get_constant("overlay_widget_column_width", 122)
#: Above this an annotation is a title, not a label.
_MAX_FONT_SIZE: Final[int] = 200

_ComboT = TypeVar("_ComboT", bound=QComboBox)

#: The CSS generic families Matplotlib resolves itself, offered above the
#: installed faces: a portable descriptor wants "monospace", not "Menlo".
_GENERIC_FONT_FAMILIES: Final[tuple[str, ...]] = (
    "sans-serif", "serif", "monospace", "cursive", "fantasy",
)

# Cell kinds. Plain cells (FLOAT/TEXT/ENUM) read a top-level descriptor
# key; widget cells (COLOR/LINESTYLE/FONT/SIZE) read/write one kwargs key.
_FLOAT, _TEXT, _ENUM = "float", "text", "enum"
_COLOR, _LINESTYLE, _FONT, _SIZE, _KWARGS = "color", "linestyle", "font", "size", "kwargs"
_EFFECT = "effect"
#: A line width, and a text that is only read (the row's "position"; the cell keeps _Col.key, the axis it belongs to).
_WIDTH, _LABEL = "width", "label"

#: kwargs keys a widget column also consumes on load (Matplotlib aliases).
_KWARG_ALIASES: Final[dict[str, tuple[str, ...]]] = {
    "fontfamily": ("family", "fontname"),
    "fontsize": ("size",),
    "linestyle": ("ls",),
}


@dataclass(frozen=True)
class _Col:
    """One table column: how to build its cell and where its value lives."""

    header: str
    kind: str
    key: str = ""
    #: (label, value) pairs for an _ENUM column.
    choices: tuple[tuple[str, str], ...] = ()
    default: str = ""
    #: What an _EFFECT column draws its effect on: "series" (a line) or "text".
    artist: str = "series"
    #: What a _COLOR column calls no colour of its own.
    none_label: str = "(none)"
    #: ... and, where that means "Default", what it calls drawing nothing ("" for not offered).
    transparent_label: str = ""


_ANNOTATION_COLS: Final[tuple[_Col, ...]] = (
    _Col("X", _FLOAT, "x"),
    _Col("Y", _FLOAT, "y"),
    _Col("Type", _ENUM, "type",
         tuple((t, t) for t in ANNOTATION_TYPES), default="text"),
    _Col("Text", _TEXT, "text"),
    _Col("Color", _COLOR, "color"),
    _Col("Font", _FONT, "fontfamily"),
    _Col("Size", _SIZE, "fontsize"),
    _Col("Effect", _EFFECT, "path_effects", artist="text"),
    _Col("Kwargs JSON", _KWARGS),
)
_LINE_COLS: Final[tuple[_Col, ...]] = (
    _Col("Orientation", _ENUM, "orientation", LINE_ORIENTATIONS, default="vertical"),
    _Col("Value", _FLOAT, "value"),
    # A sloped line goes through (At X, Value).
    _Col("At X", _FLOAT, "x"),
    _Col("Slope", _FLOAT, "slope"),
    _Col("Color", _COLOR, "color"),
    _Col("Style", _LINESTYLE, "linestyle"),
    _Col("Effect", _EFFECT, "path_effects"),
    _Col("Kwargs JSON", _KWARGS),
)
_MEASUREMENT_COLS: Final[tuple[_Col, ...]] = (
    _Col("Start X", _FLOAT, "x0"),
    _Col("Start Y", _FLOAT, "y0"),
    _Col("End X", _FLOAT, "x1"),
    _Col("End Y", _FLOAT, "y1"),
    _Col("Color", _COLOR, "color"),
    _Col("Effect", _EFFECT, "path_effects"),
    _Col("Kwargs JSON", _KWARGS),
)
_PATH_COLS: Final[tuple[_Col, ...]] = (
    _Col("Points", _TEXT, "points"),
    # "hole": cut out of the path above it.
    _Col("Closed", _ENUM, "closed", (("yes", "yes"), ("no", "no"), ("hole", "hole")), default="yes"),
    _Col("Edge", _COLOR, "edgecolor"),
    _Col("Fill", _COLOR, "facecolor"),
    _Col("Effect", _EFFECT, "path_effects", artist="patch"),
    _Col("Kwargs JSON", _KWARGS),
)
#: The rectangles that mark this axis' subplots. Where they are is the subplots' own limits; the rows name
#: them, say where they are and how they look.
_SUBPLOT_COLS: Final[tuple[_Col, ...]] = (
    _Col("Name", _TEXT, "name"),
    _Col("Position", _LABEL, "axis"),
    _Col("Edge", _COLOR, "edgecolor", none_label="Default"),
    _Col("Fill", _COLOR, "facecolor", none_label="Default", transparent_label="(none)"),
    _Col("Style", _LINESTYLE, "linestyle"),
    _Col("Width", _WIDTH, "linewidth"),
    _Col("Kwargs JSON", _KWARGS),
)
_WIDGET_KINDS: Final[frozenset[str]] = frozenset({_COLOR, _LINESTYLE, _FONT, _SIZE, _EFFECT, _WIDTH})


def _value_of(editor: QWidget) -> Any:
    """What a cell's control, or the detail's, holds."""
    if isinstance(editor, MatplotlibColorCombo):
        return editor.current_hex()
    if isinstance(editor, LineStyleCombo):
        return editor.current_linestyle()
    if isinstance(editor, PathEffectCombo):
        return editor.current_effect()
    if isinstance(editor, (QSpinBox, QDoubleSpinBox)):
        return editor.value()
    return cast(QComboBox, editor).currentData()  # the font


def _set_value(editor: QWidget, value: Any) -> None:
    """Show *value* (as _value_of reads it) in a control of the same kind."""
    if isinstance(editor, MatplotlibColorCombo):
        if not (value and editor.set_current_hex(value)):
            editor.setCurrentIndex(0)
    elif isinstance(editor, LineStyleCombo):
        editor.set_current_linestyle(value or DEFAULT)
    elif isinstance(editor, PathEffectCombo):
        editor.set_current_effect(value or "")
    elif isinstance(editor, QDoubleSpinBox):
        editor.setValue(float(value or 0.0))
    elif isinstance(editor, QSpinBox):
        editor.setValue(int(value or 0))
    else:
        combo = cast(QComboBox, editor)
        combo.setCurrentIndex(max(0, combo.findData(value)))


class _RowDetail(InspectorSection):
    """What the selected rows look like, under their table: the columns the table leaves out.

    The table's hidden cells hold the values - what is saved is read from them, as ever. This section shows the
    current row's, and a change made here is written to every selected row: that one value, nothing else.
    """

    def __init__(self, panel: OverlayPropertiesWidget, table: QTableWidget, cols: tuple[_Col, ...],
                 parent: QWidget, key: str) -> None:
        super().__init__(_("Style"), parent, key=key)
        self._panel, self._table = panel, table
        self._kwargs_column = len(cols) - 1
        layout = QVBoxLayout(self.body)
        layout.setContentsMargins(0, 0, 0, 0)
        form = InspectorForm(self.body)
        #: {descriptor key: control}
        self.editors: dict[str, QWidget] = {}
        for index, col in enumerate(cols):
            if col.kind not in _WIDGET_KINDS:
                continue
            editor = cast(QWidget, panel._make_cell(self.body, col, {}, {}))
            editor.setMaximumWidth(_UNBOUNDED)  # a row's width here, not a column's
            editor.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
            changed = editor.valueChanged if isinstance(editor, (QSpinBox, QDoubleSpinBox)) else editor.currentIndexChanged
            changed.connect(lambda _value=0, column=index, source=editor: self._write(column, source))
            self.editors[col.key] = editor
            form.add_row(_(col.header), editor)
        layout.addWidget(form)

        advanced = InspectorSection(_("Advanced"), self.body, key=f"{key}.advanced", collapsed=True, card=False)
        advanced_layout = QVBoxLayout(advanced.body)
        advanced_layout.setContentsMargins(0, 0, 0, 0)
        advanced_form = InspectorForm(advanced.body)
        self.kwargs_edit = QLineEdit(advanced.body)
        self.kwargs_edit.setPlaceholderText('{"linewidth": 2}')
        self.kwargs_edit.setToolTip(table.toolTip())
        self.kwargs_edit.editingFinished.connect(self._write_kwargs)
        advanced_form.add_row(_("Kwargs JSON"), self.kwargs_edit)
        advanced_layout.addWidget(advanced_form)
        layout.addWidget(advanced)
        InspectorForm.align_labels((form, advanced_form))
        table.itemSelectionChanged.connect(self.sync)
        table.currentCellChanged.connect(lambda *_cells: self.sync())

    def _rows(self) -> list[int]:
        return sorted({index.row() for index in self._table.selectionModel().selectedIndexes()})

    def sync(self) -> None:
        """Show the current row; nothing to show without rows, nothing to change without a selected one."""
        # The holder, not the section: the page's filter shows every section again when it is cleared.
        self.parentWidget().setVisible(self._table.rowCount() > 0)
        rows = self._rows()
        self.body.setEnabled(bool(rows))
        if not rows:
            return
        row = self._table.currentRow() if self._table.currentRow() in rows else rows[0]
        with self._panel._reloading_controls():  # showing a row is not editing it
            for column, editor in zip(self._columns(), self.editors.values()):
                cell = self._table.cellWidget(row, column)
                if cell is not None:
                    _set_value(editor, _value_of(cell))
            self.kwargs_edit.setText(self._panel._cell_text(self._table, row, self._kwargs_column))

    def _columns(self) -> list[int]:
        """The table column of each editor, in the editors' order."""
        return [column for column in range(self._table.columnCount())
                if self._table.horizontalHeaderItem(column).data(Qt.ItemDataRole.UserRole) in self.editors]

    def _write(self, column: int, editor: QWidget) -> None:
        if self._panel._reloading_depth:
            return
        value = _value_of(editor)
        for row in self._rows():
            cell = self._table.cellWidget(row, column)
            if cell is not None and _value_of(cell) != value:
                _set_value(cell, value)  # the cell's own signal queues the apply

    def _write_kwargs(self) -> None:
        if self._panel._reloading_depth:
            return
        text = self.kwargs_edit.text().strip()
        rows = self._rows()
        current = self._table.currentRow() if self._table.currentRow() in rows else (rows[0] if rows else -1)
        if current < 0 or text == self._panel._cell_text(self._table, current, self._kwargs_column):
            return  # left the box without a change: the other rows keep theirs
        for row in rows:
            self._table.item(row, self._kwargs_column).setText(text)


class OverlayPropertiesWidget(BaseProperties):
    """Edit the annotations, reference lines and measurements of the
    selected axis."""

    #: Emitted with ``{"axis_id": int, "annotations": [...], "lines": [...],
    #: "measurements": [...], "paths": [...], "subplots": [...]}``. Not the axis panel's own signal: that
    #: payload carries the whole axis, so a partial one from here would
    #: clear whatever it left out.
    overlay_options_requested = Signal(dict)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._current_axis_id: int | None = None
        self._shown_axis_id: int | None = None  # whose rows the tables hold: their selection is kept for it
        self._details: list[_RowDetail] = []
        self._subplot_titles: dict[int, str] = {}  # what a subplot without a name of its own is called
        self._build_ui()
        self._install_auto_apply(self._emit_overlay_options_requested)
        self._annotations_table.itemChanged.connect(self._queue_auto_apply)
        self._lines_table.itemChanged.connect(self._queue_auto_apply)
        self._measurements_table.itemChanged.connect(self._queue_auto_apply)
        self._paths_table.itemChanged.connect(self._queue_auto_apply)
        self._subplots_table.itemChanged.connect(self._queue_auto_apply)
        self.clear_connected_figure()

    # ------------------------------------------------------------------
    # Construction
    # ------------------------------------------------------------------
    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(*MARGIN_PANEL)
        root.setSpacing(14)
        root.addWidget(self._build_axis_card(), 0)

        self._choice = SegmentedControl(self)
        self._stack = QStackedWidget(self)
        self._stack.setMinimumHeight(0)
        self._stack.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self._choice.current_changed.connect(self._stack.setCurrentIndex)

        self._annotations_table = self._add_tab(
            _("Annotations"), "overlayAnnotationsCard", "axisAnnotationsTable",
            _ANNOTATION_COLS, add_text=_("Add annotation"),
            tooltip=_(
                "Annotations are stored in axis options. Color, font and size "
                "have their own columns; anything else goes in Kwargs JSON, "
                "for example: {\"xytext\": [10, 10], \"textcoords\": \"offset "
                "points\"}."
            ),
        )
        self._lines_table = self._add_tab(
            _("Lines"), "overlayLinesCard", "axisLinesTable",
            _LINE_COLS, add_text=_("Add line"),
            tooltip=_(
                "A vertical or horizontal line across the whole axes, at a "
                "value in data coordinates. Color and style have their own "
                "columns; anything else goes in Kwargs JSON, for example: "
                "{\"linewidth\": 2, \"label\": \"limit\"}."
            ),
        )
        self._measurements_table = self._add_tab(
            _("Measurements"), "overlayMeasurementsCard", "axisMeasurementsTable",
            _MEASUREMENT_COLS, add_text=_("Add measurement"),
            tooltip=_(
                "A ruler between two points, with its dx/dy/slope written "
                "beside it - the same thing a chart's own \"Measure from "
                "here\" / \"Measure to here\" right-click actions create. "
                "Color has its own column; anything else goes in Kwargs "
                "JSON."
            ),
        )
        self._paths_table = self._add_tab(
            _("Paths"), "overlayPathsCard", "axisPathsTable",
            _PATH_COLS, add_text=_("Add path"),
            tooltip=_(
                "A polygon or a polyline through points in data coordinates, "
                "written as \"x,y; x,y; ...\" (at least two). Closed joins the "
                "last point to the first; Edge and Fill are colors; anything "
                "else goes in Kwargs JSON, for example: {\"linewidth\": 2}."
            ),
        )
        self._subplots_table = self._add_tab(
            _("Subplots"), "overlaySubplotsCard", "axisSubplotsTable",
            _SUBPLOT_COLS, add_text="",
            tooltip=_(
                "The rectangles that mark this axis' subplots, with the x and y "
                "ranges each covers. Name is for this list only. Each follows its "
                "subplot's limits: move it on the chart, or zoom the subplot. "
                "Anything the fields do not cover goes in Kwargs JSON, for "
                "example: {\"alpha\": 0.3}."
            ),
        )
        self._subplots_page = self._choice.count() - 1
        root.addWidget(self._choice, 0)
        root.addWidget(self._stack, 1)

    def _build_axis_card(self) -> QWidget:
        """Name the axis being edited without an empty card body."""
        title = QLabel(_("Axis: No axis selected"), self)
        title.setProperty("sectionTitle", True)
        title.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self._axis_heading = title
        self.axis_stepper = AxisStepper(self)
        holder = QWidget(self)
        line = QHBoxLayout(holder)
        line.setContentsMargins(0, 0, 0, 0)
        line.addWidget(title, 1)
        line.addWidget(self.axis_stepper)
        return holder

    def _add_tab(
        self,
        title: str,
        card_name: str,
        table_name: str,
        cols: tuple[_Col, ...],
        *,
        add_text: str,
        tooltip: str,
    ) -> QTableWidget:
        """Build one tab (table + Add/Delete row) and return its table.

        The page is the tab's own ground, as Axis properties' tabs: no card
        around the table, whose frame is enough - a card made a frame inside
        a frame with the tab bar stuck to its top edge (B-11).
        """
        card = QWidget(self._stack)
        card.setObjectName(card_name)
        card.setProperty("toolboxPage", True)
        card.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        layout = QVBoxLayout(card)
        layout.setContentsMargins(0, 10, 0, 0)
        layout.setSpacing(8)

        table = QTableWidget(0, len(cols), card)
        table.setObjectName(table_name)
        table.setHorizontalHeaderLabels([_(c.header) for c in cols])
        for index, col in enumerate(cols):
            table.horizontalHeaderItem(index).setData(Qt.ItemDataRole.UserRole, col.key)
        table.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding
        )
        table.setMinimumHeight(TABLE_MIN_HEIGHT)
        table.setToolTip(tooltip)
        # As the app's other tables: the shared panel look, striped rows, no row numbers, whole rows selected.
        mark_editor_panel(table)
        table.setAlternatingRowColors(True)
        table.verticalHeader().setVisible(False)
        table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)

        # The table is the values; what a row looks like is under it (_RowDetail), so it is never wider than
        # the panel. The text column takes the room left, or all of them share it.
        header = table.horizontalHeader()
        values = [i for i, col in enumerate(cols) if col.kind not in _WIDGET_KINDS and col.kind != _KWARGS]
        has_text = any(cols[i].kind == _TEXT for i in values)
        for index, col in enumerate(cols):
            table.setColumnHidden(index, index not in values)
            if index in values:
                header.setSectionResizeMode(index, QHeaderView.ResizeMode.Stretch
                                            if not has_text or col.kind == _TEXT
                                            else QHeaderView.ResizeMode.ResizeToContents)
        header.setStretchLastSection(False)
        table.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        layout.addWidget(table, 1)

        if add_text:
            layout.addWidget(self._row_buttons(card, table, cols, add_text), 0)

        holder = QWidget(card)
        holder_layout = QVBoxLayout(holder)
        holder_layout.setContentsMargins(0, 0, 0, 0)
        detail = _RowDetail(self, table, cols, holder, key=f"overlay.{card_name}")
        holder_layout.addWidget(detail)
        layout.addWidget(holder, 0)
        table.row_detail = detail  # type: ignore[attr-defined]
        self._details.append(detail)
        holder.hide()

        self._choice.add_segment(title)
        self._stack.addWidget(card)
        return table

    def _row_buttons(self, card: QWidget, table: QTableWidget, cols: tuple[_Col, ...], add_text: str) -> QWidget:
        """Add and Delete, under a table whose rows are the user's own."""
        row = QWidget(card)
        row_layout = QHBoxLayout(row)
        stdSizeAndlayout(row_layout)
        # Short labels: the tab already says what is added or deleted, and
        # "Add annotation" / "Delete selected" were cut off in a narrow
        # panel. The full wording stays in the tooltip.
        add = QPushButton(_("Add"), row)
        add.setToolTip(add_text)
        delete = QPushButton(_("Delete"), row)
        delete.setToolTip(_("Delete selected"))
        mark_destructive_button(delete)
        add.clicked.connect(lambda: self._add_new_row(table, cols))
        delete.clicked.connect(lambda: self._delete_selected_rows(table))
        row_layout.addWidget(add)
        row_layout.addWidget(delete)
        row_layout.addStretch(1)

        buttons = (add, delete)
        if cols is _ANNOTATION_COLS:
            self._btn_add_annotation, self._btn_delete_annotation = buttons
        elif cols is _LINE_COLS:
            self._btn_add_line, self._btn_delete_line = buttons
        elif cols is _PATH_COLS:
            self._btn_add_path, self._btn_delete_path = buttons
        else:
            self._btn_add_measurement, self._btn_delete_measurement = buttons
        return row

    # ------------------------------------------------------------------
    # Cell widgets
    # ------------------------------------------------------------------
    def _table_combo(self, combo: _ComboT) -> _ComboT:
        stdSizeAndlayout(combo, minimum_contents_length=6)
        combo.setMaximumWidth(WIDGET_COLUMN_WIDTH)
        combo.currentIndexChanged.connect(self._queue_auto_apply)
        return combo

    def _font_combo(self, parent: QWidget) -> QComboBox:
        """Font families, "Default" first, then the CSS generics, then the
        installed faces. Not ``QFontComboBox``: that has no "no family" state."""
        combo = QComboBox(parent)
        combo.addItem(_("Default"), "")
        for generic in _GENERIC_FONT_FAMILIES:
            combo.addItem(generic, generic)
        combo.insertSeparator(combo.count())
        for family in QFontDatabase.families():
            combo.addItem(family, family)
        return combo

    def _size_spin(self, parent: QWidget) -> QSpinBox:
        spin = QSpinBox(parent)
        spin.setRange(0, _MAX_FONT_SIZE)
        spin.setSpecialValueText(_("Default"))
        spin.setMaximumWidth(WIDGET_COLUMN_WIDTH)
        spin.valueChanged.connect(self._queue_auto_apply)
        return spin

    def _make_cell(
        self, table: QTableWidget, col: _Col, data: dict[str, Any],
        kwargs: dict[str, Any],
    ) -> QWidget | QTableWidgetItem:
        """Build one cell. Widget cells pop their kwargs key into themselves;
        a value they cannot show is put back so the JSON column keeps it."""
        if col.kind == _FLOAT:
            return self._item(data.get(col.key, 0.0))
        if col.kind == _TEXT:
            return self._item(data.get(col.key, ""))
        if col.kind == _LABEL:
            item = self._item(data.get("position", ""))
            item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsEditable)
            item.setData(Qt.ItemDataRole.UserRole, data.get(col.key))
            return item
        if col.kind == _ENUM:
            combo = QComboBox(table)
            for label, value in col.choices:
                combo.addItem(_(label) if label != value else label, value)
            stored = str(data.get(col.key, col.default) or col.default).lower()
            if col.key == "orientation":
                stored = {"h": "horizontal", "s": "sloped"}.get(stored[:1], "vertical")
            index = combo.findData(stored)
            combo.setCurrentIndex(index if index >= 0 else 0)
            combo.currentIndexChanged.connect(self._queue_auto_apply)
            return combo

        stored = self._pop_kwarg(kwargs, col.key)
        text = "" if stored is None else str(stored).strip()

        if col.kind == _COLOR:
            combo = self._table_combo(
                MatplotlibColorCombo(table, include_none=True, none_label=_(col.none_label),
                                     transparent_label=_(col.transparent_label) if col.transparent_label else "")
            )
            if text and not (
                combo.set_current_hex(text) or combo.set_current_name(text)
            ):
                kwargs[col.key] = stored
            return combo
        if col.kind == _LINESTYLE:
            combo = self._table_combo(LineStyleCombo(table))
            if text and not combo.set_current_linestyle(text):
                kwargs[col.key] = stored
            return combo
        if col.kind == _EFFECT:
            combo = self._table_combo(PathEffectCombo(table, artist=col.artist))
            if text and not combo.set_current_effect(text):
                kwargs[col.key] = stored
            return combo
        if col.kind == _FONT:
            combo = self._table_combo(self._font_combo(table))
            if text and not self._select_by_text(combo, text):
                kwargs[col.key] = stored
            return combo
        number = _coerce_number(stored)
        if col.kind == _WIDTH:
            width = QDoubleSpinBox(table)
            width.setRange(0.0, 20.0)
            width.setSingleStep(0.5)
            width.setDecimals(1)
            width.setSpecialValueText(_("Default"))
            width.setMaximumWidth(WIDGET_COLUMN_WIDTH)
            if number is not None and number > 0:
                width.setValue(number)
            elif stored is not None:
                kwargs[col.key] = stored
            width.valueChanged.connect(self._queue_auto_apply)
            return width
        # _SIZE
        spin = self._size_spin(table)
        if number is not None and number > 0:
            spin.setValue(min(int(round(number)), _MAX_FONT_SIZE))
        elif stored is not None:
            kwargs[col.key] = stored  # non-numeric ("small") -> keep as JSON
        return spin

    def _read_cell(
        self, table: QTableWidget, col: _Col, row: int, index: int,
        out: dict[str, Any], kwargs: dict[str, Any],
    ) -> bool:
        """Read one cell into *out*/*kwargs*. Return False to drop the row."""
        if col.kind == _FLOAT:
            try:
                out[col.key] = float(self._cell_text(table, row, index))
            except ValueError:
                return False
            return True
        if col.kind == _TEXT:
            out[col.key] = self._cell_text(table, row, index)
            return True
        if col.kind == _LABEL:
            out[col.key] = table.item(row, index).data(Qt.ItemDataRole.UserRole)
            return True
        if col.kind == _ENUM:
            widget = table.cellWidget(row, index)
            value = (
                str(widget.currentData() or col.default).lower()
                if isinstance(widget, QComboBox)
                else col.default
            )
            if col.key == "type" and value not in ANNOTATION_TYPES:
                value = col.default
            out[col.key] = value
            return True
        if col.kind == _KWARGS:
            parsed = self._parse_kwargs(self._cell_text(table, row, index), row=row)
            parsed.update(kwargs)  # the widgets win over the JSON
            out["kwargs"] = parsed
            return True

        widget = table.cellWidget(row, index)
        if isinstance(widget, MatplotlibColorCombo):
            if widget.current_hex().strip():
                kwargs[col.key] = widget.current_hex().strip()
        elif isinstance(widget, LineStyleCombo):
            style = widget.current_linestyle().strip()
            if style and style != DEFAULT:
                kwargs[col.key] = style
        elif isinstance(widget, PathEffectCombo):
            effect = widget.current_effect().strip()
            if effect:
                kwargs[col.key] = effect
        elif isinstance(widget, (QSpinBox, QDoubleSpinBox)):
            if widget.value() > 0:
                kwargs[col.key] = widget.value()
        elif isinstance(widget, QComboBox):  # font
            family = str(widget.currentData() or "").strip()
            if family:
                kwargs[col.key] = family
        return True

    @staticmethod
    def _pop_kwarg(kwargs: dict[str, Any], key: str) -> Any:
        """Pop *key* and its aliases; return the first value that was set."""
        value = kwargs.pop(key, None)
        for alias in _KWARG_ALIASES.get(key, ()):
            alt = kwargs.pop(alias, None)
            if value is None:
                value = alt
        return value

    @staticmethod
    def _select_by_text(combo: QComboBox, text: str) -> bool:
        index = combo.findData(text)
        if index < 0:
            index = combo.findText(text, Qt.MatchFlag.MatchFixedString)
        if index < 0:
            return False
        combo.setCurrentIndex(index)
        return True

    def _item(self, value: object = "") -> QTableWidgetItem:
        item = QTableWidgetItem(str(value if value is not None else ""))
        item.setFlags(item.flags() | Qt.ItemFlag.ItemIsEditable)
        return item

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------
    def set_axis(self, axis_id: int | None) -> None:
        """Follow the axis the Axis properties panel has selected."""
        self._current_axis_id = None if axis_id is None else int(axis_id)
        self.reload_controls()

    def show_subplot(self, axis_id: int, subplot_axis: int) -> bool:
        """Open the Subplots tab on the rectangle that *subplot_axis* has on *axis_id*; False when it has none."""
        if self._current_axis_id != axis_id:
            self.set_axis(axis_id)
        table = self._subplots_table
        for row in range(table.rowCount()):
            if table.item(row, 1).data(Qt.ItemDataRole.UserRole) == subplot_axis:
                self._choice.set_current_index(self._subplots_page)
                table.selectRow(row)
                return True
        return False

    def current_axis_id(self) -> int | None:
        return self._current_axis_id

    def clear_connected_figure(self) -> None:
        self._current_axis_id = None
        self._annotations_table.setRowCount(0)
        self._lines_table.setRowCount(0)
        self._measurements_table.setRowCount(0)
        self._paths_table.setRowCount(0)
        self._subplots_table.setRowCount(0)
        self._axis_heading.setText(_("Axis: No axis selected"))
        for detail in self._details:
            detail.sync()
        super().clear_connected_figure()

    # ------------------------------------------------------------------
    # Loading
    # ------------------------------------------------------------------
    def _reload_from_descriptor(self) -> None:
        tables = (self._annotations_table, self._lines_table, self._measurements_table, self._paths_table,
                  self._subplots_table)
        same = self._current_axis_id == self._shown_axis_id
        selected = [(table.currentRow(), {i.row() for i in table.selectionModel().selectedIndexes()})
                    if same else (-1, set()) for table in tables]
        self._shown_axis_id = self._current_axis_id
        self._annotations_table.setRowCount(0)
        self._lines_table.setRowCount(0)
        self._measurements_table.setRowCount(0)
        self._paths_table.setRowCount(0)
        self._subplots_table.setRowCount(0)

        options = self._axis_options()
        if options is None:
            self._axis_heading.setText(_("Axis: No axis selected"))
            self._set_enabled_state(False)
            self._offer_subplots(False)
            return

        self._axis_heading.setText(_("Axis: {name}").format(name=self._axis_title(options)))
        self._load_rows(self._annotations_table, _ANNOTATION_COLS, options, "annotations")
        self._load_rows(self._lines_table, _LINE_COLS, options, "lines")
        self._load_rows(self._measurements_table, _MEASUREMENT_COLS, options, "measurements")
        self._load_rows(self._paths_table, _PATH_COLS, options, "paths")
        self._load_rows(self._subplots_table, _SUBPLOT_COLS, {"subplots": self._subplot_rows()}, "subplots")
        self._offer_subplots(self._subplots_table.rowCount() > 0)
        for table, (current, rows) in zip(tables, selected):
            self._select_rows(table, current, rows)
        self._set_enabled_state(True)

    def _subplot_rows(self) -> list[dict[str, Any]]:
        """The rectangles drawn on this axis, each under its name, or its subplot's title, with its x and y ranges."""
        assert self._repo is not None and self._current_axis_id is not None
        rows: list[dict[str, Any]] = []
        self._subplot_titles = {}
        for number, found in enumerate(self._repo.zoom_rectangles(int(self._current_axis_id)), start=1):
            title = next((title for axis_id, _index, title in self._repo.list_axes_for_figure(found["figure"])
                          if axis_id == found["axis"]), "")
            title = axis_options.axis_title(self._repo.get_axis_options(found["axis"]) or {}, title)
            title = self._subplot_titles[found["axis"]] = f"{number}. {title}".rstrip()
            (x0, x1), (y0, y1) = found["x"], found["y"]
            rows.append({"axis": found["axis"], "name": found["name"] or title,
                         "position": f"X {x0:.6g} – {x1:.6g}\nY {y0:.6g} – {y1:.6g}", "kwargs": found["kwargs"]})
        return rows

    def _offer_subplots(self, there_are: bool) -> None:
        """The Subplots tab, only for an axis that has some."""
        button = self._choice.button(self._subplots_page)
        assert button is not None
        if not there_are and self._choice.current_index() == self._subplots_page:
            self._choice.set_current_index(0)
        button.setVisible(there_are)

    def _select_rows(self, table: QTableWidget, current: int, rows: set[int]) -> None:
        """Select *rows* again after a reload, *current* being the current one; the first row when none stayed."""
        table.clearSelection()
        rows = {row for row in rows if row < table.rowCount()}
        if table.rowCount():
            if current not in rows:
                current = min(rows, default=0)
            table.selectRow(current)
            for row in rows - {current}:
                table.selectionModel().select(
                    table.model().index(row, 0),
                    QItemSelectionModel.SelectionFlag.Select | QItemSelectionModel.SelectionFlag.Rows)
        table.row_detail.sync()  # type: ignore[attr-defined]

    def _load_rows(
        self, table: QTableWidget, cols: tuple[_Col, ...],
        options: dict[str, Any], key: str,
    ) -> None:
        items = options.get(key, [])
        if not isinstance(items, list):
            applogger.warning(
                "Invalid axis %s=%r", key, items,
            )
            return
        for item in items:
            if isinstance(item, dict):
                self._add_row(table, cols, cast("dict[str, Any]", item))

    def _axis_options(self) -> dict[str, Any] | None:
        if self._repo is None or self._current_axis_id is None:
            return None
        try:
            options = self._repo.get_axis_options(int(self._current_axis_id))
        except Exception:
            applogger.exception("Could not read the axis options for the overlays.")
            return None
        return dict(options or {})

    def _axis_title(self, options: dict[str, Any]) -> str:
        """Name the axis the way the Axis properties panel's selector does."""
        title = ""
        if (
            self._repo is not None
            and self._figure_id is not None
            and self._current_axis_id is not None
        ):
            try:
                axes = self._repo.list_axes_for_figure(int(self._figure_id))
            except Exception:
                axes = []
            for axis_id, _index, axis_title in axes:
                if int(axis_id) == int(self._current_axis_id):
                    title = str(axis_title or "").strip()
                    break
        title = axis_options.axis_title(options, title)
        return title or _("Axis {id}").format(id=self._current_axis_id)

    # ------------------------------------------------------------------
    # Rows
    # ------------------------------------------------------------------
    def _add_row(
        self, table: QTableWidget, cols: tuple[_Col, ...],
        data: dict[str, Any] | None = None,
    ) -> None:
        data = dict(data or {})
        raw = data.get("kwargs")
        kwargs = dict(raw) if isinstance(raw, dict) else {}
        # Populating the cells fires itemChanged; the guard keeps that from
        # queuing an apply for a row the user has not touched yet.
        with self._reloading_controls():
            row = table.rowCount()
            table.insertRow(row)
            for index, col in enumerate(cols):
                if col.kind == _KWARGS:
                    continue  # after the widget columns have claimed their keys
                cell = self._make_cell(table, col, data, kwargs)
                if isinstance(cell, QTableWidgetItem):
                    table.setItem(row, index, cell)
                else:
                    table.setCellWidget(row, index, cell)
            table.setItem(
                row, len(cols) - 1, self._item(self._kwargs_text(kwargs))
            )
            if any(col.kind == _LABEL for col in cols):
                table.resizeRowToContents(row)  # a position takes two lines
            table.row_detail.sync()  # type: ignore[attr-defined]

    def _add_new_row(self, table: QTableWidget, cols: tuple[_Col, ...]) -> None:
        """The Add button: a row of defaults, selected, so its look is there to set."""
        self._add_row(table, cols)
        table.selectRow(table.rowCount() - 1)

    def _delete_selected_rows(self, table: QTableWidget) -> None:
        rows = {index.row() for index in table.selectedIndexes()}
        if not rows and table.currentRow() >= 0:
            rows = {table.currentRow()}
        if not rows:
            return
        for row in sorted(rows, reverse=True):
            table.removeRow(row)
        if table.rowCount():
            table.selectRow(min(min(rows), table.rowCount() - 1))
        table.row_detail.sync()  # type: ignore[attr-defined]
        self._queue_auto_apply()

    def _cell_text(self, table: QTableWidget, row: int, column: int) -> str:
        item = table.item(row, column)
        return item.text().strip() if item is not None else ""

    def _kwargs_text(self, kwargs: Any) -> str:
        if isinstance(kwargs, dict) and kwargs:
            return json.dumps(kwargs, ensure_ascii=False)
        return kwargs if isinstance(kwargs, str) else ""

    def _parse_kwargs(self, text: str, *, row: int) -> dict[str, Any]:
        """Parse one JSON kwargs cell. A bad one costs its kwargs, not the row."""
        if not text:
            return {}
        try:
            parsed = json.loads(text)
        except json.JSONDecodeError:
            applogger.warning(
                "Skipping invalid kwargs JSON on row %s", row + 1,
            )
            return {}
        if not isinstance(parsed, dict):
            applogger.warning(
                "Skipping non-object kwargs on row %s", row + 1,
            )
            return {}
        return cast("dict[str, Any]", parsed)

    # ------------------------------------------------------------------
    # Saving
    # ------------------------------------------------------------------
    def _payload(self, table: QTableWidget, cols: tuple[_Col, ...]) -> list[dict[str, Any]]:
        rows: list[dict[str, Any]] = []
        for row in range(table.rowCount()):
            out: dict[str, Any] = {}
            kwargs: dict[str, Any] = {}
            if all(
                self._read_cell(table, col, row, index, out, kwargs)
                for index, col in enumerate(cols)
            ):
                rows.append(out)
            else:
                applogger.warning(
                    "Skipping overlay row %s with an unusable value", row + 1,
                )
        return rows

    def _emit_overlay_options_requested(self) -> None:
        """Send both lists for the selected axis - they are two keys of one
        axis's options, so a payload with only one would be ambiguous."""
        if self._current_axis_id is None:
            return
        subplots = self._payload(self._subplots_table, _SUBPLOT_COLS)
        for row in subplots:
            if row["name"] == self._subplot_titles.get(row["axis"]):
                row["name"] = ""  # still the title's, and follows it
        self.overlay_options_requested.emit(
            {
                "axis_id": int(self._current_axis_id),
                "annotations": self._payload(self._annotations_table, _ANNOTATION_COLS),
                "lines": self._payload(self._lines_table, _LINE_COLS),
                "measurements": self._payload(self._measurements_table, _MEASUREMENT_COLS),
                "paths": self._payload(self._paths_table, _PATH_COLS),
                "subplots": subplots,
            }
        )

    def _set_enabled_state(self, enabled: bool) -> None:
        for widget in (
            self._annotations_table, self._btn_add_annotation,
            self._btn_delete_annotation, self._lines_table,
            self._btn_add_line, self._btn_delete_line,
            self._measurements_table, self._btn_add_measurement,
            self._btn_delete_measurement,
            self._paths_table, self._btn_add_path, self._btn_delete_path,
            self._subplots_table,
            *self._details,
        ):
            widget.setEnabled(enabled)


def _coerce_number(value: Any) -> float | None:
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, (int, float)):
        return float(value)
    if isinstance(value, str):
        try:
            return float(value.strip())
        except ValueError:
            return None
    return None
