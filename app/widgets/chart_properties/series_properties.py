"""Property editor for the series of the selected axis.

Handles per-series style (colour, marker, line style, alpha, visibility, legend
participation), ordering, deletion, and the series SQL query.
"""
from __future__ import annotations

import json
import re
import sys
from dataclasses import dataclass, replace
from functools import cache
from typing import Any, ClassVar

from matplotlib import rcParams
from matplotlib.collections import Collection, PathCollection
from matplotlib.colors import to_hex
from matplotlib.container import Container, StemContainer
from matplotlib.lines import Line2D
from matplotlib.patches import Patch
from PySide6.QtCore import QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QBrush, QColor, QIcon, QPainter, QPen, QTextOption
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from app.utils.logger import applogger
from app.plugin_api.charts.dashes import is_custom, to_matplotlib
from app.plugin_api.charts.kwarg_spec import DEFAULT
from app.styles.style import (
    MARGIN_PANEL,
    CardFrame,
    create_section_title,
    create_action_button,
    create_hidpi_pixmap,
    load_icon,
    mark_destructive_button,
    show_as_arrow,
    stdSizeAndlayout,
)
from app.scanners.axis_renderer_scanner import (
    get_renderer,
    ignored_series_styles,
    series_style_words,
    unset_drawn_series_styles,
)
from app.utils import series_clipboard
from app.utils.config import get_constant
from app.utils.i18n import _
from app.utils.messages import ask
from app.widgets.drop_down_controls.path_effect_combo import PathEffectCombo
from app.widgets.chart_properties.base_properties import BaseProperties
from app.widgets.chart_jump_bar import AxisStepper
from app.widgets.chart_properties.series_preview import SeriesPreview
from app.widgets.inspector import InspectorCard, InspectorForm, InspectorSection
from app.widgets.chart_properties.series_style_editors import (
    DRAWN,
    NONE,
    BarPictureEditor,
    LineStyleEditor,
    MarkerStyleEditor,
)

AxisDescriptorLike = Any
SeriesDescriptorLike = Any

SQL_QUERY_VISIBLE_LINES = get_constant("sql_query_visible_lines", 6)

_SWATCH_W, _SWATCH_H = 28, 14
#: No line, or no marker, as matplotlib and the styles write it.
_NO_LINE = frozenset({"none", "None", "", " "})

#: Matplotlib linestyle code -> Qt pen style, same mapping LineStyleCombo
#: uses. Anything not in here (an unrecognised code, "none") falls back to
#: a plain solid line - "none" is handled separately, as a dot.
_SWATCH_PEN_STYLES: dict[str, Qt.PenStyle] = {
    "-": Qt.PenStyle.SolidLine,
    "--": Qt.PenStyle.DashLine,
    "-.": Qt.PenStyle.DashDotLine,
    ":": Qt.PenStyle.DotLine,
}


@dataclass(frozen=True, slots=True)
class _Swatch:
    """What one row of the series list shows: a line, points, both, or a filled shape."""

    color: str
    #: matplotlib's name, or a pattern of the line styles' own (charts.dashes); "none" for no line.
    linestyle: str = "-"
    marker: bool = False
    filled: bool = False


@cache
def _series_swatch_icon(swatch: _Swatch) -> QIcon:
    """The small picture of a series: enough to tell "the blue dashed one" without opening it."""
    pixmap = create_hidpi_pixmap(_SWATCH_W, _SWATCH_H)
    qcolor = QColor(swatch.color)
    if not qcolor.isValid():
        qcolor = QColor("#808080")

    painter = QPainter(pixmap)
    try:
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        middle = QPointF(_SWATCH_W / 2, _SWATCH_H / 2)
        if swatch.filled:
            painter.fillRect(QRectF(5, 2, _SWATCH_W - 10, _SWATCH_H - 4), qcolor)
            return QIcon(pixmap)
        if swatch.linestyle != "none":
            pen = QPen(qcolor)
            pen.setWidth(2)
            pattern = to_matplotlib(swatch.linestyle)
            if isinstance(pattern, tuple):
                pen.setCapStyle(Qt.PenCapStyle.FlatCap)
                pen.setDashPattern([max(float(length), 0.1) for length in pattern[1]])
            else:
                pen.setStyle(_SWATCH_PEN_STYLES.get(swatch.linestyle, Qt.PenStyle.SolidLine))
            painter.setPen(pen)
            painter.drawLine(QPointF(2, middle.y()), QPointF(_SWATCH_W - 2, middle.y()))
        if swatch.marker or swatch.linestyle == "none":  # neither line nor points: a dot, not an empty row
            painter.setBrush(QBrush(qcolor))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.drawEllipse(middle, 3, 3)
    finally:
        painter.end()
    return QIcon(pixmap)


def _drawn_swatch(handle: Any) -> _Swatch | None:
    """The swatch of a series as the chart draws it, from its legend handle; None for one that is not known."""
    if isinstance(handle, StemContainer):
        return _Swatch(to_hex(handle.markerline.get_color()), marker=True)
    if isinstance(handle, Container):  # bars, or a line with its error bars
        handle = next((part for part in handle if part is not None), None)
    if isinstance(handle, Line2D):
        linestyle = str(handle.get_linestyle())
        return _Swatch(to_hex(handle.get_color()), "none" if linestyle in _NO_LINE else linestyle,
                       marker=str(handle.get_marker()) not in _NO_LINE)
    if isinstance(handle, Patch):
        if handle.get_fill() and handle.get_facecolor()[3] > 0:
            return _Swatch(to_hex(handle.get_facecolor()), filled=True)
        return _Swatch(to_hex(handle.get_edgecolor()), str(handle.get_linestyle()))
    if isinstance(handle, Collection):
        faces = handle.get_facecolor()
        colors = faces if len(faces) else handle.get_edgecolor()
        if not len(colors):
            return None
        color = to_hex(colors[len(colors) // 2])  # points coloured by a column: one from the middle
        if isinstance(handle, PathCollection):
            return _Swatch(color, "none", marker=True)
        return _Swatch(color, filled=bool(len(faces)))
    return None


_ORDER_BY_AT_END = re.compile(r"\s+ORDER\s+BY\s+[^()]*?;?\s*$", re.IGNORECASE)


def is_sorted(sql: str) -> bool:
    """Whether the query ends with its own ORDER BY (one inside a subquery does not count)."""
    return bool(_ORDER_BY_AT_END.search(sql or ""))


def without_sort(sql: str) -> str:
    return _ORDER_BY_AT_END.sub("", sql or "").rstrip()


def with_sort(sql: str, column: str) -> str:
    quoted = '"' + column.replace('"', '""') + '"'
    return f"{without_sort(sql).rstrip().rstrip(';')}\nORDER BY {quoted}"


class SeriesPropertiesWidget(BaseProperties):
    """Compact editor for series descriptor style/options."""

    series_selected = Signal(int)
    #: A series chosen here by the person (not a reload): its id and name, for the chart to show it.
    series_picked = Signal(int, str)
    series_options_requested = Signal(dict)
    series_order_requested = Signal(list)
    series_delete_requested = Signal(int)
    #: Apply in the Function card: {"series_id", "function" (the formula), "parameters", "x", "y"}.
    function_edit_requested = Signal(dict)

    # Fixed height, in visible lines, for the SQL query editor. A fixed
    # size rather than Expanding keeps the form layout stable regardless
    # of query length and avoids the editor growing to swallow the panel.

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)

        # _repo/_figure_id/_figure/_redraw_callback come from BaseProperties.
        self._current_axis_id: int | None = None
        self._current_series_id: int | None = None
        self._series_map: dict[int, SeriesDescriptorLike] = {}
        #: key -> (stored value, combo index it was loaded as); see _load_choice.

        self._build_ui()
        self._install_auto_apply(self._emit_series_options_requested)
        self._connect_auto_apply()
        self.clear_connected_figure()

    def _connect_auto_apply(self) -> None:
        """Apply a style edit a short moment after the last control change.

        ``_series_combo`` is left out: it picks which series is shown, not
        an edit to one, and its handler repopulates the form under the
        reload guard anyway.
        """
        self._watch(
            self._legend_label_edit,
            self._sql_query_edit,
            self._visible_check,
            self._show_in_legend_check,
            self._sort_x_check,
            self._line_editor,
            self._marker_editor,
            self._bar_picture_editor,
            self._effect_combo,
        )

    def _build_ui(self) -> None:
        """Build all UI sections inside a resizable scrollable container.

        The selector card stays at natural height. The options card receives
        the remaining vertical space while still allowing the whole panel to
        scroll when the host becomes too small.
        """
        self.setSizePolicy(
            QSizePolicy.Policy.Expanding,
            QSizePolicy.Policy.Expanding,
        )

        content = QWidget(self)
        content.setProperty("toolboxPage", True)
        content.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        content.setSizePolicy(
            QSizePolicy.Policy.Expanding,
            QSizePolicy.Policy.Expanding,
        )

        root = QVBoxLayout(content)
        root.setContentsMargins(*MARGIN_PANEL)
        root.setSpacing(12)

        self._selector_section = self._build_selector_section()
        root.addWidget(self._selector_section, 0)

        self._build_groups()
        for card in self._groups:
            root.addWidget(card, 0)
        InspectorForm.align_all_labels(content)  # Legend, Line, Marker, Effect: their fields in one column

        self._function_section = self._build_function_section()
        root.addWidget(self._function_section, 0)
        root.addStretch(1)  # the spare height goes below the last section, not between Query and Function

        scroll = QScrollArea(self)
        scroll.setProperty("toolboxPage", True)
        scroll.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        scroll.viewport().setProperty("toolboxPage", True)
        scroll.viewport().setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        scroll.setSizePolicy(
            QSizePolicy.Policy.Expanding,
            QSizePolicy.Policy.Expanding,
        )
        scroll.setWidget(content)

        main = QVBoxLayout(self)
        stdSizeAndlayout(main)
        main.addWidget(scroll, 1)

    def _build_selector_section(self) -> QWidget:
        """Create the series selector and ordering controls."""
        holder = QWidget(self)
        holder.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        outer = QVBoxLayout(holder)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(4)
        # The axis' name and its arrows, as the Overlays page has them, over a card as the Axis page's.
        self._series_title = create_section_title(_("Axis"), holder)
        self.axis_stepper = AxisStepper(holder)
        heading = QHBoxLayout()
        heading.addWidget(self._series_title, 1)
        heading.addWidget(self.axis_stepper)
        outer.addLayout(heading)
        section = CardFrame(holder, "seriesSelectorCard")
        outer.addWidget(section)
        layout = section.layout()

        self._series_combo = QComboBox(section)
        stdSizeAndlayout(self._series_combo)
        self._series_combo.setIconSize(QSize(_SWATCH_W, _SWATCH_H))  # whole: a dash pattern reads at its own size
        self._series_combo.currentIndexChanged.connect(
            self._on_series_combo_changed
        )
        # activated: a choice made here, never a reload's - only that is shown on the chart.
        self._series_combo.activated.connect(self._on_series_combo_activated)
        layout.addWidget(self._series_combo)

        # Shift-click on the chart adds series edited together with this one.
        self._also_ids: list[int] = []
        self._also_label = QLabel(section)
        self._also_label.setObjectName("seriesAlsoEditing")
        self._also_label.setWordWrap(True)
        self._also_label.setTextFormat(Qt.TextFormat.RichText)
        self._also_label.linkActivated.connect(lambda _link: self.clear_also_series())
        self._also_label.hide()
        layout.addWidget(self._also_label)
        # Or every series of the axis (issue #43): the list is off, and what is changed next reaches them all.
        self._all_check = QCheckBox(_("All the series of this axis"), section)
        self._all_check.setObjectName("seriesEditAll")
        self._all_check.setToolTip(_("Edit every series of this axis together: a change reaches them all, "
                                     "a name excepted. The fields show the series chosen in the list."))
        self._all_check.toggled.connect(self._all_toggled)
        self._all_check.hide()
        layout.addWidget(self._all_check)

        row = QWidget(section)
        row_layout = QHBoxLayout(row)
        stdSizeAndlayout(row_layout)

        self._btn_move_up = create_action_button(
            parent=row,
            action_id="up",
            action=self._move_current_series_up,
            layout=row_layout,
        )
        self._btn_move_down = create_action_button(
            parent=row,
            action_id="down",
            action=self._move_current_series_down,
            layout=row_layout,
        )
        self._btn_copy = create_action_button(
            parent=row,
            action_id="copy",
            action=self._copy_current_series,
            layout=row_layout,
            presentation=(load_icon("copy"), _("Copy series"),
                          _("Copy this series, with its style: right-click a chart to paste it there")),
        )
        self._btn_delete = create_action_button(
            parent=row,
            action_id="delete",
            action=self._on_delete_clicked,
            layout=row_layout,
        )
        mark_destructive_button(self._btn_delete)  # red, as every delete of the app
        show_as_arrow(self._btn_move_up)
        show_as_arrow(self._btn_move_down, down=True)
        for _button in (self._btn_copy, self._btn_delete):
            _button.setIconSize(QSize(14, 14))  # a small icon, so a short word keeps room beside it
            _button.setMinimumWidth(78)
            if sys.platform == "darwin":  # a Mac button is its word
                _button.setIcon(QIcon())
        # No Apply button: every style control applies itself a short moment
        # after it changes (see _connect_auto_apply). Up / Down / Delete stay
        # - they reorder and remove series, not commit the form.

        row_layout.addStretch(1)
        layout.addWidget(row)

        return holder

    def _build_function_section(self) -> InspectorCard:
        """A function series' function: its formula, this series' values and range (FunctionEditor), Apply.

        Shown only for a series that draws a stored function, closed until opened. The formula is the
        project's - every chart of the function follows it; the values and the range are this series' own.
        """
        from PySide6.QtWidgets import QPushButton

        from app.widgets.function_editor import FunctionEditor

        section = InspectorCard(self, _("Function"), "seriesFunctionCard", collapsed=True, prefix="series")
        layout = section.card.layout()
        self._function_note = QLabel(section.card)
        self._function_note.setWordWrap(True)
        self._function_note.setProperty("muted", True)
        self._function_editor = FunctionEditor(section.card)
        buttons = QHBoxLayout()
        buttons.addStretch(1)
        self._function_trust = QPushButton(_("Trust..."), section.card)
        self._function_trust.setToolTip(_("Run the project's functions on this computer: their code is shown first."))
        self._function_trust.clicked.connect(self._trust_function)
        self._function_apply = QPushButton(_("Apply"), section.card)
        self._function_apply.setToolTip(_("The formula for every chart of the function; the values and the range "
                                          "for this series."))
        self._function_apply.clicked.connect(self._apply_function)
        buttons.addWidget(self._function_trust)
        buttons.addWidget(self._function_apply)
        layout.addWidget(self._function_note)
        layout.addWidget(self._function_editor)
        layout.addLayout(buttons)
        #: The function query the series was loaded with (parse_function_sql), or None.
        self._function_query: Any = None
        section.hide()
        return section

    def _load_function(self, series_desc: SeriesDescriptorLike | None) -> None:
        """The Function card for *series_desc*: shown with its function when it draws one, hidden otherwise."""
        from app.data.repo.function_sql import function_names, parse_function_sql

        sql = str(getattr(series_desc, "sql_query", "") or "") if series_desc is not None else ""
        query = parse_function_sql(sql) if "chartlibre_function" in sql else None
        stored = None
        if query is not None and self._repo is not None:
            # Only for a series that draws a function: the store brings SymPy, half a second to import.
            from app.data_operations import sympy_store

            stored = sympy_store.get(self._repo, query.name)
        self._function_query = query if stored is not None else None
        self._function_section.setVisible(stored is not None)
        if stored is None:
            return
        self._function_editor.load(stored, values=query.parameters, x=query.x, y=query.y)
        trusted = sympy_store.is_trusted(stored)
        self._function_editor.set_read_only(not trusted)
        self._function_trust.setVisible(not trusted)
        self._function_apply.setEnabled(trusted)
        others = sum(1 for row in self._repo.list_series_dict()
                     if int(row["id"]) != int(series_desc.id) and query.name in function_names([row["sql_query"]]))
        notes = [_("'{name}': the formula is the project's - {count} other series draw it too.").format(
            name=query.name, count=others) if others else
            _("'{name}': the formula is the project's; the values and the range are this series'.").format(
                name=query.name)]
        if not trusted:
            notes.append(_("Not trusted on this computer: shown, not run."))
        self._function_note.setText(" ".join(notes))

    def _apply_function(self) -> None:
        """Apply: what is wrong said in the card, nothing sent; otherwise the edit, to the window."""
        editor, query = self._function_editor, self._function_query
        if query is None or self._current_series_id is None:
            return
        problem = editor.problem()
        if not problem and (editor.ndim() == 2) != (query.y is not None):
            problem = (_("This series draws z = f(x, y): the formula must use y.") if query.y is not None else
                       _("This series draws y = f(x): a formula of x and y needs a chart of its own (Function)."))
        if problem:
            self._function_note.setText(problem)
            return
        self.function_edit_requested.emit({
            "series_id": int(self._current_series_id), "function": editor.function_data(),
            "parameters": editor.parameters(), "x": editor.x_range(), "y": editor.y_range(),
        })

    def _trust_function(self) -> None:
        from app.dialogs.function_trust_dialog import ask_to_trust

        if self._repo is not None and ask_to_trust(self, self._repo):
            self._load_function(self._series_map.get(int(self._current_series_id))
                                if self._current_series_id is not None else None)
            self.function_edit_requested.emit({"series_id": None})  # only drawn again

    def _sort_toggled(self, on: bool) -> None:
        """Add or remove ORDER BY <x> at the end of the query (the query is applied as typed)."""
        if self._reloading_depth:
            return
        sql = self._sql_query_edit.toPlainText()
        column = getattr(self, "_x_column", "")
        if not column or on == is_sorted(sql):
            return
        self._sql_query_edit.setPlainText(with_sort(sql, column) if on else without_sort(sql))

    def _build_groups(self) -> None:
        """Create the series' controls and their sections (self._groups): Legend, Line, Marker, Bar picture, Effect,
        Query."""
        section = self
        self._legend_label_edit = QLineEdit(section)
        stdSizeAndlayout(self._legend_label_edit)

        self._sql_query_edit = QPlainTextEdit(
            section,
            readOnly=False,
            placeholderText="Enter SQL query for this series.",
            undoRedoEnabled=True,
        )
        self._sql_query_edit.setLineWrapMode(
            QPlainTextEdit.LineWrapMode.WidgetWidth
        )
        self._sql_query_edit.setWordWrapMode(
            QTextOption.WrapMode.WrapAtWordBoundaryOrAnywhere
        )
        self._sql_query_edit.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAsNeeded
        )
        stdSizeAndlayout(self._sql_query_edit)
        self._sql_query_edit.setFixedHeight(
            self._sql_query_edit.fontMetrics().lineSpacing()
            * SQL_QUERY_VISIBLE_LINES
            + 12
        )

        self._visible_check = QCheckBox(_("Visible"), section)
        self._show_in_legend_check = QCheckBox(_("Show in legend"), section)
        # Adds or removes ORDER BY <x> at the end of the series' query: the sort is the query's, not the chart's.
        self._sort_x_check = QCheckBox(_("Sort by X ascending (ORDER BY in the query)"), section)

        stdSizeAndlayout(self._visible_check)
        stdSizeAndlayout(self._show_in_legend_check)
        stdSizeAndlayout(self._sort_x_check)

        flags_row = QWidget(section)
        stdSizeAndlayout(flags_row)

        flags_layout = QHBoxLayout(flags_row)
        stdSizeAndlayout(flags_layout)
        flags_layout.addWidget(self._visible_check, 0)
        flags_layout.addWidget(self._show_in_legend_check, 0)
        flags_layout.addStretch(1)

        # The line and the markers, each a class of its own (series_style_editors).
        self._line_editor = LineStyleEditor(section)
        self._marker_editor = MarkerStyleEditor(section, repo=lambda: self._repo)
        # How the series is drawn - the style's way, a line, markers, both or nothing -, as Origin's plot type: the
        # Line and Marker blocks show only for what is drawn (issue #43). Filled for the chart (_fill_draw_as).
        self._draw_as = QComboBox(section)
        self._draw_as.setToolTip(_("How the series is drawn. Default: as the style draws it."))
        self._draw_as.currentIndexChanged.connect(self._draw_as_chosen)
        self._line_ok, self._marker_ok = True, True
        # One picture of the line and the markers together, as the chart draws them.
        self._preview = SeriesPreview(self._previewed_style, section, repo=lambda: self._repo)
        for editor in (self._line_editor, self._marker_editor):
            editor.value_changed.connect(self._preview.update)
        self._part_words: dict[str, str] = {}
        self._bar_picture_editor = BarPictureEditor(section, repo=lambda: self._repo)
        # An outline, a shadow or a glow under what the series draws, and its legend entry (charts.path_effects).
        self._effect_combo = PathEffectCombo(section, artist="series")
        self._effect_combo.setToolTip(_("An outline, a shadow or a glow drawn under the series' lines, points, bars "
                                        "or wedges, and under its legend entry"))
        self._sort_x_check.toggled.connect(self._sort_toggled)

        self._group_forms: dict[str, InspectorForm] = {}

        def group(title: str, name: str, rows: list[tuple[str, QWidget]], *, collapsed: bool = False,
                  foldable: bool = False) -> InspectorSection:
            # An inspector section: a title row with a chevron over one label/control grid, no box.
            card = InspectorSection(title, self, key="series." + name, collapsed=collapsed, foldable=foldable)
            card.setProperty("seriesGroup", name)
            card.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Minimum)  # never below its height
            box_form = InspectorForm(card.body)
            body_layout = QVBoxLayout(card.body)
            body_layout.setContentsMargins(0, 0, 0, 0)
            body_layout.addWidget(box_form)
            for label, widget in rows:
                box_form.add_row(label, widget) if label else box_form.add_wide(widget)
            self._group_forms[name] = box_form
            return card

        self._groups = [
            group(_("Legend"), "legend", [(_("Label"), self._legend_label_edit), ("", flags_row)]),
            # The series' colour is its line's and its markers' (the line editor keeps it).
            group(_("Drawing"), "drawing", [("", self._preview), (_("Draw as"), self._draw_as),
                                             (_("Color"), self._line_editor.colour_combo)]),
            group(_("Line"), "line", [("", self._line_editor)]),
            group(_("Marker"), "marker", [("", self._marker_editor)]),
            group(_("Bar picture"), "bar_picture", [("", self._bar_picture_editor)]),
            group(_("Effect"), "effect", [(_("Effect"), self._effect_combo)]),
            group(_("Query"), "query", [("", self._sql_query_edit), ("", self._sort_x_check)], collapsed=True,
              foldable=True),
        ]

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    # set_connected_figure is BaseProperties': attach the four attributes,
    # then call _reload_from_descriptor() below, which already ends by
    # enabling or disabling this editor's own controls itself.

    def clear_connected_figure(self) -> None:
        """Reset UI and disable editing."""
        self._current_axis_id = None
        self._current_series_id = None
        self._series_map.clear()
        self._refresh_also_series()
        self._series_title.setText(_("Axis: No axis selected"))
        self._clear_series_combo()
        self._clear_series_fields()
        super().clear_connected_figure()

    def set_current_axis_id(self, axis_id: int | None) -> None:
        """Limit the series selector to one axis."""
        axis_id = int(axis_id) if axis_id is not None else None
        if axis_id != self._current_axis_id:
            self._also_ids.clear()
        self._current_axis_id = axis_id
        if self._repo is not None and self._figure_id is not None:
            self.reload_controls()

    def current_axis_id(self) -> int | None:
        """Return the current axis id filter."""
        return self._current_axis_id

    def select_series_named(self, name: str) -> bool:
        """Show the series called *name* on the current axis (a click on it in the chart).

        The chart labels a series' artists with its name - or a name it
        starts with, for a series split by a group column or given a
        companion line ("name (rolling)") - so an exact match wins, then
        the longest name the label starts with.
        """
        series_id = self._series_id_named(name)
        if series_id is None:
            return False
        self._select_series(series_id)
        return True

    def _series_id_named(self, name: str) -> int | None:
        matches = [
            (len(str(desc.name)), series_id)
            for series_id, desc in self._series_map.items()
            if name == str(desc.name) or name.startswith(str(desc.name))
        ]
        if not matches:
            return None
        exact = [series_id for series_id, desc in self._series_map.items() if name == str(desc.name)]
        return exact[0] if exact else max(matches)[1]

    def add_series_named(self, name: str) -> bool:
        """Edit the series called *name* together with the shown one (a Shift-click on it in the chart).

        Its name matched as in select_series_named. One already added is
        taken out again; with none shown yet it becomes the shown one.
        """
        picked = self._series_id_named(name)
        if picked is None or self._current_series_id is None:
            return self.select_series_named(name)
        if picked in self._also_ids:
            self._also_ids.remove(picked)
        elif picked != self._current_series_id:
            self._also_ids.append(picked)
        self._refresh_also_series()
        return True

    def also_series_ids(self) -> list[int]:
        """The series edited together with the shown one."""
        return list(self._also_ids)

    def edit_all_series(self) -> None:
        """Edit every series of the axis together with the shown one."""
        if self._current_series_id is None:
            return
        self._also_ids = [i for i in self._series_map if i != self._current_series_id]
        self._refresh_also_series()

    def _all_toggled(self, on: bool) -> None:
        if on:
            self.edit_all_series()
        else:
            self.clear_also_series()

    def clear_also_series(self) -> None:
        self._also_ids.clear()
        self._refresh_also_series()

    def _refresh_also_series(self) -> None:
        """Keep the added series that are still on this axis, and say which they are."""
        self._also_ids = [i for i in self._also_ids if i in self._series_map and i != self._current_series_id]
        names = ", ".join(str(self._series_map[i].name) for i in self._also_ids)
        self._also_label.setText(
            _("Also editing: {names}").format(names=names) + f' <a href="clear">{_("Clear")}</a>'
            if names else ""
        )
        every = self._current_series_id is not None and len(self._also_ids) + 1 == len(self._series_map) > 1
        self._also_label.setVisible(bool(names) and not every)  # All ticked says it
        # Offered for an axis of more than one series; ticked while all of them are edited, the list then off.
        self._all_check.setVisible(len(self._series_map) > 1)
        self._all_check.blockSignals(True)
        self._all_check.setChecked(every)
        self._all_check.blockSignals(False)
        self._series_combo.setEnabled(not every and self._series_combo.count() > 0)

    def _on_series_combo_activated(self, index: int) -> None:
        """A series chosen here: it alone is edited, and it is shown on the chart."""
        self.clear_also_series()
        if self._series_combo.itemData(index) is not None:
            self.series_picked.emit(int(self._series_combo.itemData(index)), self._series_combo.itemText(index))

    # ------------------------------------------------------------------
    # Descriptor loading
    # ------------------------------------------------------------------

    def _reload_from_descriptor(self) -> None:
        """Reload the series selector from the connected figure descriptor.

        This is the single descriptor reload path for the series panel. It is
        safe during shutdown, chart deletion, stale selection changes, and
        descriptor schema errors.
        """
        if self._repo is None or self._figure_id is None:
            self.clear_connected_figure()
            return

        descriptor = self._repo.load_figure_descriptor(self._figure_id)
        previous_series_id = self._current_series_id

        self._series_map.clear()
        self._series_combo.blockSignals(True)
        try:
            self._series_combo.clear()

            if descriptor is None:
                # Normal after a Cancel or a new Preview took the figure away: not a warning.
                applogger.debug(
                    "No figure descriptor found for figure_id=%s. "
                    "Series editing disabled for this figure.",
                    self._figure_id,
                )
                return

            for axis_desc in self._axes_from_descriptor(descriptor):
                self._add_axis_series(axis_desc)
        finally:
            self._series_combo.blockSignals(False)

        self._update_title()

        if self._series_combo.count() == 0:
            self._load_series_descriptor(None)
            self._set_enabled_state(False)
            self._refresh_also_series()
            return

        self._set_enabled_state(True)
        self._select_series(previous_series_id)
        self._refresh_also_series()  # the series of the axis may have changed: the All link with them

    def _axes_from_descriptor(self, descriptor: Any) -> list:
        """Return axes from a validated descriptor."""
        axes = getattr(descriptor, "axes", None)
        if axes is None:
            applogger.error(
                "Figure descriptor id=%r has no axes list. "
                "Series editing stopped; please check the descriptor schema.",
                getattr(descriptor, "id", self._figure_id),
            )
            return []
        return list(axes)

    def _add_axis_series(self, axis_desc: AxisDescriptorLike) -> None:
        """Add all series for the axis when it passes the current filter."""
        axis_id = int(axis_desc.id)

        if self._current_axis_id is not None and axis_id != self._current_axis_id:
            return

        for series_desc in list(axis_desc.series or []):
            series_id = int(series_desc.id)
            self._series_map[series_id] = series_desc
            self._series_combo.addItem(
                self._series_swatch_icon_for(series_desc, self._series_combo.count()),
                self._series_display_label(series_desc),
                series_id,
            )

    def _series_swatch_icon_for(self, series_desc: SeriesDescriptorLike, place: int) -> QIcon:
        """The picture of one row, the series at *place* in the list: as the chart draws it.

        A series the chart does not name - hidden, or out of the legend - is told from its own style, and from
        how the other series of its axis are drawn.
        """
        style = self._series_style(series_desc)
        handles = self._drawn_handles()
        name = str(series_desc.name)
        label = str(style.get("label") or "")
        handle = handles.get(label) or handles.get(name) or next(
            (found for shown, found in handles.items() if shown.startswith(name)), None)  # split by a group
        drawn = _drawn_swatch(handle) if handle is not None and bool(style.get("visible", True)) else None

        linestyle = str(style.get("linestyle", "") or "").strip()
        if linestyle.lower() in ("", DEFAULT):
            linestyle = ""
        elif linestyle.lower() in _NO_LINE:
            linestyle = "none"
        if drawn is not None:
            # A dash pattern of one's own: the artist only says it is dashed.
            return _series_swatch_icon(replace(drawn, linestyle=linestyle) if is_custom(linestyle)
                                       and drawn.linestyle != "none" else drawn)

        color = str(style.get("color", "") or "").strip()
        if not color:
            try:
                cycle = rcParams["axes.prop_cycle"].by_key().get("color") or []
            except (KeyError, AttributeError, TypeError):
                cycle = []
            cycle = list(cycle) or ["#1f77b4"]
            color = str(cycle[place % len(cycle)])
        try:
            color = to_hex(color)  # "C0", "tab:blue" and "k" are no colours of Qt's
        except ValueError:
            color = "#808080"
        like = next((swatch for swatch in map(_drawn_swatch, handles.values()) if swatch is not None), None)
        if like is None:
            like = _Swatch(color, "none", marker=True) if self._axis_is_scatter(series_desc) else _Swatch(color)
        return _series_swatch_icon(replace(like, color=color, linestyle=linestyle or like.linestyle))

    def _axis_is_scatter(self, series_desc: SeriesDescriptorLike) -> bool:
        return self._chart_type_of(int(series_desc.id)) == "Scatter Plot"

    def _drawn_handles(self) -> dict[str, Any]:
        """Legend name -> what the chart drew for it, on the axis shown (every axis with none chosen)."""
        found: dict[str, Any] = {}
        for axes in getattr(self._figure, "axes", None) or ():
            axis_id = getattr(axes, "_chartlibre_axis_id", None)
            if axis_id is None or self._current_axis_id not in (None, int(axis_id)):
                continue
            for handle, label in zip(*axes.get_legend_handles_labels()):
                found.setdefault(str(label), handle)
        return found

    def refresh_swatches(self) -> None:
        """The rows' pictures again, once the chart was drawn with a changed style."""
        for index in range(self._series_combo.count()):
            series = self._series_map.get(int(self._series_combo.itemData(index) or 0))
            if series is not None:
                self._series_combo.setItemIcon(index, self._series_swatch_icon_for(series, index))

    def _select_series(self, preferred_series_id: int | None) -> None:
        """Select the previous series when possible, otherwise first."""
        index_to_select = 0

        if preferred_series_id is not None:
            for index in range(self._series_combo.count()):
                data = self._series_combo.itemData(index)
                if data is not None and int(data) == preferred_series_id:
                    index_to_select = index
                    break

        self._series_combo.setCurrentIndex(index_to_select)
        self._on_series_combo_changed(index_to_select)

    def _update_title(self) -> None:
        """Name the axis whose series are being edited."""
        if self._current_axis_id is None:
            self._series_title.setText(_("Axis: No axis selected"))
            return
        name = ""
        if self._repo is not None and self._figure_id is not None:
            try:
                for axis_id, _index, title in self._repo.list_axes_for_figure(int(self._figure_id)):
                    if int(axis_id) == self._current_axis_id:
                        name = str(title or "").strip()
                        break
            except Exception:
                applogger.debug("Could not resolve the series axis title.", exc_info=True)
        name = name or _("Axis {id}").format(id=self._current_axis_id)
        self._series_title.setText(_("Axis: {name}").format(name=name))

    # ------------------------------------------------------------------
    # Series binding
    # ------------------------------------------------------------------

    def _series_style(self, series_desc: SeriesDescriptorLike) -> dict[str, Any]:
        """Return a mutable series style dictionary."""
        if series_desc.options is None:
            return {}

        if isinstance(series_desc.options, dict):
            return dict(series_desc.options)

        applogger.error(
            f"Series id={series_desc.id!r} has invalid style. Editing stopped; "
            "please check the descriptor schema."
        )
        return {}

    def _series_display_label(self, series_desc: SeriesDescriptorLike) -> str:
        """Build selector text for one series."""
        style = self._series_style(series_desc)
        name = str(
            series_desc.name
            or style.get("label")
            or f"Series {series_desc.id}"
        ).strip()

        return name if bool(style.get("visible", True)) else f"{name} (hidden)"

    def _load_series_descriptor(
        self,
        series_desc: SeriesDescriptorLike | None,
    ) -> None:
        """Load one series descriptor into the form."""
        if series_desc is None:
            self._clear_series_fields()
            return

        self._load_function(series_desc)
        with self._reloading_controls():
            self._current_series_id = int(series_desc.id)
            style = self._series_style(series_desc)

            self._legend_label_edit.setText(str(style.get("label", "") or ""))
            self._sql_query_edit.setPlainText(
                str(getattr(series_desc, "sql_query", "") or "")
            )
            self._visible_check.setChecked(bool(style.get("visible", True)))
            self._show_in_legend_check.setChecked(
                bool(style.get("show_in_legend", True))
            )
            sql = str(getattr(series_desc, "sql_query", "") or "")
            roles = getattr(series_desc, "roles", None) or {}
            if isinstance(roles, str):  # kept as JSON text in some descriptors
                try:
                    roles = json.loads(roles) or {}
                except ValueError:
                    roles = {}
            self._x_column = str((roles.get("x") if isinstance(roles, dict) else "") or "")
            if style.get("sort_x") and self._x_column and not is_sorted(sql):
                # The chart used to sort it; the query does now (the old key goes on the next apply).
                self._sql_query_edit.setPlainText(with_sort(sql, self._x_column))
            self._sort_x_check.setEnabled(bool(self._x_column))
            self._sort_x_check.setChecked(is_sorted(self._sql_query_edit.toPlainText()))

            chart_type = self._chart_type_of(int(series_desc.id))
            unset_drawn = unset_drawn_series_styles(chart_type)
            self._line_editor.unset_drawn = "line" in unset_drawn
            self._marker_editor.unset_drawn = "marker" in unset_drawn
            self._line_editor.load(style)
            self._marker_editor.load(self._drawn_marker_style(chart_type, style))
            self._bar_picture_editor.load(style)
            if not self._effect_combo.set_current_effect(str(style.get("path_effects") or "")):
                self._effect_combo.set_current_effect("")
            # Only a bar chart's series can be drawn as pictures.
            self._group_card("bar_picture").setVisible(chart_type in ("Bar Chart", "Horizontal Bar Chart"))
            entry = get_renderer(chart_type) or {}
            self._marker_editor.set_turnable("rotation" in (entry.get("optional") or ()))
            self._show_words_of(chart_type)
            self._show_preview_of(series_desc)
            self._fill_draw_as(ignored_series_styles(chart_type))

    # -- Draw as (issue #43)
    #: Its entries: what each draws - (line, markers) - and its words.
    DRAW_AS: ClassVar[dict[str, tuple[bool, bool]]] = {
        "default": (True, True), "line": (True, False), "markers": (False, True), "both": (True, True),
        "nothing": (False, False)}

    def _group_card(self, name: str) -> QWidget:
        return next(card for card in self._groups if card.property("seriesGroup") == name)

    def _previewed_style(self) -> dict[str, Any]:
        """What the Line and Marker blocks hold now, of what the chart draws."""
        style = {**self._marker_editor.values(), **self._line_editor.values()}
        for editor, drawn in ((self._line_editor, self._line_ok), (self._marker_editor, self._marker_ok)):
            if not drawn:
                style[editor.SHAPE] = NONE
            elif editor.mode == DEFAULT:  # stored as nothing where that is what draws the style's
                style[editor.SHAPE] = DEFAULT
        return style

    def _show_words_of(self, chart_type: str) -> None:
        """The line and the markers called what they are in this chart, with only the fields it reads."""
        parts, draw_as, kind = series_style_words(chart_type)
        for name, editor, title in (("line", self._line_editor, "Line"), ("marker", self._marker_editor, "Marker")):
            words, note, keys = parts.get(name, (title, "", ()))
            self._group_card(name).set_title(_(words))
            editor.set_ignored(_(note) if note else "")
            editor.set_read_keys(keys)
        self._part_words = draw_as
        self._preview.kind = kind or "line"
        self._group_forms["drawing"].set_row_visible(0, bool(kind))

    def _show_preview_of(self, series_desc: SeriesDescriptorLike | None) -> None:
        """The preview in the colour the palette gives the series, with the axis' own options (a bar's border)."""
        place, options = 0, {}
        figure = self._repo.load_figure_descriptor(int(self._figure_id)) \
            if self._repo is not None and self._figure_id is not None else None
        for axis in getattr(figure, "axes", ()) or ():
            for index, series in enumerate(getattr(axis, "series", ()) or ()):
                if series_desc is not None and int(getattr(series, "id", -1)) == int(series_desc.id):
                    place, options = index, dict(getattr(axis, "options", None) or {})
        cycle = rcParams["axes.prop_cycle"].by_key().get("color") or ["#1f77b4"]
        self._preview.colour = to_hex(cycle[place % len(cycle)])
        self._preview.options = options
        self._preview.update()

    def _fill_draw_as(self, ignored: frozenset[str]) -> None:
        """Draw as for a chart that does not draw what *ignored* names ("line", "marker"), on the series loaded:
        only its choices, and the Line and Marker blocks of what it draws."""
        self._line_ok, self._marker_ok = "line" not in ignored, "marker" not in ignored
        line, marker = self._line_editor, self._marker_editor
        labels = {"default": _("Default"), "line": _("Line"), "markers": _("Markers"),
                  "both": _("Line and markers"), "nothing": _("Nothing")}
        keys = ["default"] + (["line"] if self._line_ok else []) + (["markers"] if self._marker_ok else []) \
            + (["both"] if self._line_ok and self._marker_ok else []) \
            + (["nothing"] if self._line_ok or self._marker_ok else [])
        if self._part_words:  # the chart's own choices, in its words
            labels.update({name: _(words) for name, words in self._part_words.items()})
            keys = [name for name in self._part_words if name in keys]
        modes = [editor.mode for editor, ok in ((line, self._line_ok), (marker, self._marker_ok)) if ok]
        line_on = self._line_ok and line.mode != NONE
        marker_on = self._marker_ok and marker.mode != NONE
        if modes and all(mode == DEFAULT for mode in modes):
            key = "default"
        else:
            key = {(True, True): "both", (True, False): "line", (False, True): "markers"}.get(
                (line_on, marker_on), "nothing")
            for editor, ok in ((line, self._line_ok), (marker, self._marker_ok)):
                if ok and editor.mode == DEFAULT:  # the style's shape, shown in its box and kept as it is
                    editor.set_mode(DRAWN, chosen=False)
        if modes and key not in keys:  # one the chart does not offer, stored before: shown as it is
            keys.append(key)
        self._draw_as.blockSignals(True)
        self._draw_as.clear()
        for name in keys:
            self._draw_as.addItem(labels[name], name)
        self._draw_as.setCurrentIndex(max(0, self._draw_as.findData(key)))
        self._draw_as.blockSignals(False)
        self._group_forms["drawing"].set_row_visible(1, self._line_ok or self._marker_ok)
        self._show_drawn_blocks()

    def _show_drawn_blocks(self) -> None:
        self._group_card("line").setVisible(self._line_ok and self._line_editor.mode != NONE)
        self._group_card("marker").setVisible(self._marker_ok and self._marker_editor.mode != NONE)

    def _draw_as_chosen(self, _index: int) -> None:
        """Draw as picked: each block the chart draws drawn the style's way, as its box has it, or not at all."""
        key = str(self._draw_as.currentData() or "default")
        line_on, marker_on = self.DRAW_AS.get(key, (True, True))
        for editor, ok, on in ((self._line_editor, self._line_ok, line_on),
                               (self._marker_editor, self._marker_ok, marker_on)):
            if ok:
                editor.set_mode(DEFAULT if key == "default" else (DRAWN if on else NONE))
        self._show_drawn_blocks()
        self._preview.update()

    @staticmethod
    def _drawn_marker_style(chart_type: str, style: dict[str, Any]) -> dict[str, Any]:
        """*style* as the Marker block shows it: a scatter's series with no marker and no line of its own is drawn
        with the style's marker (the chart falls back on it), so it reads - and is kept - as Default. Read as "no
        marker", a line set here took the points away (issue #43)."""
        line = str(style.get("linestyle") or "").strip().lower()
        if chart_type == "Scatter Plot" and style.get("marker") is None and line in ("", "none"):
            return {**style, "marker": DEFAULT}
        return style

    def _chart_type_of(self, series_id: int) -> str:
        """The chart type of the axis the series is on ("" when it cannot be told)."""
        if self._repo is None or self._figure_id is None:
            return ""
        try:
            figure = self._repo.load_figure_descriptor(int(self._figure_id))
        except Exception:
            return ""
        for axis in getattr(figure, "axes", ()) or ():
            if any(int(getattr(series, "id", -1)) == series_id for series in getattr(axis, "series", ()) or ()):
                return str(getattr(axis, "name", ""))
        return ""

    def _clear_series_fields(self) -> None:
        """Clear form fields for the no-selection state."""
        self._function_section.hide()
        self._function_query = None
        with self._reloading_controls():
            self._current_series_id = None
            self._legend_label_edit.clear()
            self._sql_query_edit.clear()
            self._visible_check.setChecked(True)
            self._show_in_legend_check.setChecked(True)
            self._sort_x_check.setChecked(False)
            self._line_editor.unset_drawn = self._marker_editor.unset_drawn = False
            self._line_editor.clear()
            self._marker_editor.clear()
            self._bar_picture_editor.clear()
            self._effect_combo.set_current_effect("")
            self._group_card("bar_picture").setVisible(False)
            self._show_words_of("")
            self._show_preview_of(None)
            self._fill_draw_as(frozenset())

    # ------------------------------------------------------------------
    # Events and actions
    # ------------------------------------------------------------------

    def _clear_series_combo(self) -> None:
        """Clear the selector without emitting selection-change signals."""
        self._series_combo.blockSignals(True)
        self._series_combo.clear()
        self._series_combo.blockSignals(False)

    def _set_enabled_state(self, enabled: bool) -> None:
        """Enable or disable interactive controls."""
        for widget in (
            self._series_combo,
            self._btn_move_up,
            self._btn_move_down,
            self._btn_copy,
            self._btn_delete,
            self._legend_label_edit,
            self._sql_query_edit,
            self._visible_check,
            self._show_in_legend_check,
            self._sort_x_check,
            self._line_editor,
            self._marker_editor,
            self._bar_picture_editor,
        ):
            widget.setEnabled(enabled)


    def _on_series_combo_changed(self, index: int) -> None:
        """Handle series selector changes."""
        if index < 0:
            self._load_series_descriptor(None)
            return

        data = self._series_combo.itemData(index)
        if data is None:
            self._load_series_descriptor(None)
            return

        series_id = int(data)
        series_desc = self._series_map.get(series_id)

        if series_desc is None:
            applogger.error(
                "Series descriptor id=%r not found in the map. "
                "Editing stopped; please check the descriptor.",
                series_id,
            )
            self._load_series_descriptor(None)
            return

        self._load_series_descriptor(series_desc)
        self._refresh_also_series()
        self.series_selected.emit(series_id)

    def _copy_current_series(self) -> None:
        """Keep the selected series, as it is now, for "Paste series" in a chart's menu."""
        series = self._series_map.get(self._current_series_id or 0)
        if series is None:
            return
        roles = getattr(series, "roles", None) or {}
        if isinstance(roles, str):
            roles = json.loads(roles)
        copied = series_clipboard.CopiedSeries(str(series.name), str(series.sql_query or ""), dict(roles),
                                               self._series_style(series))
        series_clipboard.copy_series(copied)
        applogger.info(_("Series '{series}' copied: right-click a chart to paste it.").format(series=copied.name))

    def _on_delete_clicked(self) -> None:
        """Delete the selected series."""
        index = self._series_combo.currentIndex()
        if index < 0:
            return

        data = self._series_combo.itemData(index)
        if data is None:
            return

        series_id = int(data)

        if not ask(
            self,
            "series.confirm_delete",
            series=self._series_combo.itemText(index),
        ):
            return

        if series_id in self._series_map:
            del self._series_map[series_id]

        self._series_combo.removeItem(index)
        self.series_delete_requested.emit(int(series_id))

    def _move_current_series_up(self) -> None:
        """Move the selected series up in combo order."""
        self._move_current_series(-1)

    def _move_current_series_down(self) -> None:
        """Move the selected series down in combo order."""
        self._move_current_series(1)

    def _move_current_series(self, offset: int) -> None:
        """Move the selected series by one row and emit the new order."""
        index = self._series_combo.currentIndex()
        target = index + offset

        if index < 0 or target < 0 or target >= self._series_combo.count():
            return

        text = self._series_combo.itemText(index)
        icon = self._series_combo.itemIcon(index)
        data = self._series_combo.itemData(index)

        self._series_combo.removeItem(index)
        self._series_combo.insertItem(target, icon, text, data)
        self._series_combo.setCurrentIndex(target)

        self._emit_series_order_requested()

    def _emit_series_order_requested(self) -> None:
        """Emit the current combo order."""
        ordered_ids: list[int] = []

        for index in range(self._series_combo.count()):
            data = self._series_combo.itemData(index)
            if data is not None:
                ordered_ids.append(int(data))

        self.series_order_requested.emit(ordered_ids)

    def _emit_series_options_requested(self) -> None:
        """Emit the current form payload."""
        self.series_options_requested.emit(
            {
                "series_id": self._current_series_id,
                "also_series_ids": list(self._also_ids),
                "label": self._legend_label_edit.text().strip(),
                "sql_query": self._sql_query_edit.toPlainText().strip(),
                "visible": bool(self._visible_check.isChecked()),
                "show_in_legend": bool(self._show_in_legend_check.isChecked()),
                "sort_x": None,  # the sort is the query's ORDER BY now: the old key is removed
                # The line's and the markers' keys; None removes one (series_style_editors).
                **self._line_editor.values(),
                **self._marker_editor.values(),
                **self._bar_picture_editor.values(),
                "path_effects": self._effect_combo.current_effect() or None,  # None removes the key
            }
        )
