"""The main window's chart properties: the panel at the right of the chart, and what it changes in the figure, its
axes, series and overlays.

The functions are methods of MainWindow, which takes them in its class body."""
from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING, Any, cast

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QLabel, QLineEdit, QMessageBox, QScrollArea, QSizePolicy, QVBoxLayout, QWidget

from app.data.repo._common import ensure_read_only_select
from app.data.sqlite_repo import DatabaseError
from app.plugin_api.charts import layout_edit, layout_presets
from app.styles.style import MARGIN_TOOLBOX_PAGE, dress_search_field, stdSizeAndlayout
from app.utils.config import get_constant, get_value, set_value
from app.utils.i18n import _
from app.utils.logger import applogger
from app.utils.messages import ask, choose, show_message
from app.widgets.chart_panel import ChartPanel
from app.widgets.chart_properties.animation_properties import AnimationPropertiesWidget
from app.widgets.chart_properties.axis_properties import AxisPropertiesWidget
from app.widgets.chart_properties.figure_properties import FigurePropertiesWidget
from app.widgets.chart_properties.overlay_properties import OverlayPropertiesWidget
from app.widgets.chart_properties.series_properties import SeriesPropertiesWidget
from app.widgets.inspector import InspectorPages, filter_page, page_shows_anything

if TYPE_CHECKING:
    from app.main_window.main_window import MainWindow

# Coalescing window for property-driven chart reloads, in milliseconds.
# Long enough to swallow a spinbox drag, short enough to feel immediate.
PROPERTIES_REDRAW_DEBOUNCE_MS: int = get_constant("properties_redraw_debounce_ms", 120)


def _create_properties_control(self: MainWindow) -> InspectorPages:
    """Figure, Axis, Series, Animation and Overlays behind one row of words, each page scrolling on its own.

    Segments rather than tabs (dev/plans/chart_properties_ui_plan.txt):
    the five tab titles did not fit the panel and the bar scrolled,
    Overlays out of sight. Words, not icons, which were not understood;
    a word too long for a narrow panel is elided, whole in its tooltip.
    """
    self._figure_widget = FigurePropertiesWidget(self)
    self._axis_widget = AxisPropertiesWidget(self)
    self._series_widget = SeriesPropertiesWidget(self)
    self._overlay_widget = OverlayPropertiesWidget(self)
    self._animation_widget = AnimationPropertiesWidget(self)

    control = InspectorPages(self)
    # Last: annotations and reference lines are the finishing pass on a
    # chart, done once the data, the axes and the series are right.
    for page, title, tooltip, icon in (
        (self._figure_widget, _("Figure"), _("Figure properties"), "figure"),
        (self._axis_widget, _("Axis"), _("Axis properties"), "axis"),
        (self._series_widget, _("Series"), _("Series properties"), "series"),
        (self._animation_widget, _("Animation"), _("Play the figure along a column or a parameter"), "animation"),
        (self._overlay_widget, _("Overlays"), _("Overlay properties"), "overlays"),
    ):
        # The ground and the room a toolbox page had: the window grey on
        # macOS, white on Windows (the toolboxPage rule in each sheet).
        page.setProperty("toolboxPage", True)
        page.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        layout = page.layout()
        if layout is not None and layout.contentsMargins().isNull():
            layout.setContentsMargins(*MARGIN_TOOLBOX_PAGE)
        index = control.addTab(self._scrollable(page), title, icon)
        control.setTabToolTip(index, tooltip)
    # The page last used is the page shown next time (user.json "inspector_page": its index).
    remembered = get_value("inspector_page", 0)
    control.setCurrentIndex(remembered if isinstance(remembered, int) and 0 <= remembered < control.count() else 0)
    control.currentChanged.connect(self._remember_properties_page)
    # Find a property: only the rows whose label or tooltip has the words, on every page.
    self._property_filter = QLineEdit(control)
    dress_search_field(self._property_filter, _("Search properties..."))
    self._property_filter.textChanged.connect(self._filter_properties)
    control.currentChanged.connect(lambda _index: self._show_filter_result())
    self._no_property_label = QLabel(_("No property found"), control)
    self._no_property_label.setProperty("muted", True)
    self._no_property_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
    self._no_property_label.hide()
    holder = QWidget(control)
    holder_layout = QVBoxLayout(holder)
    holder_layout.setContentsMargins(8, 0, 8, 4)
    holder_layout.setSpacing(2)
    holder_layout.addWidget(self._property_filter)
    holder_layout.addWidget(self._no_property_label)
    control.set_header(holder)
    self._connect_property_signals()
    self._clear_property_widgets()
    return control


def _step_axis(self: MainWindow, delta: int) -> None:
    """The previous (-1) or next (+1) axis: the Axis page's menu moves, and Series and Overlays follow."""
    combo = self._axis_widget._axis_combo
    index = combo.currentIndex() + delta
    if 0 <= index < combo.count():
        combo.setCurrentIndex(index)
        combo.activated.emit(index)  # as a choice from the menu: the chart flashes the axis


def _refresh_axis_steppers(self: MainWindow) -> None:
    combo = self._axis_widget._axis_combo
    for page in (self._series_widget, self._overlay_widget):
        page.axis_stepper.set_position(combo.currentIndex(), combo.count())


def _filter_properties(self: MainWindow, text: str) -> None:
    """Apply the find box to the five pages (inspector.filter_page)."""
    for page in (self._figure_widget, self._axis_widget, self._series_widget, self._animation_widget,
                 self._overlay_widget):
        filter_page(page, text)
    self._show_filter_result()


def _show_filter_result(self: MainWindow) -> None:
    """"No property found" under the find box when the page in view has nothing left to show."""
    page = self._properties_pages_current()
    text = self._property_filter.text().strip()
    self._no_property_label.setVisible(bool(text) and page is not None and not page_shows_anything(page))


def _properties_pages_current(self: MainWindow) -> QWidget | None:
    pages = (self._figure_widget, self._axis_widget, self._series_widget, self._animation_widget,
             self._overlay_widget)
    index = self._properties_control.currentIndex()
    return pages[index] if 0 <= index < len(pages) else None


def _remember_properties_page(self: MainWindow, index: int) -> None:
    set_value("inspector_page", int(index))


def _connect_property_signals(self: MainWindow) -> None:
    """Connect property widgets to main-window persistence handlers."""
    self._figure_widget.style_changed.connect(self._on_figure_style_changed)
    self._figure_widget.style_applied_to_all.connect(self._on_style_applied_to_all)
    self._figure_widget.layout_preset_requested.connect(self._on_layout_preset_requested)
    self._figure_widget.template_requested.connect(self._on_template_requested)
    self._figure_widget.template_save_requested.connect(self._on_template_save_requested)
    self._figure_widget.look_template_requested.connect(self._on_look_template_requested)
    self._figure_widget.look_template_save_requested.connect(self._on_look_template_save_requested)
    self._figure_widget.figure_options_requested.connect(self._on_figure_options_requested)
    self._figure_widget.axis_selected_on_map.connect(self._on_map_axis_selected)
    self._figure_widget.axis_opened_on_map.connect(self._on_map_axis_opened)
    self._figure_widget.axis_delete_requested.connect(self._on_map_axis_delete)
    self._figure_widget.layout_plan_requested.connect(self._apply_layout_plan)
    self._axis_widget.axis_selected.connect(self._on_axis_selected)
    # Chosen here, shown there: the chart highlights the axis or series for a moment (S-01).
    self._axis_widget.axis_picked.connect(self._flash_on_chart)
    self._series_widget.series_picked.connect(
        lambda _series_id, name: self._flash_on_chart(self._axis_widget.current_axis_id(), name))
    self._axis_widget.renderer_changed.connect(self._on_axis_renderer_changed)
    self._axis_widget.axis_options_requested.connect(self._on_axis_options_requested)
    self._axis_widget.axis_action_requested.connect(self._on_axis_action_requested)
    self._series_widget.series_options_requested.connect(self._on_series_options_requested)
    self._series_widget.series_order_requested.connect(self._on_series_order_requested)
    self._series_widget.series_delete_requested.connect(self._on_series_delete_requested)
    self._series_widget.function_edit_requested.connect(self._on_function_edit_requested)
    self._overlay_widget.overlay_options_requested.connect(
        self._on_overlay_options_requested
    )
    self._animation_widget.animation_changed.connect(self._on_animation_changed)
    # ‹ › on the Series and Overlays pages: the previous / next axis, for all three pages at once.
    combo = self._axis_widget._axis_combo
    for page in (self._series_widget, self._overlay_widget):
        page.axis_stepper.step.connect(self._step_axis)
    model = combo.model()
    for signal in (combo.currentIndexChanged, model.rowsInserted, model.rowsRemoved, model.modelReset):
        signal.connect(lambda *_a: self._refresh_axis_steppers())
    self._refresh_axis_steppers()


def _configure_properties_control(self: MainWindow) -> None:
    """Keep the properties control shrink-friendly.

    The properties pane is later wrapped in a scroll area so it can exceed
    the available height without forcing the whole main window taller.
    """
    self._properties_control.setMinimumSize(0, 0)
    self._properties_control.setSizePolicy(
        QSizePolicy.Policy.Preferred,
        QSizePolicy.Policy.Ignored,
    )


def _scrollable(self: MainWindow, widget: QWidget) -> QScrollArea:
    """Wrap *widget* in a QScrollArea with no minimum-height floor of
    its own - see _create_left_stack for why every page that can grow
    without bound needs this."""
    scroll = QScrollArea(self)
    stdSizeAndlayout(scroll)
    scroll.setMinimumSize(0, 0)
    scroll.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
    scroll.setWidgetResizable(True)
    scroll.setWidget(widget)
    return scroll


def _update_properties_for_current_chart(self: MainWindow) -> None:
    """Connect the properties control to the currently selected chart."""
    panel = self._current_chart_panel()
    if panel is None :
        self._clear_property_widgets()
        return

    # A no-op unless _reload_tabs built this panel with defer_render:
    # this is the one place every "the current chart is now this panel"
    # path converges (initial load, tab click, Undo, chart deletion),
    # so it is where a still-unrendered tab's first render belongs.
    panel.ensure_rendered()
    self._set_property_widgets_connected(
        figure_id=int(panel.figure_id),
        figure=panel.figure,
        redraw_callback=panel.reload,
        panel=panel,
    )


def _set_property_widgets_connected(
    self: MainWindow,
    *,
    figure_id: int,
    figure: Any,
    redraw_callback: Any | None = None,
    panel: ChartPanel | None = None,
) -> None:
    """Load the direct QToolBox property pages for one chart.

    Why the property widgets get ``_redraw_properties_chart`` rather than the
    panel's own ``reload``: a full rebuild costs a complete re-render, so
    every redraw request from a spinbox or colour picker has to go through
    the same debounce as the ones raised here.
    """
    self._properties_figure_id = int(figure_id)
    self._properties_figure = figure
    self._properties_redraw_callback = redraw_callback
    self._properties_panel = panel
    for widget in (
        self._figure_widget,
        self._axis_widget,
        self._series_widget,
        self._overlay_widget,
        self._animation_widget,
    ):
        widget.set_connected_figure(
            repo=self._repo,
            figure_id=figure_id,
            figure=figure,
            redraw_callback=self._redraw_properties_chart,
        )
    self._animation_widget.set_player(getattr(panel, "animation_player", None))
    current_axis_id = self._axis_widget.current_axis_id()
    self._figure_widget.set_selected_axis(current_axis_id)
    self._series_widget.set_current_axis_id(current_axis_id)
    self._overlay_widget.set_axis(current_axis_id)
    self._axis_widget.rebuild_kwargs_editor(current_axis_id)


def _clear_property_widgets(self: MainWindow) -> None:
    """Clear all direct property pages."""
    # Drop any pending redraw: its target chart is going away.
    self._properties_redraw_timer.stop()
    self._properties_figure_id = None
    self._properties_figure = None
    self._properties_redraw_callback = None
    self._properties_panel = None
    self._figure_widget.clear_connected_figure()
    self._axis_widget.clear_connected_figure()
    self._series_widget.clear_connected_figure()
    self._overlay_widget.clear_connected_figure()
    self._animation_widget.clear_connected_figure()
    self._axis_widget.rebuild_kwargs_editor(None)


def _redraw_properties_chart(self: MainWindow) -> None:
    """Request a reload of the chart connected to the property pages.

    The request is debounced: dragging a spinbox emits a change per step and
    each reload re-renders the whole figure, so without coalescing the UI
    thread stalls for the duration of every intermediate value.  Same
    pattern as the style editor's 300 ms timer, tightened to keep the chart
    feeling live.
    """
    self._properties_redraw_timer.start(PROPERTIES_REDRAW_DEBOUNCE_MS)


def _flush_properties_chart_redraw(self: MainWindow) -> None:
    """Run the debounced chart reload."""
    if self._properties_redraw_callback is not None:
        self._properties_redraw_callback()
        self._series_widget.refresh_swatches()


def _reload_property_widgets(self: MainWindow) -> None:
    """Reload direct property pages while preserving selected axis."""
    if self._properties_figure_id is None or self._properties_figure is None:
        return
    current_axis_id = self._axis_widget.current_axis_id()
    for widget in (
        self._figure_widget,
        self._axis_widget,
        self._series_widget,
        self._overlay_widget,
        self._animation_widget,
    ):
        widget.set_connected_figure(
            repo=self._repo,
            figure_id=self._properties_figure_id,
            figure=self._properties_figure,
            redraw_callback=self._properties_redraw_callback,
        )
    self._figure_widget.set_selected_axis(self._axis_widget.current_axis_id())
    self._series_widget.set_current_axis_id(current_axis_id)
    self._overlay_widget.set_axis(current_axis_id)
    self._axis_widget.rebuild_kwargs_editor(current_axis_id)


def _properties_figure_options(self: MainWindow) -> dict[str, Any]:
    """Return mutable figure options for the active property figure."""
    if self._properties_figure_id is None:
        return {}
    desc = self._repo.load_figure_descriptor(self._properties_figure_id)
    if desc is None:
        return {}
    if desc.options is None:
        return {}
    if isinstance(desc.options, dict):
        return dict(desc.options)
    applogger.error("Figure id=%r has invalid options.", desc.id)
    return {}


def _properties_series_descriptor(self: MainWindow, series_id: int | None) -> Any | None:
    """Return one series descriptor by id from the active figure."""
    if self._properties_figure_id is None or series_id is None:
        return None
    desc = self._repo.load_figure_descriptor(self._properties_figure_id)
    if desc is None or desc.axes is None:
        return None
    for axis_desc in desc.axes:
        for series_desc in list(axis_desc.series or []):
            if int(series_desc.id) == int(series_id):
                return series_desc
    return None


def _axis_rows(self: MainWindow) -> list[tuple[int, int, str]]:
    """Return axes for the active property figure."""
    if self._properties_figure_id is None:
        return []
    return [
        (int(axis_id), int(axis_index), str(title or ""))
        for axis_id, axis_index, title in self._repo.list_axes_for_figure(
            int(self._properties_figure_id)
        )
    ]


def _move_axis_descriptor(self: MainWindow, axis_id: int, delta: int) -> bool:
    """Move one axis through repository-managed index swapping."""
    rows = self._axis_rows()
    ordered_ids = [axis_id_value for axis_id_value, _index, _title in rows]
    if not ordered_ids or self._properties_figure_id is None:
        return False
    try:
        current_index = ordered_ids.index(int(axis_id))
    except ValueError:
        return False
    target_index = current_index + int(delta)
    if target_index < 0 or target_index >= len(ordered_ids):
        return False
    self._repo.swap_axis_indexes(
        figure_id=int(self._properties_figure_id),
        first_axis_id=ordered_ids[current_index],
        second_axis_id=ordered_ids[target_index],
    )
    return True


def _delete_axis_descriptor(self: MainWindow, axis_id: int) -> bool:
    """Delete one axis through the repository."""
    existing_axis_ids = {axis_id_value for axis_id_value, _index, _title in self._axis_rows()}
    if int(axis_id) not in existing_axis_ids:
        return False
    self._repo.delete_axis(int(axis_id))
    return True


def _on_figure_style_changed(self: MainWindow, style_text: str) -> None:
    if self._properties_figure_id is None:
        return
    options = self._properties_figure_options()
    style = str(style_text or "")
    if style:
        options["mpl_style"] = style
    else:
        options.pop("mpl_style", None)
    self._repo.set_figure_options(self._properties_figure_id, options)
    self._redraw_properties_chart()


def _on_style_applied_to_all(self: MainWindow, style_text: str) -> None:
    """Every figure of the project takes *style_text* (or the default, when empty) - after asking; undoable."""
    figures = [int(figure_id) for figure_id, _name in self._repo.load_figures_from_db()]
    if not figures or not ask(self, "figure.confirm_style_to_all", count=len(figures)):
        return
    self._repo.snapshot_for_undo(list(self._repo.DESCRIPTOR_TABLES), label="Style applied to all figures")
    style = str(style_text or "")
    for figure_id in figures:
        options = dict(self._repo.get_figure_options(figure_id) or {})
        if style:
            options["mpl_style"] = style
        else:
            options.pop("mpl_style", None)
        self._repo.set_figure_options(figure_id, options)
    self._reload_tabs(select_figure_id=self._properties_figure_id)


def _apply_layout_plan(self: MainWindow, plan: layout_presets.LayoutPlan) -> None:
    """Write a layout's plan (a preset, the map): one Undo step of its own, then the panels and the chart
    again."""
    if self._properties_figure_id is None:
        return
    self._last_snapshot_label = ""  # a layout picked at once after another is still a step of its own
    self._snapshot_descriptors(_("Figure layout"))
    self._repo.apply_axis_layout(
        figure_id=int(self._properties_figure_id),
        nrows=plan.nrows,
        ncols=plan.ncols,
        placements=[(p.axis_id, p.axis_index, p.options) for p in plan.axes],
    )
    self._reload_property_widgets()
    self._redraw_properties_chart()


def _on_template_requested(self: MainWindow, path: str) -> None:
    """Lay the current figure out as the template at *path* says, one undo step; what it could not do, said."""
    from app.data import figure_templates

    if self._properties_figure_id is None:
        return
    try:
        template = figure_templates.load(Path(path))
    except ValueError as exc:
        QMessageBox.warning(self, _("Template"), str(exc))
        return
    fitted = self._fit_template_to_axes(template)
    if fitted is None:
        return
    template, delete_extra = fitted
    self._last_snapshot_label = ""  # a template picked at once after another is still a step of its own
    self._snapshot_descriptors(_("Figure template"))
    notes = figure_templates.apply_template(self._repo, int(self._properties_figure_id), template,
                                            delete_extra=delete_extra)
    for note in notes:
        applogger.info(note)
    self._reload_property_widgets()
    self._redraw_properties_chart()


def _fit_template_to_axes(self: MainWindow, template: dict[str, Any]) -> tuple[dict[str, Any], bool] | None:
    """Ask what to do when *template*'s panels and the figure's axes differ in number.

    Returns the template to apply and whether the axes it has no panel for are to be deleted; None when the
    person cancels. Nothing is asked for a figure without axes: it takes the template's.
    """
    from app.data import figure_templates

    assert self._properties_figure_id is not None
    descriptor = self._repo.load_figure_descriptor(int(self._properties_figure_id))
    axes = sorted(descriptor.axes if descriptor is not None else [], key=lambda axis: int(axis.index))
    have, panels = len(axes), len(template.get("axes") or ())
    if not have or have == panels:
        return template, False
    if have < panels:
        answer = choose(self, "figure.template_fewer_axes",
                        [_("Arrange only my axes"), _("Add empty panels")],
                        panels=panels, axes=have, missing=panels - have)
        if answer is None:
            return None
        return (figure_templates.first_axes(template, have) if answer == 0 else template), False
    extra = axes[panels:]
    names = [f"{chr(ord('A') + number) if number < 26 else number + 1} "
             f"({str((axis.options or {}).get('title') or axis.title or axis.name)})".replace("\\n", " ")
             for number, axis in enumerate(extra, start=panels)]
    answer = choose(self, "figure.template_more_axes", [_("Keep all axes"), _("Delete the extra axes")],
                    panels=panels, axes=have, extra=len(extra), with_data=sum(bool(a.series) for a in extra),
                    names=", ".join(names[:6]) + (", …" if len(names) > 6 else ""))
    return None if answer is None else (template, answer == 1)


def _on_template_save_requested(self: MainWindow, name: str) -> None:
    """The current figure's layout and settings saved as template *name*, in app/templates."""
    from app.data import figure_templates

    if self._properties_figure_id is None:
        return
    descriptor = self._repo.load_figure_descriptor(int(self._properties_figure_id))
    if descriptor is None:
        return
    path = figure_templates.save(figure_templates.to_template(descriptor, name))
    applogger.info(_("Template saved: {path}").format(path=path))


def _on_look_template_requested(self: MainWindow, name: str) -> None:
    """Give the current figure the saved look *name*, one undo step; its data, titles and labels stay."""
    from app.utils import graph_templates

    if self._properties_figure_id is None:
        return
    try:
        template = graph_templates.load_template(name)
        self._snapshot_descriptors(_("Apply template"))
        changed = graph_templates.apply_template(self._repo, int(self._properties_figure_id), template)
    except (OSError, ValueError, DatabaseError):
        applogger.exception("Could not apply the template %r", name)
        QMessageBox.warning(self, _("Apply a template"), _("The template could not be applied; see the log."))
        return
    applogger.info("Graph template %r applied to figure %s (%d items).", name, self._properties_figure_id, changed)
    self._reload_property_widgets()
    self._redraw_properties_chart()


def _on_look_template_save_requested(self: MainWindow, name: str) -> None:
    """The current figure's look - style, axes, series - saved as graph template *name*."""
    from app.utils import graph_templates

    if self._properties_figure_id is None:
        return
    descriptor = self._repo.load_figure_descriptor(figure_id=int(self._properties_figure_id))
    if descriptor is None:
        return
    try:
        path = graph_templates.save_template(name, graph_templates.template_from_figure(descriptor))
    except OSError:
        applogger.exception("Could not save the template %r", name)
        show_message(self, "chart.save_failed")
        return
    applogger.info("Graph template %r saved: %s", name, path)


def _on_layout_preset_requested(self: MainWindow, preset: str) -> None:
    """Arrange every axis of the current figure using *preset*.

    The grid size and every axis's row_span/col_span/sharex/sharey/
    twin_of come entirely from layout_presets.plan_layout - this only
    supplies the one thing it cannot know on its own: which axes the
    figure actually has, in the order the axis panel lists them.
    """
    if self._properties_figure_id is None:
        return
    figure_id = int(self._properties_figure_id)
    axis_ids = [
        axis_id
        for axis_id, _axis_index, _title in self._repo.list_axes_for_figure(figure_id)
    ]
    self._apply_layout_plan(layout_presets.plan_layout(preset, axis_ids))


def _on_animation_changed(self: MainWindow, settings: dict[str, Any] | None) -> None:
    """Store what the Animation page says (None: not animated) and redraw the chart with its play bar."""
    if self._properties_figure_id is None:
        return
    options = self._properties_figure_options()
    if options.get("animation") == settings:
        return
    self._snapshot_descriptors(_("Animation"))
    if settings is None:
        options.pop("animation", None)
    else:
        options["animation"] = settings
    self._repo.set_figure_options(self._properties_figure_id, options)
    self._redraw_properties_chart()


def _on_figure_options_requested(self: MainWindow, payload: dict[str, Any]) -> None:
    """Persist the figure options the properties widget just emitted.

    Same rule as the axis handler: store the whole payload rather than a
    hand-listed subset, so a control added to the widget cannot silently
    fail to persist. None removes the key.
    """
    if self._properties_figure_id is None:
        return

    options = self._properties_figure_options()
    edited = {key for key, value in payload.items()
              if key not in self._FIGURE_PAYLOAD_NON_OPTIONS and options.get(key) != value}
    descriptor = self._repo.load_figure_descriptor(int(self._properties_figure_id))
    if descriptor is None:
        return
    name = str(payload.get("name") or "").strip()
    if not edited and name in ("", str(descriptor.name)):
        return  # nothing to write, and no step for Undo to take back to no effect
    if payload.get("gesture"):
        self._last_snapshot_label = ""  # a handle let go, Manual chosen: a step of its own
    self._snapshot_descriptors(self._undo_label(edited, _("the figure")))

    for key, value in payload.items():
        if key in self._FIGURE_PAYLOAD_NON_OPTIONS:
            continue
        if value is None or (key == "mpl_style" and not str(value)):
            options.pop(key, None)
        else:
            options[key] = value

    # "layout" is the older spelling; keep layout_mode authoritative.
    options["layout_mode"] = str(
        payload.get("layout_mode", payload.get("layout", "constrained"))
        or "constrained"
    )

    self._repo.set_figure_options(self._properties_figure_id, options)
    self._rename_figure_if_requested(payload)
    self._figure_widget.refresh_layout_map()  # the grid and the figure's proportions
    self._redraw_properties_chart()


def _rename_figure_if_requested(self: MainWindow, payload: dict[str, Any]) -> None:
    """Rename the figure and its chart tab when the payload carries a name."""
    if self._properties_figure_id is None or "name" not in payload:
        return

    name = str(payload.get("name") or "").strip()
    if not name:
        return

    figure_id = int(self._properties_figure_id)
    try:
        descriptor = self._repo.load_figure_descriptor(figure_id)
        if descriptor is None or str(descriptor.name) == name:
            return
        self._repo.set_figure_properties(
            figure_id,
            nrows=int(descriptor.nrows or 1),
            ncols=int(descriptor.ncols or 1),
            name=name,
            options=descriptor.options or {},
        )
    except Exception:
        applogger.exception("Failed to rename figure_id=%s", figure_id)
        return

    self._update_tab_title(figure_id, name)


def _update_tab_title(self: MainWindow, figure_id: int, name: str) -> None:
    """Retitle the chart tab that shows a given figure."""
    for index in range(self._tabs.count()):
        widget = self._tabs.widget(index)
        if isinstance(widget, ChartPanel) and int(widget.figure_id) == figure_id:
            self._tabs.setTabText(index, name)
            self._tabs.setTabToolTip(index, name)
            self._sync_chart_navigation()
            return


def _on_chart_object_clicked(self: MainWindow, panel: Any, hit: dict[str, Any]) -> None:
    """A click on the chart opens Chart properties on what it landed on.

    Outside every axis: the Figure page. On an axis: the Axis page on that
    axis - on its X, Y or Z tab for a click on that coordinate's ticks or
    label, on Properties for its title. On a series' line, points or bar:
    the Series page on that series - with Shift, added to the series
    edited together. On the border of a subplot's rectangle: the Overlays
    page's Subplots, on that subplot.
    """
    control = self._properties_control
    if panel is not self._current_chart_panel():
        return
    if not control.isVisible():
        # A click on a chart opens Chart properties on what it landed on.
        self.show_chart_properties()
    show = self._show_properties_page

    axis_id = hit.get("axis_id")
    if axis_id is None or not self._axis_widget.select_axis(int(axis_id)):
        show(self._figure_widget)
        return
    subplot = hit.get("subplot")
    if subplot is not None and self._overlay_widget.show_subplot(int(axis_id), int(subplot)):
        show(self._overlay_widget)
        return
    series = hit.get("series")
    pick = self._series_widget.add_series_named if hit.get("add") else self._series_widget.select_series_named
    if series and pick(str(series)):
        show(self._series_widget)
        return
    part = hit.get("part")
    if part:
        self._axis_widget.show_coordinate(None if part == "title" else str(part))
    show(self._axis_widget)


def _flash_on_chart(self: MainWindow, axis_id: int | None, series: str | None = None) -> None:
    panel = self._current_chart_panel()
    if panel is not None and axis_id is not None and hasattr(panel, "flash"):
        panel.flash(int(axis_id), series)


def _on_map_axis_selected(self: MainWindow, axis_id: int) -> None:
    """A block clicked on the layout map: that axis on the Axis page, and shown for a moment on the chart."""
    if self._axis_widget.select_axis(axis_id):
        self._flash_on_chart(axis_id)


def _on_map_axis_opened(self: MainWindow, axis_id: int) -> None:
    """A block double-clicked on the layout map: the Axis page, on that axis."""
    if self._axis_widget.select_axis(axis_id):
        self._show_properties_page(self._axis_widget)


def _on_map_axis_delete(self: MainWindow, axis_id: int) -> None:
    """An empty axis deleted on the layout map: nothing to lose, so unasked, and one Undo step."""
    if axis_id not in {row[0] for row in self._axis_rows()} or self._repo.get_series(axis_id):
        return
    self._last_snapshot_label = ""  # each one deleted is a step of its own
    self._on_axis_action_requested({"action": "delete", "axis_id": axis_id})


def _show_properties_page(self: MainWindow, widget: QWidget) -> None:
    """Bring the Chart properties page holding *widget* to the front."""
    control = self._properties_control
    for index in range(control.count()):
        page = control.widget(index)
        if page is widget or (isinstance(page, QScrollArea) and page.widget() is widget):
            control.setCurrentIndex(index)
            return


def _on_axis_selected(self: MainWindow, axis_id: int) -> None:
    self._figure_widget.set_selected_axis(axis_id)
    self._series_widget.set_current_axis_id(axis_id)
    # One axis selector in the application: the overlays panel edits
    # whichever axis this one is on rather than carrying a second combo
    # that could disagree with it.
    self._overlay_widget.set_axis(axis_id)
    self._axis_widget.rebuild_kwargs_editor(axis_id)


def _on_axis_renderer_changed(self: MainWindow, _renderer_name: str) -> None:
    self._axis_widget.rebuild_kwargs_editor(self._axis_widget.current_axis_id())


def _on_axis_action_requested(self: MainWindow, payload: dict[str, Any]) -> None:
    action = str(payload.get("action", "") or "").strip()
    axis_id_value = payload.get("axis_id")
    if axis_id_value is None:
        return
    axis_id = int(axis_id_value)
    self._snapshot_descriptors(_("Axis: {action}").format(action=action))
    changed = False
    if action == "move_up":
        changed = self._move_axis_descriptor(axis_id, -1)
    elif action == "move_down":
        changed = self._move_axis_descriptor(axis_id, 1)
    elif action == "delete":
        changed = self._delete_axis_descriptor(axis_id)
    if changed:
        self._reload_property_widgets()
        self._redraw_properties_chart()


def _axis_label(self: MainWindow, axis_id: int) -> str:
    """The axis as an Undo step names it: "the axis 'Monthly CO2'", else by its place in the figure."""
    descriptor = self._repo.load_figure_descriptor(self._properties_figure_id) \
        if self._properties_figure_id is not None else None
    for index, axis in enumerate(descriptor.axes if descriptor is not None else []):
        if int(axis.id) == int(axis_id):
            return _("the axis '{name}'").format(name=axis.title) if axis.title else \
                _("axis {number}").format(number=index + 1)
    return _("the axis")


def _on_axis_options_requested(self: MainWindow, payload: dict[str, Any]) -> None:
    """Persist the axis options the properties widget just emitted.

    Everything in the payload is stored, rather than a hand-listed subset.
    Why: the previous version copied ~10 named keys, so every control added
    to the widget was silently dropped here - it looked like the setting
    did nothing and reset itself on the next panel switch, because it was
    never written. A whitelist that has to be edited in a second file to
    add a control is a bug waiting to happen twice.

    None means "not configured" and is removed rather than persisted, so a
    disabled control does not overwrite a real value with null.
    """
    axis_id_value = payload.get("axis_id")
    if axis_id_value is None:
        return
    axis_id = int(axis_id_value)
    options = self._repo.get_axis_options(axis_id) or {}
    payload = dict(payload)
    shared_with = self._sharing_changes(axis_id, options, payload)
    edited = {key for key, value in payload.items()
              if key not in self._AXIS_PAYLOAD_NON_OPTIONS and options.get(key) != value}
    self._snapshot_descriptors(self._undo_label(edited, self._axis_label(axis_id)))
    for other_id, changes in shared_with.items():
        other = self._repo.get_axis_options(other_id) or {}
        other.update(changes)
        self._repo.set_axis_options(other_id, {key: value for key, value in other.items() if value is not None})

    for key, value in payload.items():
        if key in self._AXIS_PAYLOAD_NON_OPTIONS:
            continue
        if value is None:
            options.pop(key, None)
        else:
            options[key] = value

    # "hidden" is the legacy spelling the renderer still reads.
    options["hidden"] = bool(payload.get("hide_axis", False))

    renderer_name = str(payload.get("renderer", "") or "").strip()
    if renderer_name:
        options["renderer"] = renderer_name
        options["renderer_name"] = renderer_name
    else:
        options.pop("renderer", None)
        options.pop("renderer_name", None)
    axis_kwargs = self._axis_widget.clean_kwargs()
    if axis_kwargs:
        options["axis_kwargs"] = axis_kwargs
    else:
        options.pop("axis_kwargs", None)
    self._repo.set_axis_options(axis_id, options)
    self._figure_widget.refresh_layout_map()  # spans, sharing and titles are drawn on it
    self._redraw_properties_chart()


def _sharing_changes(self: MainWindow, axis_id: int, options: dict[str, Any],
                     payload: dict[str, Any]) -> dict[int, dict[str, Any]]:
    """Turn the Share boxes of *payload* into what is stored, and say what the figure's other axes need.

    A box says only whether the axis shares; what it stores (True, or the id of the axis shared with) is
    layout_edit's. An unchanged box keeps the stored value.
    """
    others: dict[int, dict[str, Any]] = {}
    keys = [key for key in layout_edit.SHARE_KEYS if key in payload]
    if not keys:
        return others
    axes = [(other_id, self._repo.get_axis_options(other_id) or {})
            for other_id, _index, _title in self._axis_rows()]
    for key in keys:
        wanted = bool(payload[key])
        if wanted == layout_edit.shares(axes, key, axis_id):
            payload[key] = options.get(key)
            continue
        changes = layout_edit.set_sharing(axes, key, axis_id, wanted)
        payload[key] = changes.pop(axis_id, options.get(key))
        for other_id, value in changes.items():
            others.setdefault(other_id, {})[key] = value
    return others


def _on_overlay_options_requested(self: MainWindow, payload: dict[str, Any]) -> None:
    """Persist the annotations, reference lines and measurements of one axis.

    Its own handler rather than the axis one: that payload describes a
    whole axis - renderer, projection, hide_axis - and is written as
    such, so a partial one sent through it would clear what it left
    out. This writes exactly the three keys it owns.
    """
    axis_id_value = payload.get("axis_id")
    if axis_id_value is None:
        return
    axis_id = int(axis_id_value)

    self._snapshot_descriptors(_("Overlay properties"))
    options = self._repo.get_axis_options(axis_id) or {}
    for key in ("annotations", "lines", "measurements", "paths"):
        value = payload.get(key)
        if not isinstance(value, list):
            continue
        # An empty list means "there are none now", which is a real
        # edit - the user deleted the last row - so the key is removed
        # rather than stored as [].
        if value:
            options[key] = value
        else:
            options.pop(key, None)

    # A subplot's rectangle: its name and look are kept with its link; where it is stays the subplot's.
    looks = {row["axis"]: row for row in payload.get("subplots") or ()}
    for link in options.get("zoom_links") or ():
        look = looks.get(link.get("axis"))
        if look is None:
            continue
        for key, value, plain in (("name", look["name"], ""), ("kwargs", look["kwargs"], {})):
            if value == plain:
                link.pop(key, None)
            else:
                link[key] = value

    self._repo.set_axis_options(axis_id, options)
    self._redraw_properties_chart()


def _on_series_order_requested(self: MainWindow, ordered_ids: list[int]) -> None:
    axis_id_value = self._series_widget.current_axis_id()
    if axis_id_value is None:
        return
    axis_id = int(axis_id_value)
    self._snapshot_descriptors(_("Reorder series"))
    options = self._repo.get_axis_options(axis_id) or {}
    options["series_order"] = [int(series_id) for series_id in ordered_ids]
    self._repo.set_axis_options(axis_id, options)
    self._reload_property_widgets()
    self._redraw_properties_chart()


def _on_series_delete_requested(self: MainWindow, series_id: int) -> None:
    self._snapshot_descriptors(_("Delete series"))
    self._repo.delete_series(int(series_id))
    self._reload_property_widgets()
    self._redraw_properties_chart()


def _on_series_options_requested(self: MainWindow, payload: dict[str, Any]) -> None:
    series_id_value = payload.get("series_id")
    if series_id_value is None:
        return
    series_id = int(series_id_value)
    raw_series_desc = self._properties_series_descriptor(series_id)
    if raw_series_desc is None:
        applogger.error("Series descriptor id=%r not found.", series_id)
        return
    series_desc = cast(Any, raw_series_desc)
    if series_desc.options is None:
        style: dict[str, Any] = {}
    elif isinstance(series_desc.options, dict):
        style = dict(series_desc.options)
    else:
        applogger.error("Series id=%r has invalid style.", series_desc.id)
        return
    edited = {key for key, value in payload.items()
              if key not in {"series_id", "also_series_ids", "sql_query"} and style.get(key) != value}
    if str(payload.get("sql_query", "") or "").strip() not in ("", str(series_desc.sql_query or "").strip()):
        edited.add("sql_query")
    together = [self._properties_series_descriptor(int(i)) for i in payload.get("also_series_ids") or ()]
    names = ", ".join(f"'{desc.name}'" for desc in (series_desc, *together) if desc is not None)
    self._snapshot_descriptors(self._undo_label(edited, names))
    before = dict(style)
    # Same rule as the axis and figure handlers: everything the widget
    # sends is stored, minus the addressing keys.
    for key, value in payload.items():
        if key in {"series_id", "also_series_ids", "sql_query"}:
            continue
        if value is None:
            style.pop(key, None)
        else:
            style[key] = value

    sql_query = str(payload.get("sql_query", "") or "").strip()
    self._repo.update_series_style(series_id, style)
    try:
        # Typed by hand in the Series properties: the SQL guard's moment.
        if " " in sql_query:
            ensure_read_only_select(sql_query)
    except ValueError as exc:
        QMessageBox.warning(self, _("SQL blocked"), str(exc))
    else:
        self._repo.update_series_sql_query(series_id, sql_query)
    changes = {key: style.get(key) for key in {*before, *style} if before.get(key) != style.get(key)}
    # The series edited together take the same change - all but a name.
    shared = {key: value for key, value in changes.items() if key != "label"}
    others = [self._properties_series_descriptor(int(i)) for i in payload.get("also_series_ids") or ()]
    others = [desc for desc in others if desc is not None and shared]
    for desc in others:
        other_style = dict(desc.options) if isinstance(desc.options, dict) else {}
        for key, value in shared.items():
            if value is None:
                other_style.pop(key, None)
            else:
                other_style[key] = value
        self._repo.update_series_style(int(desc.id), other_style)
    self._reload_property_widgets()
    if sql_query == str(series_desc.sql_query or "").strip() and all(
        self._preview_series_style(str(desc.name), changes if desc is series_desc else shared)
        for desc in (series_desc, *others)
    ):
        self._series_widget.refresh_swatches()
        return
    self._redraw_properties_chart()


def _on_function_edit_requested(self: MainWindow, payload: dict[str, Any]) -> None:
    """The Function card's Apply: the formula saved for the project, this series' query rewritten; one Undo step.

    The function's stored values and range stay its own: what was edited in the card is this series'.
    Every chart of the function is drawn again - the formula is theirs too.
    """
    from app.data.repo.function_sql import replace_function_sql
    from app.data_operations import sympy_store

    series_id = payload.get("series_id")
    if series_id is not None:
        series_desc = self._properties_series_descriptor(int(series_id))
        edited = payload.get("function") or {}
        stored = sympy_store.get(self._repo, str(edited.get("function_name", "")))
        if series_desc is None or stored is None:
            return
        self._repo.snapshot_for_undo([*self._repo.DESCRIPTOR_TABLES, sympy_store.TABLE],
                                     label=_("Function of '{name}'").format(name=series_desc.name))
        function = {**stored, **{key: edited[key] for key in ("source_type", "symbols", "code_string",
                                                                "description") if key in edited}}
        sympy_store.save(self._repo, function)
        query = sympy_store.source_sql(function, payload.get("parameters") or {}, payload.get("x"),
                                       payload.get("y"))
        self._repo.update_series_sql_query(int(series_id),
                                           replace_function_sql(str(series_desc.sql_query or ""), query))
        self._refresh_undo_item()
    self._reload_property_widgets()
    self._redraw_properties_chart()
    reload_charts = getattr(self, "_reload_function_charts", None)
    if callable(reload_charts):
        reload_charts()


def _preview_series_style(self: MainWindow, series: str, changes: dict[str, Any]) -> bool:
    """A colour, line or marker edit shown on the chart's own lines - no render (S-01)."""
    panel = self._properties_panel
    axis_id = self._axis_widget.current_axis_id()
    if panel is None or axis_id is None or not hasattr(panel, "preview_series_style"):
        return False
    if any(value is None for value in changes.values()):
        return False  # back to the style's default: only a render knows it
    return bool(panel.preview_series_style(int(axis_id), series, changes))
