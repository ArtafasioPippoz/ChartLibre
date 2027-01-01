"""Clone axis and Create subplot on the chart panel, and the rectangle a subplot leaves on its source.

A subplot is a copy of the figure whose axis is set to a selection's limits (SqliteRepo.create_subplot). The source
axis draws a rectangle for it, from the subplot's own limits (render_figure._draw_zoom_rectangles), so the two stay
in step by construction: this module only has to write the limits when either side is moved.

 - the rectangle is dragged by its border (a corner resizes it, the rest of the border moves it) and the subplot's
   limits follow;
 - zooming or panning the subplot's own chart writes its limits (a moment after the movement stops), and the source's
   rectangle follows the next time that chart is shown (refresh_if_stale, called when a tab is selected).
"""
from __future__ import annotations

from collections.abc import Callable
from typing import TYPE_CHECKING, Any

import numpy as np
from PySide6.QtCore import QTimer, Signal

from app.utils.config import speed_settings
from app.utils.i18n import _
from app.utils.logger import applogger
from app.plugin_api.charts.axis_options import axis_title
from app.styles.style import MenuItem, create_menu, create_menu_item

if TYPE_CHECKING:
    from PySide6.QtGui import QAction
    from PySide6.QtWidgets import QMenu

#: How near the pointer must be to the rectangle's border to take it, and to a corner to resize it (pixels).
EDGE_PX = 6.0
CORNER_PX = 10.0
#: Limits that differ by less than this (relative to the range) are the same.
SAME = 1e-9
#: Quiet time after a zoom or pan before its limits are written.
VIEW_WRITE_MS = 300


def _same_view(first: tuple[tuple[float, float], tuple[float, float]],
               second: tuple[tuple[float, float], tuple[float, float]]) -> bool:
    for (a0, a1), (b0, b1) in zip(first, second):
        scale = max(abs(a1 - a0), abs(b1 - b0), 1e-300)
        if abs(a0 - b0) > SAME * scale or abs(a1 - b1) > SAME * scale:
            return False
    return True


class SubplotMixin:
    """Part of ChartPanel. Needs ``_repo``, ``_figure_id``, ``_figure``, ``_canvas``, ``_toolbar``, ``reload``,
    ``figure_edited``, ``cloned`` and the box selection's ``_last_box``."""

    cloned: Signal  # declared by ChartPanel
    CLICK_SLOP_PX: int  # likewise

    def _init_subplots(self) -> None:
        self._zoom_press_px = (0.0, 0.0)  # where the drag began, in pixels: a click may tremble
        #: The rectangle being dragged: (artist, link, mode, fixed corner or press point, original bounds).
        self._zoom_drag: tuple[Any, dict, str, tuple[float, float], tuple[float, float, float, float]] | None = None
        self._view_timer = QTimer(self)  # type: ignore[arg-type]
        self._view_timer.setSingleShot(True)
        self._view_timer.setInterval(VIEW_WRITE_MS)
        self._view_timer.timeout.connect(self._write_subplot_views)
        self._view_pending: set[int] = set()

    # ------------------------------------------------------------------
    # Menu and actions
    # ------------------------------------------------------------------
    def _add_subplot_menu_item(self, menu: QMenu, axis_id: int) -> None:
        """"Create subplot", for a box selection on this axis."""
        box = getattr(self, "_last_box", None)
        if box is None or box[0] != axis_id:
            return
        menu.addSeparator()
        create_menu_item(
            parent=self, menu=menu, icon="copy", checkable=False, text=_("Create subplot"),
            tooltip=_("A copy of this chart zoomed to the selected rectangle, which is marked on this one. "
                      "Move the rectangle, or zoom the copy, and the other follows."),
            key=None, action=lambda: self.create_subplot(axis_id))

    def _add_clone_axis_items(self, menu: QMenu) -> None:
        """The two ways to clone an axis, under "Clone figure" in the toolbar's menu.

        With one axis they act at once; with more each opens the list of the axes, read again whenever the menu
        opens.
        """
        actions = menu.actions()
        at = next(i for i, action in enumerate(actions) if action.text() == _("Clone figure"))
        entries: list[tuple[QAction, Callable[[int], None]]] = []
        for text, tooltip, clone in (
                (_("Clone axis to a new figure"),
                 _("A new chart holding a copy of this axis, with its series and settings."),
                 self.clone_axis_to_new_figure),
                (_("Clone axis to this figure"),
                 _("Add a copy of this axis, with its series and settings, to this chart."),
                 self.clone_axis_here)):
            action = create_menu_item(parent=self, menu=menu, icon="copy", checkable=False, text=text,
                                      tooltip=tooltip, key=None,
                                      action=lambda _checked=False, clone=clone: self._clone_only_axis(clone))
            menu.removeAction(action)
            menu.insertAction(actions[at + 1], action)
            entries.append((action, clone))
        menu.aboutToShow.connect(lambda: self._list_axes_to_clone(menu, entries))

    def _axes_to_clone(self) -> list[tuple[int, str]]:
        """(id, "1. title") of the figure's axes, by their place; an axis with no title goes by its chart type."""
        figure = self._repo.load_figure_descriptor(self._figure_id)
        axes = sorted(figure.axes, key=lambda axis: axis.index) if figure is not None else []
        return [(int(axis.id), f"{number}. {axis_title(axis.options or {}, axis.title) or axis.name}")
                for number, axis in enumerate(axes, start=1)]

    def _clone_only_axis(self, clone: Callable[[int], None]) -> None:
        axes = self._axes_to_clone()
        if len(axes) == 1:
            clone(axes[0][0])

    def _list_axes_to_clone(self, menu: QMenu, entries: list[tuple[QAction, Callable[[int], None]]]) -> None:
        axes = self._axes_to_clone()
        for action, clone in entries:
            old = action.menu()
            action.setMenu(None)
            if old is not None:
                old.deleteLater()
            action.setEnabled(bool(axes))
            if len(axes) > 1:
                action.setMenu(create_menu(menu, [
                    MenuItem(title.replace("&", "&&"),
                             callback=lambda _checked=False, axis_id=axis_id, clone=clone: clone(axis_id))
                    for axis_id, title in axes]))

    def clone_axis_to_new_figure(self, axis_id: int) -> None:
        found = self._repo.clone_axis(int(axis_id))
        if found:
            self.cloned.emit(int(found[0]))

    def clone_axis_here(self, axis_id: int) -> None:
        if self._repo.clone_axis(int(axis_id), to_figure=self._figure_id):
            self.reload()
            self.figure_edited.emit()

    def create_subplot(self, axis_id: int) -> None:
        box = getattr(self, "_last_box", None)
        if box is None or box[0] != int(axis_id):
            return
        _axis, x0, x1, y0, y1 = box
        found = self._repo.create_subplot(int(axis_id), (x0, x1), (y0, y1))
        if found:
            self._last_box = None
            self.reload()  # the new axis and the rectangle
            self.figure_edited.emit()

    # ------------------------------------------------------------------
    # The rectangle on the source: drag to move or resize
    # ------------------------------------------------------------------
    def _zoom_rectangle_at(self, event: Any) -> tuple[Any, dict, str, tuple[float, float]] | None:
        """(artist, link, mode, fixed point) of the zoom rectangle whose border is under *event*, or None.

        mode "move" takes the rectangle by an edge (the fixed point is the press, in data units); "resize" takes a
        corner (the fixed point is the opposite corner).
        """
        axes = event.inaxes
        if axes is None or event.xdata is None:
            return None
        for artist in axes.get_children():
            link = getattr(artist, "_chartlibre_zoom_link", None)
            if link is None:
                continue
            x0, y0, width, height = artist.get_bbox().bounds
            corners = [(x0, y0), (x0 + width, y0), (x0, y0 + height), (x0 + width, y0 + height)]
            pixels = axes.transData.transform(corners)
            mouse = np.array([event.x, event.y], dtype=float)
            for index, corner in enumerate(pixels):
                if np.hypot(*(corner - mouse)) <= CORNER_PX:
                    return artist, link, "resize", corners[3 - index]
            (left, bottom), (right, top) = pixels[0], pixels[3]
            inside_x = left - EDGE_PX <= mouse[0] <= right + EDGE_PX
            inside_y = bottom - EDGE_PX <= mouse[1] <= top + EDGE_PX
            near_edge = (abs(mouse[0] - left) <= EDGE_PX or abs(mouse[0] - right) <= EDGE_PX) and inside_y \
                or (abs(mouse[1] - bottom) <= EDGE_PX or abs(mouse[1] - top) <= EDGE_PX) and inside_x
            if near_edge:
                return artist, link, "move", (float(event.xdata), float(event.ydata))
        return None

    def _on_zoom_rect_press(self, event: Any) -> None:
        if getattr(self, "_select_mode_enabled", False) or getattr(self, "_draw_tool", None) is not None:
            return
        if event.button != 1 or str(getattr(self._toolbar, "mode", "")) != "":
            return
        hit = self._zoom_rectangle_at(event)
        if hit is not None:
            artist, link, mode, point = hit
            self._zoom_drag = (artist, link, mode, point, artist.get_bbox().bounds)
            self._zoom_press_px = (float(event.x), float(event.y))

    def _on_zoom_rect_motion(self, event: Any) -> None:
        drag = self._zoom_drag
        if drag is None or event.inaxes is None or event.xdata is None or event.ydata is None:
            return
        artist, _link, mode, point, (x0, y0, width, height) = drag
        if mode == "move":
            artist.set_xy((x0 + event.xdata - point[0], y0 + event.ydata - point[1]))
        else:
            left, right = sorted((point[0], float(event.xdata)))
            low, high = sorted((point[1], float(event.ydata)))
            artist.set_bounds(left, low, right - left, high - low)
        self._canvas.draw_idle()

    def _on_zoom_rect_release(self, event: Any) -> None:
        drag, self._zoom_drag = self._zoom_drag, None
        if drag is None:
            return
        artist, link, _mode, _point, original = drag
        x0, y0, width, height = artist.get_bbox().bounds
        if tuple(artist.get_bbox().bounds) == tuple(original):
            return  # pressed and released where it was
        if max(abs(event.x - self._zoom_press_px[0]), abs(event.y - self._zoom_press_px[1])) <= self.CLICK_SLOP_PX:
            artist.set_bounds(*original)  # a click, which opens its properties: not a move
            self._canvas.draw_idle()
            return
        if width <= 0 or height <= 0:
            self.reload()
            return
        try:
            self._repo.snapshot_for_undo(self._repo.DESCRIPTOR_TABLES, label=_("Move subplot rectangle"))
            self._repo.set_axis_view(int(link["axis"]), (x0, x0 + width), (y0, y0 + height))
        except Exception:
            applogger.exception("Could not move the subplot's rectangle.")
        self.reload()
        self.figure_edited.emit()

    # ------------------------------------------------------------------
    # A subplot's own zoom and pan: written to its limits
    # ------------------------------------------------------------------
    def _connect_subplot_view_callbacks(self) -> None:
        """After a draw: watch the limits of the axes that are subplots of another."""
        for axes in self._figure.axes:
            axis_id = getattr(axes, "_chartlibre_axis_id", None)
            if axis_id is None or hasattr(axes, "get_zlim"):
                continue
            if not (self._repo.get_axis_options(int(axis_id)) or {}).get("zoom_source"):
                continue
            for event in ("xlim_changed", "ylim_changed"):
                axes.callbacks.connect(event, lambda changed, _id=int(axis_id): self._subplot_view_moved(_id))  # type: ignore[attr-defined]

    def _subplot_view_moved(self, axis_id: int) -> None:
        self._view_pending.add(axis_id)
        self._view_timer.start()

    def _write_subplot_views(self) -> None:
        pending, self._view_pending = self._view_pending, set()
        written = False
        for axes in self._figure.axes:
            axis_id = getattr(axes, "_chartlibre_axis_id", None)
            if axis_id not in pending:
                continue
            view = (tuple(float(v) for v in axes.get_xlim()), tuple(float(v) for v in axes.get_ylim()))
            stored = self._repo.axis_view(int(axis_id))
            if stored is None or not _same_view(view, stored):
                self._repo.set_axis_view(int(axis_id), view[0], view[1])  # type: ignore[arg-type]
                written = True
        if written:
            self.refresh_if_stale()  # the rectangle on the source, when it is in this figure too

    # ------------------------------------------------------------------
    def refresh_if_stale(self) -> bool:
        """Redraw when a rectangle here, or this chart's own limits as a subplot, no longer match the stored
        limits of the subplot - they were changed while another chart was shown; or when "Fast" or its points
        changed since it was drawn. True if it redrew."""
        if getattr(self, "_drawn_speed", None) not in (None, speed_settings()):
            self.reload()
            return True
        for axes in self._figure.axes:
            axis_id = getattr(axes, "_chartlibre_axis_id", None)
            if axis_id is None or hasattr(axes, "get_zlim"):
                continue
            drawn = {tuple(a.get_bbox().bounds): a._chartlibre_zoom_link["axis"]  # type: ignore[attr-defined]
                     for a in axes.get_children() if getattr(a, "_chartlibre_zoom_link", None)}
            wanted = self._repo.zoom_rectangles(int(axis_id))
            options = self._repo.get_axis_options(int(axis_id)) or {}
            if not wanted and not drawn and not options.get("zoom_source"):
                continue
            stale = len(wanted) != len(drawn) or any(
                (w["x"][0], w["y"][0], w["x"][1] - w["x"][0], w["y"][1] - w["y"][0]) not in drawn for w in wanted)
            view = self._repo.axis_view(int(axis_id)) if options.get("zoom_source") else None
            if view is not None and not _same_view(
                    (tuple(axes.get_xlim()), tuple(axes.get_ylim())), view):  # type: ignore[arg-type]
                stale = True
            if stale:
                self.reload()
                return True
        return False
