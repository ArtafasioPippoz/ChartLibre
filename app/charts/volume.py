"""3D renderers of a volume: its slices or the faces of its box, and voxels, one cube per row."""
from __future__ import annotations

from typing import Any, ClassVar

import numpy as np
from matplotlib import colormaps
from matplotlib.cm import ScalarMappable
from matplotlib.colors import Normalize, is_color_like, to_rgba

from app.plugin_api.charts.base import VIEW_OPTIONS, BaseAxisRenderer, SeriesData, merge
from app.utils.coercion import column_of, to_numbers
from app.utils.logger import applogger

#: Past this a box of voxels takes minutes to draw.
MAX_VOXELS: int = 100_000


def _numbers(sd: SeriesData, *roles: str) -> list[np.ndarray]:
    """The columns of *roles* as numbers, only the rows where all of them are."""
    columns = [to_numbers(column_of(sd.df, role)).to_numpy(dtype=float) for role in roles]
    keep = np.all([np.isfinite(column) for column in columns], axis=0)
    return [column[keep] for column in columns]


class VolumeSlicesAxisRenderer(BaseAxisRenderer):
    """A value over a grid of x, y and z, read on planes cut through it or on the faces of its box."""

    Name: str = "Volume Slices"
    WhenToUse: str = "Use it to look inside a value measured over a grid of three coordinates."
    Category: str = "3D and volumetric data"
    Description: str = "Planes cut through a volume of values, or the values on the faces of its box."
    Keywords: str = "volume slices cross section planes box faces tomography sezioni piani volume facce"
    Goals: ClassVar[list[str]] = ["explain"]
    Link: str = "https://matplotlib.org/stable/gallery/mplot3d/intersecting_planes.html"

    RequiredRoles: ClassVar[list[str]] = ["x", "y", "z", "value"]
    OptionalRoles: ClassVar[list[str]] = []
    RoleHelp: ClassVar[dict[str, str]] = {"value": "The value at each (x, y, z) of a complete grid."}
    MaxSeries: int | None = 1

    Kwargs: ClassVar[dict[str, Any]] = {
        "cmap": {"default": "viridis", "type": str, "group": "Appearance",
                 "description": "Colormap the values are mapped through."},
        "alpha": {"default": 1.0, "type": float, "min": 0.0, "max": 1.0, "step": 0.05, "group": "Appearance",
                  "description": "Opacity."},
    }
    Options: ClassVar[dict[str, Any]] = merge(
        VIEW_OPTIONS,
        {
            "show": {"default": "slices", "type": ["slices", "faces"], "group": "Planes",
                     "description": "Planes cut through the volume, or the faces of its box."},
            "x_at": {"default": None, "type": float, "group": "Planes",
                     "description": "Where the plane across x is cut. Empty: the middle."},
            "y_at": {"default": None, "type": float, "group": "Planes",
                     "description": "Where the plane across y is cut. Empty: the middle."},
            "z_at": {"default": None, "type": float, "group": "Planes",
                     "description": "Where the plane across z is cut. Empty: the middle."},
            "levels": {"default": 20, "type": int, "min": 2, "max": 100, "group": "Planes",
                       "description": "How many levels of colour on the faces."},
            "colorbar": {"default": True, "type": bool, "group": "Colorbar",
                         "description": "Add a colorbar for the values."},
        },
    )

    def render_axis(self, ax: Any, series: list[SeriesData], options: dict) -> None:
        options = options or {}
        sd = self.single_series(series, reason="two volumes would hide each other")
        if sd is None or not self.ensure_required_roles(sd.df):
            return
        style = self.merge_style(options, sd.style or {})
        x, y, z, value = _numbers(sd, *self.RequiredRoles)
        axes = [np.unique(column) for column in (x, y, z)]
        shape = tuple(len(values) for values in axes)
        if min(shape, default=0) < 2 or np.prod(shape) != value.size:
            applogger.error("Volume Slices needs a complete grid: every x with every y and every z, exactly once.")
            return
        volume = np.full(shape, np.nan)
        volume[tuple(np.searchsorted(values, column) for values, column in zip(axes, (x, y, z)))] = value
        if np.isnan(volume).any():
            applogger.error("Volume Slices needs a complete grid: some (x, y, z) are missing or repeated.")
            return

        chosen = self.get_kwargs(style)
        cmap = colormaps[str(chosen.get("cmap") or "viridis")]
        norm = Normalize(float(value.min()), float(value.max()))
        alpha = 1.0 if chosen.get("alpha") in (None, "") else float(chosen["alpha"])
        if str(self.opt("show", style) or "slices") == "faces":
            self._faces(ax, axes, volume, cmap, norm, alpha, int(self.opt("levels", style) or 20))
        else:
            cuts = []
            for values, name in zip(axes, ("x_at", "y_at", "z_at")):
                at = self.opt(name, style)
                wanted = (values[0] + values[-1]) / 2 if at in (None, "") else float(at)
                cuts.append(int(np.abs(values - wanted).argmin()))
            self._slices(ax, axes, volume, cuts, cmap, norm, alpha)
        for set_limits, values in zip((ax.set_xlim, ax.set_ylim, ax.set_zlim), axes):
            set_limits(float(values[0]), float(values[-1]))
        if self.opt("colorbar", style):
            self.add_colorbar(ax, ScalarMappable(norm=norm, cmap=cmap), style)
        self.apply_view(ax, options)
        self.apply_annotations(ax, options)

    @staticmethod
    def _faces(ax: Any, axes: list[np.ndarray], volume: np.ndarray, cmap: Any, norm: Normalize, alpha: float,
               levels: int) -> None:
        """The three faces seen from the default view: the top, the front (low y) and the right (high x)."""
        x, y, z = axes
        steps = np.linspace(norm.vmin, norm.vmax if norm.vmax > norm.vmin else norm.vmin + 1, levels + 1)
        look = {"levels": steps, "cmap": cmap, "alpha": alpha}
        gx, gy = np.meshgrid(x, y, indexing="ij")
        ax.contourf(gx, gy, volume[:, :, -1], zdir="z", offset=z[-1], **look)
        gx, gz = np.meshgrid(x, z, indexing="ij")
        ax.contourf(gx, volume[:, 0, :], gz, zdir="y", offset=y[0], **look)
        gy, gz = np.meshgrid(y, z, indexing="ij")
        ax.contourf(volume[-1, :, :], gy, gz, zdir="x", offset=x[-1], **look)
        edge = {"color": "0.2", "linewidth": 1.0, "zorder": 1000}
        ax.plot([x[-1], x[-1]], [y[0], y[0]], [z[0], z[-1]], **edge)
        ax.plot([x[0], x[-1]], [y[0], y[0]], [z[-1], z[-1]], **edge)
        ax.plot([x[-1], x[-1]], [y[0], y[-1]], [z[-1], z[-1]], **edge)

    @staticmethod
    def _slices(ax: Any, axes: list[np.ndarray], volume: np.ndarray, cuts: list[int], cmap: Any, norm: Normalize,
                alpha: float) -> None:
        """One plane across each direction, each in four pieces so that mplot3d can order what crosses."""
        for across in range(3):
            u, v = [i for i in range(3) if i != across]
            plane = np.take(volume, cuts[across], axis=across)
            for u0, u1 in ((0, cuts[u]), (cuts[u], len(axes[u]) - 1)):
                for v0, v1 in ((0, cuts[v]), (cuts[v], len(axes[v]) - 1)):
                    if u1 <= u0 or v1 <= v0:
                        continue
                    part = plane[u0:u1 + 1, v0:v1 + 1]
                    cells = (part[:-1, :-1] + part[1:, :-1] + part[:-1, 1:] + part[1:, 1:]) / 4
                    grid = np.meshgrid(axes[u][u0:u1 + 1], axes[v][v0:v1 + 1], indexing="ij")
                    points: list[np.ndarray] = [np.empty(0)] * 3
                    points[u], points[v] = grid
                    points[across] = np.full_like(grid[0], axes[across][cuts[across]])
                    ax.plot_surface(*points, facecolors=cmap(norm(cells), alpha=alpha), shade=False,
                                    rcount=part.shape[0], ccount=part.shape[1], linewidth=0)


class VoxelsAxisRenderer(BaseAxisRenderer):
    """One cube (or slice of a ring) for each row, centred on x, y, z."""

    Name: str = "Voxels"
    WhenToUse: str = "Use it to show which cells of a 3D grid are filled, and with what."
    Category: str = "3D and volumetric data"
    Description: str = "A block for each row of a three-dimensional grid."
    Keywords: str = "voxel cubes volume blocks cubi volume blocchi"
    Goals: ClassVar[list[str]] = ["describe"]
    Link: str = "https://matplotlib.org/stable/gallery/mplot3d/voxels.html"

    RequiredRoles: ClassVar[list[str]] = ["x", "y", "z"]
    OptionalRoles: ClassVar[list[str]] = ["color"]
    RoleHelp: ClassVar[dict[str, str]] = {
        "x": "The centre of each block across; the radius in cylindrical coordinates.",
        "y": "The centre of each block in depth; the angle in radians in cylindrical coordinates.",
        "color": "A colour's name or #rrggbb, or a number mapped through the colormap.",
    }

    Kwargs: ClassVar[dict[str, Any]] = {
        "color": {"default": None, "type": str, "kind": "color", "group": "Appearance",
                  "description": "One colour for every block, when there is no color column."},
        "cmap": {"default": "viridis", "type": str, "group": "Appearance",
                 "description": "Colormap for a numeric color column."},
        "edgecolor": {"default": None, "type": str, "kind": "color", "group": "Appearance",
                      "description": "Colour of the blocks' edges. Empty draws none."},
        "linewidth": {"default": 0.5, "type": float, "min": 0.0, "max": 10.0, "step": 0.1, "group": "Appearance",
                      "description": "Width of the edges."},
        "alpha": {"default": 1.0, "type": float, "min": 0.0, "max": 1.0, "step": 0.05, "group": "Appearance",
                  "description": "Opacity."},
    }
    Options: ClassVar[dict[str, Any]] = merge(
        VIEW_OPTIONS,
        {
            "coordinates": {"default": "cartesian", "type": ["cartesian", "cylindrical"], "group": "Shape",
                            "description": "What x, y, z are: cylindrical reads them as radius, angle, height."},
            "gap": {"default": 0.0, "type": float, "min": 0.0, "max": 0.9, "step": 0.05, "group": "Shape",
                    "description": "Room left between blocks, as a part of their size."},
        },
    )

    def render_axis(self, ax: Any, series: list[SeriesData], options: dict) -> None:
        options = options or {}
        sd = self.single_series(series, reason="two sets of blocks would fill the same cells")
        if sd is None or not self.ensure_required_roles(sd.df):
            return
        style = self.merge_style(options, sd.style or {})
        columns = [to_numbers(column_of(sd.df, role)).to_numpy(dtype=float) for role in ("x", "y", "z")]
        keep = np.all([np.isfinite(column) for column in columns], axis=0)
        if not keep.any():
            applogger.info("Series '%s' skipped: no finite x/y/z rows.", sd.name)
            return
        grid = [self._cells(column[keep]) for column in columns]
        shape = tuple(len(edges) - 1 for _index, edges in grid)
        if np.prod(shape) > MAX_VOXELS:
            applogger.error("Voxels: a grid of %d x %d x %d is too large to draw.", *shape)
            return

        where = tuple(index for index, _edges in grid)
        filled = np.zeros(shape, dtype=bool)
        filled[where] = True
        chosen = self.get_kwargs(style)
        colours = np.zeros((*shape, 4))
        colours[where] = self._colours(sd, keep, chosen, style)
        colours[..., 3] *= 1.0 if chosen.get("alpha") in (None, "") else float(chosen["alpha"])

        edges = [values for _index, values in grid]
        gap = float(self.opt("gap", style) or 0.0)
        if gap > 0:
            edges, filled, colours = self._spread(edges, filled, colours, gap)
        points = np.meshgrid(*edges, indexing="ij")
        if str(self.opt("coordinates", style) or "cartesian") == "cylindrical":
            radius, angle, height = points
            points = [radius * np.cos(angle), radius * np.sin(angle), height]
        ax.voxels(*points, filled, facecolors=colours, edgecolors=chosen.get("edgecolor") or None,
                  linewidth=float(chosen.get("linewidth") or 0.0))
        if str(self.opt("coordinates", style) or "cartesian") == "cylindrical":
            ax.set_aspect("equal")  # radius and height share a unit: a ring stays round
        self.apply_view(ax, options)
        self.apply_annotations(ax, options)

    @staticmethod
    def _cells(values: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        """Each value's cell along one direction, and the cells' edges.

        Values on a regular step keep the cells they skip (a hole in the blocks); others get edges half way.
        """
        centres = np.unique(values)
        if len(centres) == 1:
            return np.zeros(len(values), dtype=int), np.array([centres[0] - 0.5, centres[0] + 0.5])
        step = float(np.diff(centres).min())
        places = (centres - centres[0]) / step
        if np.allclose(places, np.round(places), atol=1e-3) and places[-1] < 1000:
            edges = centres[0] + step * (np.arange(int(round(places[-1])) + 2) - 0.5)
            return np.round((values - centres[0]) / step).astype(int), edges
        middle = (centres[:-1] + centres[1:]) / 2
        edges = np.concatenate([[2 * centres[0] - middle[0]], middle, [2 * centres[-1] - middle[-1]]])
        return np.searchsorted(centres, values), edges

    def _colours(self, sd: SeriesData, keep: np.ndarray, chosen: dict[str, Any], style: dict) -> Any:
        """One colour for all the rows, or one each from the color column."""
        single = to_rgba(chosen.get("color") or self.series_color(sd.style or {}, 0))
        if "color" not in sd.df.columns:
            return single
        values = sd.df["color"].iloc[np.flatnonzero(keep)]
        numbers = to_numbers(values).to_numpy(dtype=float)
        if np.isfinite(numbers).all():
            norm = Normalize(numbers.min(), numbers.max())
            return colormaps[str(chosen.get("cmap") or "viridis")](norm(numbers))
        texts = [str(value) for value in values]
        if not all(map(is_color_like, texts)):
            applogger.warning("Voxels: the color column holds neither numbers nor colour names.")
            return single
        return np.array([to_rgba(text) for text in texts])

    @staticmethod
    def _spread(edges: list[np.ndarray], filled: np.ndarray, colours: np.ndarray, gap: float,
                ) -> tuple[list[np.ndarray], np.ndarray, np.ndarray]:
        """Each block shrunk about its centre: the grid doubled, the cells in between left empty."""
        shrunk = []
        for values in edges:
            trim = np.diff(values) * gap / 2
            shrunk.append(np.ravel(np.column_stack([values[:-1] + trim, values[1:] - trim])))
        shape = tuple(2 * n - 1 for n in filled.shape)
        wider = np.zeros(shape, dtype=bool)
        wider[::2, ::2, ::2] = filled
        painted = np.zeros((*shape, 4))
        painted[::2, ::2, ::2] = colours
        return shrunk, wider, painted
