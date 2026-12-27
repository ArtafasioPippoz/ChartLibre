"""3D renderers: two surfaces, a point cloud, and a line.

Two shapes of input, two Matplotlib functions - the same split the contour
renderers (app/charts/contour.py) are built around, and for the same
reason: a grid and a scattered cloud need genuinely different drawing
calls, not one call fed differently-shaped arrays.  The decision itself -
is this actually a grid? - is shared with them, in app/plugin_api/charts/grids.py.

``SurfaceAxisRenderer`` pivots x/y/z rows into a regular grid and draws
``Axes.plot_surface``, for data sampled at every combination of some set of
x values and some set of y values - equispaced or not, as long as it is a
complete grid.  ``TriSurfaceAxisRenderer`` skips the pivot and triangulates
the raw points with ``Axes.plot_trisurf`` instead, which is what scattered,
non-gridded x/y/z needs - see
https://matplotlib.org/stable/gallery/mplot3d/surface3d.html and
https://matplotlib.org/stable/gallery/mplot3d/trisurf3d.html.

``Scatter3DAxisRenderer`` draws the points themselves rather than a skin
over them, for a cloud whose shape - clusters, a plane, an outlier - is the
reading, and for data too sparse or too noisy for a surface to be honest
about.

``Line3DAxisRenderer`` connects the points in row order instead of either -
a trajectory or a parametric curve, where *which point comes after which*
is the reading, not the cloud's shape or a skin over it. The scattered
renderer sorts nothing and pivots nothing, on purpose: unlike a surface or
a cloud, a curve's row order is data, usually the time or parameter each
point was sampled at, and reordering it would draw a different curve.

All four request a 3D axes through ``options["projection"] = "3d"``, returned by
create_chart_dialog.py's per-chart-type axis defaults;
render_figure.py's _subplot_kwargs_for_axis already reads a generic
"projection" option for every renderer, so nothing about axis creation had to
change for 3D support.
"""
from __future__ import annotations

from typing import Any, ClassVar

import numpy as np
from matplotlib import colormaps, rcParams
from matplotlib.colors import LightSource, is_color_like, to_rgba

from app.utils.logger import applogger
from app.plugin_api.charts import point_labels
from app.plugin_api.charts.base import (
    ARTIST_KWARGS,
    CMAP_KWARGS,
    LINE_KWARGS,
    VIEW_OPTIONS,
    BaseAxisRenderer,
    SeriesArtistTags,
    SeriesData,
    merge,
    pick,
)
from app.plugin_api.charts.grids import finite_xyz, pivot_to_grid
from app.utils.coercion import column_of, to_numbers


def _surface_kwargs(renderer: BaseAxisRenderer, options: dict[str, Any]) -> dict[str, Any]:
    """Return the keywords to forward, with the style's colormap applied.

    Nothing to remove - Options never reaches here.  The colormap is the one
    decision made in code rather than in the schema: a surface is always
    colour-mapped, so an unset cmap falls back to the style's ``image.cmap``
    rather than leaving Matplotlib to draw one flat colour.  Which map is the
    style's to say; that there is one is the renderer's.
    """
    kwargs = renderer.get_kwargs(options)
    kwargs.setdefault("cmap", rcParams["image.cmap"])
    return kwargs



def _drawable_marker(kwargs: dict[str, Any]) -> None:
    """Turn kwargs' marker into what matplotlib takes, or drop it.

    A character ("☺"), "$...$" or "(5, 1, 0)" is kept as typed; not drawable
    (or a picture, which 3D axes do not draw) leaves matplotlib's default.
    """
    if "marker" not in kwargs:
        return
    from app.plugin_api.charts.markers import to_matplotlib

    text = str(kwargs["marker"]).strip()
    marker = None if text.startswith("image:") else to_matplotlib(text)
    if marker is None:
        kwargs.pop("marker")
    else:
        kwargs["marker"] = marker

#: How contours are asked for, over the surface or projected on the walls.
CONTOUR_OPTIONS: dict[str, Any] = {
    "walls": {"default": "none", "type": ["none", "contour", "filled contour"], "group": "Contours",
              "description": "Contours projected on the floor and the two back walls of the box."},
    "levels": {"default": 10, "type": int, "min": 2, "max": 100, "group": "Contours",
               "description": "How many contour levels."},
}


def _draw_walls(ax: Any, kind: str, contour: Any, filled: Any, data: tuple[np.ndarray, ...], levels: int,
                cmap: str) -> None:
    """Contours of *data* (x, y, z) flattened on the floor and the back walls, the box widened to hold them."""
    if kind not in ("contour", "filled contour"):
        return
    draw = filled if kind == "filled contour" else contour
    limits = []
    for values in data:
        low, high = float(np.nanmin(values)), float(np.nanmax(values))
        pad = 0.25 * ((high - low) or 1.0)
        limits.append((low - pad, high + pad))
    for zdir, offset in (("z", limits[2][0]), ("x", limits[0][0]), ("y", limits[1][1])):
        draw(*data, zdir=zdir, offset=offset, levels=levels, cmap=cmap)
    ax.set_xlim(*limits[0])
    ax.set_ylim(*limits[1])
    ax.set_zlim(*limits[2])


class SurfaceAxisRenderer(BaseAxisRenderer):
    """Surface plot over a regular x/y grid.

    Role columns:
        x, y, z   required.  Every (x, y) combination present must appear
                  exactly once - a complete Cartesian product of the
                  distinct x and y values, at any spacing. A row missing
                  from that product leaves a hole in the surface; renders
                  nothing and logs an error instead of guessing a value for
                  it, since a wrong-but-present point looks like real data.
    """

    Name: str = "Surface Plot"
    WhenToUse: str = "Use it to show the shape of z = f(x, y) on a regular grid."
    Category: str = "3D and volumetric data"
    Description: str = "3D surface over a regular x/y grid."
    Keywords: str = "superficie 3d response surface superficie di risposta"
    Goals: ClassVar[list[str]] = ["explain"]
    Link: str = "https://matplotlib.org/stable/gallery/mplot3d/surface3d.html"

    RequiredRoles: ClassVar[list[str]] = ["x", "y", "z"]
    OptionalRoles: ClassVar[list[str]] = []

    #: Two surfaces sharing one set of axes occlude each other.
    MaxSeries: int | None = 1

    #: Forwarded verbatim to ``plot_surface``.
    Kwargs: ClassVar[dict[str, Any]] = merge(
        pick(CMAP_KWARGS, "cmap"),
        pick(ARTIST_KWARGS, "alpha"),
        {
            "cmap": {
                "description": (
                    "Colormap the surface height is mapped through. From the "
                    "style's image.cmap when unset - a surface is always "
                    "colour-mapped, but which map is the style's to say."
                ),
            },
            "alpha": {"description": "Surface opacity."},
            "edgecolor": {
                "default": None,
                "type": str,
                "kind": "color",
                "group": "Appearance",
                "description": "Face outline colour. Leave empty for no visible mesh.",
            },
            "linewidth": {
                # Deliberately 0.0 rather than left to patch.linewidth: a mesh
                # over a dense grid is a black rectangle, so this renderer
                # overrules the style on purpose and says so.
                "default": 0.0,
                "type": float,
                "min": 0.0,
                "max": 5.0,
                "step": 0.1,
                "group": "Appearance",
                "description": "Face outline width. 0 draws no mesh.",
            },
            "antialiased": {
                "default": True,
                "type": bool,
                "group": "Appearance",
                "description": "Antialias the surface edges.",
            },
            "rstride": {
                "default": 1,
                "type": int,
                "min": 0,
                "max": 100,
                "group": "Sampling",
                "description": "Draw every Nth row of the grid. Raise this on a large grid to keep rendering fast.",
            },
            "cstride": {
                "default": 1,
                "type": int,
                "min": 0,
                "max": 100,
                "group": "Sampling",
                "description": "Draw every Nth column of the grid.",
            },
        },
    )

    #: Read here and never forwarded: the mask reshapes the data before it is
    #: drawn, and the camera is set on the axes afterwards.
    Options: ClassVar[dict[str, Any]] = merge(
        VIEW_OPTIONS,
        CONTOUR_OPTIONS,
        {
            "draw": {
                "default": "surface",
                "type": ["surface", "wireframe", "contour", "filled contour"],
                "group": "Appearance",
                "description": "What is drawn of z: faces, the grid's lines, or its levels. A stride of 0 "
                               "leaves out a wireframe's lines in that direction.",
            },
            "checker": {"default": "", "type": str, "group": "Appearance",
                        "description": "Two colours, e.g. 'gold, royalblue': the faces as a chequerboard."},
            "hillshade": {"default": False, "type": bool, "group": "Appearance",
                          "description": "Light the surface from one side, as a relief map."},
            "extend3d": {"default": False, "type": bool, "group": "Contours",
                         "description": "Each contour line stretched into a ribbon."},
            "circular_mask": {
                "default": False,
                "type": bool,
                "group": "Mask",
                "description": "Blank out the grid outside a circular boundary centred on the data - a wafer-shaped surface instead of a rectangular one.",
            },
            "mask_radius": {
                "default": None,
                "type": float,
                "min": 0.0,
                "group": "Mask",
                "description": "Radius of the circular mask, in x/y data units. Defaults to half the shorter grid extent when empty.",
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
            series, reason="two surfaces on one set of axes occlude each other"
        )
        if sd is None:
            return
        merged = self.merge_style(axis_options, sd.style or {})
        grid = pivot_to_grid(sd.df, gaps=True)
        if grid is None:
            applogger.error(
                "Surface Plot needs a complete grid: every x value paired "
                "with every y value exactly once. Use 'Surface Plot "
                "(Scattered)' for data that is not on a regular grid.",
            )
            return

        x_grid, y_grid, z_grid = grid
        if bool(self.opt("circular_mask", merged)):
            z_grid = self._apply_circular_mask(x_grid, y_grid, z_grid, merged)

        kwargs = _surface_kwargs(self, merged)
        draw = str(self.opt("draw", merged) or "surface")
        cmap, levels = kwargs["cmap"], int(self.opt("levels", merged) or 10)
        if draw == "wireframe":
            line = {key: kwargs[key] for key in ("alpha", "rstride", "cstride") if kwargs.get(key) is not None}
            ax.plot_wireframe(x_grid, y_grid, z_grid, color=self.series_color(sd.style or {}, 0),
                              linewidth=float(kwargs.get("linewidth") or 0.8), **line)
        elif draw == "contour":
            ax.contour(x_grid, y_grid, z_grid, levels=levels, cmap=cmap, extend3d=bool(self.opt("extend3d", merged)))
        elif draw == "filled contour":
            ax.contourf(x_grid, y_grid, z_grid, levels=levels, cmap=cmap)
        else:
            faces = self._face_colours(z_grid, str(self.opt("checker", merged) or ""),
                                       bool(self.opt("hillshade", merged)), cmap)
            if faces is not None:
                kwargs = {key: value for key, value in kwargs.items() if key not in ("cmap", "color")}
                kwargs.update(facecolors=faces, shade=False)
            ax.plot_surface(x_grid, y_grid, z_grid, **kwargs)
        _draw_walls(ax, str(self.opt("walls", merged) or "none"), ax.contour, ax.contourf, (x_grid, y_grid, z_grid),
                    levels, cmap)

        self.apply_view(ax, axis_options)

        self.apply_annotations(ax, axis_options)

    @staticmethod
    def _face_colours(z_grid: np.ndarray, checker: str, hillshade: bool, cmap: str) -> np.ndarray | None:
        """A colour per face for a chequerboard or a lit relief; None for the colormap by height."""
        names = [name.strip() for name in checker.split(",") if name.strip()]
        if len(names) == 2 and all(map(is_color_like, names)):
            colours = np.array([to_rgba(name) for name in names])
            return colours[np.indices(z_grid.shape).sum(axis=0) % 2]
        if checker.strip():
            applogger.warning("Surface Plot: 'checker' wants two colours, not %r.", checker)
        if hillshade:
            return LightSource(270, 45).shade(z_grid, cmap=colormaps[cmap], vert_exag=0.1, blend_mode="soft")
        return None

    def _apply_circular_mask(
        self,
        x_grid: np.ndarray,
        y_grid: np.ndarray,
        z_grid: np.ndarray,
        options: dict[str, Any],
    ) -> np.ndarray:
        center_x = float((x_grid.min() + x_grid.max()) / 2.0)
        center_y = float((y_grid.min() + y_grid.max()) / 2.0)
        radius_option = self.opt("mask_radius", options)
        if radius_option is not None and radius_option != "":
            radius = float(str(radius_option))
        else:
            radius = min(
                (x_grid.max() - x_grid.min()) / 2.0,
                (y_grid.max() - y_grid.min()) / 2.0,
            )

        distance = np.hypot(x_grid - center_x, y_grid - center_y)
        masked = z_grid.copy()
        masked[distance > radius] = np.nan
        return masked


class TriSurfaceAxisRenderer(BaseAxisRenderer):
    """Surface plot over scattered, non-gridded x/y/z points.

    Role columns:
        x, y, z   required, one point per row - any layout, no grid needed.

    Triangulates the x/y points with Matplotlib's own Delaunay triangulation
    and shades each triangular face by z, which is honest about what is
    actually known between measured points in a way that interpolating onto
    a grid first would not be.
    """

    Name: str = "Surface Plot (Scattered)"
    WhenToUse: str = "Use it to show a surface from points that are not on a grid."
    Category: str = "3D and volumetric data"
    Description: str = "3D triangulated surface for scattered (non-gridded) x/y/z data."
    Link: str = "https://matplotlib.org/stable/gallery/mplot3d/trisurf3d.html"

    RequiredRoles: ClassVar[list[str]] = ["x", "y", "z"]
    OptionalRoles: ClassVar[list[str]] = []

    #: Two surfaces sharing one set of axes occlude each other.
    MaxSeries: int | None = 1

    #: The gridded renderer's, without the two grid-only sampling keywords:
    #: ``plot_trisurf`` walks triangles, not rows and columns.
    Kwargs: ClassVar[dict[str, Any]] = {
        key: value
        for key, value in SurfaceAxisRenderer.Kwargs.items()
        if key not in ("rstride", "cstride")
    }
    Kwargs["linewidth"] = {
        **dict(Kwargs["linewidth"]),  # pyright: ignore[reportArgumentType]
        # Not 0.0 here: the triangles of a scattered surface are the reading,
        # and a faint mesh is what shows where the data actually was.
        "default": 0.2,
        "description": "Triangle outline width.",
    }
    Kwargs["edgecolor"] = {
        **dict(Kwargs["edgecolor"]),  # pyright: ignore[reportArgumentType]
        "description": "Triangle outline colour. Leave empty for no visible mesh.",
    }

    #: No mask: it blanks cells of a grid, and there is no grid here.
    Options: ClassVar[dict[str, Any]] = merge(
        VIEW_OPTIONS,
        CONTOUR_OPTIONS,
        {"draw": {"default": "surface", "type": ["surface", "contour", "filled contour"], "group": "Appearance",
                  "description": "What is drawn of z: faces, or its levels over the triangulation."}},
    )

    def render_axis(
        self,
        ax: Any,
        series: list[SeriesData],
        options: dict[str, Any] | None = None,
    ) -> None:
        axis_options = options or {}
        sd = self.single_series(
            series, reason="two surfaces on one set of axes occlude each other"
        )
        if sd is None:
            return
        merged = self.merge_style(axis_options, sd.style or {})
        x, y, z = finite_xyz(sd.df)
        if x.size < 3:
            applogger.error(
                "Surface Plot (Scattered) needs at least 3 points to "
                "triangulate.",
            )
            return

        kwargs = _surface_kwargs(self, merged)
        draw = str(self.opt("draw", merged) or "surface")
        cmap, levels = kwargs["cmap"], int(self.opt("levels", merged) or 10)
        if draw == "contour":
            ax.tricontour(x, y, z, levels=levels, cmap=cmap)
        elif draw == "filled contour":
            ax.tricontourf(x, y, z, levels=levels, cmap=cmap)
        else:
            ax.plot_trisurf(x, y, z, **kwargs)
        _draw_walls(ax, str(self.opt("walls", merged) or "none"), ax.tricontour, ax.tricontourf, (x, y, z), levels, cmap)

        self.apply_view(ax, axis_options)

        self.apply_annotations(ax, axis_options)


class Scatter3DAxisRenderer(BaseAxisRenderer):
    """Points in three dimensions, one mark per row.

    Role columns:
        x, y, z          required, one point per row.
        color, size      optional, read exactly as the 2D scatter reads them
                         - a numeric column mapped through the colormap, and
                         a numeric column as marker areas.

    Deliberately not a subclass of ``ScatterAxisRenderer``, even though the
    two draw the same thing. That renderer's ``render_axis`` reads two role
    columns, resolves a line style, sorts by x, fits trend lines and draws
    confidence ellipses - all of it two-dimensional, and none of it
    meaningful on a 3D axes, where "sorted by x" is not a property of
    anything and an ellipse has no plane to lie in. What is shared is the
    option vocabulary, which comes from ``kwarg_spec`` rather than from the
    other renderer.

    Like both surfaces, this asks for a 3D axes through
    ``options["projection"] = "3d"``, which create_chart_dialog sets when the
    chart type is created (CHART_TYPES_NEEDING_3D_AXES) and
    render_figure._subplot_kwargs_for_axis reads for every renderer.
    """

    SeriesStyles: ClassVar[tuple[str, ...]] = ("marker",)
    SeriesStyleParts: ClassVar[dict[str, tuple[str, str, tuple[str, ...]]]] = {
        "marker": ("Points", "Their size and edge are in Axis > Renderer options.", ("marker",)),
    }
    SeriesPreview: str = "points"
    Name: str = "Scatter Plot (3D)"
    WhenToUse: str = "Use it to explore three numeric variables together."
    Category: str = "3D and volumetric data"
    Description: str = (
        "Points in three dimensions, optionally coloured and sized by further "
        "columns - a cloud read for its shape rather than a surface."
    )
    Link: str = "https://matplotlib.org/stable/gallery/mplot3d/scatter3d.html"

    RequiredRoles: ClassVar[list[str]] = ["x", "y", "z"]
    OptionalRoles: ClassVar[list[str]] = ["color", "size", "xerr", "yerr", "zerr", "label"]
    RoleHelp: ClassVar[dict[str, str]] = {
        "xerr": "The error bar each side of a point, along x.",
        "yerr": "The error bar each side of a point, along y.",
        "zerr": "The error bar each side of a point, along z.",
    }

    Kwargs: ClassVar[dict[str, Any]] = merge(
        pick(ARTIST_KWARGS, "alpha", "label", "zorder", "visible", "rasterized"),
        pick(CMAP_KWARGS, "cmap", "norm", "vmin", "vmax"),
        {
            "marker": {
                "default": "o",
                "type": str,
                "group": "Appearance",
                "description": "Marker shape, as a Matplotlib marker code.",
            },
            "s": {
                "default": None,
                "type": float,
                "min": 0.0,
                "max": 1000.0,
                "step": 5.0,
                "group": "Appearance",
                "description": (
                    "Marker area in points squared, for every point. Ignored "
                    "when a size role column is mapped."
                ),
            },
            "color": {
                "default": None,
                "type": str,
                "kind": "color",
                "group": "Appearance",
                "description": (
                    "One colour for every point. Ignored when a color role "
                    "column is mapped, which colours them individually."
                ),
            },
            "depthshade": {
                "default": True,
                "type": bool,
                "group": "Appearance",
                "description": (
                    "Fade the points that are further away. It is the main "
                    "depth cue a still 3D image has."
                ),
            },
            "edgecolor": {
                "default": None,
                "type": str,
                "kind": "color",
                "group": "Appearance",
                "description": "Marker outline colour.",
            },
        },
    )

    #: The camera, and the stems: read here rather than forwarded.
    Options: ClassVar[dict[str, Any]] = merge(
        VIEW_OPTIONS,
        point_labels.LABEL_OPTIONS_FREE,
        {
            "stem": {"default": "off", "type": ["off", "z", "x", "y"], "group": "Stems",
                     "description": "A line from each point to a base plane, along this direction."},
            "stem_bottom": {"default": 0.0, "type": float, "group": "Stems",
                            "description": "Where the base plane of the stems is."},
        },
    )

    def render_axis(
        self,
        ax: Any,
        series: list[SeriesData],
        options: dict[str, Any] | None = None,
    ) -> None:
        axis_options = options or {}

        tags = SeriesArtistTags(ax)
        for index, sd in enumerate(series):
            tags.next(sd.name)
            style = dict(sd.style or {})
            if not style.get("visible", True) or not self.ensure_required_roles(sd.df):
                continue

            x, y, z = finite_xyz(sd.df)
            if x.size == 0:
                applogger.info("Series '%s' skipped: no finite x/y/z rows.", sd.name)
                continue

            merged = self.merge_style(axis_options, style)
            kwargs = {
                key: value
                for key, value in self.get_kwargs(merged).items()
                if value is not None and value != ""
            }
            kwargs.setdefault("label", style.get("label") or sd.name)

            _drawable_marker(kwargs)
            self._draw_stems_and_errors(ax, sd, (x, y, z), merged, self.series_color(style, index))

            colors = self._aligned_column(sd, "color", x.size)
            if colors is not None:
                # c, not color: one is an array mapped through the colormap,
                # the other is a single colour, and passing both is refused.
                kwargs.pop("color", None)
                kwargs["c"] = colors
                kwargs.setdefault("cmap", rcParams["image.cmap"])
            else:
                for key in ("cmap", "norm", "vmin", "vmax"):
                    kwargs.pop(key, None)
                kwargs.setdefault("color", self.series_color(style, index))

            sizes = self._aligned_column(sd, "size", x.size)
            if sizes is not None:
                kwargs.pop("s", None)
                kwargs["s"] = sizes

            if colors is not None:
                tags.follow(())  # coloured by the column: only a render redraws it
            elif sizes is not None:
                tags.follow(("color", "marker"))  # sized by the column
            try:
                ax.scatter(x, y, z, **kwargs)
            except Exception:
                applogger.exception(
                    "Scatter Plot (3D) failed to draw series '%s'.", sd.name
                )

            tags.follow(())  # the labels: only a render redraws them
            keep = np.isfinite(np.column_stack([to_numbers(column_of(sd.df, role)).to_numpy(dtype=float)
                                                for role in ("x", "y", "z")])).all(axis=1)
            point_labels.draw(ax, (x, y, z), point_labels.texts(sd.df, keep),
                              lambda key, merged=merged: self.opt(key, merged), name=sd.name)

        tags.done()
        self.apply_view(ax, axis_options)

        self.apply_annotations(ax, axis_options)

    def _draw_stems_and_errors(self, ax: Any, sd: SeriesData, points: tuple[np.ndarray, ...],
                               options: dict[str, Any], color: Any) -> None:
        """What goes under the marks: a stem to the base plane, and the error bars of the error columns."""
        direction = str(self.opt("stem", options) or "off")
        if direction in ("x", "y", "z"):
            stems = ax.stem(*points, bottom=float(self.opt("stem_bottom", options) or 0.0), orientation=direction,
                            linefmt="-", markerfmt=" ", basefmt=" ")
            stems.stemlines.set_color(color)
        errors = {role: self._aligned_column(sd, role, points[0].size) for role in ("xerr", "yerr", "zerr")}
        errors = {role: np.abs(values) for role, values in errors.items() if values is not None}
        if errors:
            ax.errorbar(*points, fmt="none", ecolor=color, capsize=2.0, linewidth=1.0, **errors)

    def _aligned_column(
        self, sd: SeriesData, role: str, expected: int
    ) -> np.ndarray | None:
        """Return one optional numeric role, aligned to the finite x/y/z rows.

        None when the column is absent, or when dropping the non-finite rows
        has left it a different length than the points: colouring or sizing
        the wrong points is worse than doing neither.
        """
        if role not in sd.df.columns:
            return None

        frame = sd.df
        finite = np.isfinite(
            np.column_stack(
                [
                    to_numbers(column_of(frame, name)).to_numpy(dtype=float)
                    for name in ("x", "y", "z")
                ]
            )
        ).all(axis=1)
        values = to_numbers(column_of(frame, role)).to_numpy(dtype=float)
        values = values[finite]
        if values.size != expected or not np.isfinite(values).all():
            applogger.info(
                "Series '%s': the %s column does not line up with the points, "
                "so it is ignored.",
                sd.name,
                role,
            )
            return None
        return values


class Line3DAxisRenderer(BaseAxisRenderer):
    """A curve through three-dimensional points, in row order.

    Role columns:
        x, y, z   required, one point per row, connected in the order the
                  query returns them - a trajectory or a parametric curve,
                  not a cloud. Map an ORDER BY onto whatever the path
                  actually follows (time, arc length, a parameter) or the
                  line will cut across itself.

    Several series draw as several curves on the same axes, each in its own
    colour from the style cycle - the natural way to compare a handful of
    trajectories in the same 3D space.
    """

    SeriesStyles: ClassVar[tuple[str, ...]] = ("line", "marker")
    SeriesStyleParts: ClassVar[dict[str, tuple[str, str, tuple[str, ...]]]] = {
        "line": ("Line", "", ("linestyle", "linewidth")), "marker": ("Marker", "", ("marker", "markersize")),
    }
    Name: str = "3D Line Plot"
    WhenToUse: str = "Use it for a path or a trajectory in space."
    Category: str = "3D and volumetric data"
    Description: str = (
        "A trajectory or parametric curve through three dimensions, points "
        "connected in row order rather than drawn as an unconnected cloud."
    )
    Link: str = "https://matplotlib.org/stable/gallery/mplot3d/lines3d.html"

    RequiredRoles: ClassVar[list[str]] = ["x", "y", "z"]
    OptionalRoles: ClassVar[list[str]] = ["label"]

    Kwargs: ClassVar[dict[str, Any]] = merge(
        pick(ARTIST_KWARGS, "alpha", "label", "zorder", "visible", "rasterized"),
        LINE_KWARGS,
        {
            "marker": {
                "default": "",
                "type": str,
                "group": "Appearance",
                "description": "Marker drawn at each sample along the curve, as a Matplotlib marker code. Empty draws the line only.",
            },
            "markersize": {
                "default": 4.0,
                "type": float,
                "min": 0.0,
                "max": 40.0,
                "step": 0.5,
                "group": "Appearance",
                "description": "Marker size, in points. Only visible with Marker set.",
            },
        },
    )

    #: Read here rather than forwarded: the camera, and the fill.
    Options: ClassVar[dict[str, Any]] = merge(
        VIEW_OPTIONS,
        point_labels.LABEL_OPTIONS_FREE,
        {
            "fill": {"default": "none", "type": ["none", "under", "between"], "group": "Fill",
                     "description": "Colour under each curve, down to a height of z, or between each curve and "
                                    "the one before it (both need the same number of points)."},
            "fill_to": {"default": 0.0, "type": float, "group": "Fill", "description": "The z a fill under goes down to."},
            "fill_alpha": {"default": 0.4, "type": float, "min": 0.0, "max": 1.0, "step": 0.05, "group": "Fill",
                           "description": "Opacity of the fill."},
        },
    )

    def render_axis(
        self,
        ax: Any,
        series: list[SeriesData],
        options: dict[str, Any] | None = None,
    ) -> None:
        axis_options = options or {}

        tags = SeriesArtistTags(ax)
        previous: tuple[np.ndarray, ...] | None = None
        for index, sd in enumerate(series):
            tags.next(sd.name)
            style = dict(sd.style or {})
            if not style.get("visible", True) or not self.ensure_required_roles(sd.df):
                continue

            x, y, z = finite_xyz(sd.df)
            if x.size == 0:
                applogger.info("Series '%s' skipped: no finite x/y/z rows.", sd.name)
                continue

            merged = self.merge_style(axis_options, style)
            kwargs = {
                key: value
                for key, value in self.get_kwargs(merged).items()
                if value is not None and value != ""
            }
            kwargs.setdefault("label", style.get("label") or sd.name)
            kwargs.setdefault("color", self.series_color(style, index))
            _drawable_marker(kwargs)

            self._fill(ax, sd.name, (x, y, z), previous, merged, kwargs["color"])
            previous = (x, y, z)

            try:
                ax.plot(x, y, z, **kwargs)
            except Exception:
                applogger.exception(
                    "3D Line Plot failed to draw series '%s'.", sd.name
                )

            tags.follow(())  # the labels: only a render redraws them
            keep = np.isfinite(np.column_stack([to_numbers(column_of(sd.df, role)).to_numpy(dtype=float)
                                                for role in ("x", "y", "z")])).all(axis=1)
            point_labels.draw(ax, (x, y, z), point_labels.texts(sd.df, keep),
                              lambda key, merged=merged: self.opt(key, merged), name=sd.name)

        tags.done()
        self.apply_view(ax, axis_options)

        self.apply_annotations(ax, axis_options)

    def _fill(self, ax: Any, name: str, curve: tuple[np.ndarray, ...], previous: tuple[np.ndarray, ...] | None,
              options: dict[str, Any], color: Any) -> None:
        """The surface under *curve*, or between it and the *previous* one, as the options ask."""
        fill = str(self.opt("fill", options) or "none")
        if fill == "under":
            floor = float(self.opt("fill_to", options) or 0.0)
            other: tuple[np.ndarray, ...] = (curve[0], curve[1], np.full_like(curve[2], floor))
        elif fill == "between" and previous is not None:
            if previous[0].size != curve[0].size:
                applogger.warning("Series '%s' is not filled: it has not as many points as the one before it.", name)
                return
            other = previous
        else:
            return
        alpha = self.opt("fill_alpha", options)
        try:
            ax.fill_between(*curve, *other, color=color, alpha=0.4 if alpha in (None, "") else float(alpha),
                            linewidth=0)
        except Exception:
            applogger.exception("3D Line Plot failed to fill series '%s'.", name)
