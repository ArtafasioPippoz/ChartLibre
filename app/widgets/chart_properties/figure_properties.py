"""Property editor for figure-level settings.

Covers the figure name, grid shape, layout mode and margins, suptitle, and the
attached Matplotlib style.  Every change goes through the connected redraw
callback, which is debounced by the main window.
"""
from __future__ import annotations

from app.styles.style import field_label
from pathlib import Path
from typing import Any

from matplotlib import rcParams
from PySide6.QtCore import QSize, Qt, QTimer, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QFileDialog,
    QGridLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QHBoxLayout,
    QMessageBox,
    QPushButton,
    QSizePolicy,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from app.dialogs.edit_mpl_styles_dialog import (
    MplStyleEditorDialog,
    _sanitize_mplstyle_text,
)
from app.utils.logger import applogger
from app.plugin_api.charts import layout_edit, layout_presets, panel_labels, watermark
from app.plugin_api.charts.kwarg_spec import DEFAULT
from app.plugin_api.charts.layout_edit import FigureLayout
from app.plugin_api.charts.render_figure import (
    DEFAULT_MPL_STYLE_KEY,
    OPT_DOWNSAMPLE_THRESHOLD,
    OPT_SHARED_HORIZONTAL_SPACE,
    OPT_SHARED_VERTICAL_SPACE,
    drawn_spacing,
)
from app.styles.style import (
    CardFrame,
    create_section_title,
    MARGIN_PANEL,
    create_action_button,
    fit_spin_width,
    load_icon,
    stdSizeAndlayout,
)
from app.utils.config import MPLSTYLES_DIR, get_value
from app.utils.figure_metrics import (
    CM_PER_INCH,
    DEFAULT_FIGURE_DPI,
    DEFAULT_FIGURE_SIZE_IN,
    OPT_FIGURE_DPI,
    OPT_FIGURE_HEIGHT_CM,
    OPT_FIGURE_WIDTH_CM,
    figure_metrics_from_options,
)
from app.utils.hidpi import apply_configured_dpi
from app.utils.i18n import _
from app.widgets.chart_properties.base_properties import BaseProperties
from PySide6.QtGui import QPalette
from app.widgets.inspector import InspectorCard, InspectorForm, InspectorSection, SegmentedControl, drawn_icon
from app.widgets.drop_down_controls.color_combo import (
    DEFAULT_COLOR_LABEL,
    MatplotlibColorCombo,
    color_preview_icon,
)
from app.widgets.drop_down_controls.line_combo import LineStyleCombo
from app.widgets.drop_down_controls.path_effect_combo import PathEffectCombo
from app.widgets.font_scale_control import FontScaleControl
from app.widgets.sf_widgets import PanelCheck, PanelCombo
from app.widgets.layout_gallery import PresetGallery, TemplateList
from app.widgets.layout_map import GridStepper, LayoutMap, ShareChecks, Spacing


def _read_text_any_encoding(path: Path) -> str:
    raw = path.read_bytes()
    for enc in ("utf-8", "utf-8-sig", "cp1252", "latin-1"):
        try:
            return raw.decode(enc).replace("\r\n", "\n").replace("\r", "\n")
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="replace").replace("\r\n", "\n").replace("\r", "\n")


#: Figure widths journals ask for, in cm: (label, width). A figure set to one keeps its proportions.
JOURNAL_WIDTHS: tuple[tuple[str, float], ...] = (
    ("Nature - one column (8.9 cm)", 8.9), ("Nature - two columns (18.3 cm)", 18.3),
    ("Science - one column (5.5 cm)", 5.5), ("Science - two columns (12.0 cm)", 12.0),
    ("Science - three columns (18.3 cm)", 18.3),
    ("Cell - one column (8.5 cm)", 8.5), ("Cell - 1.5 columns (11.4 cm)", 11.4),
    ("Cell - two columns (17.4 cm)", 17.4),
    ("PNAS - one column (8.7 cm)", 8.7), ("PNAS - two columns (17.8 cm)", 17.8),
    ("IEEE - one column (8.89 cm)", 8.89), ("IEEE - two columns (18.19 cm)", 18.19),
    ("APS - one column (8.6 cm)", 8.6), ("APS - two columns (17.8 cm)", 17.8),
    ("A4 page width, 2 cm margins (17.0 cm)", 17.0),
)
#: The figure option naming the one of JOURNAL_WIDTHS it is made for; none for a size of its own.
OPT_PUBLICATION = "publication"


class FigurePropertiesWidget(BaseProperties):
    """Reusable Figure properties editor extracted from the old dialog Figure tab.

    Width, height, and DPI belong to the figure, not to the application: they
    are stored in the connected figure's descriptor options and pushed into
    rcParams only for the duration of a render, so that switching figures picks
    up that figure's own metrics instead of whatever was edited last.
    """

    style_changed = Signal(str)
    #: The current style, for every figure of the project.
    style_applied_to_all = Signal(str)
    figure_options_requested = Signal(dict)
    #: Emitted with one of app.plugin_api.charts.layout_presets.PRESETS.
    layout_preset_requested = Signal(str)
    #: A figure template to apply (its file's path), and a name to save this figure as one under.
    template_requested = Signal(str)
    template_save_requested = Signal(str)
    #: A saved look (app.utils.graph_templates) to put on this figure, by name; a name to save its look under.
    look_template_requested = Signal(str)
    look_template_save_requested = Signal(str)
    #: An axis clicked on the layout map, and one double-clicked there to be edited.
    axis_selected_on_map = Signal(int)
    axis_opened_on_map = Signal(int)
    #: An axis without series to be deleted, asked for on the map.
    axis_delete_requested = Signal(int)
    #: A layout_presets.LayoutPlan asked for on the map: a drag, a key, rows, columns or sharing.
    layout_plan_requested = Signal(object)

    #: (label, preset constant) of the preset thumbnails, in the order shown. Grid first, since it is what a
    #: new figure already looks like - picking it is how another preset gets undone.
    LAYOUT_PRESETS: tuple[tuple[str, str], ...] = (
        ("Grid", layout_presets.GRID),
        ("Shared axes (grid)", layout_presets.SHARED_GRID),
        ("Main + secondary (grid)", layout_presets.MAIN_AND_SECONDARY),
        ("Main on the left", layout_presets.MAIN_ON_THE_LEFT),
        ("Main with marginals", layout_presets.MAIN_WITH_MARGINALS),
        ("Overlapping (twin Y)", layout_presets.OVERLAPPING),
        ("Stacked, shared x", layout_presets.STACKED_SHARED_X),
        ("Side by side, shared y", layout_presets.SIDE_BY_SIDE_SHARED_Y),
    )

    #: The shipped style the "ChartLibreDefault" button applies (file stem in MPLSTYLES_DIR).

    #: (label, descriptor value, tooltip) for Matplotlib's layout engines.
    #:
    #: These four are the whole set Matplotlib accepts.  GridSpec is not one of
    #: them - it is how axes are *created*, which this application already does
    #: for every figure (see ``_create_axes_from_gridspec``), and it is what
    #: gives an axis its row_span/col_span.  The engine only decides how the
    #: resulting axes are spaced.
    #: The engine a figure gets when its descriptor names none. Tight is
    #: forgiving on the simple single- and few-axis figures most charts are,
    #: and needs no per-figure margins block to look right.
    DEFAULT_LAYOUT_MODE = "tight"

    LAYOUT_ENGINES: tuple[tuple[str, str, str], ...] = (
        (
            "Tight",
            "tight",
            "Automatic spacing that keeps axes, labels and titles from "
            "overlapping. The default; best for simple grids.",
        ),
        (
            "Constrained",
            "constrained",
            "A more thorough solver than Tight. Better for a dense grid of "
            "plots or figure-level legends and colorbars.",
        ),
        (
            "Compressed",
            "compressed",
            "Like Constrained, but pulls fixed-aspect axes together and "
            "removes the gaps between them.",
        ),
        (
            "Manual",
            "none",
            "The margins and gaps are set by hand: on the layout map, or in "
            "Exact values.",
        ),
    )

    #: (label, row-count threshold, tooltip) for the downsample combo. 0
    #: disables it - a very large series is drawn in full unless a threshold
    #: is actually picked, since decimating a series changes what a plot
    #: shows and should never happen invisibly. Above the threshold, a
    #: series query is decimated to roughly that many rows before it ever
    #: reaches pandas - see SqliteRepo.downsampled_series_frame.
    #: The threshold a figure gets when its descriptor names none. Enough
    #: points to keep the shape of almost any curve, few enough that a
    #: redraw stays quick even on a huge series.
    DEFAULT_DOWNSAMPLE_THRESHOLD = 1_000

    DOWNSAMPLE_THRESHOLDS: tuple[tuple[str, int, str], ...] = (
        ("Off", 0, "Draw every point, however many a series has."),
        (
            "100",
            100,
            "Decimate a series past 100 points to roughly that many, "
            "picked at even intervals.",
        ),
        (
            "1,000",
            1_000,
            "Decimate a series past 1,000 points to roughly that many. "
            "The default.",
        ),
        (
            "10,000",
            10_000,
            "Decimate a series past 10,000 points to roughly that many - "
            "about where redraws start to feel slow.",
        ),
        (
            "100,000",
            100_000,
            "Decimate a series past 100,000 points to roughly that many.",
        ),
    )

    #: (option key, label, default, tooltip) for the manual spacing block.
    #: Defaults match ``_apply_subplot_margins`` in the renderer, so opening
    #: this panel on a figure that has no margins block shows what it is
    #: actually being drawn with.
    MARGIN_FIELDS: tuple[tuple[str, str, float, str], ...] = (
        ("left", "Left", 0.04, "Left edge of the axes area, as a fraction of figure width."),
        ("right", "Right", 0.99, "Right edge of the axes area, as a fraction of figure width."),
        ("bottom", "Bottom", 0.06, "Bottom edge of the axes area, as a fraction of figure height."),
        ("top", "Top", 0.97, "Top edge of the axes area, as a fraction of figure height."),
        ("wspace", "Column gap", 0.08, "Width of the gap between columns, as a fraction of the average axis width."),
        ("hspace", "Row gap", 0.08, "Height of the gap between rows, as a fraction of the average axis height."),
    )

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        # _repo/_figure_id/_figure/_redraw_callback come from BaseProperties.
        #: Text of the style currently attached to the figure ("" = Matplotlib's own).
        self._style_text = ""

        self._style_edit: QLineEdit

        self._fig_dpi: QSpinBox
        self._fig_width_cm: QDoubleSpinBox
        self._fig_height_cm: QDoubleSpinBox
        self._fig_frameon: QCheckBox
        self._fig_layout_mode: QComboBox
        self._downsample_combo: QComboBox
        self._panel_labels_combo: QComboBox
        self._panel_position_combo: QComboBox
        # Bound before _build_ui rather than declared: the layout combo's
        # currentIndexChanged handler reads them, and a stray signal during
        # construction would otherwise hit an attribute that does not exist.
        self._margin_spins: dict[str, QDoubleSpinBox] = {}
        self._margins_section: QWidget | None = None

        self._apply_persisted_metrics_to_rcparams()
        self._build_ui()
        self._install_auto_apply(self._apply_all)
        self._connect_auto_apply()
        self.clear_connected_figure()

    def _load_note(self, desc: Any) -> None:
        """Show the figure's notes and dates, without saving them back.

        Notes still waiting to be saved belong to the figure shown before,
        and are saved to it first.
        """
        if self._note_timer.isActive():
            self._note_timer.stop()
            self._save_note()
        self._note_figure_id = getattr(desc, "id", None)
        self._note_edit.blockSignals(True)
        self._note_edit.setPlainText(str(getattr(desc, "note", "") or ""))
        self._note_edit.blockSignals(False)
        self._show_dates(desc)

    def _show_dates(self, desc: Any) -> None:
        from app.widgets.project_info_panel import readable_date

        created = str(getattr(desc, "created", "") or "")
        modified = str(getattr(desc, "last_modified", "") or "")
        parts = []
        if created:
            parts.append(_("Created {date}").format(date=readable_date(created)))
        if modified:
            parts.append(_("modified {date}").format(date=readable_date(modified)))
        self._dates_label.setText(" · ".join(parts))

    def _save_note(self) -> None:
        """Write the notes typed, a moment after typing stopped."""
        figure_id = getattr(self, "_note_figure_id", None)
        if self._repo is None or figure_id is None:
            return
        try:
            self._repo.set_figure_note(int(figure_id), self._note_edit.toPlainText())
        except Exception as exc:
            applogger.exception("Could not save the figure's notes: %s", exc)
            return
        if figure_id == self._figure_id:
            self._show_dates(self._repo.get_figure_descriptor(int(figure_id)))

    def _connect_auto_apply(self) -> None:
        """Apply an edit a short moment after the last control change.

        The style, layout-preset and display combos are left out: each
        already applies itself through its own handler, and the layout
        preset in particular is a one-shot rearrangement that deliberately
        does not ride on the panel's apply.
        """
        self._watch(
            self._name_edit,  # Enter or leaving the box applies
            self._fig_layout_mode,
            self._downsample_combo,
            self._fig_dpi,
            self._fig_width_cm,
            self._fig_height_cm,
            self._shared_vspace,
            self._shared_hspace,
            *self._margin_spins.values(),
            self._background_combo,
            self._axes_background_combo,
            self._transparent_check,
            self._fig_frameon,
            self._border_color_combo,
            self._border_style_combo,
            self._font_scale,
            self._scale_to_grid,
            self._text_effect,
            self._sketch_combo,
            self._panel_labels_combo,
            self._panel_position_combo,
            self._watermark_text,
            self._watermark_place,
            self._watermark_alpha,
            self._watermark_angle,
            self._watermark_size,
            self._watermark_scale,
            self._watermark_color,
            self._watermark_behind,
            self._font_file_edit,
            self._figure_legend_combo,
            self._shared_colorbar_check,
        )

    def _shared_space_spin(self, parent: QWidget) -> QDoubleSpinBox:
        """A spin box for one shared-axis gap, in Matplotlib's own units.

        Same range and step as the Manual gaps, which these
        are the shared-axis counterpart of: a fraction of the average axis
        size, which can legitimately exceed 1 when panels need spreading
        far apart.
        """
        spin = QDoubleSpinBox(parent)
        spin.setRange(0.0, 2.0)
        spin.setDecimals(3)
        spin.setSingleStep(0.01)
        spin.setValue(0.0)
        fit_spin_width(spin)
        spin.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        return spin

    def _build_ui(self) -> None:
        lay = QVBoxLayout(self)
        lay.setContentsMargins(*MARGIN_PANEL)
        lay.setSpacing(0)

        lay.addWidget(self._build_name_section())
        lay.addWidget(self._build_options_section())  # "Size": how big it is
        lay.addWidget(self._build_style_section())  # its look
        lay.addWidget(self._build_grid_section())  # "Layout": where the axes go
        lay.addWidget(self._build_spacing_section())  # the room between them
        lay.addWidget(self._build_panel_letters_section())  # what they have in common
        lay.addWidget(self._build_watermark_section())
        lay.addStretch(1)
        InspectorForm.align_labels(self.findChildren(InspectorForm))

    def _build_name_section(self) -> QWidget:
        """The figure's name over a card with its name and notes, as the Axis and Series pages begin: it never folds."""
        # One card: a name is a line and the notes a few more, and two cards
        # spent a title and a frame's padding on each.
        # Notes are saved on their own, a moment after typing stops: they
        # change nothing drawn, so they do not go through the panel's apply
        # and its redraw.
        holder = QWidget(self)
        outer = QVBoxLayout(holder)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(4)
        self._figure_title = create_section_title(_("Figure"), holder)
        outer.addWidget(self._figure_title)
        name_section = CardFrame(holder, "figureNameCard")
        outer.addWidget(name_section)
        name_section_lay = name_section.layout()

        self._name_edit = QLineEdit(name_section)
        self._name_edit.setPlaceholderText(_("Chart name"))
        self._name_edit.setToolTip(
            _("Name of this figure. Also the title of its chart tab.")
        )
        stdSizeAndlayout(self._name_edit)
        self._name_edit.textChanged.connect(self._show_name)
        name_section_lay.addWidget(self._name_edit)

        self._note_edit = QPlainTextEdit(name_section)
        self._note_edit.setPlaceholderText(_("What this figure shows, where its data came from..."))
        self._note_edit.setFixedHeight(72)
        self._note_edit.setToolTip(_("Kept with the figure in the project, and printed under it in reports."))
        name_section_lay.addWidget(self._note_edit)
        self._dates_label = QLabel(name_section)
        self._dates_label.setProperty("muted", True)
        self._dates_label.setWordWrap(True)
        name_section_lay.addWidget(self._dates_label)
        self._note_timer = QTimer(self)
        self._note_timer.setSingleShot(True)
        self._note_timer.setInterval(700)
        self._note_timer.timeout.connect(self._save_note)
        self._note_edit.textChanged.connect(self._note_timer.start)
        return holder

    def _show_name(self, name: str) -> None:
        """The page's heading: "Figure: <its name>"."""
        name = name.strip()
        self._figure_title.setText(f"{_('Figure')}: {name}" if name else _("Figure"))

    def _build_style_section(self) -> QWidget:
        """The Style card."""
        style_section = InspectorCard(self, _("Style"), "figureStyleCard")
        style_section_lay = style_section.card.layout()

        # The style's name, shown, not typed: a grey field, and a small "…" at its left picks another.
        self._style_edit = QLineEdit(style_section)
        self._style_edit.setReadOnly(True)
        self._style_edit.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._style_edit.setEnabled(False)  # read-only and greyed: nothing to type here
        self._style_edit.setToolTip(_("The figure's style - Browse… chooses another"))

        style_buttons_row = QWidget(style_section)
        style_buttons_lay = QGridLayout(style_buttons_row)
        style_buttons_lay.setContentsMargins(0, 0, 0, 0)
        style_buttons_lay.setSpacing(8)
        style_buttons_lay.setColumnStretch(0, 1)
        style_buttons_lay.setColumnStretch(1, 1)

        self._btn_browse = create_action_button(
            parent=style_buttons_row,
            action_id="open",
            action=self._browse_for_style_file,
            layout=None,
            presentation=(load_icon("open"), "", _("Browse… Pick a .mplstyle file from the mplstyles folder")),
        )
        self._btn_browse.setFixedWidth(34)
        # A folder drawn here, in the button's own text colour: the catalogue's icon showed as a blank grey button.
        self._btn_browse.setIcon(drawn_icon("folder", self._btn_browse.palette().color(QPalette.ColorRole.ButtonText)))
        self._btn_browse.setIconSize(QSize(16, 16))
        style_buttons_lay.addWidget(self._style_edit, 0, 0, 1, 2)
        style_buttons_lay.addWidget(self._btn_browse, 0, 2)
        self._btn_style_to_all = create_action_button(
            parent=style_buttons_row,
            action_id="copy",
            action=lambda: self.style_applied_to_all.emit(self._current_style_text()),
            layout=None,
            presentation=(load_icon("copy"), _("Apply to all"),
                          _("Give every figure of the project this style")),
        )
        self._btn_edit = create_action_button(
                             parent=style_buttons_row,
                             action_id="edit",
                             action=self._edit_current_style,
                             layout=None,
                         )
        style_buttons_lay.addWidget(self._btn_edit, 1, 0)
        style_buttons_lay.addWidget(self._btn_style_to_all, 1, 1, 1, 2)
        # No Apply button: every control on this panel applies itself a
        # short moment after it changes (see _connect_auto_apply).

        style_section_lay.addWidget(style_buttons_row)
        # The hand-drawn look of xkcd: every line, bar and frame wobbles (matplotlib's sketch).
        self._sketch_combo = PanelCombo(style_section)
        for label, value in (("Off", ""), ("Light", "light"), ("XKCD", "xkcd")):
            self._sketch_combo.addItem(_(label), value)
        self._sketch_combo.setToolTip(_("Draw lines, bars and frames as if by hand, as in the xkcd comics."))
        # No text of its own: the row's label already says "Frame", and a
        # sentence beside the box ran off the edge of the panel.
        self._fig_frameon = PanelCheck(style_section)
        # Saved looks - style, axes and series colours and markers - to apply, save or forget.
        # Its own row: a look leaves the layout alone, which is what the Preset combo's templates carry.
        self._look_combo = PanelCombo(style_section)
        self._configure_combo_width(self._look_combo, minimum_contents_length=14)
        self._look_combo.setToolTip(
            _("Colours, fonts, grid and markers kept from one figure, to give them to another. Its data, titles and labels stay.")
        )
        self._fill_look_combo()
        self._look_combo.activated.connect(self._on_look_selected)
        # What is behind the figure and behind the data; "Default" stores nothing: the style's.
        self._background_combo = MatplotlibColorCombo(style_section, include_none=True, none_label=DEFAULT_COLOR_LABEL)
        self._background_combo.setToolTip(_("Colour behind the whole figure, titles and labels included."))
        self._axes_background_combo = MatplotlibColorCombo(style_section, include_none=True,
                                                           none_label=DEFAULT_COLOR_LABEL)
        self._axes_background_combo.setToolTip(_("Colour behind the data of every axis."))
        for combo in (self._background_combo, self._axes_background_combo):
            self._configure_combo_width(combo, minimum_contents_length=14)
        self._transparent_check = PanelCheck(_("Transparent"), style_section)
        self._transparent_check.setToolTip(_("No background: a PNG, SVG or PDF saved from the figure shows what is under it."))
        self._transparent_check.toggled.connect(self._update_background_controls_enabled)
        # A line round the whole figure. (Matplotlib's frameon is the figure's
        # background, which on a white page showed no change at all.)
        self._fig_frameon.setToolTip(_("Draw a line round the whole figure"))
        # The border's own colour and line; "Default" stores nothing: solid, in the axes' edge colour.
        self._border_color_combo = MatplotlibColorCombo(style_section, include_none=True,
                                                        none_label=DEFAULT_COLOR_LABEL)
        self._configure_combo_width(self._border_color_combo, minimum_contents_length=14)
        self._border_color_combo.setToolTip(_("Colour of the border. Default is the colour of the axes' edges."))
        self._border_style_combo = LineStyleCombo(style_section)
        self._configure_combo_width(self._border_style_combo, minimum_contents_length=14)
        self._border_style_combo.setToolTip(_("Line of the border. Default is a solid line."))
        self._fig_frameon.toggled.connect(self._update_border_controls_enabled)
        # Every font of the figure at once, on top of its style.
        self._font_scale = FontScaleControl(style_section)
        fit_spin_width(self._font_scale)
        self._font_scale.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self._scale_to_grid = PanelCheck(_("Smaller with more axes"), style_section)
        self._scale_to_grid.setChecked(True)
        self._scale_to_grid.setToolTip(_("Text and markers shrink as the figure gets more rows or columns of charts, so that they still fit."))
        # The halo, outline or shadow of every text of the figure; an axis can have its own. "Style's" takes the
        # one the style carries (none, for most), "None" none even then.
        self._text_effect = PathEffectCombo(style_section, inherit=_("Style's"))

        # A .ttf or .otf file whose font every text of the figure takes.
        self._font_file_edit = QLineEdit(style_section)
        self._font_file_edit.setPlaceholderText(_("Style's"))
        self._font_file_edit.setClearButtonEnabled(True)
        self._font_file_edit.setToolTip(_("Path of a .ttf or .otf file: every text of the figure in that font."))
        browse = self._font_file_edit.addAction(load_icon("open"), QLineEdit.ActionPosition.TrailingPosition)
        browse.setToolTip(_("Choose a font file"))
        browse.triggered.connect(self._choose_font_file)

        form = InspectorForm(style_section)
        for text, field in (
            (_("Style template"), self._look_combo),
            (_("Font file"), self._font_file_edit),
            (_("Font size"), self._font_scale),
            ("", self._scale_to_grid),
            (_("Text effect"), self._text_effect),
            (_("Hand-drawn"), self._sketch_combo),
            (_("Background"), self._background_combo),
            (_("Data area"), self._axes_background_combo),
            ("", self._transparent_check),
            (_("Border"), self._fig_frameon),
            (_("Border color"), self._border_color_combo),
            (_("Border style"), self._border_style_combo),
        ):
            form.add_row(text, field, field.toolTip())
        style_section_lay.addWidget(form)
        return style_section

    def _build_grid_section(self) -> QWidget:
        """Where the axes go: the ready arrangements, the map, its rows and columns, the shared scales."""
        grid_section = InspectorCard(self, _("Layout"), "figureGridCard")
        grid_section_lay = grid_section.card.layout()

        form = InspectorForm(grid_section)
        # Layouts to pick by their drawing; a click arranges every axis of the figure.
        self._preset_gallery = PresetGallery(self.LAYOUT_PRESETS, grid_section)
        self._preset_gallery.preset_chosen.connect(self.layout_preset_requested)
        form.add_wide(self._preset_gallery)
        # The figure drawn small: what the rows under it arrange.
        self._layout_map = LayoutMap(grid_section)
        self._layout_map.axis_clicked.connect(self.axis_selected_on_map)
        self._layout_map.axis_activated.connect(self.axis_opened_on_map)
        self._layout_map.delete_requested.connect(self.axis_delete_requested)
        self._layout_map.layout_requested.connect(self.layout_plan_requested)
        self._layout_map.spacing_changed.connect(self._on_map_spacing)
        form.add_wide(self._layout_map)
        self._rows_stepper = GridStepper(
            self._layout_map, layout_edit.add_row, layout_edit.remove_row, lambda grid: grid.nrows,
            _("Add a row"), _("Remove the last row"), grid_section)
        self._columns_stepper = GridStepper(
            self._layout_map, layout_edit.add_column, layout_edit.remove_column, lambda grid: grid.ncols,
            _("Add a column"), _("Remove the last column"), grid_section)
        self._share_checks = ShareChecks(self._layout_map, grid_section)
        form.add_row(_("Rows"), self._rows_stepper)
        form.add_row(_("Columns"), self._columns_stepper)
        form.add_row(_("Share"), self._share_checks, _("Whether the axis selected on the map shares its scales."))

        # Whole layouts kept earlier: last, the drawings above are the quick way.
        templates = InspectorSection(_("Saved templates"), grid_section, key="figure.savedTemplates",
                                     collapsed=True, card=False)
        templates_layout = QVBoxLayout(templates.body)
        templates_layout.setContentsMargins(0, 0, 0, 0)
        self._template_list = TemplateList(templates.body)
        self._template_list.template_chosen.connect(self.template_requested)
        self._template_list.save_requested.connect(self._on_save_template)
        templates_layout.addWidget(self._template_list)
        form.add_wide(templates)
        grid_section_lay.addWidget(form)
        return grid_section

    def _build_spacing_section(self) -> QWidget:
        """The room between the axes and round them: done by Matplotlib or by hand, then the numbers."""
        section = InspectorCard(self, _("Spacing"), "figureSpacingCard", collapsed=True)
        layout = section.card.layout()
        # Axes that share a scale are drawn flush by default, the way
        # Matplotlib's own shared-axis gallery example does it - these two
        # are how to ask for a gap anyway. They apply only between axes
        # that actually share the scale that gap runs across (see
        # render_figure._close_gaps_between_shared_neighbours), which is
        # what makes them a different setting from Manual spacing below:
        # that one is the whole figure's margins under one layout mode,
        # this one is what "attached" means when axes are attached.
        self._shared_vspace = self._shared_space_spin(section)
        self._shared_vspace.setToolTip(
            _("Gap between shared axes stacked one above the other. 0 draws them flush.")
        )
        self._shared_hspace = self._shared_space_spin(section)
        self._shared_hspace.setToolTip(
            _("Gap between shared axes side by side. 0 draws them flush.")
        )
        # Automatic or Manual in one control; the engines that space a figure by themselves under Automatic.
        self._spacing_mode = SegmentedControl(section)
        self._spacing_mode.add_segment(_("Automatic"), _("Matplotlib spaces the axes so that titles and labels fit."))
        manual = next(tooltip for _label, value, tooltip in self.LAYOUT_ENGINES if value == "none")
        self._spacing_mode.add_segment(_("Manual"), _(manual))
        self._spacing_mode.current_changed.connect(self._on_spacing_mode)
        self._manual_spacing = False
        self._fig_layout_mode = PanelCombo(section)
        self._configure_combo_width(self._fig_layout_mode, minimum_contents_length=14)
        for label, value, tooltip in self.LAYOUT_ENGINES:
            if value == "none":
                continue
            self._fig_layout_mode.addItem(_(label), value)
            self._fig_layout_mode.setItemData(
                self._fig_layout_mode.count() - 1,
                _(tooltip),
                Qt.ItemDataRole.ToolTipRole,
            )
        form = InspectorForm(section)
        form.add_wide(self._spacing_mode)
        form.add_row(_("Engine"), self._fig_layout_mode)
        layout.addWidget(form)
        layout.addWidget(self._build_margins_section(section))
        return section

    def _build_watermark_section(self) -> QWidget:
        """A text or a picture over the whole figure, in a section that starts closed."""
        section = InspectorSection(_("Watermark"), self, key="figure.watermark", collapsed=True, card=True)
        body = section.body
        self._watermark_text = QLineEdit(body)
        self._watermark_text.setPlaceholderText(_("e.g. DRAFT"))
        #: The picture, as the options keep it (base64 PNG); "" for none.
        self._watermark_picture = ""
        holder = QWidget(body)
        buttons = QHBoxLayout(holder)
        stdSizeAndlayout(buttons)
        buttons.setContentsMargins(0, 0, 0, 0)
        self._watermark_choose = QPushButton(_("Choose…"), holder)
        self._watermark_choose.setToolTip(_("A picture from a file: a logo, a stamp. It is stored in the project."))
        self._watermark_choose.clicked.connect(self._choose_watermark_picture)
        self._watermark_remove = QPushButton(_("Remove"), holder)
        self._watermark_remove.clicked.connect(lambda: self._set_watermark_picture(""))
        buttons.addWidget(self._watermark_choose)
        buttons.addWidget(self._watermark_remove)
        buttons.addStretch(1)
        self._watermark_place = PanelCombo(body)
        for value, text in watermark.PLACES:
            self._watermark_place.addItem(_(text), value)
        self._watermark_alpha = QDoubleSpinBox(body)
        self._watermark_alpha.setRange(0.0, 1.0)
        self._watermark_alpha.setSingleStep(0.05)
        self._watermark_alpha.setValue(0.25)
        self._watermark_angle = QDoubleSpinBox(body)
        self._watermark_angle.setRange(-180.0, 180.0)
        self._watermark_angle.setDecimals(0)
        self._watermark_angle.setSingleStep(15.0)
        self._watermark_size = QSpinBox(body)
        self._watermark_size.setRange(0, 400)
        self._watermark_size.setSpecialValueText(_("Auto"))
        self._watermark_scale = QSpinBox(body)
        self._watermark_scale.setRange(1, 100)
        self._watermark_scale.setSuffix(" %")
        self._watermark_scale.setValue(30)
        self._watermark_scale.setToolTip(_("The picture's width, as a share of the figure's."))
        self._watermark_color = MatplotlibColorCombo(body, include_none=True, none_label=_("Default"))
        self._configure_combo_width(self._watermark_color, minimum_contents_length=10)
        self._watermark_behind = PanelCheck(_("Behind the charts"), body)
        form = InspectorForm(body)
        for text, field in (
            (_("Text"), self._watermark_text),
            (_("Picture"), holder),
            (_("Position"), self._watermark_place),
            (_("Opacity"), self._watermark_alpha),
            (_("Text angle"), self._watermark_angle),
            (_("Text size"), self._watermark_size),
            (_("Picture width"), self._watermark_scale),
            (_("Text color"), self._watermark_color),
        ):
            form.add_row(text, field, field.toolTip())
        form.add_wide(self._watermark_behind)
        QVBoxLayout(body).addWidget(form)
        body.layout().setContentsMargins(0, 0, 0, 0)
        return section

    def _choose_watermark_picture(self) -> None:
        path, _unused = QFileDialog.getOpenFileName(
            self, _("Choose a picture"), "", _("Pictures (*.png *.jpg *.jpeg *.bmp *.gif *.tif *.tiff)"))
        if not path:
            return
        try:
            picture = watermark.encode_picture(path)
        except (OSError, ValueError) as error:
            applogger.warning("Cannot read the picture %s: %s", path, error)
            QMessageBox.warning(self, _("Watermark"), _("This file cannot be read as a picture."))
            return
        self._set_watermark_picture(picture)

    def _set_watermark_picture(self, picture: str) -> None:
        self._watermark_picture = picture
        self._watermark_remove.setEnabled(bool(picture))
        self._queue_auto_apply()

    def _load_watermark(self, options: dict[str, Any]) -> None:
        self._watermark_text.setText(str(options.get("watermark_text") or ""))
        self._watermark_picture = str(options.get("watermark_image") or "")
        self._watermark_remove.setEnabled(bool(self._watermark_picture))
        self._watermark_place.setCurrentIndex(max(0, self._watermark_place.findData(
            str(options.get("watermark_place") or "center"))))
        self._watermark_alpha.setValue(float(options.get("watermark_alpha", 0.25)))
        self._watermark_angle.setValue(float(options.get("watermark_angle", 0.0)))
        self._watermark_size.setValue(int(options.get("watermark_size", 0)))
        self._watermark_scale.setValue(int(options.get("watermark_scale", 30)))
        colour = str(options.get("watermark_color") or "")
        if not (colour and self._watermark_color.set_current_hex(colour)):
            self._watermark_color.setCurrentIndex(0)
        self._watermark_behind.setChecked(bool(options.get("watermark_behind", False)))

    def _watermark_payload(self) -> dict[str, Any]:
        """The watermark's options; all None (removed) when there is neither a text nor a picture."""
        text = self._watermark_text.text().strip()
        values = {
            "watermark_text": text or None,
            "watermark_image": self._watermark_picture or None,
            "watermark_place": str(self._watermark_place.currentData() or "center"),
            "watermark_alpha": float(self._watermark_alpha.value()),
            "watermark_angle": float(self._watermark_angle.value()),
            "watermark_size": int(self._watermark_size.value()),
            "watermark_scale": int(self._watermark_scale.value()),
            "watermark_color": self._watermark_color.current_hex() or None,
            "watermark_behind": bool(self._watermark_behind.isChecked()),
        }
        return values if text or self._watermark_picture else dict.fromkeys(values)

    def _choose_font_file(self) -> None:
        path, _unused = QFileDialog.getOpenFileName(self, _("Choose a font file"), "", _("Fonts (*.ttf *.otf)"))
        if path:
            self._font_file_edit.setText(path)
            self._queue_auto_apply()

    def _build_panel_letters_section(self) -> QWidget:
        """What the axes of a figure have in common: a letter each, for a text to refer to, one legend, one colour bar."""
        section = InspectorCard(self, _("Letters and legend"), "figureLettersCard", collapsed=True)
        form = InspectorForm(section)
        self._panel_labels_combo = PanelCombo(section)
        self._configure_combo_width(self._panel_labels_combo, minimum_contents_length=10)
        for value, text in panel_labels.STYLES:
            self._panel_labels_combo.addItem(_(text), value)
        self._panel_labels_combo.setToolTip(_("Write a letter on each panel of a multi-axis figure."))
        self._panel_position_combo = PanelCombo(section)
        self._configure_combo_width(self._panel_position_combo, minimum_contents_length=10)
        for value, text in panel_labels.POSITIONS:
            self._panel_position_combo.addItem(_(text), value)
        form.add_row(_("Letters"), self._panel_labels_combo, self._panel_labels_combo.toolTip())
        form.add_row(_("Letter position"), self._panel_position_combo)
        self._figure_legend_combo = PanelCombo(section)
        self._configure_combo_width(self._figure_legend_combo, minimum_contents_length=10)
        for value, text in (("", "One per axis"), ("upper center", "One, above"), ("lower center", "One, below"),
                            ("center right", "One, on the right")):
            self._figure_legend_combo.addItem(_(text), value)
        self._figure_legend_combo.setToolTip(_("One legend for the whole figure, each name once, outside the axes."))
        form.add_row(_("Legend"), self._figure_legend_combo, self._figure_legend_combo.toolTip())
        self._shared_colorbar_check = PanelCheck(_("One for the figure"), section)
        self._shared_colorbar_check.setToolTip(_("One colour bar for every chart coloured by value, all on the same "
                                                 "scale."))
        form.add_row(_("Colour bar"), self._shared_colorbar_check, self._shared_colorbar_check.toolTip())
        section.card.layout().addWidget(form)
        return section

    def _build_options_section(self) -> QWidget:
        """The Figure options card."""
        opts_section = InspectorCard(self, _("Size"), "figureOptionsCard")
        opts_section_lay = opts_section.card.layout()

        self._fig_dpi = QSpinBox(opts_section)
        self._fig_dpi.setRange(20, 2400)
        self._fig_dpi.setSingleStep(10)
        fit_spin_width(self._fig_dpi)
        self._fig_dpi.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

        def fit_size_width(spin: QDoubleSpinBox) -> None:
            """Wide enough for any page (99.99 cm): two of these share a row, and 500 would widen the panel."""
            most = spin.maximum()
            spin.setMaximum(99.99)
            fit_spin_width(spin)
            spin.setMaximum(most)

        self._fig_width_cm = QDoubleSpinBox(opts_section)
        self._fig_width_cm.setRange(0.1, 500.0)
        self._fig_width_cm.setDecimals(2)
        self._fig_width_cm.setSingleStep(0.5)
        fit_size_width(self._fig_width_cm)
        self._fig_width_cm.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

        self._fig_height_cm = QDoubleSpinBox(opts_section)
        self._fig_height_cm.setRange(0.1, 500.0)
        self._fig_height_cm.setDecimals(2)
        self._fig_height_cm.setSingleStep(0.5)
        fit_size_width(self._fig_height_cm)
        self._fig_height_cm.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

        # The width a journal's column asks for; the height follows, the proportions kept.
        self._journal_combo = PanelCombo(opts_section)
        self._configure_combo_width(self._journal_combo, minimum_contents_length=14)
        self._journal_combo.addItem(_("Custom"), "")
        for label, _width in JOURNAL_WIDTHS:
            self._journal_combo.addItem(_(label), label)
        self._journal_combo.setToolTip(_("Set the width a journal's column asks for; the height keeps the proportions."))
        self._journal_combo.activated.connect(self._on_journal_width_selected)
        # A large series drawn in full costs more the more of it there is to
        # paint. Rather than one hard-coded cutoff, this
        # offers a few, so a figure with genuinely huge series can pick one
        # deliberately instead of the application guessing at what "large"
        # means for it.
        self._downsample_combo = PanelCombo(opts_section)
        self._configure_combo_width(self._downsample_combo, minimum_contents_length=14)
        self._downsample_combo.setVisible(False)  # moved to the axis (Max points); kept for the loading code
        # The label is one word: a long one ("Downsample large series above")
        # sets the width of the label column for the whole form, and every
        # other row - Width and Height in particular - loses that width to a
        # phrase only this row needs. The tooltip says the rest.
        self._downsample_combo.setToolTip(
            _("Draw at most this many points per series, sampling the rest away.")
        )
        for label, value, tooltip in self.DOWNSAMPLE_THRESHOLDS:
            self._downsample_combo.addItem(_(label), value)
            self._downsample_combo.setItemData(
                self._downsample_combo.count() - 1,
                _(tooltip),
                Qt.ItemDataRole.ToolTipRole,
            )

        # How big the figure is, and nothing else: its look is the Style card's, its arrangement the Layout's.
        self._fig_width_cm.setToolTip(_("Width"))
        self._fig_height_cm.setToolTip(_("Height"))
        for spin in (self._fig_width_cm, self._fig_height_cm):
            spin.setAccessibleName(spin.toolTip())
        size = QWidget(opts_section)
        size_layout = QHBoxLayout(size)
        size_layout.setContentsMargins(0, 0, 0, 0)
        size_layout.setSpacing(4)
        size_layout.addWidget(self._fig_width_cm, 1)
        size_layout.addWidget(QLabel("\u00d7", size))
        size_layout.addWidget(self._fig_height_cm, 1)
        form = InspectorForm(opts_section)
        for text, field in (
            (_("Dimensions (cm)"), size),
            (_("DPI"), self._fig_dpi),
            (_("Standard publication"), self._journal_combo),
        ):
            form.add_row(text, field, field.toolTip())
        opts_section_lay.addWidget(form)
        return opts_section


    def _build_margins_section(self, parent: QWidget) -> QWidget:
        """The spacing's numbers, a closed sub-section of Spacing: what the handles on the map set.

        The margins and gaps apply only under "Manual" - the automatic engines compute them and overwrite
        whatever subplots_adjust set - so they are off otherwise. The two shared gaps, between axes attached by
        a shared scale, apply in both.
        """
        # Closed: the map is where the spacing is set. Its key is the one it had as "Manual spacing", so a
        # section left open stays open.
        section = InspectorSection(_("Exact values"), parent, key="figure.figureMarginsCard", collapsed=True,
                                   card=False)
        section.setObjectName("figureMarginsCard")
        section_lay = QVBoxLayout(section.body)
        section_lay.setContentsMargins(0, 0, 0, 0)

        form = InspectorForm(section.body)
        self._margin_spins = {}
        for key, label, default, tooltip in self.MARGIN_FIELDS:
            spin = QDoubleSpinBox(section.body)
            # Fractions of the figure, so 0..1 for edges.  wspace/hspace
            # are fractions of the average axis size and can legitimately
            # exceed 1 when axes need to be spread far apart.
            spin.setRange(0.0, 2.0 if key in ("wspace", "hspace") else 1.0)
            spin.setDecimals(3)
            spin.setSingleStep(0.01)
            spin.setValue(default)
            spin.setToolTip(_(tooltip))
            fit_spin_width(spin)
            spin.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
            self._margin_spins[key] = spin
            form.add_row(_(label), spin, _(tooltip))

        form.add_row(_("Shared gap V"), self._shared_vspace, self._shared_vspace.toolTip())
        form.add_row(_("Shared gap H"), self._shared_hspace, self._shared_hspace.toolTip())
        section_lay.addWidget(form)
        self._margins_section = section
        return section

    def refresh_layout_map(self) -> None:
        """Draw the connected figure on the layout map, as it is stored now."""
        descriptor = None
        if self._repo is not None and self._figure_id is not None:
            descriptor = self._repo.load_figure_descriptor(self._figure_id)
        if descriptor is None:
            self._layout_map.show_layout(None, {}, 0.0)
            self._preset_gallery.show_figure(None, 0.0)
            return
        titles = {int(axis.id): str((axis.options or {}).get("title") or axis.title or axis.name or "")
                  .replace("\\n", " ") for axis in descriptor.axes}
        height = self._fig_height_cm.value()
        figure, aspect = FigureLayout.of(descriptor), self._fig_width_cm.value() / height if height > 0 else 0.0
        empty = {int(axis.id) for axis in descriptor.axes if not axis.series}
        self._layout_map.show_layout(figure, titles, aspect, self._spacing(), empty=empty)
        self._preset_gallery.show_figure(figure, aspect)

    def set_selected_axis(self, axis_id: int | None) -> None:
        """Mark on the map the axis the Axis page is on."""
        self._layout_map.set_selected(axis_id)

    def _update_border_controls_enabled(self) -> None:
        """The border's colour and line are for a figure that has one."""
        enabled = self._fig_frameon.isChecked() and self._figure_id is not None
        self._border_color_combo.setEnabled(enabled)
        self._border_style_combo.setEnabled(enabled)

    def _update_background_controls_enabled(self) -> None:
        """A transparent figure has no colour behind it to choose."""
        enabled = self._figure_id is not None
        self._transparent_check.setEnabled(enabled)
        for combo in (self._background_combo, self._axes_background_combo):
            combo.setEnabled(enabled and not self._transparent_check.isChecked())

    def _load_backgrounds(self, fig_opts: dict[str, Any]) -> None:
        self._transparent_check.setChecked(bool(fig_opts.get("transparent_background")))
        self._show_colour(self._background_combo, fig_opts.get("background_color"), "figure.facecolor")
        self._show_colour(self._axes_background_combo, fig_opts.get("axes_background_color"), "axes.facecolor")
        self._update_background_controls_enabled()

    @staticmethod
    def _show_colour(combo: MatplotlibColorCombo, stored: Any, rc_default: str) -> None:
        """Show a stored colour, or Default with the swatch of what the style draws."""
        colour = str(stored or "")
        if not colour:
            combo.setCurrentIndex(0)
        elif not (combo.set_current_hex(colour) or combo.set_current_name(colour)):
            # A colour with no name of its own (a template's, or one typed in a project): listed, so it is kept.
            combo.addItem(color_preview_icon(colour), colour, colour)
            combo.setCurrentIndex(combo.count() - 1)
        combo.setItemIcon(0, color_preview_icon(str(rcParams[rc_default])))

    def _load_border_into_combos(self, fig_opts: dict[str, Any]) -> None:
        """Show the border's stored colour and line, or Default."""
        self._show_colour(self._border_color_combo, fig_opts.get("border_color"), "axes.edgecolor")
        if not self._border_style_combo.set_current_linestyle(str(fig_opts.get("border_style") or DEFAULT)):
            self._border_style_combo.set_current_linestyle(DEFAULT)

    def _update_margin_controls_enabled(self) -> None:
        """The margins and gaps are Manual's, the engine is Automatic's."""
        manual = self._spacing_mode.current_index() == 1
        connected = self._figure_id is not None
        for spin in self._margin_spins.values():
            spin.setEnabled(manual and connected)
        self._fig_layout_mode.setEnabled(not manual and connected)

    def _layout_mode(self) -> str:
        """The "layout_mode" the page says: "none" under Manual, else the engine."""
        if self._spacing_mode.current_index() == 1:
            return "none"
        return str(self._fig_layout_mode.currentData() or self.DEFAULT_LAYOUT_MODE)

    def _on_spacing_mode(self, index: int) -> None:
        """Automatic or Manual chosen. Manual starts from the spacing the chart is drawn with now."""
        changed, self._manual_spacing = (index == 1) != self._manual_spacing, index == 1
        self._update_margin_controls_enabled()
        if not changed or self._reloading_depth or self._figure_id is None:
            return
        if index == 1:
            drawn = drawn_spacing(self._figure)
            figure = self._layout_map.layout_shown()
            if figure is not None:  # a gap closed by sharing says nothing about the gap of Manual
                grid = layout_edit.read_grid(figure)
                for key, along_rows in (("hspace", True), ("wspace", False)):
                    if layout_edit.all_neighbours_share(figure, grid, along_rows=along_rows):
                        drawn.pop(key, None)
            with self._reloading_controls():
                for key, value in drawn.items():
                    self._margin_spins[key].setValue(value)
        self._apply_gesture()

    def _on_map_spacing(self, values: dict[str, float]) -> None:
        """A spacing handle let go on the map: its value into its field, and written."""
        shared = {"shared_v": self._shared_vspace, "shared_h": self._shared_hspace}
        with self._reloading_controls():
            for name, value in values.items():
                (shared.get(name) or self._margin_spins[name]).setValue(value)
        self._apply_gesture()

    def _spacing(self) -> Spacing:
        """The spacing the page says, for the map to draw."""
        return Spacing(
            manual=self._spacing_mode.current_index() == 1,
            shared_v=self._shared_vspace.value(), shared_h=self._shared_hspace.value(),
            **{key: spin.value() for key, spin in self._margin_spins.items()},
        )

    def _before_reload(self) -> None:
        """Push this figure's own metrics into rcParams before reloading.

        Runs after set_connected_figure has set _repo/_figure_id/_figure
        (both helpers below read _figure_id) and before
        _reload_from_descriptor rebuilds the fields from them.
        """
        self._apply_persisted_metrics_to_rcparams()
        self._apply_rcparams_to_connected_figure()

    def clear_connected_figure(self) -> None:
        self._set_style("", None)

        width_cm, height_cm = self._rcparams_figsize_cm()
        self._fig_dpi.setValue(self._rcparams_dpi())
        self._fig_width_cm.setValue(width_cm)
        self._fig_height_cm.setValue(height_cm)
        self._fig_frameon.setChecked(False)
        self._load_border_into_combos({})
        self._load_backgrounds({})
        self._load_watermark({})
        self._font_scale.set_factor(1.0)
        self._scale_to_grid.setChecked(True)
        self._text_effect.set_current_effect("")
        self._sketch_combo.setCurrentIndex(0)
        self._select_layout_mode(self.DEFAULT_LAYOUT_MODE)
        self._select_downsample_threshold(self.DEFAULT_DOWNSAMPLE_THRESHOLD)
        self._load_shared_spacing_into_spins({})
        self._load_margins_into_spins({})
        self._name_edit.clear()
        if self._note_timer.isActive():
            self._note_timer.stop()
            self._save_note()
        self._note_figure_id = None
        self._note_edit.blockSignals(True)
        self._note_edit.clear()
        self._note_edit.blockSignals(False)
        self._dates_label.clear()
        super().clear_connected_figure()
        self.refresh_layout_map()

    def _set_enabled_state(self, enabled: bool) -> None:
        for widget in (
            self._name_edit,
            self._note_edit,
            self._btn_browse,
            self._btn_edit,
            self._rows_stepper,
            self._columns_stepper,
            self._share_checks,
            self._preset_gallery,
            self._template_list,
            self._shared_vspace,
            self._shared_hspace,
            self._fig_dpi,
            self._fig_frameon,
            self._font_scale,
            self._scale_to_grid,
            self._text_effect,
            self._sketch_combo,
            self._spacing_mode,
            self._fig_layout_mode,
            self._downsample_combo,
            self._panel_labels_combo,
            self._panel_position_combo,
            self._watermark_text,
            self._watermark_choose,
            self._watermark_place,
            self._watermark_alpha,
            self._watermark_angle,
            self._watermark_size,
            self._watermark_scale,
            self._watermark_color,
            self._watermark_behind,
            self._layout_map,
        ):
            widget.setEnabled(enabled)
        self._journal_combo.setEnabled(enabled)
        self._update_size_enabled()

        # Always last: the spacing controls need the layout mode as well as the
        # connected state, so they cannot just follow ``enabled``.
        self._update_margin_controls_enabled()
        self._update_border_controls_enabled()
        self._update_background_controls_enabled()

    def _figure_options(self) -> dict[str, Any]:
        """Return figure options safely from the connected descriptor."""
        if self._repo is None or self._figure_id is None:
            return {}

        desc = self._repo.load_figure_descriptor(self._figure_id)

        if desc is None:
            applogger.warning(
                "No figure descriptor found for figure_id=%s. "
                "Figure options unavailable.",
                self._figure_id,
            )
            return {}

        options = getattr(desc, "options", None)

        if options is None:
            return {}

        if isinstance(options, dict):
            return dict(options)

        applogger.error(
            "Figure id=%r has invalid options. Editing stopped; "
            "please check the descriptor schema.",
            getattr(desc, "id", self._figure_id),
        )
        return {}

    def _reload_from_descriptor(self) -> None:
        """Reload figure controls from the current descriptor.

        This is the single descriptor reload path for the figure panel. It
        handles missing descriptors safely and keeps the UI in a valid state.
        """
        if self._repo is None or self._figure_id is None:
            self.clear_connected_figure()
            return

        desc = self._repo.load_figure_descriptor(self._figure_id)

        if desc is None:
            applogger.warning(
                "No figure descriptor found for figure_id=%s. "
                "Figure editing disabled for this figure.",
                self._figure_id,
            )
            self._set_style("", None)

            width_cm, height_cm = self._rcparams_figsize_cm()
            self._fig_dpi.setValue(self._rcparams_dpi())
            self._fig_width_cm.setValue(width_cm)
            self._fig_height_cm.setValue(height_cm)
            self._fig_frameon.setChecked(False)
            self._load_border_into_combos({})
            self._load_backgrounds({})
            self._font_scale.set_factor(1.0)
            self._scale_to_grid.setChecked(True)
            self._text_effect.set_current_effect("")
            self._sketch_combo.setCurrentIndex(0)
            self._select_layout_mode(self.DEFAULT_LAYOUT_MODE)
            self._select_downsample_threshold(self.DEFAULT_DOWNSAMPLE_THRESHOLD)
            self._load_shared_spacing_into_spins({})
            self._load_margins_into_spins({})
            self.refresh_layout_map()
            self._set_enabled_state(False)
            return

        options = getattr(desc, "options", None)

        if options is None:
            fig_opts: dict[str, Any] = {}
        elif isinstance(options, dict):
            fig_opts = dict(options)
        else:
            applogger.error(
                "Figure id=%r has invalid options. Editing stopped; "
                "please check the descriptor schema.",
                getattr(desc, "id", self._figure_id),
            )
            fig_opts = {}

        self._name_edit.setText(str(getattr(desc, "name", "") or ""))
        self._load_note(desc)

        self._load_style_from_text(str(fig_opts.get("mpl_style", "") or ""))

        self._load_metrics_into_spins(fig_opts)
        self._load_shared_spacing_into_spins(fig_opts)
        self._load_margins_into_spins(fig_opts)
        self._fig_frameon.setChecked(bool(fig_opts.get("border", False)))
        self._load_border_into_combos(fig_opts)
        self._load_backgrounds(fig_opts)
        self._load_watermark(fig_opts)
        self._font_file_edit.setText(str(fig_opts.get("font_file") or ""))
        self._figure_legend_combo.setCurrentIndex(
            max(0, self._figure_legend_combo.findData(str(fig_opts.get("figure_legend") or ""))))
        self._shared_colorbar_check.setChecked(bool(fig_opts.get("shared_colorbar", False)))
        self._font_scale.set_factor(fig_opts.get("font_scale", 1.0))
        self._scale_to_grid.setChecked(bool(fig_opts.get("scale_to_grid", True)))
        if not self._text_effect.set_current_effect(str(fig_opts.get("text_effect") or "")):
            self._text_effect.set_current_effect("")
        self._sketch_combo.setCurrentIndex(max(0, self._sketch_combo.findData(str(fig_opts.get("sketch") or ""))))

        current_layout = str(
            fig_opts.get("layout_mode", fig_opts.get("layout", self.DEFAULT_LAYOUT_MODE))
            or self.DEFAULT_LAYOUT_MODE
        )

        self._select_layout_mode(current_layout)
        for combo, key, default in (
            (self._panel_labels_combo, "panel_labels", ""),
            (self._panel_position_combo, "panel_label_position", "outside"),
        ):
            index = combo.findData(str(fig_opts.get(key) or default))
            combo.setCurrentIndex(max(0, index))

        try:
            downsample_threshold = int(
                fig_opts.get(OPT_DOWNSAMPLE_THRESHOLD, self.DEFAULT_DOWNSAMPLE_THRESHOLD)
            )
        except (TypeError, ValueError):
            downsample_threshold = self.DEFAULT_DOWNSAMPLE_THRESHOLD
        self._select_downsample_threshold(downsample_threshold)
        self.refresh_layout_map()

        self._set_enabled_state(True)

    @staticmethod
    def _style_label_for_path(path: Path) -> str:
        """Return a "folder.style" label for a style file under MPLSTYLES_DIR.

        Example: ``mplstyles/color/discrete-rainbow/discrete-rainbow-10.mplstyle``
        becomes ``color.discrete-rainbow.discrete-rainbow-10``.
        """
        try:
            rel = path.relative_to(MPLSTYLES_DIR)
        except ValueError:
            return path.name
        return ".".join(rel.with_suffix("").parts)

    def _set_style(self, text: str, path: Path | None) -> None:
        """Show a style in the text box; no signal is emitted."""
        self._style_text = text
        if path is not None:
            label = self._style_label_for_path(path)
        elif text.strip():
            label = _("(Embedded style)")
        else:
            # No style of its own: it is drawn with the default chart style of Settings > Charts, by name.
            label = str(get_value(DEFAULT_MPL_STYLE_KEY) or "").strip().replace("/", ".") or _("Matplotlib")
        self._style_edit.setText(label)
        self._style_edit.setToolTip(str(path) if path is not None else _(
            "This figure has no style of its own: it uses the default chart style (Settings > Charts)."))
        self._update_style_buttons()

    def _load_style_from_text(self, current_style: str) -> None:
        """Show the figure's stored style, naming the mplstyles file it equals if any."""
        matched: Path | None = None
        if current_style and MPLSTYLES_DIR.exists():
            for path in sorted(MPLSTYLES_DIR.rglob("*.mplstyle")):
                try:
                    text = _sanitize_mplstyle_text(_read_text_any_encoding(path))
                except OSError:
                    continue
                if text == current_style:
                    matched = path
                    break
        self._set_style(current_style, matched)

    def _apply_style_file(self, path: Path) -> None:
        text = _sanitize_mplstyle_text(_read_text_any_encoding(path))
        self._set_style(text, path)
        self.style_changed.emit(text)

    def _browse_for_style_file(self) -> None:
        """Pick a ``.mplstyle`` file, starting in the mplstyles folder."""
        if self._repo is None or self._figure_id is None:
            return
        start_dir = str(MPLSTYLES_DIR) if MPLSTYLES_DIR.exists() else ""
        path_str, _unused = QFileDialog.getOpenFileName(
            self,
            _("Select Matplotlib Style"),
            start_dir,
            _("Matplotlib Style (*.mplstyle);;All Files (*)"),
        )
        if path_str:
            self._apply_style_file(Path(path_str))

    def _update_style_buttons(self) -> None:
        """Enable Edit only when a concrete or embedded style is selected."""
        self._btn_edit.setEnabled(bool(self._style_text.strip()))

    def _current_style_text(self) -> str:
        """Return the style text currently attached to the figure."""
        return self._style_text

    def _edit_current_style(self) -> None:
        """Open the style editor preloaded with the current selected style."""
        if self._repo is None or self._figure_id is None:
            return

        style_text = self._current_style_text()
        if not style_text.strip():
            return

        style_holder: dict[str, str] = {"text": ""}

        def capture_style(style_path: str) -> None:
            path = Path(style_path)
            if not path.exists():
                applogger.error(
                    f"Style file not found: {path}. Editing stopped; please check it."
                )
            style_holder["text"] = _sanitize_mplstyle_text(
                _read_text_any_encoding(path)
            )
            dialog.accept()

        repo, figure_id = self._repo, int(self._figure_id)

        def draw_this_figure(figure: Any) -> None:
            """The chart being styled, without its saved style, so the
            editor's own rcParams are what it is drawn with."""
            from dataclasses import replace

            from app.plugin_api.charts.render_figure import (
                render_figure_from_descriptor,
            )

            descriptor = repo.load_figure_descriptor(figure_id)
            if descriptor is None:
                return
            options = dict(descriptor.options or {})
            options.pop("mpl_style", None)
            render_figure_from_descriptor(
                figure=figure, descriptor=replace(descriptor, options=options), repo=repo
            )

        dialog = MplStyleEditorDialog(
            parent=self,
            apply_callback=capture_style,
            initial_style_text=style_text,
            figure_drawer=draw_this_figure,
        )
        if not dialog.exec():
            return

        edited_style_text = style_holder["text"]
        if not edited_style_text.strip():
            return

        self.style_changed.emit(edited_style_text)
        self._load_style_from_text(edited_style_text)

    def _apply_all(self) -> None:
        """Apply the page's figure options (the layout is written as it is asked for, by the map and the presets)."""
        self._save_figure_options()

    def _on_save_template(self) -> None:
        """Ask a name and have this figure's layout saved under it, then list it."""
        if self._repo is None or self._figure_id is None:
            return
        name, accepted = QInputDialog.getText(self, _("Save as template"), field_label(_("Template name")))
        if accepted and name.strip():
            self.template_save_requested.emit(name.strip())
            self._template_list.refresh()

    def _on_journal_width_selected(self, _index: int) -> None:
        """The chosen publication's width, the height scaled with it, and both held; Custom lets them go."""
        self._update_size_enabled()
        self._queue_auto_apply()  # the choice is the figure's, even when its size does not change
        width = dict(JOURNAL_WIDTHS).get(str(self._journal_combo.currentData() or ""))
        if not width:
            return
        old_width, old_height = self._fig_width_cm.value(), self._fig_height_cm.value()
        self._fig_width_cm.setValue(float(width))
        if old_width > 0:
            self._fig_height_cm.setValue(round(old_height * float(width) / old_width, 2))

    def _update_size_enabled(self) -> None:
        """Width and height are typed for a Custom size only."""
        own = self._journal_combo.isEnabled() and not self._journal_combo.currentData()
        self._fig_width_cm.setEnabled(own)
        self._fig_height_cm.setEnabled(own)

    #: The look combo's data for "save this look" and "delete one"; a saved look's data is its name.
    SAVE_LOOK = "\0save-look"
    DELETE_LOOK = "\0delete-look"

    def _fill_look_combo(self) -> None:
        """A prompt, the saved looks, then "Save this look as a template..." and "Delete a template..."."""
        from app.utils import graph_templates

        combo = self._look_combo
        combo.blockSignals(True)
        try:
            combo.clear()
            combo.addItem(_("Apply a template…"), None)
            names = graph_templates.list_templates()
            for name in names:
                combo.addItem(name, name)
            combo.insertSeparator(combo.count())
            combo.addItem(_("Save this style as a template…"), self.SAVE_LOOK)
            if names:
                combo.addItem(_("Delete a template…"), self.DELETE_LOOK)
        finally:
            combo.blockSignals(False)

    def _on_look_selected(self, _index: int) -> None:
        """Apply the look picked, or save or delete one; the combo back on its prompt either way."""
        from app.utils import graph_templates

        choice = self._look_combo.currentData()
        self._look_combo.setCurrentIndex(0)
        if not choice or self._repo is None or self._figure_id is None:
            return
        names = graph_templates.list_templates()
        if choice == self.SAVE_LOOK:
            title = self._repo.get_figure_title(self._figure_id) or _("My template")
            name, accepted = QInputDialog.getItem(
                self, _("Save as template"), _("Template name (an existing name is replaced):"),
                names or [title], 0, True,
            )
            if accepted and str(name).strip():
                self.look_template_save_requested.emit(str(name).strip())
        elif choice == self.DELETE_LOOK:
            name, accepted = QInputDialog.getItem(self, _("Delete a template"), field_label(_("Template")), names, 0, False)
            if accepted:
                graph_templates.delete_template(str(name))
                applogger.info("Graph template %r deleted.", name)
        else:
            self.look_template_requested.emit(str(choice))
        self._fill_look_combo()

    def _select_layout_mode(self, mode: str) -> None:
        """Show *mode*: Manual for "none", else Automatic with that engine (the default for one unknown)."""
        manual = str(mode or "") == "none"
        index = self._fig_layout_mode.findData(str(mode or ""))
        if index < 0:
            index = max(0, self._fig_layout_mode.findData(self.DEFAULT_LAYOUT_MODE))
        with self._reloading_controls():
            self._fig_layout_mode.setCurrentIndex(index)
            self._spacing_mode.set_current_index(1 if manual else 0)
        self._manual_spacing = manual
        self._update_margin_controls_enabled()

    def _select_downsample_threshold(self, threshold: int) -> None:
        """Show *threshold* in the downsample combo, or the default."""
        index = self._downsample_combo.findData(int(threshold))
        if index < 0:
            index = max(
                0, self._downsample_combo.findData(self.DEFAULT_DOWNSAMPLE_THRESHOLD)
            )
        self._downsample_combo.setCurrentIndex(index)

    def _rcparams_dpi(self) -> int:
        try:
            dpi = int(round(float(rcParams.get("figure.dpi", DEFAULT_FIGURE_DPI))))
        except (TypeError, ValueError):
            return int(DEFAULT_FIGURE_DPI)
        return max(1, dpi)

    def _load_margins_into_spins(self, fig_opts: dict[str, Any]) -> None:
        """Show this figure's manual spacing, or the renderer's defaults.

        Each field falls back independently: a figure whose options set only
        ``hspace`` should show its own hspace next to the defaults for the
        rest, which is what the renderer draws it with.
        """
        margins = fig_opts.get("margins")
        margins = margins if isinstance(margins, dict) else {}

        for key, _label, default, _tooltip in self.MARGIN_FIELDS:
            try:
                value = float(margins.get(key, default))
            except (TypeError, ValueError):
                value = default

            spin = self._margin_spins[key]
            spin.setValue(min(max(value, spin.minimum()), spin.maximum()))

    def _load_shared_spacing_into_spins(self, fig_opts: dict[str, Any]) -> None:
        """Show this figure's shared-axis gaps, or the flush default.

        0.0 for a figure that has never set them, which is what the
        renderer draws shared axes with - see
        render_figure._shared_axis_spacing.
        """
        for key, spin in (
            (OPT_SHARED_VERTICAL_SPACE, self._shared_vspace),
            (OPT_SHARED_HORIZONTAL_SPACE, self._shared_hspace),
        ):
            try:
                value = float(fig_opts.get(key, 0.0) or 0.0)
            except (TypeError, ValueError):
                value = 0.0
            spin.setValue(min(max(value, spin.minimum()), spin.maximum()))

    def _load_metrics_into_spins(self, fig_opts: dict[str, Any]) -> None:
        """Show this figure's own metrics, falling back to the rcParams ones.

        A figure saved before metrics were per-figure carries no keys, so the
        fallback is the live rcParams value - which is what that figure has
        been rendering with all along.
        """
        metrics = figure_metrics_from_options(fig_opts)
        if metrics is None:
            width_cm, height_cm = self._rcparams_figsize_cm()
            dpi = self._rcparams_dpi()
        else:
            width_cm, height_cm, dpi_value = metrics
            dpi = int(round(dpi_value))

        self._fig_dpi.setValue(max(1, dpi))
        self._fig_width_cm.setValue(width_cm)
        self._fig_height_cm.setValue(height_cm)
        # Custom again when the width was changed elsewhere since: by a template, by a figure copied smaller.
        chosen = str(fig_opts.get(OPT_PUBLICATION) or "")
        kept = abs(dict(JOURNAL_WIDTHS).get(chosen, 0.0) - width_cm) < 0.005
        self._journal_combo.setCurrentIndex(max(0, self._journal_combo.findData(chosen)) if kept else 0)
        self._update_size_enabled()

    def _rcparams_figsize_cm(self) -> tuple[float, float]:
        try:
            width_in, height_in = rcParams.get("figure.figsize", DEFAULT_FIGURE_SIZE_IN)
            width_cm = float(width_in) * CM_PER_INCH
            height_cm = float(height_in) * CM_PER_INCH
        except (TypeError, ValueError):
            width_cm = DEFAULT_FIGURE_SIZE_IN[0] * CM_PER_INCH
            height_cm = DEFAULT_FIGURE_SIZE_IN[1] * CM_PER_INCH

        if width_cm <= 0.0 or height_cm <= 0.0:
            width_cm = DEFAULT_FIGURE_SIZE_IN[0] * CM_PER_INCH
            height_cm = DEFAULT_FIGURE_SIZE_IN[1] * CM_PER_INCH
        return width_cm, height_cm

    def _apply_size_to_rcparams(self) -> None:
        width_cm = float(self._fig_width_cm.value())
        height_cm = float(self._fig_height_cm.value())
        width_in = width_cm / CM_PER_INCH
        height_in = height_cm / CM_PER_INCH
        dpi = float(self._fig_dpi.value())

        rcParams["figure.figsize"] = [width_in, height_in]
        rcParams["figure.dpi"] = dpi
        # No persistence here: the values ride out in the options payload that
        # _save_figure_options emits, and are stored against this figure alone.
        self._apply_rcparams_to_connected_figure()

    def _apply_rcparams_to_connected_figure(self) -> None:
        """Push the edited size and dpi onto the figure this panel is showing.

        ``set_dpi`` is not called directly.  rcParams holds the dpi the user
        typed into the spin box, with no display scaling in it, while the Qt
        backend keeps ``figure.dpi`` in device pixels.  Writing the configured
        value straight onto the figure broke that invariant for whatever
        ChartPanel was showing, so editing any figure property re-introduced
        the sizing bug that ChartPanel had just fixed - which is what made
        FIXED zoom wrong again.
        """
        if self._figure is None:
            return
        try:
            width_in, height_in = rcParams.get("figure.figsize", DEFAULT_FIGURE_SIZE_IN)
            dpi = float(rcParams.get("figure.dpi", DEFAULT_FIGURE_DPI))
            apply_configured_dpi(self._figure, self._figure.canvas, dpi)
            self._figure.set_size_inches(float(width_in), float(height_in), forward=False)
        except Exception:
            return
        # The chart panel owns how the figure is shown (its FIXED-mode zoom
        # lives in the dpi just overwritten): let it put that back.
        widget = self._figure.canvas
        while widget is not None and not hasattr(widget, "reapply_view_geometry"):
            widget = widget.parent() if hasattr(widget, "parent") else None
        if widget is not None:
            widget.reapply_view_geometry()

    def _apply_persisted_metrics_to_rcparams(self) -> None:
        """Push the connected figure's own metrics into rcParams.

        Called before a render rather than once at startup: rcParams is global
        and every figure wants a different answer, so the value has to be set
        from the descriptor each time a figure becomes the current one.

        A figure with no metrics of its own resets rcParams to Matplotlib's
        defaults rather than leaving the previous figure's size in place -
        selecting a plain figure after one with an explicit large size used
        to push that large size onto the plain figure's canvas.
        """
        metrics = figure_metrics_from_options(self._figure_options())
        if metrics is None:
            width_in, height_in = DEFAULT_FIGURE_SIZE_IN
            dpi = DEFAULT_FIGURE_DPI
        else:
            width_cm, height_cm, dpi = metrics
            width_in = float(width_cm) / CM_PER_INCH
            height_in = float(height_cm) / CM_PER_INCH

        if width_in > 0.0 and height_in > 0.0:
            rcParams["figure.figsize"] = [width_in, height_in]
        if dpi > 0.0:
            rcParams["figure.dpi"] = float(dpi)

    def _apply_gesture(self) -> None:
        """Write the page for something done in one go - a handle let go, Manual chosen: an Undo step of its own."""
        self._save_figure_options(gesture=True)

    def _save_figure_options(self, *, gesture: bool = False) -> None:
        self._apply_size_to_rcparams()

        payload = {
            "name": self._name_edit.text().strip(),
            "background_color": self._background_combo.current_hex() or None,
            "axes_background_color": self._axes_background_combo.current_hex() or None,
            "transparent_background": bool(self._transparent_check.isChecked()) or None,
            "border": bool(self._fig_frameon.isChecked()),
            "border_color": self._border_color_combo.current_hex() or None,
            "border_style": None if self._border_style_combo.current_linestyle() == DEFAULT
            else self._border_style_combo.current_linestyle(),
            "font_scale": float(self._font_scale.factor()),
            "scale_to_grid": bool(self._scale_to_grid.isChecked()),
            "text_effect": self._text_effect.current_effect(),
            "sketch": str(self._sketch_combo.currentData() or ""),
            "layout_mode": self._layout_mode(),
            "font_file": self._font_file_edit.text().strip() or None,
            "figure_legend": str(self._figure_legend_combo.currentData() or "") or None,
            "shared_colorbar": bool(self._shared_colorbar_check.isChecked()) or None,
            "panel_labels": str(self._panel_labels_combo.currentData() or "") or None,
            "panel_label_position": str(self._panel_position_combo.currentData() or "outside"),
            # Max points is the axis' now (Axis > Max points); a figure's earlier value is kept as it is,
            # the axes without their own still read it.
            OPT_SHARED_VERTICAL_SPACE: float(self._shared_vspace.value()),
            OPT_SHARED_HORIZONTAL_SPACE: float(self._shared_hspace.value()),
            OPT_FIGURE_WIDTH_CM: float(self._fig_width_cm.value()),
            OPT_FIGURE_HEIGHT_CM: float(self._fig_height_cm.value()),
            OPT_FIGURE_DPI: float(self._fig_dpi.value()),
            OPT_PUBLICATION: str(self._journal_combo.currentData() or "") or None,
            "margins": {
                key: float(spin.value())
                for key, spin in self._margin_spins.items()
            },
        }
        payload.update(self._watermark_payload())
        if gesture:
            payload["gesture"] = True
        self.figure_options_requested.emit(payload)

        if callable(self._redraw_callback):
            self._redraw_callback()
