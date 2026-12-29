"""Strict-typed, responsive axis properties editor for ChartLibre.

Edits one axis: its title and labels, its scale and limits, its grid and
legend, and the selected renderer's own Kwargs/Options, which are built from
the renderer's declarations rather than laid out by hand (see
``app/plugin_api/charts/base.py``).

Reloads route every control through ``_FormSignalBlocker`` so that
repopulating the form does not read back as the user editing it - a cascade
that used to apply an edit per widget on every axis change.
"""
from __future__ import annotations

import sys

from typing import Any, ClassVar, Final, TypeAlias, cast

from PySide6.QtGui import QIcon
from PySide6.QtCore import QEvent, QObject, QSignalBlocker, QSize, Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QSizePolicy,
    QSpinBox,
    QStackedWidget,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from app.utils.logger import applogger
from app.plugin_api.charts import axis_options, kwarg_spec, layout_edit, secondary_axis
from app.plugin_api.charts.render_figure import AXIS_SCALE_LABELS, SUPPORTED_AXIS_SCALES
from app.plugin_api.charts.text_lines import display_text
from app.styles.style import (
    mark_destructive_button,
    MARGIN_PANEL,
    CardFrame,
    create_action_button,
    keep_check_box_whole,
    mark_icon_only,
    show_as_arrow,
    stdSizeAndlayout,
)
from app.utils.messages import ask
from app.styles.icons import mac_look
from app.widgets.axis_picker import AxisPicker
from app.widgets.sf_widgets import PanelCheck, PanelCombo, RuledRows, panel_label
from app.widgets.inspector import InspectorForm, InspectorSection
from app.widgets.chart_properties.axis_background_form import AxisBackgroundForm
from app.widgets.chart_properties.base_properties import BaseProperties
from app.widgets.dictionary_editor import DictEditorPanel
from app.widgets.drop_down_controls.color_combo import DEFAULT_COLOR_LABEL, MatplotlibColorCombo
from app.widgets.drop_down_controls.path_effect_combo import PathEffectCombo
from app.widgets.font_scale_control import FontScaleControl

AxisDescriptorLike: TypeAlias = Any
RendererConfig: TypeAlias = dict[str, Any]
AxisPayload: TypeAlias = dict[str, Any]

from app.scanners.axis_renderer_scanner import get_renderer, import_class_from_file
from app.utils.i18n import _, tr

MAX_QT_HEIGHT: int = 16_777_215

# The editor offers exactly what the renderer knows how to apply, so the two
# cannot drift: these come straight from render_figure.
AXIS_SCALES: Final[tuple[str, ...]] = SUPPORTED_AXIS_SCALES
#: Kept for the figure options elsewhere in this module; the axis grid and
#: tick controls now come from app.plugin_api.charts.axis_options, which is the same
#: vocabulary the renderer applies.
# The empty entry means "leave the Matplotlib default alone".

def _plain_options(value: object) -> dict[str, Any]:
    """Return a copy of a descriptor/options mapping with strict typing."""
    if isinstance(value, dict):
        return dict(cast(dict[str, Any], value))
    return {}

def parse_limit(text: str) -> float | None:
    """A typed axis limit: "0.5", "1e-3", "1,5" (a comma for the decimal point); None when it is no number."""
    cleaned = str(text or "").strip().replace(" ", "")
    if not cleaned:
        return None
    if "," in cleaned and "." not in cleaned:
        cleaned = cleaned.replace(",", ".")
    try:
        value = float(cleaned)
    except ValueError:
        return None
    return value if value == value and abs(value) != float("inf") else None


class AxisPropertiesWidget(BaseProperties):
    """Compact editor for axis descriptor properties.

    The widget intentionally works with the current descriptor schema. Missing
    descriptor fields are logged instead of guessed through legacy fallbacks.
    """

    axis_selected = Signal(int)
    #: An axis chosen here by the person (not a reload), for the chart to show it.
    axis_picked = Signal(int)
    axis_options_requested = Signal(dict)
    axis_action_requested = Signal(dict)
    renderer_changed = Signal(str)

    KWARGS_PANEL_MIN_HEIGHT: int = 220

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        # _repo/_figure_id/_figure/_redraw_callback come from BaseProperties.
        self._current_axis_id: int | None = None
        #: The selected axis's renderer name, untranslated (the label shows it translated).
        self._renderer_key = ""
        self._axis_map: dict[int, AxisDescriptorLike] = {}
        self._kwargs_editor: DictEditorPanel | None = None
        # (axis_id, renderer_key, resolved kwargs values) of the editor
        # currently built - see rebuild_kwargs_editor's no-op guard.
        self._kwargs_build_signature: tuple[Any, ...] | None = None
        #: The renderer's own options (not Matplotlib's keywords) and what each is when nobody chose it.
        self._option_defaults: dict[str, Any] = {}
        self._limit_edits: dict[str, QLineEdit] = {}
        self._limit_auto_checks: dict[str, QCheckBox] = {}
        # Expanding/Expanding already set by BaseProperties.
        self.setMinimumHeight(0)
        self._build_ui()
        self._install_auto_apply(self._emit_axis_options_requested)
        self._connect_auto_apply()
        self.clear_connected_figure()

    def _connect_auto_apply(self) -> None:
        """Apply an axis edit a short moment after the last control change.

        ``_axis_combo`` is left out - it selects which axis is shown, not an
        edit to one. Every form control is populated inside
        ``_form_signal_blocker`` on a reload, so the change signals only ever
        reach the timer when the user is the one turning the control.
        """
        self._watch(
            self._axis_label_edit,
            self._coordinate_label,
            self._projection_combo,
            *self._share_checks.values(),
            self._show_axis_check,
            self._over_combo,
            self._own_y_check,
            self._max_points_combo,
            self._lines_combo,
            self._title_loc_combo,
            self._title_pad_spin,
            *self._extended_option_widgets(),
            self._font_scale,
            self._text_effect,
            *self._legend_widgets(),
            *self._background.fields(),
        )
        self._background.picture_changed.connect(self._queue_auto_apply)

    # ------------------------------------------------------------------
    # Setup helpers
    # ------------------------------------------------------------------

    def _build_ui(self) -> None:
        """The axis selector, then the sections, all of one level: Title; the X / Y / Z pills over the two sections
        that follow them, Scale and range and Ticks and grid; Position, Appearance, Legend, Renderer options."""
        outer = QVBoxLayout(self)
        outer.setContentsMargins(*MARGIN_PANEL)
        outer.setSpacing(12)
        outer.addWidget(self._build_axis_selector_section())

        self._build_coordinate_controls()
        title_section, position_section, appearance_section = self._build_shared_properties_frame()

        # One coordinate page, shown for the X, Y or Z chosen on the pills.
        coordinate_row = QWidget(self)
        coordinate_layout = QVBoxLayout(coordinate_row)
        coordinate_layout.setContentsMargins(0, 8, 0, 6)
        self._coordinate_choice = AxisPicker(coordinate_row)
        coordinate_layout.addWidget(self._coordinate_choice)
        self._projection_combo.currentIndexChanged.connect(self._sync_coordinate_choice)
        self._coordinate_choice.current_changed.connect(self._on_coordinate_chosen)
        self._build_coordinate_sections()
        self._title_section = title_section
        InspectorForm.align_all_labels(self)  # every section's fields in one column

        content = QWidget(self)
        content.setProperty("toolboxPage", True)
        content.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        layout = QVBoxLayout(content)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        for section in (title_section, coordinate_row, self._scales_section, self._ticks_section,
                        position_section, appearance_section, self._build_background_section(),
                        self._build_legend_section(), self._build_kwargs_section()):
            layout.addWidget(section)
        layout.addStretch(1)
        scroll = QScrollArea(self)
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setWidget(content)
        scroll.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        scroll.setProperty("toolboxPage", True)
        scroll.viewport().setProperty("toolboxPage", True)
        scroll.viewport().setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self._pages = scroll
        outer.addWidget(scroll, 1)
        self._on_coordinate_chosen(0)

    def _new_section(self, title: str, key: str, *, collapsed: bool = False, fixed: bool = False,
                     foldable: bool = True) -> InspectorSection:
        """An inspector section of this page with a vertical body, remembered under "axis.<key>"."""
        section = InspectorSection(title, self, key="axis." + key, collapsed=collapsed, fixed=fixed, foldable=foldable)
        body = QVBoxLayout(section.body)
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(6)
        return section

    def _new_form_section(self, title: str, key: str, *, collapsed: bool = False) -> tuple[InspectorSection, InspectorForm]:
        section = self._new_section(title, key, collapsed=collapsed)
        form = InspectorForm(section.body)
        section.body.layout().addWidget(form)
        return section, form

    #: The legend's places: (label, matplotlib "loc" or "outside right" / "outside bottom").
    LEGEND_LOCATIONS: ClassVar[tuple[tuple[str, str], ...]] = (
        ("Best", "best"), ("Upper right", "upper right"), ("Upper left", "upper left"),
        ("Lower left", "lower left"), ("Lower right", "lower right"), ("Center left", "center left"),
        ("Center right", "center right"), ("Lower center", "lower center"), ("Upper center", "upper center"),
        ("Center", "center"), ("Outside right", "outside right"), ("Outside bottom", "outside bottom"),
    )

    def _legend_widgets(self) -> tuple[QWidget, ...]:
        return (self._legend_show_combo, self._legend_loc_combo, self._legend_columns_spin,
                self._legend_title_edit, self._legend_frame_check, self._legend_size_spin, self._legend_extra_edit)

    def _build_background_section(self) -> InspectorSection:
        section = self._new_section(_("Background"), "background", collapsed=True)
        self._background = AxisBackgroundForm(section.body)
        section.body.layout().addWidget(self._background)
        return section

    def _build_legend_section(self) -> InspectorSection:
        """The legend of this axis - shown or not, where, in how many columns, its title, frame and size - in a
        section that starts closed. "Auto" everywhere leaves the legend the chart type drew."""
        section, form = self._new_form_section(_("Legend"), "legend", collapsed=True)
        body = section.body
        self._legend_show_combo = PanelCombo(body)
        for label, value in (("Auto", "auto"), ("Show", "show"), ("Hide", "hide")):
            self._legend_show_combo.addItem(_(label), value)
        self._legend_loc_combo = PanelCombo(body)
        self._legend_loc_combo.addItem(_("Auto"), "")
        for label, value in self.LEGEND_LOCATIONS:
            self._legend_loc_combo.addItem(_(label), value)
        self._legend_columns_spin = QSpinBox(body)
        self._legend_columns_spin.setRange(0, 12)
        self._legend_columns_spin.setSpecialValueText(_("Auto"))
        self._legend_title_edit = QLineEdit(body)
        self._legend_title_edit.setPlaceholderText(_("Auto"))
        self._legend_frame_check = PanelCheck(_("Frame"), body)
        self._legend_frame_check.setChecked(True)
        self._legend_size_spin = QSpinBox(body)
        self._legend_size_spin.setRange(0, 72)
        self._legend_size_spin.setSpecialValueText(_("Auto"))
        self._legend_extra_edit = QLineEdit(body)
        self._legend_extra_edit.setPlaceholderText("Cold, blue, -; Hot, red")
        self._legend_extra_edit.setToolTip(_("Entries of your own, separated by ;. Each is: name, colour, and if "
                                             "wanted a line style (- -- : -.) or a marker (o s ^)."))
        form.add_row(_("Show"), self._legend_show_combo)
        form.add_row(_("Location"), self._legend_loc_combo)
        form.add_row(_("Columns"), self._legend_columns_spin)
        form.add_row(_("Title"), self._legend_title_edit)
        form.add_row(_("Size"), self._legend_size_spin)
        form.add_row(_("Border"), self._legend_frame_check)
        form.add_row(_("Extra entries"), self._legend_extra_edit)
        return section

    def _load_legend(self, options: dict[str, Any]) -> None:
        self._legend_show_combo.setCurrentIndex(max(0, self._legend_show_combo.findData(
            str(options.get("legend_show") or "auto"))))
        self._legend_loc_combo.setCurrentIndex(max(0, self._legend_loc_combo.findData(
            str(options.get("legend_loc") or ""))))
        self._legend_columns_spin.setValue(int(options.get("legend_columns") or 0))
        self._legend_title_edit.setText(str(options.get("legend_title") or ""))
        self._legend_size_spin.setValue(int(options.get("legend_size") or 0))
        self._legend_frame_check.setChecked(bool(options.get("legend_frame", True)))
        self._legend_extra_edit.setText(str(options.get("legend_extra") or ""))

    def _legend_payload(self) -> dict[str, Any]:
        return {
            "legend_show": str(self._legend_show_combo.currentData() or "auto"),
            "legend_loc": str(self._legend_loc_combo.currentData() or ""),
            "legend_columns": int(self._legend_columns_spin.value()),
            "legend_title": self._legend_title_edit.text().strip(),
            "legend_size": int(self._legend_size_spin.value()),
            "legend_frame": bool(self._legend_frame_check.isChecked()),
            "legend_extra": self._legend_extra_edit.text().strip(),
        }

    def _on_coordinate_chosen(self, index: int) -> None:
        """X, Y or Z chosen on the pills shows the coordinate's two sections, filled with that coordinate's settings."""
        axes = axis_options.AXES
        if not 0 <= index < len(axes):
            return
        self._coordinate_axis = axes[index]
        for section, title in ((self._scales_section, _("Scale and range")), (self._ticks_section, _("Ticks and grid"))):
            section.set_title(f"{title} - {axes[index].upper()}")
        self._show_coordinates()

    def _sync_coordinate_choice(self, _index: int = 0) -> None:
        """Z is there to choose on a 3D axis only."""
        self._coordinate_choice.set_three(self._projection_combo.currentData() == "3d")

    def _build_shared_properties_frame(self) -> tuple[InspectorSection, InspectorSection, InspectorSection]:
        """The axis-wide properties as three sections: Title, Position, Axes and borders."""
        title_section, title_form = self._new_form_section(_("Title"), "title")
        position_section, position_form = self._new_form_section(_("Position"), "position")
        appearance_section, appearance_form = self._new_form_section(_("Axes and borders"), "appearance")
        host = self

        # Two lines tall: a title over two lines ("Time" / "(s)") is typed as two
        # lines, Enter between them; stored with "\n", as typed titles were.
        self._axis_label_edit = QPlainTextEdit(title_section.body)
        self._axis_label_edit.setTabChangesFocus(True)
        line = self._axis_label_edit.fontMetrics().lineSpacing()
        self._axis_label_edit.setFixedHeight(2 * line + 14)
        self._projection_combo = PanelCombo(position_section.body)
        for label, value in (
            ("rectilinear", "rectilinear"),
            ("polar", "polar"),
            ("3d", "3d"),
        ):
            self._projection_combo.addItem(label, value)
        self._show_axis_check = PanelCheck(_("Ticks, labels and borders"), appearance_section.body)
        self._show_axis_check.setChecked(True)
        self._show_axis_check.setToolTip(_("Off, only the data are drawn: a picture, a map, a pie."))
        self._font_scale = FontScaleControl(title_section.body)
        # The halo, outline or shadow of this axis' texts; "Figure's" takes the figure's (Figure properties).
        self._text_effect = PathEffectCombo(title_section.body, inherit=_("Figure's"))
        # How the lines of a title or label written over several ("Time\n(s)") line up.
        self._lines_combo = PanelCombo(title_section.body)
        for value, label in (("center", "Centred"), ("left", "Left"), ("right", "Right")):
            self._lines_combo.addItem(_(label), value)
        self._lines_combo.setToolTip(_(
            "How the lines of a title or a label written on several lines stand against each other: centred, or all "
            "starting at the left, or all ending at the right. On one line it changes nothing."))

        self._title_loc_combo = PanelCombo(title_section.body)
        for value, label in (("center", "Centred"), ("left", "Left"), ("right", "Right")):
            self._title_loc_combo.addItem(_(label), value)
        self._title_pad_spin = QSpinBox(title_section.body)
        self._title_pad_spin.setRange(0, 200)
        self._title_pad_spin.setSpecialValueText(_("Auto"))
        self._title_pad_spin.setSuffix(" pt")
        self._title_pad_spin.setToolTip(_("The space between the title and the chart under it, in points. Auto is the style's."))

        title_form.add_row(_("Title"), self._axis_label_edit)
        title_form.add_row(_("Position"), self._title_loc_combo)
        title_form.add_row(_("Distance from chart"), self._title_pad_spin, self._title_pad_spin.toolTip())
        title_form.add_row(_("Line alignment"), self._lines_combo, self._lines_combo.toolTip())
        title_form.add_row(_("Font"), self._font_scale)
        title_form.add_row(_("Effect"), self._text_effect)

        position_form.add_row(_("Projection"), self._projection_combo)
        # This axis drawn on another one's cell: on its scales (contours over an image), or with a y scale of its own.
        self._over_combo = PanelCombo(position_section.body)
        self._configure_combo_width(self._over_combo, minimum_contents_length=10)
        self._over_combo.setToolTip(_("Draw this axis on another one, in place of a cell of its own."))
        self._own_y_check = PanelCheck(_("Own Y scale"), position_section.body)
        self._own_y_check.setToolTip(_("Its own Y scale at the right; otherwise the scales of the axis under it."))
        position_form.add_row(_("Draw over"), self._over_combo)
        position_form.add_row("", self._own_y_check)
        # How many points a series of this axis draws at most (it was the figure's, for all its axes at once).
        from app.widgets.chart_properties.figure_properties import (
            FigurePropertiesWidget,
        )

        self._max_points_combo = PanelCombo(position_section.body)
        self._max_points_combo.addItem(_("Figure's"), None)
        for label, value, tooltip in FigurePropertiesWidget.DOWNSAMPLE_THRESHOLDS:
            self._max_points_combo.addItem(_(label), value)
            self._max_points_combo.setItemData(self._max_points_combo.count() - 1, _(tooltip),
                                               Qt.ItemDataRole.ToolTipRole)
        self._max_points_combo.setToolTip(_("Draw at most this many points per series, sampling the rest away."))
        position_form.add_row(_("Max points"), self._max_points_combo)

        def check_row(checks: list[QCheckBox]) -> QWidget:
            # Each letter above its own box, centred: beside it, macOS' layout rectangle for a check box (smaller
            # than the box) let each letter fall under the next box.
            holder = QWidget(position_section.body)
            layout = QHBoxLayout(holder)
            stdSizeAndlayout(layout)
            layout.setSpacing(14)
            if mac_look():  # at the right of the row, as every value
                layout.addStretch(1)
            for check in checks:
                label = QLabel(check.text(), holder)
                label.setToolTip(check.toolTip())
                label.setAlignment(Qt.AlignmentFlag.AlignHCenter)
                check.setText("")
                check.setStyleSheet("QCheckBox { spacing: 0px; }")  # no words beside it: the box alone, centred
                keep_check_box_whole(check)
                column = QVBoxLayout()
                column.setContentsMargins(0, 0, 0, 0)
                column.setSpacing(2)
                column.addWidget(label, 0, Qt.AlignmentFlag.AlignHCenter)
                column.addWidget(check, 0, Qt.AlignmentFlag.AlignHCenter)
                layout.addLayout(column)
            if not mac_look():
                layout.addStretch(1)
            return holder

        position_form.add_row(_("Share scale"), check_row(list(self._share_checks.values())))

        # Said as what is drawn, a tick for each border there: "Visible: Hide" and "Hide spines" had to be read twice.
        appearance_form.add_row(_("Show"), self._show_axis_check)
        borders = QWidget(appearance_section.body)
        grid = QGridLayout(borders)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(22)  # a Mac box is laid out smaller than it is drawn
        grid.setVerticalSpacing(10)
        for place, check in zip(((0, 0), (0, 1), (1, 0), (1, 1)),
                                (self._spine_top_check, self._spine_bottom_check,
                                 self._spine_left_check, self._spine_right_check)):
            check.setChecked(True)
            check.setProperty("beside", True)
            grid.addWidget(check, place[0], place[1] + mac_look())  # there the empty column is the first
        grid.setColumnStretch(0 if mac_look() else 2, 1)
        self._show_axis_check.toggled.connect(borders.setEnabled)  # none is drawn without the axes
        appearance_form.add_row(_("Borders"), borders)
        del host
        return title_section, position_section, appearance_section

    # ------------------------------------------------------------------
    # Coordinates: one set of controls, applied to the X, Y, Z ticked
    # ------------------------------------------------------------------
    #: A coordinate's settings as the card shows them; min/max None is Auto.
    #: The Scale card's typed values with an Auto each: the range's ends, and the major ticks' interval.
    _RANGE_FIELDS: ClassVar[tuple[str, ...]] = ("min", "max", "interval")

    _COORDINATE_DEFAULTS: ClassVar[dict[str, Any]] = {
        "label": "", "scale": "linear", "base": 10.0, "invert": False, "secondary": "", "break": "",
        "tick_length": 0.0, "tick_rotation": 0.0, "tick_length_minor": 0.0, "tick_rotation_minor": 0.0,
        "min": None, "max": None, "interval": None,
        **{f"{kind}_{which}": axis_options.AUTO for kind in ("grid", "ticks") for which in axis_options.WHICH},
        # The grid's and the ticks' colour, "" the style's.
        **{f"{kind}_color_{which}": "" for kind in ("grid", "tick") for which in axis_options.WHICH},
    }

    def _build_coordinate_controls(self) -> None:
        """One control per setting; the values live per coordinate in ``_coordinates``."""
        self._coordinates: dict[str, dict[str, Any]] = {
            axis: dict(self._COORDINATE_DEFAULTS) for axis in axis_options.AXES
        }
        #: The coordinate the X, Y, Z tabs show now.
        self._coordinate_axis = "x"
        self._share_checks: dict[str, QCheckBox] = {}
        for axis in axis_options.AXES:
            check = PanelCheck(axis.upper(), self)
            check.setToolTip(_("Share the {axis} range with the other axes that share it.").format(axis=axis.upper()))
            self._share_checks[axis] = check
        self._coordinate_label = QLineEdit(self)
        self._scale_combo = PanelCombo(self)
        for value in AXIS_SCALES:
            self._scale_combo.addItem(AXIS_SCALE_LABELS.get(value, value), value)
        self._scale_combo.currentIndexChanged.connect(self._update_scale_control_state)
        self._scale_base_spin = QDoubleSpinBox(self)
        self._scale_base_spin.setRange(1.1, 1000.0); self._scale_base_spin.setDecimals(2); self._scale_base_spin.setValue(10.0)
        self._secondary_combo = PanelCombo(self)
        self._secondary_combo.setToolTip(_("A second scale along the top (x) or the right (y): this axis in other units."))
        for value, text in secondary_axis.conversion_choices():
            self._secondary_combo.addItem(_(text), value)
        # A broken axis: the values between two ends left out.
        self._break_edit = QLineEdit(self)
        self._break_edit.setPlaceholderText(_("from, to"))
        self._break_edit.setToolTip(_("Leave out the values between two ends - 10, 90 - so the two sides fill "
                                      "the axis: a few points far from the rest. Linear scale only; x and y."))
        self._invert_check = PanelCheck(_("Invert"), self)
        self._invert_check.setToolTip(_("Invert direction"))
        self._tick_length_spin = QDoubleSpinBox(self)
        self._tick_length_spin.setRange(0.0, 50.0); self._tick_length_spin.setDecimals(1); self._tick_length_spin.setSingleStep(0.5)
        self._tick_rotation_spin = QDoubleSpinBox(self)
        self._tick_rotation_spin.setRange(-180.0, 180.0); self._tick_rotation_spin.setDecimals(0); self._tick_rotation_spin.setSingleStep(15.0)
        self._minor_tick_length_spin = QDoubleSpinBox(self)
        self._minor_tick_length_spin.setRange(0.0, 50.0); self._minor_tick_length_spin.setDecimals(1); self._minor_tick_length_spin.setSingleStep(0.5)
        self._minor_tick_rotation_spin = QDoubleSpinBox(self)
        self._minor_tick_rotation_spin.setRange(-180.0, 180.0); self._minor_tick_rotation_spin.setDecimals(0); self._minor_tick_rotation_spin.setSingleStep(15.0)
        self._grid_combos: dict[str, QComboBox] = {}
        self._tick_combos: dict[str, QComboBox] = {}
        for which in axis_options.WHICH:
            grid = PanelCombo(self); tick = PanelCombo(self)
            for value, text in axis_options.GRID_CHOICES: grid.addItem(_(text), value)
            for value, text in axis_options.TICK_CHOICES: tick.addItem(_(text), value)
            self._grid_combos[which] = grid
            self._tick_combos[which] = tick
        # Their colours: Default leaves them to the style (and draws no grid that is off).
        self._colour_combos: dict[str, MatplotlibColorCombo] = {
            f"{kind}_color_{which}": MatplotlibColorCombo(self, include_none=True, none_label=DEFAULT_COLOR_LABEL)
            for kind in ("grid", "tick") for which in axis_options.WHICH}
        for edge in self._RANGE_FIELDS:
            # A plain field: a limit is typed (1e-3, 2.5, 1,5), not stepped -
            # a spin box's arrows step by an amount that fits no axis.
            edit = QLineEdit(self)
            edit.setPlaceholderText(_("Auto"))
            auto = PanelCheck(_("Auto"), self); auto.setChecked(True)
            if edge == "interval":
                edit.setToolTip(_("The step between major ticks, in the axis' units (days on a date axis): 0.5, "
                                  "10. A linear scale only; a comma works as the decimal point too."))
                auto.setToolTip(_("Automatic ticks"))
            else:
                edit.setToolTip(_("The axis' end, as a number: 0.5, 1e-3; a comma works as the decimal point too."))
                auto.setToolTip(_("Automatic range"))
            auto.toggled.connect(lambda checked, target=edit: self._limit_auto_toggled(target, checked))
            self._limit_edits[edge] = edit
            self._limit_auto_checks[edge] = auto
        self._linthresh_spin = QDoubleSpinBox(self)
        self._linthresh_spin.setRange(1e-9, 1e9)
        self._linthresh_spin.setDecimals(6)
        self._linthresh_spin.setValue(1.0)
        self._scale_formula_edit = QLineEdit(self)
        self._scale_formula_edit.setPlaceholderText("sqrt(x); x^2")
        self._scale_formula_edit.setToolTip(_("Two formulas of x: the scale, then its inverse, separated by ;"))
        self._spine_top_check = PanelCheck(_("Top"), self); self._spine_right_check = PanelCheck(_("Right"), self)
        self._spine_bottom_check = PanelCheck(_("Bottom"), self); self._spine_left_check = PanelCheck(_("Left"), self)
        # A change goes into every coordinate ticked - before the auto-apply
        # timer reads them for the payload.
        for field, signal in self._coordinate_signals().items():
            for one in signal:
                one.connect(lambda *_args, f=field: self._store_field(f))

    def _limit_auto_toggled(self, edit: QLineEdit, automatic: bool) -> None:
        """Auto: the field off and empty. Unticked: the field on, and in focus to type the limit."""
        edit.setEnabled(not automatic)
        if automatic:
            edit.clear()
        elif self.isVisible():
            edit.setFocus()

    def _coordinate_signals(self) -> dict[str, tuple[Any, ...]]:
        """Each coordinate setting and the signals that say it was changed."""
        signals: dict[str, tuple[Any, ...]] = {
            "label": (self._coordinate_label.textChanged,),
            "scale": (self._scale_combo.currentIndexChanged,),
            "base": (self._scale_base_spin.valueChanged,),
            "formula": (self._scale_formula_edit.editingFinished,),
            "invert": (self._invert_check.toggled,),
            "secondary": (self._secondary_combo.currentIndexChanged,),
            "break": (self._break_edit.editingFinished,),
            "tick_length": (self._tick_length_spin.valueChanged,),
            "tick_rotation": (self._tick_rotation_spin.valueChanged,),
            "tick_length_minor": (self._minor_tick_length_spin.valueChanged,),
            "tick_rotation_minor": (self._minor_tick_rotation_spin.valueChanged,),
        }
        for edge in self._RANGE_FIELDS:
            signals[edge] = (self._limit_edits[edge].editingFinished, self._limit_auto_checks[edge].toggled)
        for which in axis_options.WHICH:
            signals[f"grid_{which}"] = (self._grid_combos[which].currentIndexChanged,)
            signals[f"ticks_{which}"] = (self._tick_combos[which].currentIndexChanged,)
        for field, combo in self._colour_combos.items():
            signals[field] = (combo.currentIndexChanged,)
        return signals

    def _read_field(self, field: str) -> Any:
        """The value the card shows for *field*."""
        if field == "label":
            return self._coordinate_label.text().strip()
        if field == "invert":
            return bool(self._invert_check.isChecked())
        if field == "secondary":
            return str(self._secondary_combo.currentData() or "")
        if field == "formula":
            return self._scale_formula_edit.text().strip()
        if field == "break":
            return self._break_edit.text().strip()
        if field == "scale":
            return str(self._scale_combo.currentData() or "linear")
        if field in self._RANGE_FIELDS:
            if self._limit_auto_checks[field].isChecked():
                return None
            value = parse_limit(self._limit_edits[field].text())
            # A step is a positive number: zero or less is no step.
            return None if field == "interval" and value is not None and value <= 0 else value
        if field in self._colour_combos:
            return self._colour_combos[field].current_hex().strip()
        if field.startswith(("grid_", "ticks_")):
            kind, which = field.split("_", 1)
            combo = (self._grid_combos if kind == "grid" else self._tick_combos)[which]
            return str(combo.currentData() or axis_options.AUTO)
        return float(self._value_spins()[field].value())

    def _write_field(self, field: str, value: Any) -> None:
        """Show *value* for *field* in the card."""
        if field == "label":
            self._coordinate_label.setText(str(value or ""))
        elif field == "invert":
            self._invert_check.setChecked(bool(value))
        elif field == "secondary":
            self._select_combo_value(self._secondary_combo, value, "")
        elif field == "formula":
            self._scale_formula_edit.setText(str(value or ""))
        elif field == "break":
            self._break_edit.setText(str(value or ""))
        elif field == "scale":
            self._select_combo_value(self._scale_combo, value, "linear")
        elif field in self._RANGE_FIELDS:
            edit, auto = self._limit_edits[field], self._limit_auto_checks[field]
            auto.setChecked(value is None)
            edit.setText("" if value is None else f"{float(value):.12g}")
            edit.setEnabled(value is not None)
        elif field in self._colour_combos:
            combo = self._colour_combos[field]
            colour = str(value or "")
            if not (colour and (combo.set_current_hex(colour) or combo.set_current_name(colour))):
                combo.setCurrentIndex(0)
        elif field.startswith(("grid_", "ticks_")):
            kind, which = field.split("_", 1)
            combo = (self._grid_combos if kind == "grid" else self._tick_combos)[which]
            self._select_combo_value(combo, value, axis_options.AUTO)
        else:
            self._value_spins()[field].setValue(float(value))

    def _value_spins(self) -> dict[str, QDoubleSpinBox]:
        """The settings shown in a plain number box."""
        return {"base": self._scale_base_spin, "tick_length": self._tick_length_spin,
                "tick_rotation": self._tick_rotation_spin, "tick_length_minor": self._minor_tick_length_spin,
                "tick_rotation_minor": self._minor_tick_rotation_spin}

    def _targets(self) -> list[str]:
        """The coordinate the page edits: its tab's."""
        return [self._coordinate_axis]

    def _store_field(self, field: str) -> None:
        value = self._read_field(field)
        if field in self._RANGE_FIELDS and value is None and not self._limit_auto_checks[field].isChecked():
            # Not a number, or nothing: the limit it had stays, shown again.
            kept = self._coordinates[self._coordinate_axis].get(field)
            self._limit_edits[field].setText("" if kept is None else f"{float(kept):.12g}")
            return
        for axis in self._targets():
            self._coordinates[axis][field] = value

    def _show_coordinates(self) -> None:
        """Fill the page from its coordinate's settings, without applying anything."""
        values = self._coordinates[self._coordinate_axis]
        with self._form_signal_blocker():
            for field in self._COORDINATE_DEFAULTS:
                self._write_field(field, values[field])
        self._update_scale_control_state()

    #: What "Copy ticks and grid" copies from the coordinate shown to the others.
    _TICK_AND_GRID_FIELDS: tuple[str, ...] = (
        "grid_major", "grid_minor", "ticks_major", "ticks_minor",
        "tick_length", "tick_rotation", "tick_length_minor", "tick_rotation_minor",
        "grid_color_major", "grid_color_minor", "tick_color_major", "tick_color_minor",
    )

    def _copy_ticks_and_grid(self) -> None:
        """The shown coordinate's grid and ticks, given to X, Y and Z alike."""
        source = self._coordinates[self._coordinate_axis]
        for axis in axis_options.AXES:
            for field in self._TICK_AND_GRID_FIELDS:
                self._coordinates[axis][field] = source[field]
        self._queue_auto_apply()

    def _build_coordinate_sections(self) -> None:
        """One coordinate's settings, in two sections: those of the X, Y or Z chosen on the pills.

        Two short captions and two fields a row, the fields sharing the width:
        a long caption would widen the whole first column and squeeze every
        field into an unreadable stub.
        """
        for widget in (self._scale_combo, *self._grid_combos.values(), *self._tick_combos.values(),
                       *self._colour_combos.values()):
            widget.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
            widget.setMinimumContentsLength(7)
        for edge in self._RANGE_FIELDS:
            self._limit_edits[edge].setMinimumWidth(60)
        # Their ranges are huge; their values are short.
        for spin in (self._linthresh_spin, self._scale_base_spin, *self._value_spins().values()):
            spin.setMinimumWidth(70)
            spin.setMaximumWidth(120)

        def card(title: str, name: str) -> tuple[InspectorSection, QGridLayout, QWidget]:
            section = self._new_section(title, name)
            host = RuledRows(section.body)
            grid = QGridLayout(host)
            grid.setContentsMargins(0, 0, 0, 0)
            grid.setHorizontalSpacing(8)
            grid.setVerticalSpacing(9 if mac_look() else 6)  # room for the hairlines
            grid.setColumnStretch(1, 1)
            grid.setColumnStretch(3, 1)
            cast(QVBoxLayout, section.body.layout()).addWidget(host)
            return section, grid, host

        def row(parent: QWidget, widgets: list[QWidget], *, fill: bool = False) -> QWidget:
            """*widgets* side by side; with *fill* the first takes the width left."""
            holder = QWidget(parent)
            layout = QHBoxLayout(holder)
            stdSizeAndlayout(layout)
            layout.setContentsMargins(0, 0, 0, 0)
            for index, widget in enumerate(widgets):
                layout.addWidget(widget, 1 if fill and index == 0 else 0)
            if not fill:
                layout.addStretch(1)
            return holder

        # Label, scale and range.
        self._scales_section, grid, box = card(_("Scale and range"), "axisScaleCard")
        grid.addWidget(QLabel(panel_label(_("Label")), box), 0, 0)
        grid.addWidget(self._coordinate_label, 0, 1, 1, 3)
        grid.addWidget(QLabel(panel_label(_("Scale")), box), 1, 0)
        grid.addWidget(self._scale_combo, 1, 1)
        # One box beside the scale: its base for log, its linear zone for symlog.
        self._scale_parameter_caption = QLabel(panel_label(_("Base")), box)
        self._scale_parameter = QStackedWidget(box)
        self._scale_parameter.addWidget(self._scale_base_spin)
        self._scale_parameter.addWidget(self._linthresh_spin)
        self._scale_parameter.addWidget(self._scale_formula_edit)
        grid.addWidget(self._scale_parameter_caption, 1, 2)
        grid.addWidget(self._scale_parameter, 1, 3)
        # Min, Max and the tick Interval: a row each, the field and its Auto.
        for offset, (edge, text) in enumerate((("min", _("Min")), ("max", _("Max")), ("interval", _("Interval")))):
            grid.addWidget(QLabel(panel_label(text), box), 2 + offset, 0)
            grid.addWidget(row(box, [self._limit_edits[edge], self._limit_auto_checks[edge]], fill=True),
                           2 + offset, 1, 1, 3)
        grid.addWidget(self._invert_check, 5, 0, 1, 4)
        grid.addWidget(QLabel(panel_label(_("Also in")), box), 6, 0)
        grid.addWidget(self._secondary_combo, 6, 1, 1, 3)
        grid.addWidget(QLabel(panel_label(_("Break")), box), 7, 0)
        grid.addWidget(self._break_edit, 7, 1, 1, 3)

        # Ticks and grid: major and minor as columns.
        self._ticks_section, grid, box = card(_("Ticks and grid"), "axisTicksCard")
        grid.addWidget(QLabel(_("Major"), box), 0, 1, Qt.AlignmentFlag.AlignHCenter)
        grid.addWidget(QLabel(_("Minor"), box), 0, 2, 1, 2, Qt.AlignmentFlag.AlignHCenter)
        rows = (
            (_("Grid"), self._grid_combos["major"], self._grid_combos["minor"]),
            (_("Grid color"), self._colour_combos["grid_color_major"], self._colour_combos["grid_color_minor"]),
            (_("Ticks"), self._tick_combos["major"], self._tick_combos["minor"]),
            (_("Tick color"), self._colour_combos["tick_color_major"], self._colour_combos["tick_color_minor"]),
            (_("Length"), self._tick_length_spin, self._minor_tick_length_spin),
            (_("Rotation"), self._tick_rotation_spin, self._minor_tick_rotation_spin),
        )
        for index, (text, major, minor) in enumerate(rows, start=1):
            grid.addWidget(QLabel(panel_label(text), box), index, 0)
            grid.addWidget(major, index, 1)
            grid.addWidget(minor, index, 2, 1, 2)
        copy = QPushButton(_("Copy to X, Y and Z"), box)
        copy.setToolTip(_("Give X, Y and Z this coordinate's grid and ticks."))
        copy.clicked.connect(self._copy_ticks_and_grid)
        grid.addWidget(copy, len(rows) + 1, 1, 1, 3, Qt.AlignmentFlag.AlignLeft)

    def _build_axis_selector_section(self) -> QWidget:
        """Create axis selector, axis actions and renderer display."""
        section = CardFrame(self, "axisSelectorCard")
        self._axis_selector_card = section
        raw_layout = section.layout()
        if not isinstance(raw_layout, QVBoxLayout):
            raise RuntimeError("CardFrame did not create a vertical box layout")
        layout = raw_layout

        # The axis' name above its menu, as the Series page does.
        self._axis_combo = PanelCombo(section)
        self._axis_combo.setProperty("leading", True)
        self._configure_combo_width(self._axis_combo, minimum_contents_length=24)
        # The tooltip that keeps the elided name readable is wired by
        # configure_combo_width, so it is not repeated here.
        self._axis_combo.currentIndexChanged.connect(self._on_axis_combo_changed)
        self._axis_combo.activated.connect(
            lambda index: self.axis_picked.emit(int(self._axis_combo.itemData(index)))
            if self._axis_combo.itemData(index) is not None else None
        )
        layout.addWidget(self._axis_combo)  # the menu is the Axis page's stepper: no arrows here

        action_row = QWidget(section)
        action_layout = QHBoxLayout(action_row)
        stdSizeAndlayout(action_layout)

        self._btn_move_up = create_action_button(
                                parent=action_row,
                                action_id="up",
                                action=self._on_move_up_clicked,
                                layout=action_layout,
                            )
        self._btn_move_down = create_action_button(
                                  parent=action_row,
                                  action_id="down",
                                  action=self._on_move_down_clicked,
                                  layout=action_layout,
                              )
        self._btn_delete = create_action_button(
                               parent=action_row,
                               action_id="delete",
                               action=self._on_delete_clicked,
                               layout=action_layout,
                           )
        # No Apply button: every field applies itself a short moment after
        # it changes (see _connect_auto_apply). Up / Down / Delete stay -
        # they reorder and remove axes, not commit the form.
        action_layout.addStretch(1)
        layout.addWidget(action_row)

        self._renderer_value = QLabel("", section)
        self._renderer_value.setObjectName("axisRendererValue")
        self._renderer_value.setProperty("rendererLabel", True)
        self._renderer_value.setContentsMargins(0, 0, 0, 0)
        self._renderer_value.setWordWrap(True)
        self._renderer_value.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse
        )
        mark_destructive_button(self._btn_delete)  # red, as every delete of the app
        show_as_arrow(self._btn_move_up)
        show_as_arrow(self._btn_move_down, down=True)
        self._btn_delete.setIconSize(QSize(14, 14))  # a small icon, so a short word keeps room beside it
        self._btn_delete.setMinimumWidth(78)
        if sys.platform == "darwin":  # a Mac button is its word
            self._btn_delete.setIcon(QIcon())
        self._renderer_value.hide()
        return section

    def _update_scale_control_state(self) -> None:
        """Enable only the scale parameters the scales actually use."""
        shown = str(self._scale_combo.currentData() or "linear")
        linear_zone = shown in ("symlog", "asinh")
        if hasattr(self, "_scale_parameter"):
            if shown == "function":
                widget, caption, tip = self._scale_formula_edit, _("Formula"), self._scale_formula_edit.toolTip()
            elif linear_zone:
                widget, caption, tip = (self._linthresh_spin, _("Linear zone"),
                                        _("The linear region around zero of a symlog or asinh scale."))
            else:
                widget, caption, tip = self._scale_base_spin, _("Base"), _("The base of a log scale.")
            self._scale_parameter.setCurrentWidget(widget)
            self._scale_parameter_caption.setText(panel_label(caption))
            self._scale_parameter_caption.setToolTip(tip)
        self._scale_formula_edit.setEnabled(shown == "function")
        self._scale_base_spin.setEnabled(shown == "log")
        self._linthresh_spin.setEnabled(linear_zone)
        # An even step between ticks is a linear scale's: log and symlog keep their own ticks.
        linear = shown == "linear"
        self._limit_auto_checks["interval"].setEnabled(linear)
        self._limit_edits["interval"].setEnabled(linear and not self._limit_auto_checks["interval"].isChecked())

    def _selected_scales(self) -> tuple[str, str, str]:
        """The x, y and z scales, defaulting to linear."""
        return tuple(str(self._coordinates[a]["scale"] or "linear") for a in axis_options.AXES)  # type: ignore[return-value]

    # ------------------------------------------------------------------
    # Scale / tick / grid / spine options
    # ------------------------------------------------------------------
    def _extended_option_widgets(self) -> tuple[QWidget, ...]:
        """Return the controls added by the scale and decoration sections."""
        return (
            self._scale_combo,
            self._scale_base_spin,
            self._linthresh_spin,
            self._scale_formula_edit,
            self._invert_check,
            self._secondary_combo,
            self._break_edit,
            self._tick_length_spin,
            self._tick_rotation_spin,
            self._minor_tick_length_spin,
            self._minor_tick_rotation_spin,
            self._spine_top_check,
            self._spine_right_check,
            self._spine_bottom_check,
            self._spine_left_check,
            *self._limit_auto_checks.values(),
            *self._grid_combos.values(),
            *self._tick_combos.values(),
            *self._limit_edits.values(),
        )

    @staticmethod
    def _select_combo_value(combo: QComboBox, value: object, fallback: str) -> None:
        """Select a combo entry by data, falling back when it is unknown."""
        index = combo.findData(str(value if value is not None else fallback))
        combo.setCurrentIndex(index if index >= 0 else max(0, combo.findData(fallback)))

    @staticmethod
    def _float_option(options: dict[str, Any], key: str, default: float) -> float:
        """Read a float option, keeping the default when it is unusable."""
        try:
            return float(options.get(key, default))
        except (TypeError, ValueError):
            applogger.warning("Invalid axis option %s=%r", key, options.get(key))
            return default

    def _load_extended_axis_options(self, options: dict[str, Any]) -> None:
        """Populate the scale, tick, grid and spine settings from options."""
        self._linthresh_spin.setValue(self._float_option(options, "x_linthresh", 1.0))
        legacy_tick_length = self._float_option(options, "tick_length", 0.0)
        for axis in axis_options.AXES:
            values = self._coordinates[axis]
            scale = str(options.get(f"{axis}_scale") or "linear")
            values["scale"] = scale if scale in AXIS_SCALES else "linear"
            values["base"] = self._float_option(options, f"{axis}_scale_base", 10.0) or 10.0
            values["invert"] = bool(options.get(f"invert_{axis}", False))
            values["formula"] = str(options.get(f"{axis}_scale_formula") or "")
            values["secondary"] = str(options.get(f"secondary_{axis}") or "")
            values["break"] = str(options.get(f"{axis}_break") or "")
            values["tick_length"] = self._float_option(options, f"{axis}_tick_length", legacy_tick_length) or 0.0
            values["tick_rotation"] = self._float_option(options, f"{axis}_tick_rotation", 0.0) or 0.0
            values["tick_length_minor"] = self._float_option(options, f"{axis}_minor_tick_length", 0.0) or 0.0
            values["tick_rotation_minor"] = self._float_option(options, f"{axis}_minor_tick_rotation", 0.0) or 0.0
            # Through axis_options so a figure saved before these existed opens
            # with the settings it actually had, rather than with four Autos.
            for which in axis_options.WHICH:
                values[f"grid_{which}"] = axis_options.grid_setting(options, axis, which)
                values[f"ticks_{which}"] = axis_options.tick_setting(options, axis, which)
                for kind in ("grid", "tick"):
                    values[f"{kind}_color_{which}"] = str(options.get(axis_options.colour_key(axis, kind, which))
                                                          or "")
            for edge in ("min", "max"):
                values[edge] = axis_options.manual_limit(options, axis, edge)
            values["interval"] = axis_options.manual_interval(options, axis)
        for name, check in self._spine_checks().items():
            check.setChecked(not options.get(f"hide_spine_{name}", False))
        self._show_coordinates()

    def _clear_extended_axis_options(self) -> None:
        """Reset the scale, tick, grid and spine controls to their defaults."""
        self._load_extended_axis_options({})
        self._update_scale_control_state()

    def _spine_checks(self) -> dict[str, QCheckBox]:
        """The boxes of the borders, ticked for one that is drawn, by spine name."""
        return {
            "top": self._spine_top_check,
            "right": self._spine_right_check,
            "bottom": self._spine_bottom_check,
            "left": self._spine_left_check,
        }

    def _extended_axis_options_payload(self) -> dict[str, Any]:
        """Return the scale, tick, grid and spine part of the axis payload.

        Optional numeric settings are emitted as None when they are zero or the
        control is disabled, so that "not configured" stays distinguishable from
        "configured to zero" once the payload reaches the renderer.
        """
        coordinates = self._coordinates
        scales = self._selected_scales()
        payload: dict[str, Any] = {
            # One threshold control for all three: symlog's linear region is a
            # property of the data's units, and an axis whose scale is not
            # symlog ignores the key entirely.
            "x_linthresh": float(self._linthresh_spin.value()) if {"symlog", "asinh"} & set(scales) else None,
            # Legacy global length follows X for older renderers/projects.
            "tick_length": coordinates["x"]["tick_length"] or None,
        }
        payload["y_linthresh"] = payload["z_linthresh"] = payload["x_linthresh"]
        for axis, scale in zip(axis_options.AXES, scales):
            values = coordinates[axis]
            payload[f"{axis}_scale"] = scale
            payload[f"{axis}_scale_base"] = float(values["base"]) if scale in {"log", "symlog"} else None
            payload[f"invert_{axis}"] = bool(values["invert"])
            payload[f"{axis}_scale_formula"] = (values["formula"] or None) if scale == "function" else None
            payload[f"secondary_{axis}"] = str(values["secondary"] or "")
            payload[f"{axis}_break"] = str(values["break"] or "") or None
            payload[f"{axis}_tick_length"] = values["tick_length"] or None
            payload[f"{axis}_tick_rotation"] = float(values["tick_rotation"])
            payload[f"{axis}_minor_tick_length"] = values["tick_length_minor"] or None
            payload[f"{axis}_minor_tick_rotation"] = float(values["tick_rotation_minor"])
            for which in axis_options.WHICH:
                payload[axis_options.grid_key(axis, which)] = values[f"grid_{which}"]
                payload[axis_options.tick_key(axis, which)] = values[f"ticks_{which}"]
                for kind in ("grid", "tick"):
                    payload[axis_options.colour_key(axis, kind, which)] = values[f"{kind}_color_{which}"] or None
            for edge in ("min", "max"):
                payload[axis_options.limit_key(axis, edge)] = values[edge]
            payload[axis_options.interval_key(axis)] = values["interval"]

        # The legacy keys are written as the settings imply, so a figure
        # edited here still renders in a build that predates them - and so
        # nothing downstream reads a stale "grid: True" that the user has
        # since turned off.
        payload["grid"] = False
        payload["grid_which"] = "major"
        payload["grid_axis"] = "both"
        payload["minor_ticks"] = any(
            coordinates[axis]["ticks_minor"] not in (axis_options.AUTO, axis_options.OFF)
            for axis in axis_options.AXES
        )
        payload["limits_mode"] = getattr(axis_options, "LIMITS_MANUAL", "manual")

        for name, check in self._spine_checks().items():
            payload[f"hide_spine_{name}"] = not check.isChecked()

        return payload

    def _build_kwargs_section(self) -> QWidget:
        """Create the host section for DictEditorPanel."""
        section = self._new_section(_("Renderer options"), "kwargs", collapsed=True)
        section.setSizePolicy(
            QSizePolicy.Policy.Expanding,
            QSizePolicy.Policy.Preferred,
        )
        layout = cast(QVBoxLayout, section.body.layout())
        # The reset button is not built here: it belongs on the editor's own
        # search row (see rebuild_kwargs_editor), and the editor is rebuilt
        # from scratch for every axis, so the button is too.
        self._kwargs_host = QFrame(section)
        self._kwargs_host.setObjectName("axisKwargsPanel")
        self._kwargs_host.setFrameShape(QFrame.Shape.NoFrame)
        self._kwargs_host.setMinimumHeight(self.KWARGS_PANEL_MIN_HEIGHT)
        self._kwargs_host.setSizePolicy(
            QSizePolicy.Policy.Expanding,
            QSizePolicy.Policy.Expanding,
        )
        self._kwargs_layout = QVBoxLayout(self._kwargs_host)
        self._kwargs_layout.setContentsMargins(0, 0, 0, 0)
        self._kwargs_layout.setSpacing(0)

        placeholder = QLabel(
            _("Additional kwargs editor can be inserted here by the host."),
            self._kwargs_host,
        )
        placeholder.setWordWrap(True)
        placeholder.setContentsMargins(0, 0, 0, 0)
        self._kwargs_layout.addWidget(placeholder, 0)
        layout.addWidget(self._kwargs_host, 1)
        return section

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------
    # set_connected_figure is BaseProperties': attach the four attributes,
    # then call _reload_from_descriptor() below, which already ends by
    # enabling or disabling this editor's own controls itself.

    def clear_connected_figure(self) -> None:
        """Reset UI and disable editing."""
        self.setUpdatesEnabled(False)
        try:
            self._current_axis_id = None
            self._axis_map.clear()
            with QSignalBlocker(self._axis_combo):
                self._axis_combo.clear()
            self._clear_axis_fields()
            super().clear_connected_figure()
        finally:
            self.setUpdatesEnabled(True)

    def current_axis_id(self) -> int | None:
        """Return the currently selected axis id."""
        return self._current_axis_id

    def select_axis(self, axis_id: int) -> bool:
        """Show *axis_id* (a click on it in the chart); False when it is not in the selector."""
        index = self._axis_combo.findData(int(axis_id))
        if index < 0:
            return False
        if index != self._axis_combo.currentIndex():
            self._axis_combo.setCurrentIndex(index)
        return True

    def show_coordinate(self, coordinate: str | None) -> None:
        """The pill of *coordinate* ("x", "y", "z"), or the Title section for None (a click on the title)."""
        axes = axis_options.AXES
        if coordinate in axes:
            self._scales_section.set_open(True)
            self._coordinate_choice.set_current_index(axes.index(coordinate))
            self._pages.ensureWidgetVisible(self._coordinate_choice)
        else:
            self._title_section.set_open(True)
            self._pages.ensureWidgetVisible(self._title_section)

    def set_kwargs_widget(self, widget: QWidget) -> None:
        """Replace kwargs host content."""
        self._replace_layout_widget(self._kwargs_layout, widget)

    def _abandon_kwargs_editor(self) -> None:
        """Drop the live editor before showing a note widget in its place."""
        self._kwargs_build_signature = None
        if self._kwargs_editor is not None:
            self._kwargs_editor.commit_pending_edits()
            self._kwargs_editor = None

    def rebuild_kwargs_editor(self, axis_id: int | None) -> None:
        """Rebuild the renderer kwargs editor for ``axis_id``.

        A no-op when the axis, its renderer and its resolved kwargs values
        are all identical to the last build. ``_reload_property_widgets``
        calls this on every series reorder, axis move and layout-preset
        apply in ``main_window.py`` even though none of those touch the
        selected axis's own renderer or kwargs, and a full rebuild replaces
        the whole ``DictEditorPanel`` tree - one row per kwarg - for no
        visible change. The comparison is on the *resolved values*
        (``get_kwargs(current_options)``), not on object identity or on
        ``axis_kwargs`` alone, so a real change is still picked up however
        it happened - Undo included - even with the axis_id and renderer
        unchanged: any option that feeds a kwarg's resolution changes what
        this computes, not just the axis_kwargs sub-dict (see
        ``BaseAxisRenderer._sources``).
        """
        axis_desc = self._axis_map.get(int(axis_id)) if axis_id is not None else None
        if axis_desc is None:
            self._abandon_kwargs_editor()
            self.set_kwargs_widget(self._build_note_widget(_("Select an axis to edit kwargs.")))
            return

        renderer_key = self._axis_renderer(axis_desc, self._axis_options(axis_desc))
        if not renderer_key:
            self._abandon_kwargs_editor()
            self.set_kwargs_widget(self._build_note_widget(_("Renderer not found.")))
            return

        renderer: RendererConfig | None = get_renderer(renderer_key)
        if renderer is None:
            self._abandon_kwargs_editor()
            self.set_kwargs_widget(self._build_note_widget(_("Renderer not found.")))
            return

        try:
            renderer_class = import_class_from_file(renderer)
            if renderer_class is None:
                raise RuntimeError("Renderer class not found")
            renderer_instance = renderer_class()
        except Exception:
            applogger.exception("Failed to load renderer kwargs schema")
            self._abandon_kwargs_editor()
            self.set_kwargs_widget(
                self._build_note_widget(_("Failed to load renderer kwargs schema."))
            )
            return

        # Both of the renderer's dicts: what goes to Matplotlib, and what it reads itself (fill, plane, spy...).
        options_schema = dict(getattr(renderer_instance, "Options", None) or {})
        schema = {**(getattr(renderer_instance, "Kwargs", None) or {}), **options_schema}
        if not schema:
            self._abandon_kwargs_editor()
            self.set_kwargs_widget(
                self._build_note_widget(_("No kwargs available for this renderer."))
            )
            return
        if self._repo is None:
            return

        axis_id_int = int(axis_id) if axis_id is not None else 0
        current_options: dict[str, Any] = _plain_options(
            self._repo.get_axis_options(axis_id_int) or {}
        )
        values = renderer_instance.get_kwargs(current_options)
        values.update(kwarg_spec.resolve(options_schema, renderer_instance._sources(current_options)))
        self._option_defaults = {key: kwarg_spec.as_meta(meta).get("default") for key, meta in options_schema.items()}

        signature = (axis_id_int, renderer_key, tuple(sorted(values.items())))
        if self._kwargs_editor is not None and signature == self._kwargs_build_signature:
            return

        if self._kwargs_editor is not None:
            self._kwargs_editor.commit_pending_edits()
            self._kwargs_editor = None

        editor = DictEditorPanel(schema, self)
        self._configure_kwargs_editor(editor)
        if values:
            editor.set_values(values)
            self._configure_kwargs_editor(editor)
        # Auto-apply dropped the Apply button (see _connect_auto_apply); this
        # editor is rebuilt from scratch per axis/renderer rather than wired
        # up front like the static form controls, so it has to queue its own
        # apply here or a kwargs edit is never persisted until some other
        # field happens to be touched too.
        editor.valuesChanged.connect(self._queue_auto_apply)

        # DictEditorPanel.reset_to_defaults() already existed - every kwarg's
        # schema default *is* the "leave this to the style sheet" sentinel
        # (see kwarg_spec.DEFAULT) - it just had no button anywhere calling
        # it, so the only way back to "stop overriding this" was retyping
        # "default" into each row by hand. Resets the live editor only, the
        # same as any other edit here: auto-apply persists it a moment later.
        #
        # Built per editor, and on the editor's own search row: one strip of
        # chrome over the tree instead of two, and no button left behind on
        # a tab showing "select an axis" with nothing to reset. It is owned
        # by the editor from here on, so it dies with it on the next rebuild
        # rather than being a stale pointer into a deleted panel.
        reset_button = mark_icon_only(
            create_action_button(
                parent=editor,
                action_id="reset_kwargs_to_defaults",
                action=self._reset_kwargs_to_defaults,
                layout=None,
            )
        )
        if reset_button is not None:
            editor.add_search_row_widget(reset_button)

        self._kwargs_editor = editor
        self._kwargs_build_signature = signature
        self.set_kwargs_widget(editor)

    def clean_kwargs(self) -> dict[str, Any]:
        """Commit and return the kwargs values, the empty ones left out - unless leaving one out would uncover a
        value stored outside the panel.

        A report figure (Distribution, Statistics) keeps some settings in the axis' own options rather than in
        ``axis_kwargs`` - the histogram's ``distribution_fit``, say. Those are read after ``axis_kwargs``, so a
        setting cleared here and dropped came back from there: emptying the fit drew the Normal curve again.
        For those the cleared setting is written as its default, which wins.
        """
        if self._kwargs_editor is None:
            return {}
        self._kwargs_editor.commit_pending_edits()
        values = cast(dict[str, Any], self._kwargs_editor.get_values())
        stored = self._options_below_kwargs()
        schema = self._kwargs_editor.config
        cleaned: dict[str, Any] = {}
        for key, value in values.items():
            # A renderer's own option left at its default is not written: written, it would win over a series' style.
            if key in self._option_defaults and value == self._option_defaults[key] and key not in stored:
                continue
            if value != "":
                cleaned[key] = value
            elif key in stored:
                # Cleared over a stored value: the setting's own default, said explicitly so it wins.
                meta = schema.get(key)
                cleaned[key] = meta.get("default") if isinstance(meta, dict) else None
        return cleaned

    def _options_below_kwargs(self) -> set[str]:
        """The settings the axis keeps with a value in its own options, read after ``axis_kwargs``."""
        if self._repo is None or self._kwargs_build_signature is None:
            return set()
        options = self._repo.get_axis_options(int(self._kwargs_build_signature[0])) or {}
        return {str(key) for key, value in options.items()
                if key not in ("axis_kwargs", "renderer_options") and value not in (None, "")}

    def _reset_kwargs_to_defaults(self) -> None:
        """Reset every row of the kwargs editor to "leave it to the style".

        Only the live editor changes here - exactly like typing a new value
        into any other row, this is not applied to the axis until Apply is
        pressed, so a reset can still be backed out of.
        """
        if self._kwargs_editor is None:
            return
        self._kwargs_editor.reset_to_defaults()

    def _build_note_widget(self, text: str) -> QWidget:
        note = QLabel(text, self)
        note.setWordWrap(True)
        note.setContentsMargins(0, 0, 0, 0)
        return note

    def _configure_kwargs_editor(self, editor: QWidget) -> QWidget:
        """Make renderer kwargs content expand without forcing panel growth."""
        if isinstance(editor, QFrame):
            editor.setFrameShape(QFrame.Shape.NoFrame)
            editor.setLineWidth(0)
            editor.setMidLineWidth(0)

        set_resizable = getattr(editor, "setWidgetResizable", None)
        if callable(set_resizable):
            set_resizable(True)
        horizontal_policy = getattr(editor, "setHorizontalScrollBarPolicy", None)
        if callable(horizontal_policy):
            horizontal_policy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        vertical_policy = getattr(editor, "setVerticalScrollBarPolicy", None)
        if callable(vertical_policy):
            vertical_policy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)

        editor.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        editor.setMinimumHeight(min(editor.sizeHint().height(), self.KWARGS_PANEL_MIN_HEIGHT))
        editor.setMaximumHeight(MAX_QT_HEIGHT)
        editor.setContentsMargins(0, 0, 0, 0)
        editor.updateGeometry()
        return editor

    # ------------------------------------------------------------------
    # Data loading
    # ------------------------------------------------------------------
    def _set_enabled_state(self, enabled: bool) -> None:
        """Enable or disable interactive controls."""
        widgets: tuple[QWidget, ...] = (
            self._axis_combo,
            self._btn_move_up,
            self._btn_move_down,
            self._btn_delete,
            self._axis_label_edit,
            self._projection_combo,
            self._show_axis_check,
            self._over_combo,
            self._own_y_check,
            self._max_points_combo,
            *self._legend_widgets(),
            self._background,
            self._renderer_value,
            self._pages,
        )
        for widget in widgets:
            widget.setEnabled(enabled)
        self._update_axis_action_buttons()

    def _reload_from_descriptor(self) -> None:
        """Rebuild the axis selector from the current descriptor."""
        if self._repo is None or self._figure_id is None:
            self.clear_connected_figure()
            return

        self.setUpdatesEnabled(False)
        try:
            desc = self._repo.load_figure_descriptor(self._figure_id)
            previous_axis_id = self._current_axis_id
            self._axis_map.clear()
            # Not nulled here: every caller of set_connected_figure/
            # reload_controls follows it with rebuild_kwargs_editor, and
            # that method now owns the editor's lifecycle - it commits and
            # replaces it when the axis/renderer/kwargs actually changed,
            # and leaves it alone (skipping a full QTreeWidget rebuild)
            # when they did not. Nulling it here unconditionally would
            # defeat that: rebuild_kwargs_editor only skips when an editor
            # is still there to reuse.

            with QSignalBlocker(self._axis_combo):
                self._axis_combo.clear()
                if desc is None:
                    applogger.warning(
                        "No figure descriptor found for figure_id=%s. Axis editing disabled.",
                        self._figure_id,
                    )
                    return
                for axis_desc in self._axes_from_descriptor(desc):
                    axis_id = int(axis_desc.id)
                    self._axis_map[axis_id] = axis_desc
                    self._axis_combo.addItem(
                        self._axis_display_label(axis_desc, axis_id),
                        axis_id,
                    )
        finally:
            self.setUpdatesEnabled(True)

        if self._axis_combo.count() == 0:
            self._load_axis_descriptor(None)
            self._update_axis_action_buttons()
            self._set_enabled_state(False)
            return
        self._set_enabled_state(True)
        self._select_axis(previous_axis_id)

    def _axes_from_descriptor(self, desc: Any) -> list[AxisDescriptorLike]:
        """Return axes from a validated descriptor."""
        axes = getattr(desc, "axes", None)
        if axes is None:
            applogger.error(
                "Figure descriptor id=%r has no axes list. Axis editing stopped.",
                getattr(desc, "id", self._figure_id),
            )
            return []
        return list(axes)

    def _select_axis(self, preferred_axis_id: int | None) -> None:
        """Select the previous axis when possible, otherwise select the first."""
        index_to_select = 0
        if preferred_axis_id is not None:
            for index in range(self._axis_combo.count()):
                axis_id_data = self._axis_combo.itemData(index)
                if axis_id_data is not None and int(axis_id_data) == preferred_axis_id:
                    index_to_select = index
                    break
        self._axis_combo.setCurrentIndex(index_to_select)
        self._on_axis_combo_changed(index_to_select)

    def _update_axis_action_buttons(self) -> None:
        """Enable axis structure buttons for the current combo row."""
        has_axes = self._axis_combo.count() > 0
        current_index = self._axis_combo.currentIndex()
        is_enabled = self._axis_combo.isEnabled() and has_axes
        self._btn_move_up.setEnabled(is_enabled and current_index > 0)
        self._btn_move_down.setEnabled(
            is_enabled and current_index < self._axis_combo.count() - 1
        )
        self._btn_delete.setEnabled(is_enabled)

    # ------------------------------------------------------------------
    # Descriptor binding
    # ------------------------------------------------------------------
    def _axis_display_label(
        self,
        axis_desc: AxisDescriptorLike,
        axis_id: int,
    ) -> str:
        """Build combo text for one axis."""
        options = self._axis_options(axis_desc)
        # The list names an untitled axis by its number: an empty row cannot be picked out.
        title = axis_options.axis_title(options, getattr(axis_desc, "title", "") or "") or f"Axis {axis_id}"
        renderer = self._axis_renderer(axis_desc, options)
        return f"{title} [{renderer}]" if renderer else title

    def _shares(self, key: str, options: dict[str, Any]) -> bool:
        """The Share box of the selected axis, ticked as the Figure page's: z says it itself, x and y may be
        shared without the axis saying so (the first axis of a group)."""
        figure = None
        if key in layout_edit.SHARE_KEYS and self._repo is not None and self._figure_id is not None:
            figure = self._repo.load_figure_descriptor(self._figure_id)  # as stored now: the map writes it too
        if figure is None or self._current_axis_id is None:
            return bool(options.get(key, False))
        return layout_edit.shares(layout_edit.FigureLayout.of(figure).options(), key, self._current_axis_id)

    def _load_draw_over(self, axis_id: int, options: dict[str, Any]) -> None:
        """The axes this one can be drawn over: the others that are not themselves over one."""
        self._over_combo.clear()
        self._over_combo.addItem(_("Nothing (its own cell)"), None)
        others = {int(other): desc for other, desc in self._axis_map.items() if int(other) != axis_id}
        covered = any(self._axis_options(desc).get("twin_of") == axis_id for desc in others.values())
        for other, desc in others.items():
            if not covered and self._axis_options(desc).get("twin_of") is None:
                self._over_combo.addItem(self._axis_display_label(desc, other), other)
        index = self._over_combo.findData(options.get("twin_of"))
        self._over_combo.setCurrentIndex(max(0, index))
        self._over_combo.setEnabled(self._over_combo.count() > 1)
        self._own_y_check.setChecked(index > 0 and not options.get("overlay"))

    def _load_axis_descriptor(self, axis_desc: AxisDescriptorLike | None) -> None:
        """Load one axis descriptor into the form."""
        if axis_desc is None:
            self._clear_axis_fields()
            return

        options = self._axis_options(axis_desc)
        projection = str(options.get("projection") or "rectilinear").strip()
        renderer = self._axis_renderer(axis_desc, options)
        self._current_axis_id = int(axis_desc.id)

        with self._form_signal_blocker():
            # Each "\n" shown as the line break it draws.
            self._axis_label_edit.setPlainText(
                display_text(axis_options.axis_title(options, getattr(axis_desc, "title", "") or "")))
            for axis in axis_options.AXES:
                # What the chart shows: the option when there is one, else the
                # descriptor's own column (the auto label a new chart gets from
                # its data column). Reading only the options showed such a
                # label as empty, and the next edit of any axis parameter wrote
                # that emptiness back over it - the label vanished.
                stored = options.get(f"{axis}_label")
                if stored is None:
                    stored = getattr(axis_desc, f"{axis}_label", "")
                self._coordinates[axis]["label"] = str(stored or "").strip()
                self._share_checks[axis].setChecked(self._shares(f"share{axis}", options))
            self._projection_combo.setCurrentIndex(
                max(0, self._projection_combo.findData(projection))
            )
            self._sync_coordinate_choice()  # the combo's own signals are held here
            self._show_axis_check.setChecked(
                not options.get("hide_axis", options.get("hidden", False))
            )
            self._load_draw_over(int(axis_desc.id), options)
            index = self._max_points_combo.findData(options.get("downsample_threshold"))
            self._max_points_combo.setCurrentIndex(max(0, index))
            self._lines_combo.setCurrentIndex(
                max(0, self._lines_combo.findData(str(options.get("label_multialignment") or "center")))
            )
            self._title_loc_combo.setCurrentIndex(
                max(0, self._title_loc_combo.findData(str(options.get("title_loc") or "center"))))
            self._title_pad_spin.setValue(int(options.get("title_pad") or 0))
            self._font_scale.set_factor(options.get("font_scale", 1.0))
            if not self._text_effect.set_current_effect(str(options.get("text_effect") or "")):
                self._text_effect.set_current_effect("")
            self._load_legend(options)
            self._background.load(options)
            self._load_extended_axis_options(options)

        # Translated for reading; the raw chart_type is what the signal
        # carries, since every listener looks the renderer up by that name.
        self._renderer_key = renderer
        self._renderer_value.setText(tr(renderer))
        self.renderer_changed.emit(renderer)

    class _FormSignalBlocker:
        """Small context manager that owns QSignalBlocker instances."""

        def __init__(self, widgets: tuple[QWidget, ...]) -> None:
            self._widgets = widgets
            self._blockers: list[QSignalBlocker] = []

        def __enter__(self) -> None:
            self._blockers = [QSignalBlocker(widget) for widget in self._widgets]

        def __exit__(self, *_exc: object) -> None:
            self._blockers.clear()

    def _form_signal_blocker(self) -> _FormSignalBlocker:
        return self._FormSignalBlocker(
            (
                self._axis_label_edit,
                self._coordinate_label,
                self._projection_combo,
                *self._share_checks.values(),
                self._show_axis_check,
            self._over_combo,
            self._own_y_check,
            self._max_points_combo,
                self._lines_combo,
            *self._legend_widgets(),
            *self._background.fields(),
            )
            + self._extended_option_widgets()
        )

    def _clear_axis_fields(self) -> None:
        """Clear axis-specific form fields."""
        self._current_axis_id = None
        with self._form_signal_blocker():
            self._axis_label_edit.clear()
            for axis in axis_options.AXES:
                self._coordinates[axis] = dict(self._COORDINATE_DEFAULTS)
            self._projection_combo.setCurrentIndex(0)
            self._sync_coordinate_choice()
            self._show_axis_check.setChecked(True)
            self._over_combo.clear()
            self._own_y_check.setChecked(False)
            self._max_points_combo.setCurrentIndex(0)
            self._lines_combo.setCurrentIndex(0)
            self._title_loc_combo.setCurrentIndex(0)
            self._title_pad_spin.setValue(0)
            self._font_scale.set_factor(1.0)
            self._text_effect.set_current_effect("")
            self._load_legend({})
            self._background.load({})
            self._clear_extended_axis_options()
        self._renderer_key = ""
        self._renderer_value.clear()
        self.renderer_changed.emit("")

    def _axis_options(self, axis_desc: AxisDescriptorLike) -> dict[str, Any]:
        """Return axis options as a mutable plain dictionary."""
        options = getattr(axis_desc, "options", None)
        if options is None:
            return {}
        if isinstance(options, dict):
            return dict(cast(dict[str, Any], options))
        applogger.error(
            "Axis id=%r has invalid options. Editing stopped.",
            getattr(axis_desc, "id", None),
        )
        return {}

    def _axis_renderer(
        self,
        axis_desc: AxisDescriptorLike,
        options: dict[str, Any],
    ) -> str:
        """Resolve the renderer name: the axis's chart_type first, then its options.

        The chart_type is what the figure is drawn with. ``options["renderer"]``
        once held the name as the panel *showed* it - translated, "Diagramma
        di Pareto" - which no renderer is called; reading the chart_type first
        repairs those axes too.
        """
        renderer = (
            getattr(axis_desc, "name", "")
            or options.get("renderer")
            or options.get("renderer_name")
            or ""
        )
        return str(renderer).strip()

    # ------------------------------------------------------------------
    # UI events
    # ------------------------------------------------------------------
    def _on_axis_combo_changed(self, index: int) -> None:
        """Handle axis selector changes."""
        if index < 0:
            self._load_axis_descriptor(None)
            self._update_axis_action_buttons()
            return
        axis_id_data = self._axis_combo.itemData(index)
        if axis_id_data is None:
            self._load_axis_descriptor(None)
            self._update_axis_action_buttons()
            return

        axis_id = int(axis_id_data)
        axis_desc = self._axis_map.get(axis_id)
        if axis_desc is None:
            applogger.error(
                "Axis descriptor id=%r not found in axis map. Editing stopped.",
                axis_id,
            )
            self._load_axis_descriptor(None)
            self._update_axis_action_buttons()
            return

        self._load_axis_descriptor(axis_desc)
        self._update_axis_action_buttons()
        self.axis_selected.emit(axis_id)

    def _emit_axis_action(
        self,
        action: str,
        axis_id: int | None = None,
        index: int | None = None,
    ) -> None:
        """Emit a structural axis action for host-side persistence."""
        selected_axis_id = self._axis_combo.currentData() if axis_id is None else axis_id
        selected_index = self._axis_combo.currentIndex() if index is None else index
        payload: AxisPayload = {
            "action": action,
            "axis_id": selected_axis_id,
            "figure_id": self._figure_id,
            "index": selected_index,
        }
        self.axis_action_requested.emit(payload)

    def _swap_axis_rows(self, first_row: int, second_row: int) -> None:
        """Swap two combo rows while preserving user-data axis ids."""
        first_text = self._axis_combo.itemText(first_row)
        first_data = self._axis_combo.itemData(first_row)
        second_text = self._axis_combo.itemText(second_row)
        second_data = self._axis_combo.itemData(second_row)
        with QSignalBlocker(self._axis_combo):
            self._axis_combo.setItemText(first_row, second_text)
            self._axis_combo.setItemData(first_row, second_data)
            self._axis_combo.setItemText(second_row, first_text)
            self._axis_combo.setItemData(second_row, first_data)
            self._axis_combo.setCurrentIndex(second_row)
        self._on_axis_combo_changed(second_row)

    def _move_selected_axis(self, delta: int) -> None:
        """Move the selected axis row locally and notify the host."""
        current_row = self._axis_combo.currentIndex()
        target_row = current_row + delta
        if current_row < 0 or target_row < 0 or target_row >= self._axis_combo.count():
            return
        axis_id = self._axis_combo.currentData()
        if axis_id is None:
            return
        action = "move_up" if delta < 0 else "move_down"
        self._swap_axis_rows(current_row, target_row)
        self._emit_axis_action(action, axis_id=int(axis_id), index=target_row)

    def _delete_selected_axis(self) -> None:
        """Delete selected axis row locally and notify the host."""
        current_row = self._axis_combo.currentIndex()
        axis_id = self._axis_combo.currentData()
        if current_row < 0 or axis_id is None:
            return
        axis_id_int = int(axis_id)
        if not ask(self, "axis.confirm_delete", axis=self._axis_combo.itemText(current_row)):
            return
        self._emit_axis_action("delete", axis_id=axis_id_int, index=current_row)
        self._axis_map.pop(axis_id_int, None)
        with QSignalBlocker(self._axis_combo):
            self._axis_combo.removeItem(current_row)
            next_row = min(current_row, self._axis_combo.count() - 1)
            if next_row >= 0:
                self._axis_combo.setCurrentIndex(next_row)
        if self._axis_combo.count() == 0:
            self._load_axis_descriptor(None)
            self._update_axis_action_buttons()
        else:
            self._on_axis_combo_changed(self._axis_combo.currentIndex())

    def _on_move_up_clicked(self) -> None:
        self._move_selected_axis(-1)

    def _on_move_down_clicked(self) -> None:
        self._move_selected_axis(1)

    def _on_delete_clicked(self) -> None:
        self._delete_selected_axis()

    def _emit_axis_options_requested(self) -> None:
        """Emit the current axis options payload."""
        # Line breaks stored as "\n", the way a one-line field took them.
        label_text = self._axis_label_edit.toPlainText().strip().replace("\n", "\\n")
        payload: AxisPayload = {
            "axis_id": self._current_axis_id,
            "label": label_text,
            "title": label_text,
            "x_label": self._coordinates["x"]["label"],
            "y_label": self._coordinates["y"]["label"],
            "z_label": self._coordinates["z"]["label"],
            "projection": str(self._projection_combo.currentData() or "rectilinear"),
            "sharex": bool(self._share_checks["x"].isChecked()),
            "sharey": bool(self._share_checks["y"].isChecked()),
            "sharez": bool(self._share_checks["z"].isChecked()),
            "hide_axis": not self._show_axis_check.isChecked(),
            "twin_of": self._over_combo.currentData(),  # None: a cell of its own
            "overlay": (self._over_combo.currentData() is not None and not self._own_y_check.isChecked()) or None,
            "downsample_threshold": self._max_points_combo.currentData(),  # None: the figure's
            "label_multialignment": str(self._lines_combo.currentData() or "center"),
            "title_loc": str(self._title_loc_combo.currentData() or "center"),
            "title_pad": int(self._title_pad_spin.value()),
            "font_scale": float(self._font_scale.factor()),
            "text_effect": self._text_effect.current_effect(),
            # The renderer's own name, never the translated one the panel shows.
            "renderer": self._renderer_key,
        }
        payload.update(self._legend_payload())
        payload.update(self._background.values())
        payload.update(self._extended_axis_options_payload())
        # No "annotations" key: they moved to OverlayPropertiesWidget, and
        # the window merges a payload into the stored options rather than
        # replacing them - so leaving the key out leaves them alone, which
        # is exactly right for a panel that no longer edits them.
        self.axis_options_requested.emit(payload)

    # ------------------------------------------------------------------
    # Kwargs editor host helpers
    # ------------------------------------------------------------------
    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        """Default event filter retained for compatibility."""
        return super().eventFilter(watched, event)

    def _replace_layout_widget(self, layout: QVBoxLayout, widget: QWidget) -> None:
        """Replace kwargs content with a plain panel widget.

        The outgoing widget is hidden and scheduled for deletion, and
        deliberately *not* unparented on the way out.  ``setParent(None)``
        does not simply detach a widget - it promotes it to a *top-level
        window*, and the kwargs editor rebuilt here on every panel switch
        was left as exactly that: a stray, fully-populated window Qt could
        show on its own afterwards, floating over the application with its
        own title bar.

        ``takeAt`` has already removed it from the layout, so keeping the
        parent costs nothing and means the widget can never become a window
        in the first place - not even for the one event-loop pass between
        ``deleteLater`` and the deletion actually happening, which is a real
        window on screen if Qt shows it in the meantime.
        """
        while layout.count():
            item = layout.takeAt(0)
            child = item.widget() if item is not None else None
            if child is not None:
                child.hide()
                child.deleteLater()
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        widget.setContentsMargins(0, 0, 0, 0)
        widget.setSizePolicy(
            QSizePolicy.Policy.Expanding,
            QSizePolicy.Policy.Expanding,
        )
        widget.setMinimumHeight(self.KWARGS_PANEL_MIN_HEIGHT)
        widget.setMaximumHeight(MAX_QT_HEIGHT)
        layout.addWidget(widget, 0)
