"""Base protocol and shared helpers for axis renderers.

Every chart type in ``app/charts`` implements :class:`BaseAxisRenderer`.  The
protocol carries the metadata the AST scanner reads statically (``Name``,
``Description``, ``RequiredRoles``, ``OptionalRoles``, ``Kwargs``) and the
colour/kwarg helpers that keep renderers consistent with each other.

Roles are DataFrame column names, not positional arguments: a renderer declares
the columns it needs and the series SQL is responsible for aliasing to them.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, ClassVar

import matplotlib
import numpy as np
import pandas as pd
from matplotlib import colormaps, rcParams  # pyright: ignore[reportAttributeAccessIssue]
from matplotlib.colors import is_color_like, to_rgba

from app.data.series_frame import SeriesFrame
from app.utils.logger import applogger
from app.plugin_api.charts import kwarg_spec
from app.plugin_api.charts.kwarg_spec import (
    ARTIST_ADVANCED_KWARGS,
    ARTIST_KWARGS,
    CMAP_KWARGS,
    DEFAULT,
    FIT_OPTIONS,
    LEGEND_OPTIONS,
    LINE_KWARGS,
    PATCH_KWARGS,
    RCPARAM,
    STYLE_DEFAULT,
    VIEW_OPTIONS,
    merge,
    pick,
)
from app.plugin_api.charts.text_lines import display_text
from app.utils.coercion import column_of, to_numbers

# Re-exported deliberately.  Renderers are re-executed from disk by the
# renderer scanner while ``app.plugin_api.charts.base`` stays cached in sys.modules, so a
# renderer edited while the application runs can be newer than the base module
# it imports; a missing name then fails as an ImportError naming the name.
# Every renderer already imports from base, so the shared vocabulary is
# reachable the same way rather than through a second import line each of them
# would have to grow.
__all__ = [
    "ARTIST_ADVANCED_KWARGS",
    "ARTIST_KWARGS",
    "BaseAxisRenderer",
    "CMAP_KWARGS",
    "DEFAULT",
    "ERROR_BAR_KWARGS",
    "ERROR_LIMITS",
    "ERROR_BAR_ROLES",
    "in_legend",
    "FIT_OPTIONS",
    "LEGEND_OPTIONS",
    "LINE_KWARGS",
    "PATCH_KWARGS",
    "RCPARAM",
    "STYLE_DEFAULT",
    "SeriesData",
    "SeriesFrame",
    "VIEW_OPTIONS",
    "merge",
    "pick",
]


@dataclass(slots=True)
class SeriesData:
    """One series as a renderer sees it: its name, its rows, and its styling.

    ``df`` is a :class:`~app.data.series_frame.SeriesFrame` -
    columns of numpy arrays, not a ``pd.DataFrame`` - but every renderer keeps
    reading it the same way: ``sd.df["x"]``, ``"x" in sd.df.columns``,
    ``sd.df.loc[mask, "color"]``. See that module's docstring for why the
    switch is safe to make without touching those call sites.

    ``roles`` is the series descriptor's own role map - role name to the
    source column the SQL aliased to it.  ``df`` carries the aliases, so a
    renderer that needs the *original* column name (the Table renderer labels
    its columns with them) has nowhere else to get it.  Defaulted, so the
    many places that build a SeriesData with three arguments still do.
    """

    name: str
    df: SeriesFrame
    style: dict
    roles: dict = field(default_factory=dict)
    #: The table row id of each row of ``df``, when the series'
    #: query selects it - taken out of ``df``, so no renderer draws it.
    ids: np.ndarray | None = None


# ----------------------------------------------------------------------
# Error bars
# ----------------------------------------------------------------------
# Kept at module level, not only on the class: renderers are re-executed from
# disk by the renderer scanner while ``app.plugin_api.charts.base`` stays cached in
# sys.modules, so a renderer edited while the app runs can be newer than the
# base module it imports.  Importing a named symbol fails with an ImportError
# that says which symbol is missing; reading a class attribute fails with an
# AttributeError buried in a class body.

# Optional role columns understood by every renderer that draws error bars.
# A symmetric role is one column; an asymmetric pair is two, and takes
# precedence when both are present.
ERROR_BAR_ROLES: dict[str, tuple[str, str, str]] = {
    # axis: (symmetric role, lower role, upper role)
    "x": ("xerr", "xerr_low", "xerr_high"),
    "y": ("yerr", "yerr_low", "yerr_high"),
}

# Matplotlib errorbar keywords a renderer may forward, with their editor
# metadata.  Renderers merge this into their own Kwargs.
ERROR_BAR_KWARGS: dict[str, Any] = {
    "capsize": {
        "default": 0.0,
        "type": float,
        "min": 0.0,
        "max": 50.0,
        "group": "Error bars",
        "description": "Length of the error bar caps, in points. 0 draws no caps.",
    },
    "capthick": {
        "default": None,
        "type": float,
        "min": 0.0,
        "max": 20.0,
        "group": "Error bars",
        "description": "Thickness of the caps. Defaults to the bar width.",
    },
    "elinewidth": {
        "default": None,
        "type": float,
        "min": 0.0,
        "max": 20.0,
        "group": "Error bars",
        "description": "Line width of the error bars themselves.",
    },
    "ecolor": {
        "default": None,
        "type": str,
        "kind": "color",
        "group": "Error bars",
        "description": "Error bar colour. Defaults to the series colour.",
    },
    "errorevery": {
        "default": 1,
        "type": int,
        "min": 1,
        "max": 100_000,
        "group": "Error bars",
        "description": (
            "Draw an error bar every N points. Use this to keep a dense "
            "series readable instead of a solid block of bars."
        ),
    },
    "uplims": {
        "default": False,
        "type": bool,
        "group": "Error bars",
        "description": "Each y is an upper limit: an arrow downwards, as long as its error. A column of the same name marks single points.",
    },
    "lolims": {
        "default": False,
        "type": bool,
        "group": "Error bars",
        "description": "Each y is a lower limit: an arrow upwards, as long as its error. A column of the same name marks single points.",
    },
    "xuplims": {
        "default": False,
        "type": bool,
        "group": "Error bars",
        "description": "Each x is an upper limit: an arrow leftwards. A column of the same name marks single points.",
    },
    "xlolims": {
        "default": False,
        "type": bool,
        "group": "Error bars",
        "description": "Each x is a lower limit: an arrow rightwards. A column of the same name marks single points.",
    },
    "errorbox": {
        "default": False,
        "type": bool,
        "group": "Error bars",
        "description": "Shade a box over each point's x and y errors (both are needed).",
    },
}

#: The error options that mark points as limits, each also an optional column of true/false per point.
ERROR_LIMITS: tuple[str, ...] = ("uplims", "lolims", "xuplims", "xlolims")


class SeriesArtistTags:
    """Marks what each series draws with its name, as ``artist._chartlibre_series``.

    For the viewer to find a series' own lines and points again - the chart
    panel previews a style edit on them (S-01) - without relying on their
    labels, which a legend label or a companion line change. A renderer
    calls ``next(name)`` before each series and ``done()`` after the last;
    ``follow(keys)`` before a companion artist that takes only some of the
    series' style (``_chartlibre_follows``; none: only a render redraws it).
    """

    def __init__(self, ax: Any) -> None:
        self._ax = ax
        self._name: str | None = None
        self._follows: frozenset[str] | None = None
        self._seen = {id(artist) for artist in ax.get_children()}

    def next(self, name: str) -> None:
        self._tag()
        self._name, self._follows = str(name), None

    def follow(self, keys: Any) -> None:
        self._tag()
        self._follows = frozenset(keys)

    def done(self) -> None:
        self._tag()
        self._name = None

    def _tag(self) -> None:
        for artist in self._ax.get_children():
            if id(artist) not in self._seen:
                self._seen.add(id(artist))
                if self._name is not None:
                    artist._chartlibre_series = self._name
                    if self._follows is not None:
                        artist._chartlibre_follows = self._follows


def in_legend(artist: Any) -> bool:
    """Whether *artist* gets a legend entry: visible, with a label that does not start with "_"."""
    label = artist.get_label()
    return isinstance(label, str) and bool(label) and not label.startswith("_") and bool(artist.get_visible())


class BaseAxisRenderer:
    """Base class for every chart renderer: one chart type, one subclass.

    A renderer is discovered, described and driven entirely through its class
    attributes, so adding a chart type means adding a module under
    ``app/charts`` and nothing else:

    ``Name``
        Display name, and the ``chart_type`` stored in the database.  Renaming
        it orphans existing axes unless an entry is added to
        ``axis_renderer_scanner.CHART_TYPE_ALIASES``.
    ``Description`` / ``Link``
        Shown in the chart picker and in the axis properties panel.
    ``RequiredRoles`` / ``OptionalRoles``
        Column names the series query must produce.  Roles *are* DataFrame
        column names: a series aliases its SQL to match (``SELECT t AS x``).
    ``Kwargs``
        Matplotlib keyword arguments forwarded verbatim to the plot call, as
        ``{name: metadata}``.  The metadata drives the generated editor UI -
        ``default``, ``type``, ``min``/``max``, ``kind`` (``color``,
        ``marker``, ...), ``group`` and ``description`` - so a new keyword
        needs no widget code.  A name in here *is* passed to Matplotlib, so
        anything Matplotlib would reject belongs in ``Options`` instead.
    ``Options``
        Settings the renderer consumes itself and never forwards: whether to
        draw a legend, how many tick labels to keep, which fit to overlay.
        Same metadata, same editor, opposite destination.
    ``MaxSeries``
        How many series this renderer can draw on one axes, or None for any
        number.  Read by the New plot dialog, which offers a new *axis* per
        series rather than a second series the renderer would drop.

    Subclasses override :meth:`render_axis` and read their options through
    :meth:`opt` / :meth:`get_kwargs`, never from ``options`` directly, so that
    per-series overrides and defaults resolve the same way everywhere.

    The scanner matches on the literal base name, so a renderer must list
    ``BaseAxisRenderer`` in its bases even when it inherits behaviour from
    another renderer.
    """

    Name: str = "Base"
    #: Which family of plot this is, following Matplotlib's own taxonomy at
    #: https://matplotlib.org/stable/plot_types/ - "Pairwise data",
    #: "Statistical distributions", "Gridded data", "Irregularly gridded data",
    #: "3D and volumetric data".
    #:
    #: Borrowed rather than invented so that a renderer's family is decided by
    #: what it draws, not by whoever added it, and so the chart list can be read
    #: alongside the Matplotlib documentation the renderers wrap.  Inherited, so
    #: a renderer that extends another - ECDF extends Scatter - keeps the
    #: family unless it says otherwise.
    Category: str = "Pairwise data"
    Description: str = "Base class"
    #: One sentence on when this chart is the right one, shown by New plot.
    WhenToUse: str = ""
    Link:str=""
    #: Whether the chart can be played along a column (Animation): False for a chart that draws the whole
    #: table as one structure - a Sankey, a treemap, a table - where one value at a time says nothing.
    Animatable: bool = True
    RequiredRoles: ClassVar[list[str]] = []
    OptionalRoles: ClassVar[list[str]] = []
    #: What the chart does with a role's column, one sentence each, in English (translated where shown): the
    #: chart builder's role buttons say it on hover. A role left out is described by the meaning its name has
    #: in most charts (app.data.chart_draft.COMMON_ROLE_HELP), or not at all.
    RoleHelp: ClassVar[dict[str, str]] = {}
    #: What of a series' own style the chart draws, among "line" (its line style) and "marker" (its marker's shape):
    #: where a built-in chart does not, Series properties says so.
    SeriesStyles: ClassVar[tuple[str, ...]] = ()
    #: Which of those it draws when the series' style leaves them unset (absent or ""): the style's own line or
    #: marker - only "none" takes one away. The others' unset is none (a scatter's line, its marker with a line).
    #: Series properties reads such an unset one as Default and writes "none" for Nothing (issue #43).
    SeriesStylesUnsetDrawn: ClassVar[tuple[str, ...]] = ()
    #: What a series' "line" and "marker" are in the chart, where they are not a line and its points - a box's outline
    #: and its outliers -: the title of the block in Series properties, a sentence saying it, and the style keys the
    #: chart reads (the others' fields are not shown; an empty tuple for all of them).
    SeriesStyleParts: ClassVar[dict[str, tuple[str, str, tuple[str, ...]]]] = {}
    #: The words of Draw as in the chart, by choice ("default", "line", "markers", "both", "nothing"): only those
    #: given are offered. Empty: Line, Markers, Line and markers, Nothing.
    SeriesDrawAs: ClassVar[dict[str, str]] = {}
    #: What the preview of Series properties draws: "line" (a line and its points), "points" (the
    #: same, where the style's Default is a marker), "bars" or "box".
    SeriesPreview: str = "line"
    Kwargs: ClassVar[dict[str, Any]] = {}

    #: Settings the renderer reads itself, never forwarded to Matplotlib.
    #:
    #: The two used to be one dict, and the boundary lived in a removal list
    #: inside each renderer - ``bar`` dropped eleven names before calling
    #: ``bar()``, ``area`` popped ``show_legend``, ``broken_bar`` popped
    #: ``band_height``.  A name forgotten there did not fail in the editor
    #: that offered it; it failed inside Matplotlib, at draw time, as an
    #: unexpected keyword argument.  Declaring the destination makes it the
    #: schema's job: :meth:`get_kwargs` only ever reads ``Kwargs``, so an
    #: option cannot reach Matplotlib by being forgotten.
    #:
    #: A renderer still on the single dict keeps working - :meth:`opt` falls
    #: back to ``Kwargs`` - so the conversion is one renderer at a time.
    Options: ClassVar[dict[str, Any]] = {}

    #: Series this renderer can draw on one axes; None means any number.
    #:
    #: Five renderers already enforce a limit of one - a surface, a table, a
    #: pie and the two contour maps each keep the first drawable series and
    #: log the rest away - but they only find out at render time, by which
    #: point the series exist in the database and the person who added them
    #: has been shown a chart that quietly lost most of them.  Declaring the
    #: limit here lets the New plot dialog do the honest thing instead: put
    #: each series on an axis of its own.  The renderer-side guard stays as
    #: the last line of defence, because the dialog is not the only way a
    #: series reaches an axis - the fit and statistics dialogs add derived
    #: ones too.
    MaxSeries: int | None = None

    def render_axis(self, ax: Any, series: list[SeriesData], options: dict) -> None:
        """Draw *series* onto the Matplotlib axes *ax*, with the axis' *options*.

        Called once per render with the series already loaded and ordered.
        Implementations own the axes completely: labels, limits and scales are
        applied afterwards by ``render_figure._apply_axis_runtime_options``.
        """

    #: Where a value may be found, most specific first.
    #:
    #: ``axis_kwargs`` is where the properties panel writes everything it
    #: edits, options included, so it stays in the chain for both schemas -
    #: a figure saved before the split keeps the settings it had.  The flat
    #: options dict is the older location still, and is read last.
    VALUE_SOURCES: tuple[str, ...] = ("renderer_options", "axis_kwargs")

    def _sources(self, options: dict) -> list[dict]:
        """Return the places to look for a value, most specific first."""
        found = [
            options.get(name)
            for name in self.VALUE_SOURCES
            if isinstance(options.get(name), dict)
        ]
        found.append(options)
        return found  # pyright: ignore[reportReturnType]

    def opt(self, name: str, options: dict) -> Any:
        """Resolve one setting the renderer consumes itself.

        Reads :attr:`Options` first and falls back to :attr:`Kwargs`, so a
        renderer that has not been split yet resolves exactly as before.
        Returns the value raw; :meth:`opt_typed` is the converting version.
        """
        spec = self.Options if name in self.Options else self.Kwargs
        return kwarg_spec.resolve_one(spec, name, self._sources(options))

    def add_colorbar(self, ax: Any, mappable: Any, options: dict[str, Any], *, extend: str = "neither") -> None:
        """Add a colorbar for *mappable* beside *ax*, labelled by ``colorbar_label``.

        ``use_gridspec=False`` is not cosmetic.  Renderers draw while the
        figure's layout engine is still "none" - render_figure only applies
        the descriptor's layout mode once every axis has been drawn - and the
        gridspec path Matplotlib takes by default in that state builds a
        ``GridSpecFromSubplotSpec`` with zero-height padding rows.  A
        constrained or compressed engine applied afterwards then divides by
        that zero and the whole figure fails to draw.  ``make_axes`` takes the
        space out of the parent axes instead and owns no gridspec, so the
        colorbar survives whichever engine is set after it.
        """
        figure = getattr(ax, "figure", None)
        if mappable is None or figure is None:
            return
        colorbar = figure.colorbar(mappable, ax=ax, use_gridspec=False, extend=extend)
        label = self.opt("colorbar_label", options)
        if label is not None and str(label).strip() != "":
            colorbar.set_label(str(label))

    def apply_view(self, ax: Any, options: dict[str, Any]) -> None:
        """Point a 3D axis's camera as the options say (``elev``, ``azim``, ``roll``); unset ones keep Matplotlib's."""
        view: dict[str, float] = {}
        for name in ("elev", "azim", "roll"):
            value = self.opt(name, options)
            if value is not None and value != "":
                view[name] = float(str(value))
        if view:
            ax.view_init(**view)
        if str(self.opt("proj_type", options) or "persp") == "ortho":
            ax.set_proj_type("ortho")

    def merge_style(self, options: dict, style: dict) -> dict:
        """Overlay one series' style on the axis options.

        The sub-dicts are merged key by key rather than replaced, so a series
        overriding its colour keeps the axis-wide alpha.  Seven renderers had
        their own copy of this - ``bar``, ``contour``, ``broken_bar``,
        ``text``, ``table`` and both surfaces - identical down to the variable
        names.
        """
        merged = dict(options or {})
        for name in self.VALUE_SOURCES:
            nested = dict(merged.get(name, {}) or {})
            nested.update(style.get(name, {}) or {})
            if nested:
                merged[name] = nested
        for key, value in (style or {}).items():
            if key in ("marker", "linestyle") and str(value).strip().lower() == DEFAULT and merged.get(key):
                continue  # the series' "Default" marker or line style is the axis' own
            if key not in self.VALUE_SOURCES:
                merged[key] = value
        return merged


    @staticmethod
    def split_by_group(series: list[SeriesData]) -> list[SeriesData]:
        """Each series with a "group" column as one series per value of it, in the order met, named in the legend by
        the value: many lines from one table. The name stays the series', so a click still finds it."""
        found: list[SeriesData] = []
        for sd in series:
            if "group" not in sd.df.columns:
                found.append(sd)
                continue
            codes, values = pd.factorize(pd.Series(sd.df["group"]).astype(str).to_numpy())
            # Sorted once by group, the rows' order kept within each: many groups do not mean many passes.
            rows_of = np.split(np.argsort(codes, kind="stable"), np.cumsum(np.bincount(codes))[:-1]) if len(codes) else []
            columns = {column: np.asarray(sd.df[column]) for column in sd.df.columns}
            for value, rows in zip(values, rows_of):
                found.append(SeriesData(name=sd.name, roles=sd.roles, style={**(sd.style or {}), "label": value},
                                        df=SeriesFrame({name: data[rows] for name, data in columns.items()}),
                                        ids=None if sd.ids is None else sd.ids[rows]))
        return found

    def valid_series(
        self,
        series: list[SeriesData],
        *,
        require_roles: bool = True,
        require_rows: bool = True,
    ) -> list[SeriesData]:
        """Return the series worth drawing: visible, mapped, and not empty.

        The same three conditions were written out in fifteen renderers and
        then in six more as they were added, which is
        twenty-one places for one of them to be forgotten - and the one
        that gets forgotten is ``visible``, because a hidden series looks
        exactly like a series until you hide it.

        ``require_roles`` is off for a renderer that draws whatever columns
        it is given rather than named ones - the Table renderer - and
        ``require_rows`` for one that has something to say about an empty
        frame.
        """
        return [
            sd
            for sd in series
            if (sd.style or {}).get("visible", True)
            and (not require_roles or self.ensure_required_roles(sd.df))
            and (not require_rows or not sd.df.empty)
        ]

    def single_series(
        self,
        series: list[SeriesData],
        *,
        reason: str = "",
        **kwargs: Any,
    ) -> SeriesData | None:
        """Return the one series to draw, reporting the ones skipped.

        For the renderers that declare ``MaxSeries = 1``: a contour map, a
        surface, a pie, a filled mesh. A second one drawn over the first
        covers it rather than being compared with it, so the extras are
        named in the log instead of silently vanishing - "nothing happened
        when I ticked the second series" is otherwise a mystery from the
        outside.

        *reason* completes the sentence "the extras were not drawn - ...",
        because why differs: a surface occludes, a pie has one circle to
        divide, a stream plot's lines would cross.
        """
        valid = self.valid_series(series, **kwargs)
        if not valid:
            return None

        if len(valid) > 1:
            applogger.info(
                "%s draws one series; %d more on this axis were not drawn%s",
                self.Name,
                len(valid) - 1,
                f" - {reason}." if reason else ".",
            )
        return valid[0]

    def ensure_required_roles(self, df: SeriesFrame) -> bool:
        """Return True when *df* carries every column this renderer needs.

        Checked before drawing so a mis-mapped series is skipped with a log
        entry instead of raising a KeyError in the middle of a figure.
        """
        for role in self.RequiredRoles:
            if role not in df.columns:
                return False
        return True

    def opt_typed(self, name: str, options: dict) -> Any:
        """Like :meth:`opt`, but converted to the type the option declares.

        For a renderer-owned option that is still handed to Matplotlib.
        :meth:`opt` stays raw because several of them are deliberately
        free-form - contour ``levels`` is a count or a list, ``linestyles`` is
        one of four words - but a numeric one has to arrive as a number:
        ``linewidths="0.5"`` is a *string* to Matplotlib, which reads it as
        the sequence of characters ``0``, ``.``, ``5`` and draws three lines
        of nonsense widths.

        Returns None when the value cannot be converted, which every caller
        already treats as "not set".
        """
        spec = self.Options if name in self.Options else self.Kwargs
        return kwarg_spec.resolve_one(spec, name, self._sources(options), typed=True)

    def get_kwargs(self, options: dict) -> dict:
        """Build the Matplotlib keyword arguments for this renderer.

        Only :attr:`Kwargs` is read, so the result is forwardable as it
        stands: there is no removal list to keep, and an option the renderer
        consumes cannot arrive here by being forgotten.

        Keys resolving to None, to an empty string or to ``DEFAULT`` are
        dropped rather than forwarded.  For Matplotlib "absent" and "None" are
        not the same thing - ``picker=None`` reaches
        ``Line2D.set_pickradius(None)`` and raises *"pick radius should be a
        distance"*, while omitting the key uses the default - and dropping is
        also what lets the style sheet decide, which is the whole meaning of
        ``DEFAULT``.

        Values are coerced to the type each entry declares; one that cannot be
        is dropped with a log entry rather than forwarded, on the same
        principle as the rest of the option handling - a typo should cost the
        option, not the chart.
        """
        dropped: list[tuple[str, Any, Any]] = []
        kwargs = kwarg_spec.resolve(self.Kwargs, self._sources(options), dropped)
        for name, value, declared in dropped:
            applogger.debug(
                "%s: option %r=%r is not a %s; leaving it out of the chart.",
                type(self).__name__,
                name,
                value,
                getattr(declared, "__name__", "value"),
            )
        return kwargs

    # ------------------------------------------------------------------
    # Axis annotations
    # ------------------------------------------------------------------
    def apply_annotations(self, ax: Any, options: dict[str, Any]) -> None:
        """Draw the decorations the descriptor asks for: annotations, lines.

        ``options["annotations"]`` is expected to be a list of dictionaries with
        ``x``, ``y``, ``type``, ``text`` and optional ``kwargs`` keys.  The
        helper deliberately keeps kwargs open-ended because ``Axes.annotate`` and
        ``Axes.text`` expose many useful placement and styling options.

        Reference lines are drawn from here rather than from a call of their
        own: every renderer already ends with ``apply_annotations``, and a
        second method would have to be added to twenty-nine of them - one of
        which would be forgotten, and the lines would then be missing from
        that chart type for no reason anyone could see.
        """
        annotations = options.get("annotations", [])
        if isinstance(annotations, list):
            for index, annotation in enumerate(annotations):
                if isinstance(annotation, dict):
                    self.apply_annotation(ax, annotation, index=index)

        self.apply_reference_lines(ax, options)
        self.apply_measurements(ax, options)
        self.apply_paths(ax, options)

    def apply_reference_lines(self, ax: Any, options: dict[str, Any]) -> None:
        """Draw the full-width/height lines stored in ``options["lines"]``.

        Each entry is ``{"orientation": "vertical"|"horizontal"|"sloped", "value":
        float, "kwargs": {...}}``; a sloped one also has "x" and "slope", and goes
        through (x, value). A threshold, a specification limit, a
        target: things that belong to the *axes* rather than to any series,
        which is why they are stored on the axis and not drawn as a
        two-point series.

        The value is in data coordinates and the line spans the axes, so it
        stays put when the data changes underneath it - which is the whole
        difference from drawing it as data.
        """
        lines = options.get("lines", [])
        if not isinstance(lines, list):
            return
        for line in lines:
            if isinstance(line, dict):
                self.apply_reference_line(ax, line)

    @staticmethod
    def _drawn_effects(kwargs: dict[str, Any], artist: str) -> list[Any] | None:
        """Pop "path_effects" (kept as text, "outline(3, white)") out of *kwargs*: the matplotlib effects for an
        *artist* ("line" or "text"), or None for no effect or one that does not parse (charts.path_effects)."""
        if "path_effects" not in kwargs:
            return None
        from app.plugin_api.charts.path_effects import to_matplotlib

        return to_matplotlib(str(kwargs.pop("path_effects") or ""), artist) or None

    def apply_reference_line(self, ax: Any, line: dict[str, Any]) -> None:
        """Draw one reference line, or nothing if it does not describe one."""
        try:
            value = float(line.get("value"))  # type: ignore[arg-type]
        except (TypeError, ValueError):
            applogger.warning(
                "Skipping a reference line with no usable value: %r",
                line.get("value"),
            )
            return
        if not np.isfinite(value):
            return

        kwargs = line.get("kwargs", {})
        kwargs = dict(kwargs) if isinstance(kwargs, dict) else {}
        # Not "_nolegend_": a threshold with a label is worth a legend entry,
        # and one without a label already stays out of it. This only stops
        # Matplotlib from inventing "_child3".
        kwargs.setdefault("label", "_nolegend_" if not kwargs.get("label") else kwargs["label"])

        # Its effect is kept as text ("outline(3, white)"), drawn as matplotlib's (charts.path_effects).
        if "path_effects" in kwargs:
            from app.plugin_api.charts.path_effects import to_matplotlib

            effects = to_matplotlib(str(kwargs.pop("path_effects") or ""), "line")
            if effects:
                kwargs["path_effects"] = effects

        orientation = str(line.get("orientation", "vertical") or "vertical").lower()
        try:
            if orientation.startswith("s"):
                ax.axline((float(line.get("x") or 0.0), value), slope=float(line.get("slope") or 0.0), **kwargs)
            else:
                (ax.axhline if orientation.startswith("h") else ax.axvline)(value, **kwargs)
        except Exception:
            applogger.exception("A reference line could not be drawn: %r", line)

    @staticmethod
    def parse_path_points(value: Any) -> list[tuple[float, float]]:
        """The vertices of a path: "x,y; x,y; ..." or a list of pairs; the pairs that are not two finite numbers
        are left out."""
        if isinstance(value, str):
            pairs: list[Any] = [part.replace(",", " ").split() for part in value.replace("\n", ";").split(";")]
        elif isinstance(value, (list, tuple)):
            pairs = list(value)
        else:
            return []
        points: list[tuple[float, float]] = []
        for pair in pairs:
            try:
                x, y = float(pair[0]), float(pair[1])
            except (TypeError, ValueError, IndexError):
                continue
            if np.isfinite(x) and np.isfinite(y):
                points.append((x, y))
        return points

    def apply_paths(self, ax: Any, options: dict[str, Any]) -> None:
        """Draw the paths stored in ``options["paths"]``:
        ``{"points": "x,y; x,y,hx,hy", "closed": "yes"|"no", "kwargs": {...}}`` - a node with four numbers is
        a smooth (Bezier) one, an area is a closed path with a ``facecolor`` in its kwargs."""
        paths = options.get("paths", [])
        if isinstance(paths, list):
            for index, path in enumerate(paths):
                if isinstance(path, dict) and str(path.get("closed", "")).lower() != "hole":
                    # The "hole" paths that follow it are cut out of it.
                    holes = []
                    for later in paths[index + 1:]:
                        if not isinstance(later, dict) or str(later.get("closed", "")).lower() != "hole":
                            break
                        holes.append(later)
                    self.apply_path(ax, path, index=index, holes=holes)

    def apply_path(self, ax: Any, path: dict[str, Any], *, index: int | None = None,
                   holes: list[dict[str, Any]] | None = None) -> None:
        """Draw one path, or nothing if it has fewer than two usable points.

        The patch is tagged with ``_chartlibre_path_index`` when *index* is given: the drawing tools' Edit tool
        finds the stored path a click landed on by it, as the annotation drag does with annotations."""
        from app.plugin_api.charts.path_geometry import build_path, has_curves, parse_nodes, with_holes

        if getattr(ax, "name", "") == "3d":
            # A 2D patch on a 3D axes breaks Matplotlib's 3D draw ("PathPatch has no do_3d_projection"), and the
            # stored path would break every redraw of the chart: paths are drawn on 2D axes only.
            applogger.warning("Path skipped: paths are drawn on 2D axes only, and this axis is 3D.")
            return
        nodes = parse_nodes(path.get("points"))
        points = [(x, y) for x, y, _hx, _hy in nodes]
        if len(points) < 2:
            applogger.warning("Skipping a path with fewer than two points: %r", path.get("points"))
            return
        closed = str(path.get("closed", "yes") or "yes").lower() not in ("no", "false", "0")
        kwargs = path.get("kwargs", {})
        kwargs = dict(kwargs) if isinstance(kwargs, dict) else {}
        effects = self._drawn_effects(kwargs, "patch")
        if effects:
            kwargs["path_effects"] = effects
        kwargs.setdefault("facecolor", "none")
        kwargs.setdefault("edgecolor", "#d62728")
        kwargs.setdefault("linewidth", 1.6)
        kwargs.setdefault("zorder", 9_000)
        try:
            from matplotlib.patches import PathPatch, Polygon

            inner = [parse_nodes(hole.get("points")) for hole in holes or []]
            inner = [hole for hole in inner if len(hole) > 2]
            if inner:
                patch: Any = PathPatch(with_holes(build_path(nodes, True), [build_path(hole, True) for hole in inner]),
                                       **kwargs)
            elif has_curves(nodes):
                # Smooth nodes: Matplotlib's own cubic Bezier path (see charts.path_geometry).
                patch = PathPatch(build_path(nodes, closed), **kwargs)
            else:
                patch = Polygon(points, closed=closed, **kwargs)
            ax.add_patch(patch)
            if index is not None:
                patch._chartlibre_path_index = index
        except Exception:
            applogger.exception("A path could not be drawn: %r", path)

    def apply_measurements(self, ax: Any, options: dict[str, Any]) -> None:
        """Draw the rulers stored in ``options["measurements"]``.

        Each entry is ``{"x0", "y0", "x1", "y1", "kwargs": {...}}`` - the two
        points a ChartPanel ruler measurement was taken between (see
        ChartPanel._measure_to_here). Kept on the axis rather than drawn as
        a transient artist: a measurement worth taking is worth it still
        being there the next time the chart is opened, editable from the
        Overlay panel's own Measurements tab exactly like a reference line.
        """
        measurements = options.get("measurements", [])
        if not isinstance(measurements, list):
            return
        for measurement in measurements:
            if isinstance(measurement, dict):
                self.apply_measurement(ax, measurement)

    def apply_measurement(self, ax: Any, measurement: dict[str, Any]) -> None:
        """Draw one measurement: a line between two points and its dx/dy/slope."""
        try:
            x0 = float(measurement.get("x0"))  # type: ignore[arg-type]
            y0 = float(measurement.get("y0"))  # type: ignore[arg-type]
            x1 = float(measurement.get("x1"))  # type: ignore[arg-type]
            y1 = float(measurement.get("y1"))  # type: ignore[arg-type]
        except (TypeError, ValueError):
            applogger.warning(
                "Skipping a measurement with no usable coordinates: %r",
                measurement,
            )
            return
        if not all(np.isfinite(value) for value in (x0, y0, x1, y1)):
            return

        kwargs = measurement.get("kwargs", {})
        kwargs = dict(kwargs) if isinstance(kwargs, dict) else {}
        color = str(kwargs.pop("color", "") or "#d62728")
        raw_effect = kwargs.get("path_effects")
        line_effects = self._drawn_effects(kwargs, "line")  # the ruler's line, and the same on its label
        text_effects = self._drawn_effects({"path_effects": raw_effect}, "text")

        dx, dy = x1 - x0, y1 - y0
        slope_text = "undefined (Δx = 0)" if dx == 0 else f"{dy / dx:.4g}"

        try:
            if line_effects:
                kwargs["path_effects"] = line_effects
            ax.plot(
                [x0, x1],
                [y0, y1],
                color=color,
                linewidth=1.4,
                marker="+",
                markersize=11,
                markeredgewidth=1.6,
                zorder=10_000,
                **kwargs,
            )
            label = ax.annotate(
                f"Δx: {dx:.4g}\nΔy: {dy:.4g}\nslope: {slope_text}",
                xy=((x0 + x1) / 2.0, (y0 + y1) / 2.0),
                xytext=(12, 12),
                textcoords="offset points",
                fontsize=8,
                zorder=10_000,
                bbox={
                    "boxstyle": "round,pad=0.4",
                    "fc": "#ffffe0",
                    "ec": color,
                    "alpha": 0.95,
                },
            )
            if text_effects:
                label.set_path_effects(text_effects)
        except Exception:
            applogger.exception("A measurement could not be drawn: %r", measurement)

    def apply_annotation(
        self, ax: Any, annotation: dict[str, Any], *, index: int | None = None
    ) -> Any | None:
        """Apply one text, boxed text or arrow annotation to *ax*.

        Returns the artist actually drawn, tagged with ``_chartlibre_annotation_index``
        when *index* is given - ChartPanel's draggable-annotation handler
        (_annotation_artist_at) hit-tests exactly this attribute to tell a
        real axis annotation apart from the hover readout, a measurement's
        label, or any other Text/Annotation artist sharing the same axes.
        """
        try:
            x = float(annotation.get("x", 0.0))
            y = float(annotation.get("y", 0.0))
        except (TypeError, ValueError):
            return None

        annotation_type = str(annotation.get("type", "text") or "text").lower()
        text = display_text(str(annotation.get("text", "") or ""))
        kwargs = annotation.get("kwargs", {})
        if not isinstance(kwargs, dict):
            kwargs = {}
        kwargs = dict(kwargs)

        # Arrow-only placement kwargs. Popped unconditionally, not just in
        # the "arrow" branch below: the Overlay panel edits one kwargs dict
        # per annotation, so switching an annotation from arrow to text/boxed
        # text leaves these behind in it - and Axes.text() has no such
        # properties and raises AttributeError if one is still there.
        xytext = kwargs.pop("xytext", (10, 10))
        textcoords = kwargs.pop("textcoords", "offset points")
        arrowprops = kwargs.pop("arrowprops", None)
        effects = self._drawn_effects(kwargs, "text")
        if effects:
            kwargs["path_effects"] = effects

        # Placement of the other kinds, popped for the same reason as the arrow's above.
        angle = {key: kwargs.pop(key, default) for key, default in (("start", 0.0), ("end", 90.0), ("radius", 30.0))}
        slope = kwargs.pop("slope", None)
        colors = kwargs.pop("colors", None)

        if "{image:" in text and getattr(ax, "name", "") != "3d":
            artist = self._draw_picture_note(ax, x, y, text, annotation_type, xytext, textcoords, arrowprops,
                                             kwargs.get("fontsize", kwargs.get("size")))
            if artist is not None:
                if index is not None:
                    artist._chartlibre_annotation_index = index
                return artist

        if getattr(ax, "name", "") == "3d":
            # A text at x, y, z (kwargs "z", "zdir"): 3D axes have no arrows or boxes placed in points.
            try:
                z = float(kwargs.pop("z", annotation.get("z", 0.0)))
            except (TypeError, ValueError):
                return None
            if annotation_type == "boxed text":
                kwargs.setdefault("bbox", {"boxstyle": "round,pad=0.3", "facecolor": "white", "alpha": 0.8})
            artist = ax.text(x, y, z, text, **kwargs)
            if index is not None:
                artist._chartlibre_annotation_index = index
            return artist

        if annotation_type == "angle":
            artist = self._draw_angle(ax, x, y, text, angle, kwargs)
            if artist is not None and index is not None:
                artist._chartlibre_annotation_index = index
            return artist

        if slope is not None:
            # Written along a line of this slope (in data units): stays on it whatever the zoom or the window.
            try:
                kwargs.update(rotation=float(np.degrees(np.arctan(float(slope)))), rotation_mode="anchor",
                              transform_rotates_text=True)
            except (TypeError, ValueError):
                applogger.warning("A text's slope is not a number: %r", slope)

        if annotation_type == "arrow":
            if not isinstance(arrowprops, dict):
                arrowprops = {"arrowstyle": "->"}
            artist = ax.annotate(
                text,
                xy=(x, y),
                xytext=xytext,
                textcoords=textcoords,
                arrowprops=arrowprops,
                **kwargs,
            )
            if index is not None:
                artist._chartlibre_annotation_index = index
            return artist

        if annotation_type == "boxed text":
            kwargs.setdefault(
                "bbox",
                {"boxstyle": "round,pad=0.3", "facecolor": "white", "alpha": 0.8},
            )

        if colors and text.split():
            artist = self._draw_words(ax, x, y, text, str(colors), kwargs)
        else:
            artist = ax.text(x, y, text, **kwargs)
        if index is not None:
            artist._chartlibre_annotation_index = index
        return artist

    @staticmethod
    def _draw_picture_note(ax: Any, x: float, y: float, text: str, kind: str, xytext: Any, textcoords: str,
                           arrowprops: Any, size: Any) -> Any | None:
        """A note that is a picture of the project ("{image:name}"): at its point, or for an arrow at xytext with
        the arrow to the point. Its height is four times the Size, else 48 points. None without such a picture."""
        from matplotlib.offsetbox import AnnotationBbox, OffsetImage

        from app.plugin_api.charts import picture_markers

        _words, names = picture_markers.split_title(text)
        if not names:
            return None
        try:
            side = float(size) * 4 if size else 48.0
        except (TypeError, ValueError):
            side = 48.0
        array = picture_markers.picture(picture_markers.PREFIX + names[0], side, ax.figure.dpi)
        if array is None:
            applogger.warning("Annotation picture %r: no such picture in the project.", names[0])
            return None
        arrow = kind == "arrow"
        box = AnnotationBbox(
            OffsetImage(array, zoom=0.5), (x, y), xybox=xytext if arrow else (x, y),
            boxcoords=textcoords if arrow else "data", frameon=kind in ("arrow", "boxed text"), pad=0.2,
            arrowprops=(arrowprops if isinstance(arrowprops, dict) else {"arrowstyle": "->"}) if arrow else None)
        box._chartlibre_picture = picture_markers.PREFIX + names[0]
        ax.add_artist(box)
        return box

    @staticmethod
    def _draw_words(ax: Any, x: float, y: float, text: str, colors: str, kwargs: dict[str, Any]) -> Any:
        """*text* a word at a time, each in the next of *colors* ("red, green, blue"); the first word is returned."""
        palette = [name.strip() for name in colors.split(",") if name.strip()] or ["black"]
        kwargs.pop("color", None)
        kwargs.pop("bbox", None)
        words = text.split()
        first = previous = ax.text(x, y, words[0], color=palette[0], **kwargs)
        rest = {key: value for key, value in kwargs.items() if key in ("fontsize", "fontfamily", "fontweight", "style")}
        for number, word in enumerate(words[1:], start=1):
            previous = ax.annotate(word, xy=(1.0, 0.0), xycoords=previous, xytext=(4, 0), textcoords="offset points",
                                   va="bottom", color=palette[number % len(palette)], **rest)
        return first

    @staticmethod
    def _draw_angle(ax: Any, x: float, y: float, text: str, angle: dict[str, Any], kwargs: dict[str, Any]) -> Any:
        """An arc of *radius* points about (x, y), from *start* to *end* degrees, its text outside the middle.

        In points, not data units: it stays round on any axes. Returns the text, so it can be dragged."""
        from matplotlib.patches import Arc
        from matplotlib.transforms import Affine2D, ScaledTranslation

        try:
            start, end, radius = float(angle["start"]), float(angle["end"]), float(angle["radius"])
        except (TypeError, ValueError):
            applogger.warning("An angle needs numbers for start, end and radius: %r", angle)
            return None
        color = kwargs.get("color", "black")
        transform = (Affine2D().scale(1.0 / 72.0) + ax.figure.dpi_scale_trans
                     + ScaledTranslation(x, y, ax.transData))
        ax.add_patch(Arc((0.0, 0.0), 2 * radius, 2 * radius, theta1=start, theta2=end, transform=transform,
                         edgecolor=color, linewidth=1.2, clip_on=False, zorder=9_000))
        middle = np.radians(start + ((end - start) % 360.0) / 2.0)
        kwargs.setdefault("ha", "center")
        kwargs.setdefault("va", "center")
        return ax.annotate(text or f"{(end - start) % 360.0:g}\u00b0", xy=(x, y), textcoords="offset points",
                           xytext=((radius + 14) * np.cos(middle), (radius + 14) * np.sin(middle)), **kwargs)

    # ------------------------------------------------------------------
    # Error bars
    # ------------------------------------------------------------------
    ERROR_ROLES = ERROR_BAR_ROLES
    ERROR_KWARGS = ERROR_BAR_KWARGS

    def has_error_roles(self, df: SeriesFrame) -> bool:
        """True when the frame carries any error column this renderer reads."""
        return any(
            role in df.columns
            for roles in self.ERROR_ROLES.values()
            for role in roles
        )

    def error_values(
        self,
        df: SeriesFrame,
        axis: str,
        mask: Any = None,
    ) -> Any:
        """Return the ``xerr``/``yerr`` argument for one axis, or None.

        Shapes follow Matplotlib exactly:

        * symmetric -> a 1-D array, one half-width per point;
        * asymmetric -> a (2, N) array of ``[lower, upper]`` *distances* from
          the data point, not absolute positions.

        The asymmetric pair wins when both are present, because supplying both
        can only mean the pair is the more specific intent.  Negative values are
        clipped to zero: Matplotlib draws them, but a negative half-width is a
        data error, not a shorter bar.
        """
        symmetric_role, low_role, high_role = self.ERROR_ROLES[axis]

        def _column(name: str) -> Any:
            if name not in df.columns:
                return None
            values = to_numbers(column_of(df, name))
            if mask is not None:
                values = values[mask]
            return np.clip(np.nan_to_num(values.to_numpy(dtype=float)), 0.0, None)

        low = _column(low_role)
        high = _column(high_role)
        if low is not None or high is not None:
            # One half of an asymmetric pair is still usable: the missing side
            # is zero, which draws a one-sided bar.
            if low is None:
                low = np.zeros_like(high)
            if high is None:
                high = np.zeros_like(low)
            return np.vstack([low, high])

        return _column(symmetric_role)

    def series_error_kwargs(self, base_kwargs: dict[str, Any], style: dict[str, Any]) -> dict[str, Any]:
        """The error-bar keywords for one series: the axis', with the series' own over them."""
        converted = self.get_kwargs(style)
        own = {name: converted[name] for name in style if name in self.ERROR_KWARGS and name in converted}
        return self.error_kwargs({**base_kwargs, **own})

    def draw_error_bars(self, ax: Any, df: SeriesFrame, mask: Any, x_values: Any, y_values: Any, x_error: Any,
                        y_error: Any, kwargs: dict[str, Any], order: Any = None) -> None:
        """``ax.errorbar`` with no line or marker, its limit arrows (option or column) and its boxes."""
        kwargs = dict(kwargs)
        boxes = bool(kwargs.pop("errorbox", False))
        for name in ERROR_LIMITS:
            if name in df.columns:
                column = column_of(df, name)
                if mask is not None:
                    column = column[mask]
                marked = np.nan_to_num(to_numbers(column).to_numpy(dtype=float)) != 0
                kwargs[name] = marked if order is None else marked[order]
        container = ax.errorbar(x_values, y_values, xerr=x_error, yerr=y_error, fmt="none", label="_nolegend_",
                                **kwargs)
        if not boxes:
            return
        if x_error is None or y_error is None:
            applogger.warning("Error boxes need both x and y errors.")
            return
        from matplotlib.collections import PatchCollection
        from matplotlib.patches import Rectangle

        count = len(x_values)
        low_x, high_x = np.broadcast_to(x_error, (2, count))
        low_y, high_y = np.broadcast_to(y_error, (2, count))
        x_numbers = np.asarray(ax.convert_xunits(x_values), dtype=float)
        patches = [Rectangle((x - left, y - down), left + right, down + up)
                   for x, y, left, right, down, up in zip(x_numbers, y_values, low_x, high_x, low_y, high_y)]
        colour = kwargs.get("ecolor") or container.lines[2][0].get_color()[0]
        ax.add_collection(PatchCollection(patches, facecolor=colour, alpha=0.2, edgecolor="none"))

    def error_kwargs(self, base_kwargs: dict[str, Any]) -> dict[str, Any]:
        """Extract the errorbar-specific keywords from a renderer's kwargs."""
        return {
            name: base_kwargs[name]
            for name in self.ERROR_KWARGS
            if name in base_kwargs and base_kwargs[name] not in (None, "")
        }

    def palette_colors(self) -> list[Any]:
        """Return the active Matplotlib property-cycle colors.

        Keep colors in their native Matplotlib representation. Do not convert
        RGBA tuples to strings, because strings like ``"(1.0, 0.5, 0.0)"``
        are not valid Matplotlib color specifications.
        """
        colors = rcParams["axes.prop_cycle"].by_key().get("color", ["#1f77b4"])
        return list(colors)

    @staticmethod
    def cycle_value(prop: str, layer_index: int | None) -> Any:
        """The style's property cycle's *prop* at place *layer_index* (wrapping), None if it has no *prop*.

        None too without a place: a caller that does not say which series it
        draws keeps Matplotlib's own default.
        """
        if layer_index is None:
            return None
        values = list(rcParams["axes.prop_cycle"].by_key().get(prop) or [])
        return values[int(layer_index) % len(values)] if values else None

    #: Filled shapes (bars, histogram bins): the first series takes the style
    #: sheet's fill colour, ``patch.facecolor``, when the sheet sets one - a
    #: style can colour its bars apart from its points, JMP's grey-green bars
    #: beside its black dots. Left at Matplotlib's "C0" it is the first cycle
    #: colour anyway, so no other style changes.
    FILLS_FROM_STYLE: bool = False

    def series_color(self, style: dict[str, Any], layer_index: int = 0) -> Any:
        """Return an explicit style color or the rcParams cycle color."""
        style_color = str(style.get("color", "") or "").strip()
        if style_color:
            return style_color
        if self.FILLS_FROM_STYLE and layer_index == 0:
            face = matplotlib.rcParams.get("patch.facecolor")
            if isinstance(face, str) and not re.fullmatch(r"C\d+", face):
                return face
        palette = self.palette_colors()
        return palette[int(layer_index) % len(palette)]

    def series_linestyle(
        self, style: dict[str, Any], options: dict[str, Any], layer_index: int | None = None
    ) -> tuple[str | None, bool]:
        """Resolve a series' effective line style: value, and whether to draw one.

        A concrete style value - including "none", the explicit no-line
        choice - wins outright and is returned unchanged, exactly as before
        this method existed. A key that is simply absent keeps meaning "no
        line" too, for the same reason: two chart types (Scatter's marker-only
        default, in particular) already depend on that as their shape, and a
        long-missing key is not a person asking for anything.

        Only the DEFAULT sentinel - the "Default" entry in the Line style
        combo - means "I want whatever the axis or the style sheet says".
        That falls back to the axis' own ``linestyle`` option (set by the
        Function/Fit-style data operations, which want every series they
        add using the same linestyle), then to the style's property cycle
        when it has line styles - the one at the series' place,
        ``layer_index``, as :meth:`series_color` takes its colour - and
        finally to the active style sheet's ``lines.linestyle``, returned as
        ``(None, ...)`` so the caller omits the keyword rather than restating
        whatever rcParams says right now - a later style change should still
        take effect.

        Why the cycle is read here rather than left to Matplotlib: its own
        cycle moves one place per line drawn, not per series, and a series
        can draw two (its line and its rolling mean), so a journal style's
        line styles fell out of step with its colours.
        """
        raw = style.get("linestyle")
        if isinstance(raw, str) and raw.strip().lower() == DEFAULT:
            axis_value = options.get("linestyle")
            if isinstance(axis_value, str) and axis_value.strip():
                value = axis_value.strip()
                if value.lower() == "none":
                    return value, False
                return BaseAxisRenderer._linestyle_value(axis_value), True
            cycled = self.cycle_value("linestyle", layer_index)
            if cycled is not None:
                if isinstance(cycled, str):
                    if cycled.strip().lower() in ("", "none"):
                        return "None", False
                    return BaseAxisRenderer._linestyle_value(cycled), True
                return cycled, True  # a dash tuple, as Matplotlib holds it
            rc_value = str(rcParams.get("lines.linestyle", "-") or "").strip().lower()
            return None, rc_value not in ("", "none")

        value = str(raw or "").strip()
        if value.lower() not in ("", "none"):
            return BaseAxisRenderer._linestyle_value(str(raw)), True
        return value, value.lower() not in ("", "none")

    @staticmethod
    def _linestyle_value(text: str) -> Any:
        """A chosen line style as matplotlib takes it: a name as it is, a pattern ("..--", "(0, (5, 2))") as the
        tuple drawn, and None - the style's own line, not an error - for what cannot be drawn."""
        from app.plugin_api.charts.dashes import to_matplotlib

        return to_matplotlib(text.rstrip())  # a space at the end is not part of a pattern

    def series_marker(
        self,
        style: dict[str, Any],
        options: dict[str, Any],
        *,
        rcparam: str = "lines.marker",
        layer_index: int | None = None,
    ) -> tuple[str | None, bool]:
        """Resolve a series' effective marker: value, and whether to draw one.

        Mirrors :meth:`series_linestyle`. The Marker combo's "None" entry is
        the empty string, which is also what an absent key already reads as
        - both keep meaning "no marker", unchanged. Only the DEFAULT
        sentinel cascades through the axis' own ``marker`` option to the
        active style sheet.

        ``rcparam`` names which rcParam that last step reads: Matplotlib
        gives ``ax.scatter`` its own default, ``scatter.marker`` (usually
        ``"o"``), separate from the plain-line default ``lines.marker``
        (usually ``"None"``) - a caller drawing markers with ``scatter``
        rather than ``plot`` should pass ``"scatter.marker"`` so "Default"
        means what that call would draw on its own. Before it, as for the
        line style, the style's property cycle when it has markers: the one
        at the series' place, ``layer_index``.
        """
        raw = style.get("marker")
        if isinstance(raw, str) and raw.strip().lower() == DEFAULT:
            axis_value = options.get("marker")
            if isinstance(axis_value, str) and axis_value.strip():
                value = axis_value.strip()
                return (value if value.lower() == "none" else self._marker_value(value)), True
            cycled = self.cycle_value("marker", layer_index)  # the cycle's marker at the series' place
            if cycled is not None:
                if isinstance(cycled, str):
                    if cycled.strip().lower() in ("", "none"):
                        return "None", False
                    return self._marker_value(cycled), True
                return cycled, True  # a number (a tick marker) or a path, as Matplotlib holds it
            rc_value = str(rcParams.get(rcparam, "") or "").strip()
            return (None, False) if rc_value.lower() in ("", "none") else (None, True)

        value = str(raw or "").strip()
        if value and value.lower() != "none":
            return self._marker_value(value), True
        return value, value != ""

    @staticmethod
    def _marker_value(value: str) -> Any:
        """A chosen marker as the renderer takes it: a picture's "image:<name>" (charts.picture_markers), what
        matplotlib draws for a character, "$...$", a shape or a path, and None - the style's own marker, not an
        error - for what cannot be drawn."""
        from app.plugin_api.charts.markers import to_matplotlib
        from app.plugin_api.charts.picture_markers import is_picture

        return value if is_picture(value) else to_matplotlib(value)

    @staticmethod
    def literal_point_colours(values: Any) -> bool:
        """Whether a ``color`` column holds colour specs ("red", "#d62728") rather than numbers.

        What Outlier "Colour" writes: the colour of the rows it found, and
        nothing on the others, which keep the series' own colour.
        """
        from matplotlib.colors import is_color_like

        column = pd.Series(values)
        if pd.api.types.is_numeric_dtype(column.dtype):
            return False
        specs = [str(value).strip() for value in pd.unique(column.dropna()) if str(value).strip()]
        return bool(specs) and all(is_color_like(spec) for spec in specs)

    def is_discrete_integer_color(self, values: Any) -> bool:
        """True only when the color field dtype is integer.

        Integer color fields are treated as discrete category ids and mapped to
        the rcParams palette. Float color fields are continuous and must use the
        colormap path, even when their values happen to be whole numbers.
        """
        if isinstance(values, pd.Series):
            return bool(pd.api.types.is_integer_dtype(values.dtype))

        array = np.asarray(values)
        return bool(np.issubdtype(array.dtype, np.integer))

    def map_integer_colors_to_palette(self, values: Any, fallback_color: str = "") -> list[str]:
        """Map integer category ids to the active Matplotlib color cycle.

        The gather is done by NumPy rather than by a Python loop over the
        points: the index arithmetic - round, minus one, modulo the palette
        length - is the same three operations whether it runs once per point
        in Python or once over the whole array in C, and at 300 000 points
        that is 144 ms against 6.

        The lookup table is filled entry by entry on purpose. ``np.asarray``
        of a palette whose entries are RGBA tuples builds an (n, 4) array,
        not the flat array of objects the gather needs, and a style sheet is
        free to write its cycle either way.
        """
        numeric = np.asarray(to_numbers(values), dtype=float)
        palette = self.palette_colors()
        fallback = fallback_color or palette[0]

        # The fallback is the table's last entry rather than a masked
        # assignment afterwards: a colour is a string in one style sheet and
        # a three- or four-tuple in the next, and assigning a tuple into
        # masked slots of an object array broadcasts it element by element.
        # As a table entry it is one object, whatever it is made of.
        lookup = np.empty(len(palette) + 1, dtype=object)
        for index, color in enumerate(palette):
            lookup[index] = color
        lookup[len(palette)] = fallback

        finite = np.isfinite(numeric)
        indices = np.full(numeric.shape, len(palette), dtype=np.intp)
        indices[finite] = (np.rint(numeric[finite]).astype(np.intp) - 1) % len(palette)

        return lookup[indices].tolist()

    def map_continuous_colors_to_cmap(
        self,
        values: Any,
        *,
        cmap_name: str = "viridis",
        fallback_color: str = "",
    ) -> np.ndarray:
        """Map continuous numeric values to RGBA rows from a colormap.

        Returns an ``(n, 4)`` float array, which is what Matplotlib wants
        anywhere a per-point colour is accepted, and what a Colormap
        produces when called with an array. It used to call ``cmap(value)``
        once per point and build a Python list of RGBA tuples: the same
        normalisation and lookup, done n times in Python instead of once in
        C, at 2 076 ms per 300 000 points against 8.

        Non-finite values have no place on the scale and take
        *fallback_color* instead - as before, only resolved to RGBA so it
        can sit in the same array.
        """
        numeric = np.asarray(to_numbers(values), dtype=float)
        palette = self.palette_colors()
        fallback = to_rgba(fallback_color or palette[0])  # pyright: ignore[reportArgumentType]
        finite = np.isfinite(numeric)

        if not finite.any():
            return np.tile(np.asarray(fallback, dtype=float), (numeric.size, 1))

        low = float(numeric[finite].min())
        high = float(numeric[finite].max())
        span = high - low

        # 0.5 for the non-finite entries too: they are overwritten below, and
        # a NaN reaching the colormap would come back as its "bad" colour
        # rather than as the fallback that was asked for.
        normalized = np.full(numeric.shape, 0.5, dtype=float)
        if span != 0.0:
            np.divide(numeric - low, span, out=normalized, where=finite)

        mapped = np.asarray(colormaps.get_cmap(cmap_name)(normalized), dtype=float)
        mapped[~finite] = fallback
        return mapped

    def color_sequence_from_values(
        self,
        values: Any,
        *,
        fallback_color: str = "",
        cmap_name: str = "viridis",
    ) -> Any:
        """Return one colour per row: colour names are themselves, integers use the palette, floats a cmap.

        Two representations, because the two paths have different natural
        ones: a list of the palette's own colour specs for category ids, and
        an ``(n, 4)`` RGBA array for continuous values. Matplotlib accepts
        either wherever a colour sequence goes.

        A caller must therefore not ask a result for its truth value -
        ``if colors:`` raises on an array - and must compare two colours
        with ``np.array_equal`` rather than ``!=``. Both are ``len()``-able
        and indexable, which is all the drawing code needs.
        """
        if self.is_discrete_integer_color(values):
            return self.map_integer_colors_to_palette(values, fallback_color)
        if self.literal_point_colours(values):
            # "red", "#d62728": each row its own; an empty or missing one the series' colour.
            own = fallback_color or "C0"
            return [own if pd.isna(value) or not str(value).strip() else str(value).strip() for value in values]
        return self.map_continuous_colors_to_cmap(
            values,
            cmap_name=cmap_name,
            fallback_color=fallback_color,
        )

    @staticmethod
    def point_marks(df: SeriesFrame) -> pd.Series | None:
        """The colour column when it marks some rows and not others: each marked row's colour, NaN elsewhere.

        A scatter colours every point from it anyway. A chart that draws no point per row - a box plot, a
        histogram - takes a colour on every row as its own, but a colour on some rows only as marking those
        rows (the outliers Outliers coloured), and draws them apart in their colour.
        """
        if "color" not in df.columns:
            return None
        raw = pd.Series(df["color"])
        marks = raw.where(raw.notna() & (raw.astype(str).str.strip() != ""))
        valid = marks.dropna().map(is_color_like)
        marks = marks.where(valid.reindex(marks.index, fill_value=False))
        count = int(marks.notna().sum())
        return marks if 0 < count < len(marks) else None

    def first_color_from_values(
        self,
        values: Any,
        *,
        fallback_color: str = "",
        cmap_name: str = "viridis",
    ) -> Any:
        """Return the first resolved color from a color column."""
        colors = self.color_sequence_from_values(
            values,
            fallback_color=fallback_color,
            cmap_name=cmap_name,
        )
        if not len(colors):  # len(), not truthiness: colors may be an array
            return fallback_color

        first = colors[0]
        # A tuple, not the array's row: this is a *single* colour, and it
        # travels to call sites that test it with `if color:` - which raises
        # on a four-element array. One row is one tuple, so keeping the type
        # the continuous path has always returned costs nothing.
        return tuple(float(channel) for channel in first) if isinstance(
            first, np.ndarray
        ) else first
