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

from typing import TYPE_CHECKING, Any

import numpy as np
from PySide6.QtCore import QTimer, Signal

from app.utils.i18n import _
from app.utils.logger import applogger
from app.styles.style import create_menu_item

if TYPE_CHECKING:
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

    def _init_subplots(self) -> None:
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
    def _add_clone_menu_items(self, menu: QMenu, axis_id: int) -> None:
        """"Create subplot" for a box selection on this axis, and the two ways to clone the axis."""
        box = getattr(self, "_last_box", None)
        menu.addSeparator()
        if box is not None and box[0] == axis_id:
            create_menu_item(
                parent=self, menu=menu, icon="copy", checkable=False, text=_("Create subplot"),
                tooltip=_("A copy of this chart zoomed to the selected rectangle, which is marked on this one. "
                          "Move the rectangle, or zoom the copy, and the other follows."),
                key=None, action=lambda: self.create_subplot(axis_id))
        create_menu_item(
            parent=self, menu=menu, icon="copy", checkable=False, text=_("Clone axis to a new figure"),
            tooltip=_("A new chart holding a copy of this axis, with its series and settings."),
            key=None, action=lambda: self.clone_axis_to_new_figure(axis_id))
        create_menu_item(
            parent=self, menu=menu, icon="copy", checkable=False, text=_("Clone axis to this figure"),
            tooltip=_("Add a copy of this axis, with its series and settings, to this chart."),
            key=None, action=lambda: self.clone_axis_here(axis_id))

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
        limits of the subplot - they were changed while another chart was shown. True if it redrew."""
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
