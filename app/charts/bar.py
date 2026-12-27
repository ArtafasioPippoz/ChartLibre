"""Vertical and horizontal bar renderers.

``HorizontalBarAxisRenderer`` subclasses the vertical one and only flips the
orientation, so the two chart types cannot drift apart.  Categories come from
the optional ``X`` role; without it the row index is used.
"""
from __future__ import annotations

import math
from typing import Any, ClassVar, Literal

import numpy as np
from matplotlib.colors import to_rgba
from matplotlib.image import BboxImage
from matplotlib.transforms import Bbox, TransformedBbox

from app.plugin_api.charts import kwarg_spec, point_labels
from app.plugin_api.charts.base import (
    ARTIST_ADVANCED_KWARGS,
    ARTIST_KWARGS,
    LEGEND_OPTIONS,
    LINE_KWARGS,
    PATCH_KWARGS,
    BaseAxisRenderer,
    SeriesArtistTags,
    SeriesData,
    SeriesFrame,
    merge,
    pick,
)
from app.utils.coercion import column_of, to_numbers
from app.utils.logger import applogger

Orientation = Literal["vertical", "horizontal"]


class BarAxisRenderer(BaseAxisRenderer):
    """Renderer for vertical bar charts.

    Role columns:
        Y       required numeric bar value
        X       optional category/position, row index is used when omitted
        color   optional per-bar color sequence
        YError  optional vertical error bar values
        XError  optional horizontal error bar values, used by barh
        Bottom  optional vertical baseline for bar
        Left    optional horizontal baseline for barh

    The Kwargs schema intentionally mirrors the richer ScatterAxisRenderer-style
    metadata pattern: each kwarg exposes at least a default and, where useful,
    type/min/max/kind/group/description metadata for the generic kwargs editor.
    """

    FILLS_FROM_STYLE = True

    SeriesStyles: ClassVar[tuple[str, ...]] = ("line",)
    SeriesStyleParts: ClassVar[dict[str, tuple[str, str, tuple[str, ...]]]] = {
        "line": ("Bar border", "The line round each bar. Its colour and width are in Axis > Renderer options.",
                 ("linestyle",)),
    }
    SeriesDrawAs: ClassVar[dict[str, str]] = {
        "default": "Default", "line": "Bars with a border", "nothing": "Bars without a border"}
    SeriesPreview: str = "bars"
    Name: str = "Bar Chart"
    WhenToUse: str = "Use it to compare a value between categories."
    Category: str = "Pairwise data"
    Description: str = "Vertical bar chart"
    Orientation: Orientation = "vertical"
    Link="https://matplotlib.org/stable/api/_as_gen/matplotlib.axes.Axes.bar.html"

    RequiredRoles: ClassVar[list[str]] = ["Y"]
    OptionalRoles: ClassVar[list[str]] = ["X", "color", "YError", "XError", "Bottom", "Left", "label"]
    RoleHelp: ClassVar[dict[str, str]] = {
        "Y": "The height of each bar.",
        "X": "Where each bar stands, or its label.",
        "Bottom": "Where each bar starts, to stack it on another.",
    }

    #: Forwarded verbatim to ``bar``/``barh``.  Everything here is a keyword
    #: Matplotlib accepts, which is why there is nothing to remove before the
    #: call: the removal list this renderer used to keep - eleven names, kept
    #: in step with the schema by hand - is now the ``Options`` dict below.
    #:
    #: Note what is *not* here.  ``capthick``, ``elinewidth`` and
    #: ``errorevery`` are in the shared ERROR_BAR_KWARGS but ``bar`` does not
    #: take them: its error bars are configured through ``ecolor``,
    #: ``capsize`` and nothing else, and the extra three would reach
    #: ``Rectangle.set`` and raise.
    Kwargs: ClassVar[dict[str, Any]] = merge(
        # label is the renderer's own: it resolves the legend text from the
        # series and passes it separately, so it is an Option, not a keyword.
        pick(ARTIST_KWARGS, "alpha", "zorder", "visible", "rasterized", "picker"),
        ARTIST_ADVANCED_KWARGS,
        PATCH_KWARGS,
        pick(LINE_KWARGS, "color"),
        {
            "color": {
                "description": (
                    "Bar face colour. Overridden by the color role column "
                    "when the series provides one."
                ),
            },
            "align": {
                "default": "center",
                "type": ["center", "edge"],
                "group": "Geometry",
                "description": "Whether a bar is centred on its category position or starts at it.",
            },
            "ecolor": {
                "default": None,
                "type": str,
                "kind": "color",
                "group": "Error bars",
                "description": "Error bar colour. Defaults to the bar colour.",
            },
            "capsize": {
                "default": None,
                kwarg_spec.STYLE_DEFAULT: True,
                kwarg_spec.RCPARAM: "errorbar.capsize",
                "type": float,
                "min": 0.0,
                "max": 50.0,
                "step": 0.5,
                "decimals": 2,
                "group": "Error bars",
                "description": "Length of the error bar caps, in points. 0 draws no caps.",
            },
            "log": {
                "default": False,
                "type": bool,
                "group": "Behaviour",
                "description": "Use a logarithmic scale on the value axis.",
            },
        },
    )

    #: Read by this renderer and never forwarded.
    #:
    #: ``width``/``height`` look like the Matplotlib keywords of the same name
    #: and are not: the declared value is the width of the whole category
    #: group, which is divided by the number of series and passed as the width
    #: of one bar.  Forwarding it would make every series as wide as the group
    #: and draw them on top of each other.  That is the difference the single
    #: dict could not express.
    Options: ClassVar[dict[str, Any]] = merge(
        LEGEND_OPTIONS,
        {
            "width": {
                "default": 0.8,
                "type": float,
                "min": 0.0,
                "max": 10.0,
                "step": 0.05,
                "decimals": 4,
                "group": "Geometry",
                "description": "Total category width allocated to each vertical bar group.",
            },
            "height": {
                "default": 0.8,
                "type": float,
                "min": 0.0,
                "max": 10.0,
                "step": 0.05,
                "decimals": 4,
                "group": "Geometry",
                "description": "Total category height allocated to each horizontal bar group.",
            },
            "bottom": {
                "default": None,
                "type": float,
                "group": "Geometry",
                "description": "Scalar baseline for vertical bars, when no Bottom role column is present.",
            },
            "left": {
                "default": None,
                "type": float,
                "group": "Geometry",
                "description": "Scalar baseline for horizontal bars, when no Left role column is present.",
            },
            "xerr": {
                "default": None,
                "type": float,
                "min": 0.0,
                "group": "Error bars",
                "description": "Scalar horizontal error bar, when no XError role column is present.",
            },
            "yerr": {
                "default": None,
                "type": float,
                "min": 0.0,
                "group": "Error bars",
                "description": "Scalar vertical error bar, when no YError role column is present.",
            },
            "stacked": {
                "default": False,
                "type": bool,
                "group": "Geometry",
                "description": "Put each series on top of the ones before it, instead of side by side. Positive "
                               "and negative values stack apart.",
            },
            "gradient": {
                "default": False,
                "type": bool,
                "group": "Decoration",
                "description": "Fill each bar with a gradient: pale at its base, its colour at its end.",
            },
            "hat": {
                "default": False,
                "type": bool,
                "group": "Decoration",
                "description": "A hat graph: every series is drawn from the first one's value, which is an open "
                               "brim, so each hat shows the difference.",
            },
            "value_labels": {
                "default": "none",
                "type": ["none", "end", "center"],
                "group": "Values",
                "description": "Write each bar's value: beyond its end, or in its middle.",
            },
            "value_format": {
                "default": "%g",
                "type": str,
                "group": "Values",
                "description": "Format of the written value, e.g. %.1f, %.0f%% or {:,.0f}.",
            },
            "value_fontsize": {
                "default": "auto",
                "type": ["auto", "6", "7", "8", "9", "10", "11", "12"],
                "group": "Values",
                "description": "Font size of the written values.",
            },
            "bar_picture": {
                "default": "",
                "type": str,
                "group": "Picture",
                "description": "The name of a picture of the project (Project > Pictures) drawn instead of the "
                               "plain bars: stretched over each bar, or as a pictogram with the unit below.",
            },
            "picture_unit": {
                "default": 0.0,
                "type": float,
                "min": 0.0,
                "decimals": 4,
                "group": "Picture",
                "description": "0 stretches one picture over each bar. A number N draws a pictogram: one picture "
                               "stands for N, the last one cut to the fraction.",
            },
            "label": {
                "default": None,
                "type": str,
                "group": "Legend",
                "description": "Legend label override. The series name is used when empty.",
            },
            "max_tick_labels": {
                "default": 40,
                "type": int,
                "min": 1,
                "max": 1000,
                "step": 1,
                "group": "Text",
                "description": "Most category tick labels to draw. Every step-th one is kept beyond this.",
            },
            "tick_label_rotation": {
                "default": "auto",
                "type": ["auto", "0", "30", "45", "60", "90"],
                "group": "Text",
                "description": "Category label rotation. Auto rotates when there are many categories.",
            },
            "tick_label_fontsize": {
                "default": "auto",
                "type": ["auto", "6", "7", "8", "9", "10", "11", "12"],
                "group": "Text",
                "description": "Category label font size. Auto shrinks when there are many labels.",
            },
        },
    )

    def render_axis(
        self,
        ax: Any,
        series: list[SeriesData],
        options: dict[str, Any] | None = None,
    ) -> None:
        """Draw every series as one group of bars per category.

        Categories are collected across all series first, so that a series
        missing a category still leaves its slot empty instead of shifting
        every later bar left by one.
        """
        axis_options = options or {}
        valid_series = self.valid_series(series)
        if not valid_series:
            return

        categories = self._collect_categories(valid_series)
        category_pos: dict[Any, float] = {value: index for index, value in enumerate(categories)}
        layer_count = max(1, len(valid_series))
        stacked = bool(self.opt("stacked", axis_options))
        totals: dict[tuple[float, bool], float] | None = {} if stacked else None
        # On a polar axis a category is an angle: numbers that are not all whole are angles already (radians);
        # anything else is spread evenly around the circle and named there.
        polar = getattr(ax, "name", "") == "polar"
        angles = polar and self._are_angles(categories)
        span = 1.0
        if angles:
            category_pos = {value: float(value) for value in categories}
            ordered = np.unique(np.asarray(categories, dtype=float))
            span = float(np.diff(ordered).min()) if len(ordered) > 1 else 2 * math.pi
        elif polar and categories:
            span = 2 * math.pi / len(categories)
            category_pos = {value: index * span for index, value in enumerate(categories)}

        reference: dict[float, float] | None = {} if self.opt("hat", axis_options) else None
        if reference is not None:
            totals = None  # a hat stands on the first series, not on a pile
        tags = SeriesArtistTags(ax)  # each series' bars carry its name: its effect finds them (path_effects)
        for layer_index, sd in enumerate(valid_series):
            tags.next(sd.name)
            self._render_series(
                ax=ax,
                sd=sd,
                axis_options=axis_options,
                category_pos=category_pos,
                layer_index=layer_index,
                layer_count=layer_count,
                totals=totals,
                span=span,
                reference=reference,
            )
        tags.done()
        if reference:  # hats stand above the baseline: it stays in view, with room past the tallest
            horizontal = self.Orientation == "horizontal"
            values = list(reference.values())
            low, high = (ax.get_xlim if horizontal else ax.get_ylim)()
            if np.nanmin(values) > 0:
                (ax.set_xlim if horizontal else ax.set_ylim)(0.0, high + 0.08 * high)

        tick_options = self.merge_style(axis_options, valid_series[0].style or {})
        if not polar:
            self._apply_category_ticks(ax, categories, tick_options)
        elif not angles:
            ax.set_xticks([category_pos[value] for value in categories], [str(value) for value in categories])

        # after the bars/ticks so they sit over the finished chart.

        if self.opt("show_legend", tick_options):
            handles, _labels = ax.get_legend_handles_labels()
            if handles:
                ax.legend()
        # Draw descriptor annotations after renderer-owned artists.
        self.apply_annotations(ax, options or {})

    def _render_series(
        self,
        *,
        ax: Any,
        sd: SeriesData,
        axis_options: dict[str, Any],
        category_pos: dict[Any, float],
        layer_index: int,
        layer_count: int,
        totals: dict[tuple[float, bool], float] | None,
        span: float,
        reference: dict[float, float] | None = None,
    ) -> None:
        """Draw one series as the *layer_index*-th bar of each group.

        The whole group occupies the configured ``width`` (or ``height`` when
        horizontal) around the integer category position; each layer takes an
        equal share of it and is offset so the group stays centred whatever the
        number of series.

        Error bars come from a data column when the series provides one
        (``XError`` / ``YError``) and fall back to the axis option otherwise,
        which is what lets one axis mix measured and nominal series.
        """
        df = sd.df.copy()
        style = sd.style or {}
        merged_options = self.merge_style(axis_options, style)

        if "X" not in df.columns:
            df["X"] = list(range(len(df)))

        kwargs = self.get_kwargs(merged_options)
        series_label = self._series_label(
            sd=sd,
            style=style,
            axis_options=axis_options,
        )
        show_in_legend = bool(style.get("show_in_legend", True))
        label = series_label if show_in_legend else "_nolegend_"
        self._apply_series_color(
            kwargs=kwargs,
            df=df,
            style=style,
            layer_index=layer_index,
        )

        if self.Orientation == "horizontal":
            thickness = float(str(self.opt("height", merged_options)))
        else:
            thickness = float(str(self.opt("width", merged_options)))

        thickness *= span  # 1 between categories, an angle on a polar axis
        bar_thickness = thickness if totals is not None else thickness / layer_count
        offset = 0.0 if totals is not None else -thickness / 2.0 + layer_index * bar_thickness + bar_thickness / 2.0
        positions = np.asarray(
            [float(category_pos[value]) for value in df["X"].tolist()],
            dtype=float,
        ) + offset
        values = to_numbers(column_of(df, "Y")).to_numpy(dtype=float)

        horizontal = self.Orientation == "horizontal"
        role = "Left" if horizontal else "Bottom"
        base = df[role].to_numpy(dtype=float) if role in df.columns else self.opt(role.lower(), merged_options)
        if totals is not None:
            base = self._stack(totals, positions, values, base)

        if reference is not None:
            keys = [float(category_pos[value]) for value in df["X"].tolist()]
            if layer_index == 0:
                reference.update(zip(keys, values.tolist()))
                kwargs.update(edgecolor=kwargs.get("color"), color="none")
                kwargs.pop("facecolor", None)
            base = np.asarray([reference.get(key, 0.0) for key in keys], dtype=float)
            values = values - base  # the first series: a brim of no height

        picture = str(self.opt("bar_picture", merged_options) or "").strip()
        if picture:
            kwargs["visible"] = False  # the bars stay, unseen: they keep the axis limits; the pictures replace them
            label_for_legend, label = label, "_nolegend_"
        if horizontal:
            xerr = df["XError"].to_numpy(dtype=float) if "XError" in df.columns else self.opt("xerr", merged_options)
            bars = ax.barh(positions, values, height=bar_thickness, left=base, xerr=xerr, label=label, **kwargs)
        else:
            yerr = df["YError"].to_numpy(dtype=float) if "YError" in df.columns else self.opt("yerr", merged_options)
            bars = ax.bar(positions, values, width=bar_thickness, bottom=base, yerr=yerr, label=label, **kwargs)
        # A brim has no height to write.
        self._write_values(ax, bars, np.full_like(values, np.nan) if reference is not None and layer_index == 0
                           else values, merged_options, point_labels.texts(df))
        if self.opt("gradient", merged_options) and not picture:
            self._draw_gradients(ax, bars, values)
        if picture:
            self._draw_pictures(ax, picture, positions, values, bar_thickness, merged_options, kwargs,
                                label_for_legend if show_in_legend else "", base)


    def _write_values(self, ax: Any, bars: Any, values: np.ndarray, options: dict[str, Any],
                      texts: np.ndarray | None = None) -> None:
        """Each bar's own value on it (a stacked segment's, not the pile's); nothing on a gap. *texts*, a label
        column's, are written in the values' place, beyond the end unless value_labels says otherwise."""
        where = str(self.opt("value_labels", options) or "none")
        if texts is not None and where == "none":
            where = "end"
        if where not in ("end", "center"):
            return
        pattern = str(self.opt("value_format", options) or "%g")
        try:
            labels = [("" if not np.isfinite(value) else
                       pattern.format(value) if "{" in pattern else pattern % value) for value in values]
        except (ValueError, TypeError, KeyError, IndexError):
            applogger.warning("Bar values: %r is not a number format, the values are written plain.", pattern)
            labels = [f"{value:g}" if np.isfinite(value) else "" for value in values]
        if texts is not None:
            labels = [text if np.isfinite(value) else "" for text, value in zip(texts, values)]
        size = str(self.opt("value_fontsize", options) or "auto")
        ax.bar_label(bars, labels=labels, label_type="edge" if where == "end" else "center",
                     padding=2 if where == "end" else 0, **({} if size == "auto" else {"fontsize": float(size)}))
        if where == "end":  # room for the text past the longest bar
            ax.margins(**{"x" if self.Orientation == "horizontal" else "y": 0.1})

    def _draw_gradients(self, ax: Any, bars: Any, values: np.ndarray) -> None:
        """A picture of a gradient over each bar; the bar stays under it, for the limits and the legend."""
        horizontal = self.Orientation == "horizontal"
        for bar, value in zip(bars, values):
            if not np.isfinite(value) or value == 0:
                continue
            colour = np.asarray(to_rgba(bar.get_facecolor()))
            share = np.linspace(0.85, 0.0, 256)[:, None]  # towards white at the base
            ramp = colour + (1.0 - colour) * share
            ramp[:, 3] = colour[3]
            if value < 0:
                ramp = ramp[::-1]
            box = bar.get_bbox()
            frame = Bbox.from_extents(min(box.x0, box.x1), min(box.y0, box.y1), max(box.x0, box.x1),
                                      max(box.y0, box.y1))
            image = BboxImage(TransformedBbox(frame, ax.transData), origin="lower", zorder=bar.get_zorder(),
                              interpolation="bilinear")
            image.set_data(ramp[None, :, :] if horizontal else ramp[:, None, :])
            ax.add_artist(image)

    @staticmethod
    def _stack(totals: dict[tuple[float, bool], float], positions: np.ndarray, values: np.ndarray,
               base: Any) -> np.ndarray:
        """Where each bar starts: what is already piled at its position, on its side of the baseline."""
        starts = np.zeros(len(values)) + (0.0 if base is None else np.asarray(base, dtype=float))
        for index, (position, value) in enumerate(zip(positions, values)):
            if np.isfinite(value):
                key = (float(position), bool(value < 0))
                piled = totals.get(key, 0.0)
                totals[key] = piled + float(value)
                starts[index] += piled
        return starts

    @staticmethod
    def _are_angles(categories: list[Any]) -> bool:
        """Whether *categories* are angles in radians: numbers, not all of them whole (1, 2, 3 are categories)."""
        try:
            numbers = np.asarray(categories, dtype=float)
        except (TypeError, ValueError):
            return False
        return bool(numbers.size and np.isfinite(numbers).all() and (numbers != np.round(numbers)).any())

    def _draw_pictures(self, ax: Any, name: str, positions: np.ndarray, values: np.ndarray, thickness: float,
                       options: dict[str, Any], kwargs: dict[str, Any], label: str, baseline: Any) -> None:
        """The bars as the project's picture; plain bars are shown when there is no such picture."""
        from app.plugin_api.charts import picture_markers

        unit = float(str(self.opt("picture_unit", options) or 0))
        colour = kwargs.get("color")
        if not isinstance(colour, str):
            colour = None  # one colour per bar (a colour role): the picture keeps its own
        if unit > 0 and label:
            label = f"{label} (1 = {unit:g})"
        base = 0.0 if baseline is None else baseline
        if not picture_markers.draw_bars(ax, positions, values, thickness, name=name, unit=unit,
                                         horizontal=self.Orientation == "horizontal", baseline=base, colour=colour,
                                         label=label):
            for patch in ax.patches:
                patch.set_visible(True)

    def _series_label(
        self,
        *,
        sd: SeriesData,
        style: dict[str, Any],
        axis_options: dict[str, Any],
    ) -> str:
        """Resolve the legend label with the same rule as BoxAxisRenderer."""
        series_label = str(style.get("label", "") or "").strip()
        if series_label:
            return series_label

        axis_label = str(self.opt("label", axis_options) or "").strip()
        if axis_label:
            return axis_label

        fallback_label = sd.name.strip()
        if fallback_label:
            return fallback_label

        return "Series"

    def _apply_series_color(
        self,
        *,
        kwargs: dict[str, Any],
        df: SeriesFrame,
        style: dict[str, Any],
        layer_index: int,
    ) -> None:
        """Apply bar face color from the lowercase color role or style.

        Integer color values are discrete category ids mapped to the rcParams
        palette, while continuous float values are mapped through a colormap.
        """
        fallback_color = self.series_color(style, layer_index)
        if "color" in df.columns:
            colors = self.color_sequence_from_values(
                df["color"],
                fallback_color=fallback_color,
            )
            # len(), not truthiness: the continuous path returns an (n, 4)
            # RGBA array, and asking an array whether it is true raises.
            if len(colors):
                kwargs["color"] = colors
                kwargs.pop("facecolor", None)
                return
        kwargs["color"] = fallback_color
        kwargs.pop("facecolor", None)

    def _collect_categories(self, series: list[SeriesData]) -> list[Any]:
        values: list[Any] = []
        for sd in series:
            raw_values = sd.df["X"].tolist() if "X" in sd.df.columns else list(range(len(sd.df)))
            for value in raw_values:
                if value not in values:
                    values.append(value)
        return values

    def _apply_category_ticks(self, ax: Any, categories: list[Any], options: dict[str, Any]) -> None:
        """Label the category axis, thinning and rotating labels as needed.

        With more categories than labels can fit, every step-th label is drawn
        rather than all of them shrunk: Matplotlib would otherwise overlap them
        into an unreadable band.  ``auto`` rotation and font size follow the
        category count; an explicit value always wins.
        """
        count = len(categories)
        labels = [str(value) for value in categories]
        positions = list(range(count))

        max_labels = self.opt("max_tick_labels", options)
        step = max(1, math.ceil(count / int(str(max_labels)))) if max_labels else 1
        tick_positions = positions[::step]
        tick_labels = labels[::step]

        rotation_option = self.opt("tick_label_rotation", options)
        if rotation_option == "auto":
            if count > 40:
                rotation_value = 90.0
            else:
                # Level: the figure turns or wraps them once it can measure
                # them, only if they overlap (render_figure._fit_x_tick_labels).
                rotation_value = 0.0
        else:
            rotation_value = float(str(rotation_option))

        fontsize_option = self.opt("tick_label_fontsize", options)
        if fontsize_option == "auto":
            if count > 80:
                fontsize_value: float | None = 6.0
            elif count > 40:
                fontsize_value = 7.0
            elif count > 20:
                fontsize_value = 8.0
            else:
                fontsize_value = None
        else:
            fontsize_value = float(str(fontsize_option))

        # Every name, thinned labels or not: the view export writes a bar's category, not its position.
        category_axis = ax.yaxis if self.Orientation == "horizontal" else ax.xaxis
        category_axis._chartlibre_categories = dict(zip(map(float, positions), labels))

        if self.Orientation == "horizontal":
            ax.set_yticks(tick_positions)
            ax.set_yticklabels(tick_labels)
            for tick_label in ax.get_yticklabels():
                if fontsize_value is not None:
                    tick_label.set_fontsize(fontsize_value)
        else:
            ax.set_xticks(tick_positions)
            ax.set_xticklabels(tick_labels)
            ax.tick_params(axis="x", labelrotation=rotation_value)
            for tick_label in ax.get_xticklabels():
                tick_label.set_ha("right" if rotation_value else "center")
                if fontsize_value is not None:
                    tick_label.set_fontsize(fontsize_value)


class HorizontalBarAxisRenderer(BarAxisRenderer, BaseAxisRenderer):
    """Renderer for horizontal bar charts."""

    Name: str = "Horizontal Bar Chart"
    WhenToUse: str = "Use it to compare categories with long names, or ranked ones."
    Category: str = "Pairwise data"
    Description: str = "Horizontal bar chart"
    Orientation: Orientation = "horizontal"
    Link="https://matplotlib.org/stable/api/_as_gen/matplotlib.axes.Axes.barh.html"
