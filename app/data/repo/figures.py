"""Copying a figure: a new chart made already filled with the data of the first.

The copy is the whole descriptor tree - the figure, its axes and their series, with every option, style and query -
under a new name, listed right after the figure it comes from. Nothing is cut or rewritten: the series' queries are
copied as they are stored, so the copy draws what the source draws and either can be changed without the other.

The order of the figures (the chart tabs) is ``COALESCE(position, id)``: a figure with no position stands where its
id puts it, and a copy takes a position between its source and the figure that follows - no renumbering, and an old
project (no ``position``) lists as before.
"""
from __future__ import annotations

from typing import Any

from app.utils.figure_metrics import (
    DEFAULT_FIGURE_DPI,
    DEFAULT_FIGURE_SIZE_IN,
    CM_PER_INCH,
    OPT_FIGURE_DPI,
    OPT_FIGURE_HEIGHT_CM,
    OPT_FIGURE_WIDTH_CM,
    figure_metrics_from_options,
)
from app.data.repo._common import _dumps_json, _loads_json, descriptor_write_wrapper, ensure_connection_wrapper

#: A subplot's physical size, as a fraction of its source's.
SUBPLOT_SIZE_FRACTION = 0.6
#: How the figures are ordered: by position where there is one, else by id.
FIGURE_ORDER = "COALESCE(position, id), id"
#: Axis options that tie an axis to the others of its figure, or to a zoom: not copied with it. "zoom_links" (on
#: the source axis) lists the subplots drawn from it; "zoom_source" (on a subplot's axis) names the axis it zooms.
LAYOUT_KEYS = ("sharex", "sharey", "twin_of", "row_span", "col_span", "zoom_links", "zoom_source")
OPT_ZOOM_LINKS = "zoom_links"
OPT_ZOOM_SOURCE = "zoom_source"


class FiguresMixin:
    """Part of SqliteRepo: the order of the figures and copying one."""

    @ensure_connection_wrapper
    def figure_ids_in_order(self) -> list[int]:
        """The ids of the figures as the chart tabs list them."""
        assert self._con is not None
        return [int(row[0]) for row in self._con.execute(
            f"SELECT id FROM __figure_descriptors__ ORDER BY {FIGURE_ORDER}").fetchall()]

    def _position_after(self, figure_id: int) -> float:
        """A position that lists a figure right after *figure_id*."""
        assert self._con is not None
        keys = [(int(row[0]), float(row[1])) for row in self._con.execute(
            f"SELECT id, COALESCE(position, id) FROM __figure_descriptors__ ORDER BY {FIGURE_ORDER}").fetchall()]
        for index, (found, key) in enumerate(keys):
            if found == figure_id:
                return key + 1.0 if index + 1 == len(keys) else (key + keys[index + 1][1]) / 2.0
        return (keys[-1][1] + 1.0) if keys else 1.0

    def _copy_name(self, name: str) -> str:
        """"<name> (copy)", or "(copy 2)"... when that is taken."""
        return self._unique_name(f"{name} (copy)", numbered=f"{name} (copy {{n}})")

    def _unique_name(self, name: str, *, numbered: str = "") -> str:
        assert self._con is not None
        taken = {str(row[0]) for row in self._con.execute("SELECT name FROM __figure_descriptors__").fetchall()}
        candidate, number = name, 2
        while candidate in taken:
            candidate, number = (numbered or f"{name} {{n}}").format(n=number), number + 1
        return candidate

    @ensure_connection_wrapper
    @descriptor_write_wrapper
    def clone_figure(self, figure_id: int) -> int | None:
        """Copy figure *figure_id* with all its axes and series; returns the new figure's id, None if there is none.

        The copy is listed right after the source and is one Undo step.
        """
        assert self._con is not None
        if self._con.execute("SELECT 1 FROM __figure_descriptors__ WHERE id = ?", (int(figure_id),)).fetchone() is None:
            return None
        self.snapshot_for_undo(list(self.DESCRIPTOR_TABLES), label="Clone figure")
        with self.transaction(immediate=True):
            return self._copy_figure(int(figure_id))[0]

    def _copy_figure(self, figure_id: int) -> tuple[int, dict[int, int]]:
        """The work of clone_figure, inside the caller's transaction: (new figure id, {source axis id: copy's})."""
        assert self._con is not None
        from datetime import UTC, datetime

        source = self._con.execute("SELECT * FROM __figure_descriptors__ WHERE id = ?", (figure_id,)).fetchone()
        now = datetime.now(UTC).isoformat(timespec="seconds")
        cursor = self._con.execute(
            "INSERT INTO __figure_descriptors__ "
            "(name, nrows, ncols, options_json, note, created, last_modified, position) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (self._copy_name(str(source["name"])), int(source["nrows"]), int(source["ncols"]),
             source["options_json"], source["note"], now, now, self._position_after(figure_id)),
        )
        new_figure = int(cursor.lastrowid or 0)
        axis_ids: dict[int, int] = {}
        series_ids: dict[int, int] = {}
        for axis in self._con.execute(
                "SELECT * FROM __axis_descriptors__ WHERE figure_id = ? ORDER BY axis_index", (figure_id,)).fetchall():
            axis_ids[int(axis["id"])] = self._copy_axis_rows(
                axis, new_figure, int(axis["axis_index"]), series_ids, keep_layout=True)
        self._renumber_orders(new_figure, axis_ids, series_ids)
        return new_figure, axis_ids

    def _copy_axis_rows(self, axis: Any, figure_id: int, axis_index: int, series_ids: dict[int, int],
                        *, keep_layout: bool) -> int:
        """Insert a copy of the axis row *axis* and its series into *figure_id*; the new axis' id.

        The copy never carries a zoom link (the subplots of the source are not its own). With *keep_layout* False
        it also loses what ties an axis to its neighbours: sharing, twin, spans.
        """
        assert self._con is not None
        options = _loads_json(axis["options_json"])
        for key in (OPT_ZOOM_LINKS, OPT_ZOOM_SOURCE, *([] if keep_layout else LAYOUT_KEYS)):
            options.pop(key, None)
        new_axis = int(self._con.execute(
            "INSERT INTO __axis_descriptors__ "
            "(figure_id, axis_index, chart_type, title, x_label, y_label, z_label, options_json) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (figure_id, axis_index, axis["chart_type"], axis["title"], axis["x_label"], axis["y_label"],
             axis["z_label"], _dumps_json(options) if options else None)).lastrowid or 0)
        for series in self._con.execute(
                "SELECT * FROM __series_descriptors__ WHERE axis_id = ? ORDER BY series_index",
                (int(axis["id"]),)).fetchall():
            series_ids[int(series["id"])] = int(self._con.execute(
                "INSERT INTO __series_descriptors__ (axis_id, series_index, name, sql_query, roles, style_json) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (new_axis, series["series_index"], series["name"], series["sql_query"], series["roles"],
                 series["style_json"])).lastrowid or 0)
        return new_axis

    @ensure_connection_wrapper
    @descriptor_write_wrapper
    def clone_axis(self, axis_id: int, *, to_figure: int | None = None) -> tuple[int, int] | None:
        """Copy an axis with all its series into figure *to_figure* - one more axis there - or, with None, into a
        new figure listed right after the axis' own. Returns (figure id, new axis id); None for an unknown axis.

        The copy keeps the chart type, labels, limits, style and annotations; not what tied the axis to its
        neighbours (sharing, twin, spans). One Undo step.
        """
        assert self._con is not None
        axis = self._con.execute("SELECT * FROM __axis_descriptors__ WHERE id = ?", (int(axis_id),)).fetchone()
        if axis is None:
            return None
        self.snapshot_for_undo(list(self.DESCRIPTOR_TABLES), label="Clone axis")
        with self.transaction(immediate=True):
            return self._copy_axis(axis, to_figure)

    def _copy_axis(self, axis: Any, to_figure: int | None) -> tuple[int, int]:
        """clone_axis inside the caller's transaction."""
        assert self._con is not None
        series_ids: dict[int, int] = {}
        if to_figure is None:
            from datetime import UTC, datetime

            source = self._con.execute(
                "SELECT * FROM __figure_descriptors__ WHERE id = ?", (int(axis["figure_id"]),)).fetchone()
            now = datetime.now(UTC).isoformat(timespec="seconds")
            options = _loads_json(source["options_json"])
            options.pop("axes_order", None)
            label = str(axis["title"] or axis["chart_type"] or "").strip()
            name = self._unique_name(f"{source['name']} - {label}" if label else f"{source['name']} (axis)")
            to_figure = int(self._con.execute(
                "INSERT INTO __figure_descriptors__ "
                "(name, nrows, ncols, options_json, created, last_modified, position) VALUES (?, 1, 1, ?, ?, ?, ?)",
                (name, _dumps_json(options) if options else None, now, now,
                 self._position_after(int(axis["figure_id"])))).lastrowid or 0)
            index = 0
        else:
            index = self.next_axis_index(int(to_figure))
            self.ensure_figure_grid_capacity(figure_id=int(to_figure), needed_axes=index + 1)
        new_axis = self._copy_axis_rows(axis, int(to_figure), index, series_ids, keep_layout=False)
        row = self._con.execute(
            "SELECT options_json FROM __figure_descriptors__ WHERE id = ?", (int(to_figure),)).fetchone()
        options = _loads_json(row["options_json"])
        if isinstance(options.get("axes_order"), list):
            options["axes_order"] = [*options["axes_order"], new_axis]
            self._con.execute("UPDATE __figure_descriptors__ SET options_json = ? WHERE id = ?",
                              (_dumps_json(options), int(to_figure)))
        self._renumber_orders(int(to_figure), {int(axis["id"]): new_axis}, series_ids, figure_order=False)
        return int(to_figure), new_axis

    @ensure_connection_wrapper
    @descriptor_write_wrapper
    def paste_series(self, axis_id: int, *, name: str, sql_query: str, roles: dict[str, Any],
                     style: dict[str, Any]) -> int:
        """Add a copied series to axis *axis_id*, after its own; returns its id. One Undo step.

        A chart tells its series by name: one the axis has already becomes "<name> (copy)".
        """
        self.snapshot_for_undo(list(self.DESCRIPTOR_TABLES), label="Paste series")
        taken = {str(row["name"]) for row in self.get_series(int(axis_id))}
        free, number = name, 1
        while free in taken:
            free, number = f"{name} (copy)" if number == 1 else f"{name} (copy {number})", number + 1
        return self.create_series_descriptor(
            axis_id=int(axis_id), series_index=self.next_series_index(int(axis_id)), name=free, sql_query=sql_query,
            roles=roles, style=style)

    def _renumber_orders(self, figure_id: int, axis_ids: dict[int, int], series_ids: dict[int, int],
                         *, figure_order: bool = True) -> None:
        """The copy's own ids in the options that list axes and series by id (axes_order, series_order)."""
        assert self._con is not None

        def renamed(options: dict[str, Any], key: str, mapping: dict[int, int]) -> bool:
            listed = options.get(key)
            if not isinstance(listed, list):
                return False
            options[key] = [mapping.get(int(item), int(item)) if str(item).isdigit() else item for item in listed]
            return True

        row = self._con.execute(
            "SELECT options_json FROM __figure_descriptors__ WHERE id = ?", (figure_id,)).fetchone()
        options = _loads_json(row["options_json"])
        if figure_order and renamed(options, "axes_order", axis_ids):
            self._con.execute("UPDATE __figure_descriptors__ SET options_json = ? WHERE id = ?",
                              (_dumps_json(options), figure_id))
        for new_axis in axis_ids.values():
            row = self._con.execute(
                "SELECT options_json FROM __axis_descriptors__ WHERE id = ?", (new_axis,)).fetchone()
            options = _loads_json(row["options_json"])
            if renamed(options, "series_order", series_ids):
                self._con.execute("UPDATE __axis_descriptors__ SET options_json = ? WHERE id = ?",
                                  (_dumps_json(options), new_axis))

    # ------------------------------------------------------------------
    # The view of an axis, and subplots (an axis' zoom drawn as a figure of its own)
    # ------------------------------------------------------------------
    @ensure_connection_wrapper
    def axis_view(self, axis_id: int) -> tuple[tuple[float, float], tuple[float, float]] | None:
        """((x_min, x_max), (y_min, y_max)) an axis is set to show, or None when either is left automatic."""
        from app.plugin_api.charts import axis_options

        assert self._con is not None
        row = self._con.execute("SELECT options_json FROM __axis_descriptors__ WHERE id = ?", (int(axis_id),)).fetchone()
        if row is None:
            return None
        options = _loads_json(row["options_json"])
        found: list[tuple[float, float]] = []
        for axis in ("x", "y"):
            low, high = (axis_options.manual_limit(options, axis, edge) for edge in ("min", "max"))
            if axis_options.is_automatic(options, axis) or low is None or high is None or low == high:
                return None
            found.append((min(low, high), max(low, high)))
        return found[0], found[1]

    @ensure_connection_wrapper
    @descriptor_write_wrapper
    def set_axis_view(self, axis_id: int, x: tuple[float, float], y: tuple[float, float]) -> None:
        """Set an axis to show *x* and *y* (manual limits on both); no Undo entry of its own - callers record one."""
        self._write_axis_view(axis_id, x, y)
        self._commit()

    def _write_axis_view(self, axis_id: int, x: tuple[float, float], y: tuple[float, float]) -> None:
        from app.plugin_api.charts import axis_options

        assert self._con is not None
        options = _loads_json(self._con.execute(
            "SELECT options_json FROM __axis_descriptors__ WHERE id = ?", (int(axis_id),)).fetchone()["options_json"])
        options["limits_mode"] = axis_options.LIMITS_MANUAL
        for axis, (low, high) in (("x", x), ("y", y)):
            options[axis_options.limit_key(axis, "min")] = float(min(low, high))
            options[axis_options.limit_key(axis, "max")] = float(max(low, high))
        self._con.execute("UPDATE __axis_descriptors__ SET options_json = ? WHERE id = ?",
                          (_dumps_json(options), int(axis_id)))

    @ensure_connection_wrapper
    @descriptor_write_wrapper
    def create_subplot(self, axis_id: int, x: tuple[float, float], y: tuple[float, float], *,
                       in_new_figure: bool = False) -> tuple[int, int] | None:
        """A zoom of axis *axis_id* showing *x* and *y*: a copy of that axis, one more axis in the same figure (the
        owner's choice, 2026-12-22) or, with *in_new_figure*, the whole figure copied at SUBPLOT_SIZE_FRACTION of its
        size with that axis zoomed. The source axis gets a rectangle for it. Returns (figure id, the zoomed axis id);
        None for an unknown axis. One Undo step.

        The copy is a figure like any other: zoom it, change its limits, delete it; the rectangle follows (it is
        drawn from the copy's limits - see zoom_rectangles) and moving the rectangle sets those limits.
        """
        assert self._con is not None
        axis = self._con.execute("SELECT * FROM __axis_descriptors__ WHERE id = ?", (int(axis_id),)).fetchone()
        if axis is None:
            return None
        self.snapshot_for_undo(list(self.DESCRIPTOR_TABLES), label="Create subplot")
        with self.transaction(immediate=True):
            if in_new_figure:
                new_figure, axis_ids = self._copy_figure(int(axis["figure_id"]))
                new_axis = axis_ids[int(axis_id)]
                self._shrink_figure(new_figure)
            else:
                new_figure, new_axis = self._copy_axis(axis, int(axis["figure_id"]))
            self._write_axis_view(new_axis, x, y)
            self._add_zoom_link(int(axis_id), new_figure, new_axis)
        return new_figure, new_axis

    def _shrink_figure(self, figure_id: int) -> None:
        """Give figure *figure_id* SUBPLOT_SIZE_FRACTION of its physical size (a figure with no size of its own
        counts as Matplotlib's default), the dpi kept, so a subplot exports smaller than its source."""
        assert self._con is not None
        row = self._con.execute("SELECT options_json FROM __figure_descriptors__ WHERE id = ?", (figure_id,)).fetchone()
        options = _loads_json(row["options_json"])
        metrics = figure_metrics_from_options(options)
        if metrics is None:
            metrics = (DEFAULT_FIGURE_SIZE_IN[0] * CM_PER_INCH, DEFAULT_FIGURE_SIZE_IN[1] * CM_PER_INCH, DEFAULT_FIGURE_DPI)
        width, height, dpi = metrics
        options[OPT_FIGURE_WIDTH_CM] = round(width * SUBPLOT_SIZE_FRACTION, 2)
        options[OPT_FIGURE_HEIGHT_CM] = round(height * SUBPLOT_SIZE_FRACTION, 2)
        options[OPT_FIGURE_DPI] = dpi
        self._con.execute("UPDATE __figure_descriptors__ SET options_json = ? WHERE id = ?",
                          (_dumps_json(options), figure_id))

    def _add_zoom_link(self, source_axis: int, figure_id: int, axis_id: int) -> None:
        """Source axis lists the subplot; the subplot's axis names its source."""
        assert self._con is not None
        for target, key, value in (
            (source_axis, OPT_ZOOM_LINKS, None),
            (axis_id, OPT_ZOOM_SOURCE, {"axis": source_axis}),
        ):
            options = _loads_json(self._con.execute(
                "SELECT options_json FROM __axis_descriptors__ WHERE id = ?", (target,)).fetchone()["options_json"])
            if value is None:
                options[key] = [*options.get(key, []), {"figure": figure_id, "axis": axis_id}]
            else:
                options[key] = value
            self._con.execute("UPDATE __axis_descriptors__ SET options_json = ? WHERE id = ?",
                              (_dumps_json(options), target))

    @ensure_connection_wrapper
    def zoom_rectangles(self, axis_id: int) -> list[dict[str, Any]]:
        """The rectangles to draw on axis *axis_id*: one per subplot still there with its limits set, as
        {"figure", "axis", "x": (min, max), "y": (min, max), "name", "kwargs"}; "name" is the user's own, or "".
        A subplot that is gone or on automatic limits has none."""
        assert self._con is not None
        row = self._con.execute("SELECT options_json FROM __axis_descriptors__ WHERE id = ?", (int(axis_id),)).fetchone()
        links = _loads_json(row["options_json"]).get(OPT_ZOOM_LINKS) if row else None
        found: list[dict[str, Any]] = []
        for link in links if isinstance(links, list) else []:
            try:
                target = int(link["axis"])
                view = self.axis_view(target)
                exists = self._con.execute("SELECT 1 FROM __axis_descriptors__ WHERE id = ?", (target,)).fetchone()
            except (KeyError, TypeError, ValueError):
                continue
            if view is not None and exists is not None:
                found.append({"figure": int(link["figure"]), "axis": target, "x": view[0], "y": view[1],
                              "name": str(link.get("name") or ""),
                              "kwargs": dict(link.get("kwargs") or {})})
        return found
