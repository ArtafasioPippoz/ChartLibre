"""Time-series renderer for numeric or timestamp x axes.

The x column is inspected rather than assumed: a real timestamp column gets a
date locator and formatter, a numeric column stays numeric.  Optional gap
insertion breaks the line where consecutive samples are further apart than a
configurable threshold, so a data outage reads as a gap instead of a straight
line through it.
"""
from __future__ import annotations

from typing import Any, ClassVar, cast

import numpy as np
import pandas as pd
from matplotlib import rcParams
from matplotlib.colors import to_rgba
from matplotlib.dates import AutoDateLocator, ConciseDateFormatter
from matplotlib.markers import MarkerStyle

from app.data.series_frame import SeriesFrame
from app.utils.logger import applogger
from app.plugin_api.charts import marker_rotation, point_labels
from app.plugin_api.charts.dashes import line_ends
from app.plugin_api.charts.markers import edge_of
from app.plugin_api.charts.base import (
    ERROR_BAR_KWARGS,
    ERROR_LIMITS,
    BaseAxisRenderer,
    SeriesArtistTags,
    SeriesData,
    in_legend,
)
from app.utils.coercion import coerce_axis, column_of, to_numbers


#: The gap threshold read from the data: five of its typical (median) steps, and at least 2 h.
AUTO_GAP = "auto"


class TimeSeriesAxisRenderer(BaseAxisRenderer):
    """Render time series data with optional raw and rolling-average lines.

    Rules in this version:
    - If marker is set, markers are shown.
    - If line style is set, the line is shown.
    - If marker is empty and line style is enabled, only the line is drawn.
    - If both marker and line style are disabled, nothing is drawn.

    Per-series style fields supported:
        - label
        - visible
        - show_in_legend
        - sort_x
        - color
        - marker
        - linestyle
        - alpha
        - zorder
        - linewidth
        - rolling_linestyle
    """

    SeriesStyles: ClassVar[tuple[str, ...]] = ("line", "marker")
    RequiredRoles = ["x", "y"]
    OptionalRoles = [
        "color",
        # A column naming the line each row belongs to: one series, many lines.
        "group",
        # A column naming, for each point, a picture of the project to draw it as (Project > Pictures).
        "picture",
        # A column turning each point's marker: a heading, a wind direction (charts.marker_rotation).
        "rotation",
        # A column with the text written at each point (charts.point_labels).
        "label",
        # Error bands: one column for a symmetric half-width, or a low/high
        # pair for an asymmetric interval.
        "xerr",
        *ERROR_LIMITS,
        "xerr_low",
        "xerr_high",
        "yerr",
        "yerr_low",
        "yerr_high",
    ]

    Description = "Time series"
    Name = "Time Series"
    WhenToUse: str = "Use it to follow a value over time and see trends and seasonality."
    Category: str = "Pairwise data"
    Keywords: str = "serie temporale time series tempo trend andamento date"
    Goals: ClassVar[list[str]] = ["signal", "process"]

    Kwargs: ClassVar[dict[str, Any]] = {
        "alpha": {
            "default": 0.8,
            "type": float,
            "min": 0.0,
            "max": 1.0,
            "description": "Line opacity from 0.0 (transparent) to 1.0 (opaque).",
        },
        "norm": {
            "default": None,
            "type": ["linear", "log", "symlog", "logit"],
            "description": (
                "Normalization for numeric color data before colormap mapping."
            ),
        },
        "vmin": {
            "default": None,
            "type": float,
            "min": -1_000_000_000.0,
            "max": 1_000_000_000.0,
            "description": (
                "Lower bound for colormap normalization when numeric color data is used."
            ),
        },
        "vmax": {
            "default": None,
            "type": float,
            "min": -1_000_000_000.0,
            "max": 1_000_000_000.0,
            "description": (
                "Upper bound for colormap normalization when numeric color data is used."
            ),
        },
        "plotnonfinite": {
            "default": False,
            "type": bool,
            "description": (
                "Draw points whose color values are NaN, inf, or -inf "
                "using the colormap bad color."
            ),
        },
        "label": {
            "default": None,
            "type": str,
            "description": "Legend label override. If empty, the series name is used.",
        },
        "visible": {
            "default": True,
            "type": bool,
            "description": "Whether the plotted line is visible.",
        },
        "zorder": {
            "default": None,
            "type": float,
            "min": -1000.0,
            "max": 1000.0,
            "description": "Drawing order; higher values are drawn on top.",
        },
        "picker": {
            "default": None,
            "type": float,
            "min": 0.0,
            "max": 1000.0,
            "description": "Pick tolerance in points. Leave empty to disable picking.",
        },
        "rasterized": {
            "default": False,
            "type": bool,
            "description": "Rasterize the line during vector export.",
        },
        "rolling_window": {
            "default": 15,
            "type": int,
            "min": 1,
            "max": 1000,
            "description": (
                "Window size for rolling average. Higher values produce smoother lines."
            ),
        },
        "gap_threshold": {
            "default": AUTO_GAP,
            "type": str,
            "description": (
                "The line is cut where two dates are further apart than this. "
                'Examples: "30min", "2h", "1D". "auto": five typical steps, and at least 2 h.'
            ),
        },
        "show_raw": {
            "default": True,
            "type": bool,
            "description": "Whether to show the raw data line.",
        },
        "show_rolling": {
            "default": True,
            "type": bool,
            "description": "Whether to show the rolling average line.",
        },
        "linewidth": {
            "default": 1.6,
            "type": float,
            "min": 0.1,
            "max": 10.0,
            "description": "Line width for the raw data line.",
        },
        "rolling_linestyle": {
            "default": "--",
            "type": str,
            "kind": "linestyle",
            "description": 'Line style for the rolling average line, e.g. "--".',
        },
        **ERROR_BAR_KWARGS,
    }

    #: Read here, never forwarded: how the label column is written.
    Options: ClassVar[dict[str, Any]] = point_labels.LABEL_OPTIONS

    def render_axis(self, ax, series: list[SeriesData], options: dict) -> None:
        """Render one or more time series on the given axis."""
        from app.plugin_api.charts import picture_markers

        series = self.split_by_group(series)
        base_kwargs = self.get_kwargs(options)

        raw_plot_kwargs = {
            key: value
            for key, value in base_kwargs.items()
            if key
            not in {
                "show_raw",
                "show_rolling",
                "rolling_window",
                "gap_threshold",
                "rolling_linestyle",
                "norm",
                "vmin",
                "vmax",
                "plotnonfinite",
                # ax.plot does not take errorbar keywords; they go to the
                # separate ax.errorbar call below.
                *ERROR_BAR_KWARGS,
            }
        }

        show_raw = bool(base_kwargs.get("show_raw", True))
        show_rolling = bool(base_kwargs.get("show_rolling", True))
        rolling_window = int(base_kwargs.get("rolling_window", 15))
        gap_threshold = str(base_kwargs.get("gap_threshold", AUTO_GAP))
        # A name, or the tuple of a pattern of its own (kwarg_spec.resolve).
        default_rolling_linestyle = base_kwargs.get("rolling_linestyle", "--")

        legend_handles_found = False
        any_temporal_axis = False

        tags = SeriesArtistTags(ax)
        for series_index, sd in enumerate(series):
            tags.next(sd.name)
            style = dict(sd.style or {})
            if not bool(style.get("visible", True)) or not self.ensure_required_roles(sd.df):
                continue

            x_axis, x_is_temporal = self._coerce_x_axis(sd.df["x"])
            y_num = to_numbers(column_of(sd.df, "y"))

            mask = x_axis.notna() & y_num.notna()
            x_axis = x_axis[mask]
            y_num = y_num[mask]

            if x_axis.empty or y_num.empty:
                applogger.warning(
                    "Series '%s' skipped: no valid datetime/numeric data available.",
                    sd.name,
                )
                continue

            any_temporal_axis = any_temporal_axis or x_is_temporal
            frame = pd.DataFrame({"x": x_axis, "y": y_num})
            color_values_for_points = None
            color_is_discrete = False
            # Colour specs on some rows (Outlier "Colour"): the line keeps the
            # series' colour and those points get a marker of their own.
            marked_points: tuple[Any, Any, list[Any]] | None = None
            literal = "color" in sd.df.columns and self.literal_point_colours(sd.df["color"])
            if literal:
                specs = sd.df.loc[mask, "color"].reindex(frame.index)
                marked = specs.notna() & (specs.astype(str).str.strip() != "")
                marked_points = (
                    x_axis[marked].to_numpy(),
                    y_num[marked].to_numpy(dtype=float),
                    [to_rgba(cast(Any, str(spec).strip())) for spec in specs[marked]],
                )
            elif "color" in sd.df.columns:
                color_values_for_points = sd.df.loc[mask, "color"]
                color_values_for_points = color_values_for_points.reindex(frame.index)
                frame["color"] = color_values_for_points
                color_is_discrete = self.is_discrete_integer_color(color_values_for_points)

            # Error bars use the pre-gap, pre-sort arrays so they stay aligned
            # with their own points; _insert_gaps adds NaN rows that have no
            # error value of their own.
            if self.has_error_roles(sd.df):
                self._draw_error_bars(
                    ax=ax,
                    sd=sd,
                    mask=mask,
                    x_values=x_axis.to_numpy(),
                    y_values=y_num.to_numpy(dtype=float),
                    style=style,
                    base_kwargs=base_kwargs,
                    series_index=series_index,
                )

            # The markers' angles travel with their points, through the sorting and the gaps.
            turn_values = marker_rotation.turns(
                sd.df["rotation"][mask] if "rotation" in sd.df.columns else None, style, int(mask.sum()))
            if turn_values is not None:
                frame["turn"] = turn_values

            # Optional sort by X ascending.
            if bool(style.get("sort_x", False)):
                frame = frame.sort_values("x", kind="stable")
            # The pictures named per point, in the frame's order (before the gaps add rows of their own).
            point_pictures = (sd.df["picture"][mask].reindex(frame.index).astype(str).to_numpy()
                              if "picture" in sd.df.columns else None)
            label_values = None
            if "label" in sd.df.columns:
                label_values = point_labels.texts(sd.df, mask)[mask.index[mask].get_indexer(frame.index)]
            picture_xy = (frame["x"].to_numpy(), frame["y"].to_numpy(dtype=float))

            frame = self._insert_gaps(frame, gap_threshold, temporal=x_is_temporal)

            show_in_legend = bool(style.get("show_in_legend", True))
            series_label = self._series_label(sd, style, base_kwargs)

            marker_style, has_marker = self.series_marker(style, options, layer_index=series_index)
            line_style, has_line = self.series_linestyle(style, options, series_index)

            # Nothing to draw for this series.
            if not has_marker and not has_line and not show_rolling:
                '''applogger.warning(
                    "Series '%s': neither marker nor line style is enabled.",
                    sd.name,
                )'''
                marker_style="."
                line_style=""
                has_marker=True

            flat_color = self._series_line_color(sd.df, style, series_index)

            common_line_kwargs = self._common_line_kwargs(raw_plot_kwargs, style, has_line, line_style,
                                                          has_marker, marker_style, flat_color)

            # Raw line/marker rendering:
            # - markers only if marker exists and no line
            # - line only if line exists and no marker
            # - both if both exist
            if show_raw and (has_line or has_marker):
                legend_handles_found |= self._draw_raw(ax, tags, frame, common_line_kwargs, has_line, has_marker,
                                                       marker_style, flat_color, color_is_discrete,
                                                       series_label if show_in_legend else "")

            if point_pictures is not None:  # naming a picture is asking for it, line or not
                every = _marker_every(style.get("markevery"))
                picture_markers.draw_named(
                    ax, picture_xy[0], picture_xy[1], point_pictures, size_points=style.get("markersize"),
                    colour=flat_color, zorder=float(style.get("zorder") or 2.5), every=every,
                    label=series_label if show_in_legend and not has_line and not show_raw else "")

            if marked_points is not None and len(marked_points[0]):
                tags.follow(())  # each in its own colour
                self._draw_marked_points(ax, marked_points)

            if show_rolling:
                tags.follow(("color", "marker", "markersize"))  # its own line style
                legend_handles_found |= self._draw_rolling(
                    ax, frame, common_line_kwargs, style, default_rolling_linestyle, rolling_window, has_marker,
                    series_label if show_in_legend else "", raw_drawn=show_raw and (has_line or has_marker))

            if label_values is not None:
                tags.follow(())  # only a render redraws them
                merged = self.merge_style(options, style)
                point_labels.draw(ax, picture_xy, label_values,
                                  lambda key, merged=merged: self.opt(key, merged), name=sd.name)

        tags.done()
        # Only install date machinery when the axis really is temporal: on a
        # numeric axis AutoDateLocator reads the values as days since the epoch,
        # so a plain 0..4000 x range was labelled "1970 ... 1980".
        if any_temporal_axis:
            locator = AutoDateLocator()
            ax.xaxis.set_major_locator(locator)
            ax.xaxis.set_major_formatter(ConciseDateFormatter(locator))

        if legend_handles_found:
            ax.legend()
        # Draw descriptor annotations after renderer-owned artists.
        self.apply_annotations(ax, options or {})

    def _series_label(self, sd: SeriesData, style: dict, base_kwargs: dict) -> str:
        """The series' legend label: its own, else the axis' label option, else its name."""
        series_label = str(style.get("label", "") or "").strip()
        if series_label:
            return series_label
        axis_label = base_kwargs.get("label")
        if isinstance(axis_label, str) and axis_label.strip():
            return axis_label.strip()
        return sd.name.strip()

    def _common_line_kwargs(self, plot_kwargs: dict, style: dict, has_line: bool, line_style: Any, has_marker: bool,
                            marker_style: Any, flat_color: str) -> dict[str, Any]:
        """The keywords the raw and the rolling line share: the axis' plot options and the series' own style."""
        common_line_kwargs: dict[str, Any] = dict(plot_kwargs)

        if has_line:
            common_line_kwargs["linestyle"] = line_style

        if has_marker:
            common_line_kwargs["marker"] = marker_style
            marker_colour = str(style.get("markercolor") or "").strip()
            if marker_colour:  # the markers' own colour; otherwise the line's
                common_line_kwargs["markerfacecolor"] = common_line_kwargs["markeredgecolor"] = marker_colour
            try:  # the series' own marker size (points); otherwise the axis option or the style
                size = float(style.get("markersize") or 0)
            except (TypeError, ValueError):
                size = 0.0
            if size > 0:
                common_line_kwargs["markersize"] = size
            every = _marker_every(style.get("markevery"))
            if every > 1:
                common_line_kwargs["markevery"] = every  # a marker on every n-th point, the line on all of them
            common_line_kwargs.update(edge_of(style))  # an edge of its own wins over the markers' colour
        else:
            common_line_kwargs["marker"] = "None"

        if flat_color:
            common_line_kwargs["color"] = flat_color

        if "alpha" in style and style["alpha"] not in (None, ""):
            common_line_kwargs["alpha"] = style["alpha"]

        if "zorder" in style and style["zorder"] not in (None, ""):
            common_line_kwargs["zorder"] = style["zorder"]

        if "visible" in style:
            common_line_kwargs["visible"] = bool(style["visible"])

        linewidth_value = style.get("linewidth", style.get("line_width"))
        if linewidth_value not in (None, ""):
            common_line_kwargs["linewidth"] = linewidth_value
        common_line_kwargs.update(line_ends(style))
        if style.get("drawstyle"):
            common_line_kwargs["drawstyle"] = style["drawstyle"]
        return common_line_kwargs

    def _draw_raw(self, ax, tags: SeriesArtistTags, frame: pd.DataFrame, common_line_kwargs: dict, has_line: bool,
                  has_marker: bool, marker_style: Any, flat_color: str, color_is_discrete: bool, label: str) -> bool:
        """The series' own points and line; *label* empty keeps it out of the legend. True when it is in the legend."""
        raw_kwargs = dict(common_line_kwargs)
        raw_kwargs["label"] = label or "_nolegend_"
        legend_handles_found = False

        from app.plugin_api.charts import picture_markers

        if has_marker and picture_markers.is_picture(marker_style):
            # The line as it is, without markers; the pictures at every (n-th) point on top of it.
            every = int(raw_kwargs.pop("markevery", 1) or 1)
            size = raw_kwargs.pop("markersize", None)
            picture_colour = raw_kwargs.pop("markerfacecolor", None) or flat_color
            raw_kwargs.pop("markeredgecolor", None)
            raw_kwargs.pop("markeredgewidth", None)
            raw_kwargs["marker"] = "None"
            drawn = picture_markers.draw(ax, frame["x"].to_numpy()[::every], frame["y"].to_numpy(dtype=float)[::every],
                                         marker_style, size_points=size, colour=picture_colour,
                                         label="" if has_line else label)
            if not drawn:
                raw_kwargs["marker"] = "o"
            elif not has_line:
                return bool(label)
            has_marker = not drawn

        if "color" in frame.columns:
            tags.follow(())  # coloured by the column
            # Cluster/color role: ax.plot can only use one color for the
            # whole artist, so draw same-color contiguous line segments
            # and color markers with scatter. This mirrors scatter-axis
            # behavior for discrete ClusterId values.
            if has_line:
                line_kwargs = dict(raw_kwargs)
                line_kwargs["marker"] = "None"
                line_kwargs.pop("color", None)
                legend_handles_found = (
                    self._draw_color_segments(
                        ax=ax,
                        frame=frame,
                        line_kwargs=line_kwargs,
                        fallback_color=flat_color,
                        show_legend=bool(label),
                        label=label,
                    )
                    or legend_handles_found
                )

            if has_marker:
                marker_kwargs = dict(raw_kwargs)
                marker_kwargs.pop("linestyle", None)
                marker_kwargs.pop("color", None)
                marker_kwargs.pop("label", None)
                marker_kwargs.pop("marker", None)
                marker_kwargs["marker"] = marker_style
                marker_kwargs["label"] = "_nolegend_" if has_line else raw_kwargs.get("label", "_nolegend_")
                every = int(marker_kwargs.pop("markevery", 1) or 1)
                self._draw_colored_markers(
                    ax=ax,
                    frame=frame.iloc[::every],
                    marker_kwargs=marker_kwargs,
                    fallback_color=flat_color,
                    color_is_discrete=color_is_discrete,
                )
                if not has_line and label:
                    legend_handles_found = True
        else:
            # If only marker is enabled, use no connecting line.
            if has_marker and not has_line:
                raw_kwargs["linestyle"] = "None"

            raw_lines = ax.plot(
                frame["x"].to_numpy(),
                frame["y"].to_numpy(dtype=float),
                **raw_kwargs,
            )
            legend_handles_found = legend_handles_found or (bool(raw_lines) and in_legend(raw_lines[0]))
            if has_marker and "turn" in frame.columns and raw_lines:
                self._draw_turned_markers(ax, frame, raw_lines[0], marker_style,
                                          int(raw_kwargs.get("markevery", 1) or 1))
        return legend_handles_found

    @staticmethod
    def _draw_turned_markers(ax, frame: pd.DataFrame, line: Any, marker_style: Any, every: int) -> None:
        """The line's markers turned point by point: drawn as a scatter in the line's own looks, while the line keeps
        its marker for the legend and shows none."""
        points = frame.iloc[::every]
        points = points[points["y"].notna() & points["x"].notna()]
        marker = line.get_marker() if marker_style is None else marker_style
        looks: dict[str, Any] = {"s": line.get_markersize() ** 2, "marker": marker, "zorder": line.get_zorder(),
                                 "alpha": line.get_alpha(), "linewidths": line.get_markeredgewidth(),
                                 "visible": line.get_visible(), "label": "_nolegend_"}
        if MarkerStyle(marker).is_filled():
            looks.update(facecolors=line.get_markerfacecolor(), edgecolors=line.get_markeredgecolor())
        else:  # all edge: the edge's colour is the marker's
            looks["color"] = line.get_markeredgecolor()
        collection = ax.scatter(points["x"].to_numpy(), points["y"].to_numpy(dtype=float), **looks)
        marker_rotation.turn_points(collection, points["turn"].to_numpy(dtype=float), marker)
        line.set_markevery([])

    def _draw_marked_points(self, ax, marked_points: tuple[Any, Any, list[Any]]) -> None:
        """The points with a colour spec of their own (Outlier "Colour"), each a larger marker in that colour."""
        ax.scatter(
            marked_points[0],
            marked_points[1],
            c=marked_points[2],
            s=(rcParams["lines.markersize"] * 1.6) ** 2,
            zorder=3,
            label="_nolegend_",
        )

    def _draw_rolling(self, ax, frame: pd.DataFrame, common_line_kwargs: dict, style: dict,
                      default_rolling_linestyle: Any, rolling_window: int, has_marker: bool, label: str,
                      *, raw_drawn: bool) -> bool:
        """The rolling mean of the series; True when it is in the legend."""
        rolling_kwargs = dict(common_line_kwargs)
        chosen = str(style.get("rolling_linestyle") or "")
        rolling_linestyle = self._linestyle_value(chosen) if chosen.strip().lower() not in ("", "default") else None
        if rolling_linestyle is None:
            rolling_linestyle = default_rolling_linestyle
        own = str(style.get("linestyle") or "").strip().lower()
        if (own not in ("", "default", "none") and "linestyle" in common_line_kwargs
                and not style.get("rolling_linestyle")):
            # A line style chosen for the series is the rolling mean's too (it is the line the eye follows);
            # left on Default, the rolling mean keeps the axis' rolling style (dashed).
            rolling_linestyle = common_line_kwargs["linestyle"]
        rolling_kwargs["linestyle"] = rolling_linestyle
        if raw_drawn and "turn" in frame.columns:
            rolling_kwargs["markevery"] = []  # a mean has no heading: its marker shows in the legend only

        # Rolling line should not show markers unless explicitly desired - and never a picture (picture_markers).
        if not has_marker or str(rolling_kwargs.get("marker", "")).startswith("image:"):
            rolling_kwargs["marker"] = "None"
            for key in ("markevery", "markerfacecolor", "markeredgecolor", "markeredgewidth"):
                rolling_kwargs.pop(key, None)

        if label:
            rolling_kwargs["label"] = f"{label} (rolling)" if raw_drawn else label
        else:
            rolling_kwargs["label"] = "_nolegend_"

        roll = (
            frame.set_index("x")["y"]
            .rolling(
                rolling_window,
                min_periods=max(2, rolling_window // 3),
            )
            .mean()
        )

        rolling_lines = ax.plot(
            roll.index.to_numpy(),
            roll.to_numpy(dtype=float),
            **rolling_kwargs,
        )
        return bool(rolling_lines) and in_legend(rolling_lines[0])


    def _draw_colored_markers(
        self,
        *,
        ax,
        frame: pd.DataFrame,
        marker_kwargs: dict[str, Any],
        fallback_color: Any,
        color_is_discrete: bool,
    ) -> None:
        """Draw markers colored from the optional ``color`` role."""
        valid = frame["x"].notna() & frame["y"].notna()
        points = frame.loc[valid]
        if points.empty:
            return

        kwargs = dict(marker_kwargs)
        # The line's names for a marker, as scatter takes them: it fails on the line's own.
        size = kwargs.pop("markersize", None)
        if size is not None:
            kwargs["s"] = float(size) ** 2
        kwargs.pop("markerfacecolor", None)  # the column colours the points
        edge_colour = kwargs.pop("markeredgecolor", None)
        edge_width = kwargs.pop("markeredgewidth", None)
        if edge_width is not None:
            kwargs.pop("linewidth", None)
            kwargs["linewidths"] = edge_width
        color_values = points["color"]
        if color_is_discrete:
            colors = self.map_integer_colors_to_palette(color_values, fallback_color)
            kwargs.pop("c", None)
            kwargs.pop("color", None)
            kwargs.pop("facecolor", None)
            kwargs.pop("facecolors", None)
            kwargs.pop("edgecolor", None)
            kwargs.pop("edgecolors", None)
            kwargs.pop("cmap", None)
            kwargs.pop("norm", None)
            kwargs.pop("vmin", None)
            kwargs.pop("vmax", None)
            kwargs["facecolors"] = colors
        else:
            kwargs["c"] = to_numbers(color_values).to_numpy(dtype=float)
        marker = kwargs.get("marker")
        # Only a filled marker has an edge of its own: an x or a tick is drawn in its face colour.
        if MarkerStyle(rcParams["scatter.marker"] if marker is None else marker).is_filled():
            if edge_colour is not None:
                kwargs["edgecolors"] = edge_colour
            elif color_is_discrete:
                kwargs["edgecolors"] = kwargs["facecolors"]

        try:
            collection = ax.scatter(
                points["x"].to_numpy(),
                points["y"].to_numpy(dtype=float),
                **kwargs,
            )
            if "turn" in points.columns:
                marker_rotation.turn_points(collection, points["turn"].to_numpy(dtype=float), marker)
        except Exception:
            applogger.exception("Failed to draw colored time-series markers.")

    def _draw_color_segments(
        self,
        *,
        ax,
        frame: pd.DataFrame,
        line_kwargs: dict[str, Any],
        fallback_color: Any,
        show_legend: bool,
        label: str,
    ) -> bool:
        """Draw contiguous line segments using colors from the ``color`` role.

        Matplotlib ``plot`` supports one color per Line2D. A clustered time
        series needs different colors along the same series, so split the line
        whenever the resolved color changes or a NaN gap is present.
        """
        if frame.empty or "color" not in frame.columns:
            return False

        resolved_colors = self.color_sequence_from_values(
            frame["color"],
            fallback_color=fallback_color,
        )
        remaining_label = label if show_legend and label else "_nolegend_"
        legend_handle_found = False

        start = 0
        n_rows = len(frame)
        while start < n_rows - 1:
            while start < n_rows - 1 and (
                pd.isna(frame.iloc[start]["x"])
                or pd.isna(frame.iloc[start]["y"])
                or pd.isna(frame.iloc[start + 1]["x"])
                or pd.isna(frame.iloc[start + 1]["y"])
            ):
                start += 1
            if start >= n_rows - 1:
                break

            color = resolved_colors[start]
            end = start + 1
            while end < n_rows - 1:
                if (
                    pd.isna(frame.iloc[end]["x"])
                    or pd.isna(frame.iloc[end]["y"])
                    or pd.isna(frame.iloc[end + 1]["x"])
                    or pd.isna(frame.iloc[end + 1]["y"])
                    # array_equal, not !=: a resolved colour is a palette
                    # string on the discrete path and a row of four floats
                    # on the continuous one, and comparing two rows with !=
                    # gives an array rather than an answer.
                    or not np.array_equal(resolved_colors[end], color)
                ):
                    break
                end += 1

            segment = frame.iloc[start : end + 1]
            kwargs = dict(line_kwargs)
            kwargs["color"] = color
            kwargs["label"] = remaining_label
            try:
                lines = ax.plot(
                    segment["x"].to_numpy(),
                    segment["y"].to_numpy(dtype=float),
                    **kwargs,
                )
                if lines and remaining_label and not remaining_label.startswith("_"):
                    artist = lines[0]
                    if artist.get_visible():
                        legend_handle_found = True
                remaining_label = "_nolegend_"
            except Exception:
                applogger.exception("Failed to draw colored time-series segment.")

            start = max(end, start + 1)

        return legend_handle_found

    def _series_line_color(self, df: SeriesFrame, style: dict[str, Any], layer_index: int) -> Any:
        fallback_color = self.series_color(style, layer_index)
        if "color" in df.columns and not self.literal_point_colours(df["color"]):
            return self.first_color_from_values(df["color"], fallback_color=fallback_color)
        return fallback_color

    def _draw_error_bars(
        self,
        *,
        ax,
        sd: SeriesData,
        mask: pd.Series,
        x_values,
        y_values,
        style: dict[str, Any],
        base_kwargs: dict[str, Any],
        series_index: int,
    ) -> None:
        """Draw x/y error bars for one series, with no marker or line."""
        x_error = self.error_values(sd.df, "x", mask)
        y_error = self.error_values(sd.df, "y", mask)
        if x_error is None and y_error is None:
            return

        error_kwargs = self.series_error_kwargs(base_kwargs, style)
        error_kwargs.setdefault(
            "ecolor",
            str(style.get("color", "") or "").strip()
            or self.series_color(style, series_index),
        )
        if "alpha" in style and style["alpha"] not in (None, ""):
            error_kwargs["alpha"] = style["alpha"]
        if "zorder" in style and style["zorder"] not in (None, ""):
            error_kwargs["zorder"] = style["zorder"]

        try:
            self.draw_error_bars(ax, sd.df, mask, x_values, y_values, x_error, y_error, error_kwargs)
        except Exception:
            applogger.exception(
                "Failed to draw error bars for series '%s'.", sd.name
            )

    # The rule itself lives in utils.coercion, because the outlier and
    # clustering dialogs need the same one and had a broken copy.
    _coerce_x_axis = staticmethod(coerce_axis)

    @staticmethod
    def _insert_gaps(
        frame: pd.DataFrame,
        threshold: str,
        *,
        temporal: bool = True,
    ) -> pd.DataFrame:
        """Insert NaN rows before points separated by a large gap in x.

        This breaks the plotted line visually where discontinuities exceed the
        given threshold.  On a numeric axis the threshold is read as a plain
        number; on a time axis it is a pandas offset string such as "2h", or
        AUTO_GAP: a fixed one cut daily and monthly values into points.
        """
        if frame.empty:
            return frame

        result = frame.copy()

        if temporal:
            result["x"] = pd.to_datetime(result["x"], errors="coerce")
            if threshold == AUTO_GAP:
                steps = result["x"].diff()
                step = steps[steps > pd.Timedelta(0)].median()
                threshold = "2h" if pd.isna(step) else max(5 * step, pd.Timedelta("2h"))
            try:
                thr = pd.Timedelta(threshold)
            except ValueError:
                applogger.warning(
                    "Invalid time gap threshold %r; gaps disabled.",
                    threshold,
                )
                return result
        else:
            try:
                thr = float(threshold)
            except (TypeError, ValueError):
                # A time offset like "2h" on a numeric axis means "no gaps",
                # which is the safe reading: never split a line by accident.
                return result

        dt = result["x"].diff()
        gap_positions = np.flatnonzero((dt > thr).fillna(False).to_numpy())

        if gap_positions.size == 0:
            return result

        parts: list[pd.DataFrame] = []
        start = 0

        for idx in gap_positions:
            parts.append(result.iloc[start:idx])

            parts.append(
                pd.DataFrame(
                    {
                        "x": [result.iloc[idx]["x"]],
                        "y": [np.nan],
                    }
                )
            )
            start = idx

        parts.append(result.iloc[start:])
        return pd.concat(parts, ignore_index=True)


def _marker_every(value: Any) -> int:
    """A series' "Marker every" as a step: 1 (every point) for nothing, nonsense or less than 2."""
    try:
        return max(1, int(float(value)))
    except (TypeError, ValueError):
        return 1
