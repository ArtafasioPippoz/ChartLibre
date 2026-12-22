"""3D Bar Chart: categorical bars standing on the x/y plane.

The three-dimensional counterpart Bar Chart (app/charts/bar.py) already has
in two - each row is one bar, planted at (x, y) and rising to z, instead of
along a single category axis. The natural fit is a small table read both
ways at once: a value per (row category, column category) pair, read as a
bar forest rather than as a Heatmap's flat colour - useful exactly where a
heatmap's colour-only encoding is not enough to compare heights by eye.

  https://matplotlib.org/stable/gallery/mplot3d/bars3d.html
"""
from __future__ import annotations

from typing import Any, ClassVar

import numpy as np

from app.utils.logger import applogger
from app.plugin_api.charts.base import (
    ARTIST_KWARGS,
    VIEW_OPTIONS,
    BaseAxisRenderer,
    SeriesData,
    merge,
    pick,
)
from app.plugin_api.charts.grids import finite_xyz


class Bar3DAxisRenderer(BaseAxisRenderer):
    """Renderer for bars rising from the x/y plane to a mapped height.

    Role columns:
        x, y   required base position of each bar, one row per bar.
        z      required bar height - the value each (x, y) pair measures.
    """

    FILLS_FROM_STYLE = True

    Name: str = "3D Bar Chart"
    WhenToUse: str = "Use it to show a value over two categories when the 3D view helps the audience."
    Category: str = "3D and volumetric data"
    Description: str = (
        "Bars rising from the x/y plane to z - categorical data in three "
        "dimensions, where a Heatmap's flat colour alone is not enough."
    )
    Link: str = "https://matplotlib.org/stable/gallery/mplot3d/bars3d.html"

    RequiredRoles: ClassVar[list[str]] = ["x", "y", "z"]
    OptionalRoles: ClassVar[list[str]] = []

    #: A second series of bars sharing the same (x, y) footprint would grow
    #: out of the first one rather than beside it - occlusion, not
    #: comparison, exactly like the surfaces' MaxSeries.
    MaxSeries: int | None = 1

    Kwargs: ClassVar[dict[str, Any]] = merge(
        pick(ARTIST_KWARGS, "alpha", "label", "zorder", "visible"),
        {
            "width": {
                "default": 0.8,
                "type": float,
                "min": 0.01,
                "max": 10.0,
                "step": 0.05,
                "group": "Shape",
                "description": "Bar footprint along x.",
            },
            "depth": {
                "default": 0.8,
                "type": float,
                "min": 0.01,
                "max": 10.0,
                "step": 0.05,
                "group": "Shape",
                "description": "Bar footprint along y.",
            },
            "bottom": {
                "default": 0.0,
                "type": float,
                "group": "Shape",
                "description": "z each bar starts from. Only the height above this is drawn.",
            },
            "color": {
                "default": None,
                "type": str,
                "kind": "color",
                "group": "Appearance",
                "description": "One colour for every bar. Empty uses this series' own colour from the style cycle.",
            },
            "edgecolor": {
                "default": None,
                "type": str,
                "kind": "color",
                "group": "Appearance",
                "description": "Bar outline colour.",
            },
            "linewidth": {
                "default": 0.5,
                "type": float,
                "min": 0.0,
                "max": 10.0,
                "step": 0.1,
                "group": "Appearance",
                "description": "Bar outline width.",
            },
            "shade": {
                "default": True,
                "type": bool,
                "group": "Appearance",
                "description": "Light each bar's faces differently by orientation - the main depth cue a still 3D image has.",
            },
        },
    )

    #: Read here rather than forwarded: the camera, and which bars are drawn.
    Options: ClassVar[dict[str, Any]] = merge(
        VIEW_OPTIONS,
        {
            "flat": {"default": False, "type": bool, "group": "Shape",
                     "description": "Flat bars standing in the plane of each y, one colour per plane, "
                                    "instead of solid blocks. Depth and shade do not apply."},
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
            series, reason="a second forest of bars would grow out of the first"
        )
        if sd is None:
            return

        x, y, z = finite_xyz(sd.df)
        if x.size == 0:
            applogger.info("Series '%s' skipped: no finite x/y/z rows.", sd.name)
            return

        merged = self.merge_style(axis_options, sd.style or {})
        kwargs = {
            key: value
            for key, value in self.get_kwargs(merged).items()
            if key not in ("width", "depth", "bottom")
            and value is not None
            and value != ""
        }
        kwargs.setdefault("color", self.series_color(sd.style or {}, 0))

        width = float(self.opt("width", merged) or 0.8)
        depth = float(self.opt("depth", merged) or 0.8)
        bottom = float(self.opt("bottom", merged) or 0.0)

        if self.opt("flat", merged):
            self._draw_planes(ax, (x, y, z), width, bottom, kwargs, sd)
            self.apply_view(ax, axis_options)
            self.apply_annotations(ax, axis_options)
            return

        try:
            ax.bar3d(
                x - width / 2.0,
                y - depth / 2.0,
                np.full_like(z, bottom),
                width,
                depth,
                z - bottom,
                **kwargs,
            )
        except Exception:
            applogger.exception("3D Bar Chart failed to draw series '%s'.", sd.name)

        self.apply_view(ax, axis_options)

        self.apply_annotations(ax, axis_options)

    def _draw_planes(self, ax: Any, points: tuple[np.ndarray, ...], width: float, bottom: float,
                     kwargs: dict[str, Any], sd: SeriesData) -> None:
        """2D bars in the x/z plane at each distinct y, coloured plane by plane unless one colour is chosen."""
        x, y, z = points
        look = {key: value for key, value in kwargs.items() if key not in ("shade", "color")}
        chosen = self.get_kwargs(self.merge_style({}, sd.style or {})).get("color") or (sd.style or {}).get("color")
        for index, plane in enumerate(np.unique(y)):
            mine = y == plane
            try:
                ax.bar(x[mine], z[mine] - bottom, zs=plane, zdir="y", width=width, bottom=bottom,
                       color=chosen or self.series_color({}, index), **look)
            except Exception:
                applogger.exception("3D Bar Chart failed to draw the plane y=%s of series '%s'.", plane, sd.name)
