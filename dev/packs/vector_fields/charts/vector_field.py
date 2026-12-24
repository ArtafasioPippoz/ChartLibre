"""Two ways to draw a vector field: arrows at the samples, or the flow.

Both read the same four roles - ``x``, ``y``, ``u``, ``v``: a position and a
vector at it, which is what a measured or simulated field is. The third
member of the family, ``BarbsAxisRenderer``, already lives in
``app/charts/area.py`` and reads them identically; barbs encode magnitude in
flags rather than in length, which is what meteorology wants and physics
usually does not.

The two here differ in what they demand of the sampling, and the difference
is not cosmetic:

``Quiver``
    One arrow per row, wherever the rows happen to be. Nothing is assumed
    about the layout, so a field measured at scattered stations draws.

``Stream Plot``
    Integrates streamlines *through* the field, which means Matplotlib has
    to interpolate between samples - and its implementation can only do that
    on a rectangular grid with evenly spaced x and y. Rows that are not such
    a grid are refused with a message naming Quiver, the same way the
    gridded contour and surface renderers name their scattered
    counterparts (see app/plugin_api/charts/grids.py). Anything else would mean
    inventing the values between the samples and drawing streamlines
    through data nobody measured.

Neither inherits ``ScatterAxisRenderer``: a scatter reads x and y and draws
one mark per row, and a field reads four columns and draws an arrow whose
*direction* is the data. What is shared is the appearance vocabulary, and
that comes from ``kwarg_spec`` directly rather than from another renderer.
"""
from __future__ import annotations

from typing import Any, ClassVar

import numpy as np
from matplotlib import colormaps, rcParams
from matplotlib.colors import Normalize
from matplotlib.patches import FancyArrow

from app.data.series_frame import SeriesFrame
from app.utils.logger import applogger
from app.plugin_api.charts import point_labels
from app.plugin_api.charts.base import (
    ARTIST_KWARGS,
    CMAP_KWARGS,
    BaseAxisRenderer,
    SeriesData,
    merge,
    pick,
)
from app.plugin_api.charts.grids import pivot_to_grid
from app.utils.coercion import column_of, to_numbers

#: The appearance keywords every field renderer here forwards. Deliberately
#: not the scatter's whole set: a colour cycle and error bars mean nothing to
#: an arrow whose colour comes from its own magnitude.
_FIELD_KWARGS: dict[str, Any] = pick(
    ARTIST_KWARGS, "alpha", "label", "zorder", "visible", "rasterized", "picker"
)

#: Even spacing, judged relatively: floating-point coordinates that came out
#: of a database round-trip are never exactly equal, and 1e-6 of the mean
#: step is far tighter than any real sampling irregularity.
_EVEN_SPACING_TOLERANCE: float = 1e-6


def _field_columns(df: SeriesFrame) -> tuple[np.ndarray, ...]:
    """Return x, y, u, v as float arrays, unparseable entries as NaN."""
    return tuple(
        to_numbers(column_of(df, role)).to_numpy(dtype=float)
        for role in ("x", "y", "u", "v")
    )


def _finite_field(df: SeriesFrame) -> tuple[np.ndarray, ...] | None:
    """Return the rows where all four of x, y, u and v are finite."""
    columns = _field_columns(df)
    mask = np.logical_and.reduce([np.isfinite(column) for column in columns])
    if not mask.any():
        return None
    return tuple(column[mask] for column in columns)


def _is_evenly_spaced(values: np.ndarray) -> bool:
    """True when *values* are a regular sequence, within a relative tolerance."""
    if values.size < 2:
        return False
    steps = np.diff(values)
    mean_step = float(np.mean(steps))
    if mean_step == 0.0:
        return False
    return bool(
        np.allclose(steps, mean_step, rtol=_EVEN_SPACING_TOLERANCE, atol=0.0)
    )


class QuiverAxisRenderer(BaseAxisRenderer):
    """An arrow per sample: direction as angle, magnitude as length.

    Role columns:
        x, y, u, v   required. Position, then the vector's two components at
                     it. Rows with a non-finite value in any of the four are
                     dropped - an arrow needs all four to exist.
    """

    Name: str = "Quiver"
    WhenToUse: str = "Use it to show direction and strength at each point of a vector field."
    Category: str = "Gridded data"
    Description: str = (
        "An arrow at each sample showing a vector field's direction and "
        "magnitude, read from u and v components. Draws wherever the samples "
        "are; use Stream Plot for the flow through an even grid."
    )
    Link: str = "https://matplotlib.org/stable/plot_types/arrays/quiver.html"

    RequiredRoles: ClassVar[list[str]] = ["x", "y", "u", "v"]
    #: A fifth column colours the arrows through the colormap - wind speed,
    #: vorticity, error magnitude - which is the usual reason a quiver plot
    #: is preferred to barbs.
    OptionalRoles: ClassVar[list[str]] = ["color", "width", "label"]

    Kwargs: ClassVar[dict[str, Any]] = merge(
        _FIELD_KWARGS,
        pick(CMAP_KWARGS, "cmap", "norm", "vmin", "vmax"),
        {
            "scale": {
                "default": None,
                "type": float,
                "min": 0.0,
                "group": "Arrows",
                "description": (
                    "Data units per arrow length unit. Larger makes the "
                    "arrows shorter. Empty lets Matplotlib choose from the "
                    "data, which is right until two axes have to be compared."
                ),
            },
            "width": {
                "default": None,
                "type": float,
                "min": 0.0,
                "max": 1.0,
                "step": 0.001,
                "decimals": 4,
                "group": "Arrows",
                "description": "Shaft width, as a fraction of the axis width.",
            },
            "headwidth": {
                "default": 3.0,
                "type": float,
                "min": 0.0,
                "max": 20.0,
                "step": 0.5,
                "group": "Arrows",
                "description": "Head width, in multiples of the shaft width.",
            },
            "headlength": {
                "default": 5.0,
                "type": float,
                "min": 0.0,
                "max": 20.0,
                "step": 0.5,
                "group": "Arrows",
                "description": "Head length, in multiples of the shaft width.",
            },
            "pivot": {
                "default": "tail",
                "type": ["tail", "mid", "middle", "tip"],
                "group": "Arrows",
                "description": (
                    "Which part of the arrow sits on the sample point. "
                    "\"mid\" centres it, which reads better on a dense grid."
                ),
            },
            "color": {
                "default": None,
                "type": str,
                "kind": "color",
                "group": "Appearance",
                "description": (
                    "One colour for every arrow. Ignored when a color role "
                    "column is mapped, which colours them individually."
                ),
            },
        },
    )

    Options: ClassVar[dict[str, Any]] = {
        **point_labels.LABEL_OPTIONS,
        "key_length": {"default": None, "type": float, "min": 0.0, "group": "Key arrow",
                       "description": "A sample arrow this long above the axes, to read the lengths by. Empty: none."},
        "key_label": {"default": None, "type": str, "group": "Key arrow",
                      "description": "What the sample arrow says, e.g. 2 m/s. Empty: its length."},
    }

    def _draw_wide_arrows(self, ax: Any, sd: SeriesData, field: tuple[np.ndarray, ...], magnitudes: Any,
                          kwargs: dict[str, Any]) -> None:
        """Arrows from (x, y) to (x + u, y + v), each as wide as its "width": quiver has one width for all."""
        columns = _field_columns(sd.df)
        mask = np.logical_and.reduce([np.isfinite(column) for column in columns])
        widths = to_numbers(column_of(sd.df, "width")).to_numpy(dtype=float)[mask]
        if magnitudes is not None:
            norm = Normalize(kwargs.get("vmin"), kwargs.get("vmax"))
            colours = colormaps[kwargs.get("cmap") or rcParams["image.cmap"]](norm(magnitudes))
        else:
            colours = [kwargs.get("color") or "C0"] * len(widths)
        for (x, y, u, v), width, colour in zip(zip(*field), widths, colours):
            if not (np.isfinite(width) and width > 0):
                continue
            ax.add_patch(FancyArrow(x, y, u, v, width=width, length_includes_head=True,
                                    head_width=max(2.5 * width, 0.02), color=colour, alpha=kwargs.get("alpha")))
        ax.autoscale_view()

    def _draw_key(self, ax: Any, arrows: Any, options: dict[str, Any]) -> None:
        """One key for the axis, above its right end."""
        length = float(self.opt("key_length", options) or 0.0)
        if length <= 0 or any(type(artist).__name__ == "QuiverKey" for artist in ax.get_children()):
            return
        label = str(self.opt("key_label", options) or f"{length:g}")
        ax.quiverkey(arrows, 0.85, 1.03, length, label, labelpos="E", coordinates="axes")

    def render_axis(
        self,
        ax: Any,
        series: list[SeriesData],
        options: dict[str, Any] | None = None,
    ) -> None:
        axis_options = options or {}
        base_kwargs = self.get_kwargs(axis_options)

        for sd in series:
            style = dict(sd.style or {})
            if not style.get("visible", True) or not self.ensure_required_roles(sd.df):
                continue

            finite = _finite_field(sd.df)
            if finite is None:
                applogger.info("Series '%s' skipped: no finite vectors.", sd.name)
                continue
            x, y, u, v = finite
            keep = np.isfinite(np.column_stack(_field_columns(sd.df))).all(axis=1)
            point_labels.draw(ax, (x, y), point_labels.texts(sd.df, keep),
                              lambda key: self.opt(key, axis_options), name=sd.name)

            kwargs = dict(base_kwargs)
            magnitudes = self._magnitudes(sd, x.size)
            if magnitudes is not None:
                # Positional, not a keyword: quiver's fifth positional
                # argument *is* the colour array, and passing both it and
                # ``color`` is what Matplotlib refuses.
                kwargs.pop("color", None)

            if "width" in sd.df.columns:
                self._draw_wide_arrows(ax, sd, (x, y, u, v), magnitudes, kwargs)
                continue

            try:
                if magnitudes is not None:
                    arrows = ax.quiver(x, y, u, v, magnitudes, **kwargs)
                else:
                    kwargs.pop("cmap", None)
                    kwargs.pop("norm", None)
                    kwargs.pop("vmin", None)
                    kwargs.pop("vmax", None)
                    arrows = ax.quiver(x, y, u, v, **kwargs)
                self._draw_key(ax, arrows, axis_options)
            except Exception:
                applogger.exception("Quiver failed to draw series '%s'.", sd.name)

        self.apply_annotations(ax, axis_options)

    def _magnitudes(self, sd: SeriesData, expected: int) -> np.ndarray | None:
        """Return the mapped colour column, aligned to the finite rows.

        None when no colour column was mapped, or when it has been left with
        a different number of finite rows than the vectors have: colouring
        the wrong arrows is worse than colouring none of them.
        """
        if "color" not in sd.df.columns:
            return None

        columns = _field_columns(sd.df)
        mask = np.logical_and.reduce([np.isfinite(column) for column in columns])
        values = to_numbers(column_of(sd.df, "color")).to_numpy(dtype=float)
        values = values[mask]
        if values.size != expected or not np.isfinite(values).all():
            applogger.info(
                "Series '%s': the color column does not line up with the "
                "vectors, so the arrows are drawn in one colour.",
                sd.name,
            )
            return None
        return values


class StreamAxisRenderer(BaseAxisRenderer):
    """Streamlines traced through a vector field sampled on an even grid.

    Role columns:
        x, y, u, v   required, and the x/y positions must form a rectangular
                     grid with even spacing in each direction - see the
                     module docstring for why that is a demand and not a
                     preference.
    """

    Name: str = "Stream Plot"
    WhenToUse: str = "Use it to show the overall flow of a vector field on a regular grid."
    Category: str = "Gridded data"
    Description: str = (
        "Streamlines traced through a vector field, for seeing where a flow "
        "goes rather than what it does at each sample. Needs an evenly "
        "spaced grid; use Quiver for scattered samples."
    )
    Link: str = "https://matplotlib.org/stable/plot_types/arrays/streamplot.html"

    RequiredRoles: ClassVar[list[str]] = ["x", "y", "u", "v"]
    OptionalRoles: ClassVar[list[str]] = []

    #: Streamlines from two fields over one set of axes cross each other and
    #: mean nothing; the second is reported and skipped.
    MaxSeries: int | None = 1

    Kwargs: ClassVar[dict[str, Any]] = merge(
        pick(_FIELD_KWARGS, "zorder"),
        pick(CMAP_KWARGS, "cmap", "norm"),
        {
            "density": {
                "default": 1.0,
                "type": float,
                "min": 0.1,
                "max": 10.0,
                "step": 0.1,
                "group": "Streamlines",
                "description": (
                    "How closely the streamlines are seeded. Raise it for a "
                    "denser picture of the flow, at the cost of drawing time."
                ),
            },
            "linewidth": {
                "default": None,
                "type": float,
                "min": 0.0,
                "max": 10.0,
                "step": 0.1,
                "group": "Streamlines",
                "description": "Streamline width. Empty uses the style's lines.linewidth.",
            },
            "color": {
                "default": None,
                "type": str,
                "kind": "color",
                "group": "Appearance",
                "description": (
                    "One colour for every streamline. Empty colours them by "
                    "the field's own magnitude through the colormap, which is "
                    "what makes a stream plot readable."
                ),
            },
            "arrowsize": {
                "default": 1.0,
                "type": float,
                "min": 0.0,
                "max": 10.0,
                "step": 0.1,
                "group": "Streamlines",
                "description": "Size of the direction arrows along each line.",
            },
            "broken_streamlines": {
                "default": True,
                "type": bool,
                "group": "Streamlines",
                "description": (
                    "Let a streamline stop when it comes too close to "
                    "another. Turning this off draws every line to the edge "
                    "of the field, which is denser and slower."
                ),
            },
        },
    )

    def render_axis(
        self,
        ax: Any,
        series: list[SeriesData],
        options: dict[str, Any] | None = None,
    ) -> None:
        axis_options = options or {}
        sd = self.single_series(
            series, reason="streamlines from two fields cross and mean nothing"
        )
        if sd is None:
            return
        grid = self._field_grid(sd)
        if grid is None:
            return
        x_axis, y_axis, u_grid, v_grid = grid

        kwargs = self.get_kwargs(self.merge_style(axis_options, sd.style or {}))
        colour = str(kwargs.pop("color", "") or "").strip()
        if colour:
            kwargs["color"] = colour
            kwargs.pop("cmap", None)
            kwargs.pop("norm", None)
        else:
            # The field's own magnitude, which is what a stream plot is
            # usually read for: where it speeds up and where it stalls.
            kwargs["color"] = np.hypot(u_grid, v_grid)
            kwargs.setdefault("cmap", rcParams["image.cmap"])

        try:
            ax.streamplot(x_axis, y_axis, u_grid, v_grid, **kwargs)
        except Exception:
            applogger.exception("Stream Plot failed to draw series '%s'.", sd.name)

        self.apply_annotations(ax, axis_options)

    def _field_grid(
        self, sd: SeriesData
    ) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray] | None:
        """Return (x axis, y axis, U, V), or None with a message saying why.

        Pivoted twice rather than once because ``pivot_to_grid`` answers "are
        these rows a grid?" for one value column at a time; u and v are
        sampled at the same points, so the second pivot is a formality that
        keeps the grid test in one place instead of half here.
        """
        u_grid = pivot_to_grid(sd.df, z_role="u")
        v_grid = pivot_to_grid(sd.df, z_role="v")
        if u_grid is None or v_grid is None:
            applogger.error(
                "Stream Plot needs the samples on a complete x/y grid: every "
                "x value paired with every y value exactly once. Use "
                "'Quiver' for a field measured at scattered points.",
            )
            return None

        x_mesh, y_mesh, u_values = u_grid
        _x, _y, v_values = v_grid
        x_axis = x_mesh[0, :]
        y_axis = y_mesh[:, 0]

        if not (_is_evenly_spaced(x_axis) and _is_evenly_spaced(y_axis)):
            applogger.error(
                "Stream Plot needs evenly spaced x and y values: it "
                "interpolates between the samples, and Matplotlib can only "
                "do that on a regular grid. Use 'Quiver' to draw the samples "
                "themselves.",
            )
            return None

        # A NaN never reaches here - it leaves the rows one short of a
        # complete grid, and pivot_to_grid has already refused them above.
        # An infinity does: it is a number as far as the pivot is concerned,
        # and streamplot draws nothing at all when it meets one. Read as no
        # flow, which is the honest reading of a sample that overflowed.
        u_values = np.where(np.isfinite(u_values), u_values, 0.0)
        v_values = np.where(np.isfinite(v_values), v_values, 0.0)
        return x_axis, y_axis, u_values, v_values
