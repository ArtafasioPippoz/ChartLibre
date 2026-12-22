"""Image plot: a table of numbers, or a picture file, drawn as an image.

``imshow`` / ``matshow`` read a matrix as it is laid out: each row of the
table is a row of the picture and each numeric column a column, coloured by
its value. For a correlation matrix, a plate reader's wells, a spectrogram
computed elsewhere or a camera frame stored as a grid. With "spy", only where the values are not zero (a matrix's sparsity pattern). Not Heatmap, which
takes x, y, z triples and pivots them onto a grid; here the table already is
the grid. Alternatively an image file (png, jpg, tif...), shown as it is, or as
grey values through a colormap.

Roles: label (optional, the name of each row), and no column roles at all -
every numeric column is a column of the image, by its own name.

  https://matplotlib.org/stable/plot_types/arrays/imshow.html
"""
from __future__ import annotations

from pathlib import Path
from typing import Any, ClassVar

import numpy as np
from matplotlib import colormaps, rcParams
from matplotlib.cm import ScalarMappable
from matplotlib.colors import Normalize
from matplotlib.patches import Circle, Ellipse, FancyBboxPatch
from matplotlib.transforms import Affine2D

from app.utils.logger import applogger
from app.plugin_api.charts.color_scale import COLOR_SCALE_OPTIONS, color_norm
from app.plugin_api.charts.base import BaseAxisRenderer, SeriesData
from app.utils.coercion import column_of, to_numbers

_NOT_DATA = ("label", "Hide", "Selected", "__rowid__")


class ImagePlotAxisRenderer(BaseAxisRenderer):
    """A matrix (a table of numbers) or an image file, as pixels."""

    Name: str = "Image Plot"
    WhenToUse: str = "Use it to show a matrix or an image as colours, cell by cell."
    Category: str = "Gridded data"
    Description: str = (
        "A table of numbers as an image - each row a row, each numeric column a column, coloured by "
        "value - or an image file, with a colorbar."
    )
    Keywords: str = "imshow matshow spy sparsity sparse sparsità image matrix matrice immagine picture pixel grid camera"
    Goals: ClassVar[list[str]] = ["describe"]
    Link: str = "https://matplotlib.org/stable/plot_types/arrays/imshow.html"

    RequiredRoles: ClassVar[list[str]] = []
    OptionalRoles: ClassVar[list[str]] = ["label"]

    #: A second series is not drawn: its numbers, a matrix as large, are how opaque the picture is.
    MaxSeries: int | None = 2

    Kwargs: ClassVar[dict[str, Any]] = {
        "cmap": {"default": "viridis", "type": str, "group": "Appearance",
                 "description": "Colormap the values are mapped through. Ignored for a colour image file."},
        "vmin": {"default": None, "type": float, "group": "Appearance",
                 "description": "Value at the low end of the colormap. Empty: the smallest value."},
        "vmax": {"default": None, "type": float, "group": "Appearance",
                 "description": "Value at the high end of the colormap. Empty: the largest value."},
        "interpolation": {
            "default": "nearest",
            "type": ["nearest", "bilinear", "bicubic", "antialiased", "none"],
            "group": "Appearance",
            "description": "How a pixel is drawn larger than it is: nearest keeps every cell a square.",
        },
        "aspect": {"default": "auto", "type": ["auto", "equal"], "group": "Appearance",
                   "description": "equal keeps cells square, as a picture needs; auto fills the axes."},
        "alpha": {"default": None, "type": float, "min": 0.0, "max": 1.0, "step": 0.05, "group": "Appearance",
                  "description": "Opacity."},
    }

    Options: ClassVar[dict[str, Any]] = {
        "image_file": {"default": None, "type": str, "group": "Source",
                       "description": "Path of an image file to show instead of the table's numbers."},
        "colorbar": {"default": True, "type": bool, "group": "Colorbar",
                     "description": "Add a colorbar for the values. Left out for a colour image file."},
        "colorbar_label": {"default": None, "type": str, "group": "Colorbar",
                           "description": "Label written alongside the colorbar."},
        **COLOR_SCALE_OPTIONS,
        "fade_weak": {"default": False, "type": bool, "group": "Colour scale",
                      "description": "Small values fade out: the opacity grows with the value's size."},
        "under_color": {"default": None, "type": str, "kind": "color", "group": "Colour scale",
                        "description": "Colour of the values below vmin; empty: the colormap's first colour."},
        "over_color": {"default": None, "type": str, "kind": "color", "group": "Colour scale",
                       "description": "Colour of the values above vmax; empty: the colormap's last colour."},
        "bad_color": {"default": None, "type": str, "kind": "color", "group": "Colour scale",
                      "description": "Colour of the missing and masked cells; empty leaves them blank."},
        "annotate": {"default": False, "type": bool, "group": "Cells",
                     "description": "Write each cell's value in it, for a small matrix."},
        "annotate_format": {"default": ".2g", "type": str, "group": "Cells",
                            "description": "Format of the written value, e.g. .2f or .0f."},
        "spy": {"default": "off", "type": ["off", "squares", "dots"], "group": "Spy",
                "description": "Show only where the values are not zero: the matrix's sparsity pattern."},
        "spy_precision": {"default": 0.0, "type": float, "min": 0.0, "group": "Spy",
                          "description": "Values this close to zero, or closer, count as zero."},
        "spy_markersize": {"default": 5.0, "type": float, "min": 0.5, "max": 40.0, "group": "Spy",
                           "description": "The size of the dots."},
        "extent": {"default": None, "type": str, "group": "Cells",
                   "description": "Where the picture lies in x and y values, as \"x0, x1, y0, y1\": to draw other "
                                  "charts over it. Empty: the cells' numbers."},
        "rotate": {"default": 0.0, "type": float, "min": -360.0, "max": 360.0, "group": "Shape",
                   "description": "Turn the picture about its middle, in degrees."},
        "shear": {"default": 0.0, "type": float, "min": -75.0, "max": 75.0, "group": "Shape",
                  "description": "Slant the picture sideways, in degrees."},
        "clip": {"default": "none", "type": ["none", "circle", "ellipse", "rounded"], "group": "Shape",
                 "description": "Show only the part of the picture inside this shape."},
        "origin": {"default": "upper", "type": ["upper", "lower"], "group": "Cells",
                   "description": "Where the first row is: at the top, as a table, or at the bottom, as a graph."},
        "plane": {"default": "z", "type": ["z", "x", "y"], "group": "3D plane",
                  "description": "On a 3D axis (Projection: 3d): the direction across which the picture's pixels lie."},
        "plane_at": {"default": 0.0, "type": float, "group": "3D plane",
                     "description": "Where that plane is, on a 3D axis."},
    }

    #: Past this many cells no value is written into them.
    MAX_ANNOTATED_CELLS: int = 2500
    #: A picture on a 3D axis is thinned to this many pixels a side: each is a polygon.
    MAX_PLANE_PIXELS: int = 100
    #: At most this many column names are written under the picture.
    MAX_COLUMN_LABELS: int = 20

    @staticmethod
    def parse_extent(value: Any) -> tuple[float, ...] | None:
        """"x0, x1, y0, y1" as imshow's extent; None when empty or not four different-ended numbers."""
        try:
            numbers = tuple(float(part) for part in str(value or "").split(","))
        except ValueError:
            numbers = ()
        if len(numbers) != 4 or numbers[0] == numbers[1] or numbers[2] == numbers[3]:
            if value:
                applogger.warning("Image Plot: %r is not x0, x1, y0, y1.", value)
            return None
        return numbers

    def render_axis(self, ax: Any, series: list[SeriesData], options: dict) -> None:
        options = options or {}
        shown = [item for item in series if (item.style or {}).get("visible", True)]
        if not shown:
            return
        sd = shown[0]
        if len(shown) > 2:
            applogger.warning("Image Plot: the first series is the picture and the second its opacity; the others "
                              "are left out.")
        style = self.merge_style(options, sd.style or {})
        kwargs = {key: value for key, value in self.get_kwargs(style).items() if value is not None}
        origin = str(self.opt("origin", style) or "upper")

        path = str(self.opt("image_file", style) or "").strip()
        names: list[str] = []
        rows: list[str] = []
        if path:
            import matplotlib.image as mpimg

            try:
                data = mpimg.imread(Path(path))
            except Exception:
                applogger.exception("Image Plot: cannot read the image file %r.", path)
                return
            if data.ndim == 3 and data.shape[2] in (3, 4):
                kwargs.pop("cmap", None)
                style = {**style, "colorbar": False}
            elif data.ndim == 3:
                data = data[:, :, 0]
            kwargs["aspect"] = "equal"  # a picture's pixels are square
        else:
            columns = [c for c in sd.df.columns if c not in _NOT_DATA]
            numeric = [
                (column, to_numbers(column_of(sd.df, column)).to_numpy(dtype=float))
                for column in columns
            ]
            numeric = [(column, values) for column, values in numeric if np.isfinite(values).any()]
            if not numeric:
                applogger.info("Image Plot: '%s' has no numeric column.", sd.name)
                return
            data = np.column_stack([values for _column, values in numeric])
            names = [str(column) for column, _values in numeric]
            rows = sd.df["label"].astype(str).tolist() if "label" in sd.df.columns else []

        # Always drawn with the first row at the bottom of the array's own frame: the axis options
        # set the direction of y afterwards (Invert off means upward), so imshow's own "upper" origin
        # - which is an inverted axis - would be undone. The rows are turned over instead.
        if origin == "upper":
            data = data[::-1]
            rows = rows[::-1]
        spy = str(self.opt("spy", style) or "off")
        if spy != "off" and data.ndim == 2:
            filled = np.abs(np.nan_to_num(data.astype(float))) > float(self.opt("spy_precision", style) or 0.0)
            if spy == "dots":
                row, column = np.nonzero(filled)
                ax.plot(column, row, linestyle="none", marker="s", color=self.series_color(style, 0),
                        markersize=float(self.opt("spy_markersize", style) or 5.0))
                ax.set_xlim(-0.5, data.shape[1] - 0.5)
                ax.set_ylim(-0.5, data.shape[0] - 0.5)
                if str(kwargs.get("aspect")) == "equal":
                    ax.set_aspect("equal")
            else:
                ax.imshow(filled, origin="lower", cmap="binary", vmin=0, vmax=1, interpolation="nearest",
                          aspect=kwargs.get("aspect", "auto"))
            # Many columns: their numbers, as matplotlib's spy; a few keep their names.
            self._name_cells(ax, names if len(names) <= self.MAX_COLUMN_LABELS else [], rows)
            self.apply_annotations(ax, options)
            return

        if data.ndim == 2:  # a colour picture has no values to scale
            chosen = {name: self.opt(name, style) for name in COLOR_SCALE_OPTIONS}
            norm = color_norm(data, chosen, kwargs.get("vmin"), kwargs.get("vmax"))
            if norm is not None:
                kwargs.pop("vmin", None)
                kwargs.pop("vmax", None)
                kwargs["norm"] = norm
            extremes = {key: str(value) for key, option in (("under", "under_color"), ("over", "over_color"),
                                                          ("bad", "bad_color"))
                        if (value := self.opt(option, style))}
            if extremes:
                kwargs["cmap"] = colormaps[kwargs.get("cmap") or rcParams["image.cmap"]].with_extremes(**extremes)
            if bool(self.opt("fade_weak", style)):
                size = np.abs(np.nan_to_num(data.astype(float)))
                kwargs["alpha"] = size / (size.max() or 1.0)
        opacity = self._opacity(shown[1], data.shape[:2], origin) if len(shown) > 1 else None
        if opacity is not None:
            kwargs["alpha"] = opacity
        if getattr(ax, "name", "") == "3d":
            self._paint_plane(ax, data, kwargs, style)
            self.apply_annotations(ax, options)
            return
        extent = self.parse_extent(self.opt("extent", style))
        if extent:
            kwargs["extent"] = extent
        image = ax.imshow(data, origin="lower", **kwargs)

        placed = self._shape_image(ax, image, data.shape[:2], style)
        if extent:
            ax.grid(False)  # the axes read in x and y values, not in cells
        elif placed is None:
            self._name_cells(ax, names, rows)
        else:  # a turned picture's columns are no longer along the axis: numbers, not names
            ax.grid(False)

        if bool(self.opt("annotate", style)) and data.ndim == 2 and data.size <= self.MAX_ANNOTATED_CELLS:
            pattern = str(self.opt("annotate_format", style) or ".2g")
            for (row, column), value in np.ndenumerate(data):
                if not np.isfinite(value):
                    continue
                try:
                    text = format(value, pattern)
                except ValueError:
                    text = f"{value:.2g}"
                red, green, blue, _alpha = image.cmap(image.norm(value))
                dark = 0.299 * red + 0.587 * green + 0.114 * blue < 0.5
                ax.text(column, row, text, ha="center", va="center", fontsize="x-small",
                        color="white" if dark else "black", clip_on=True, **({} if placed is None else
                                                                              {"transform": placed}))

        if bool(self.opt("colorbar", style)) and data.ndim == 2:
            # The bar's pointed ends show the colours of what is off the scale.
            under, over = bool(self.opt("under_color", style)), bool(self.opt("over_color", style))
            extend = "both" if under and over else "min" if under else "max" if over else "neither"
            self.add_colorbar(ax, image, style, extend=extend)
        self.apply_annotations(ax, options)

    @staticmethod
    def _opacity(sd: SeriesData, size: tuple[int, int], origin: str) -> np.ndarray | None:
        """The second series' numbers as opacities 0 to 1: as they are when they already are, else over the largest."""
        columns = [to_numbers(column_of(sd.df, c)).to_numpy(dtype=float) for c in sd.df.columns if c not in _NOT_DATA]
        columns = [values for values in columns if np.isfinite(values).any()]
        matrix = np.column_stack(columns) if columns else np.empty((0, 0))
        if matrix.shape != size:
            applogger.warning("Image Plot: the opacity series '%s' is %s, not %s as the picture; it is left out.",
                              sd.name, "x".join(map(str, matrix.shape)), "x".join(map(str, size)))
            return None
        matrix = np.abs(np.nan_to_num(matrix))
        if matrix.max() > 1.0:
            matrix = matrix / matrix.max()
        return matrix[::-1] if origin == "upper" else matrix

    def _paint_plane(self, ax: Any, data: np.ndarray, kwargs: dict[str, Any], style: dict[str, Any]) -> None:
        """The picture painted on a plane of a 3D axis, one face a pixel, thinned when it is large."""
        step = max(1, -(-max(data.shape[:2]) // self.MAX_PLANE_PIXELS))
        rows, columns = data.shape[:2]
        data = data[::step, ::step]
        mappable = None
        if data.ndim == 2:
            norm = kwargs.get("norm") or Normalize(kwargs.get("vmin"), kwargs.get("vmax"))
            mappable = ScalarMappable(norm=norm, cmap=kwargs.get("cmap") or "viridis")
            mappable.set_array(data)
            mappable.autoscale_None()
            colours = mappable.to_rgba(np.ma.masked_invalid(data))
        else:
            colours = data / 255.0 if data.dtype.kind in "ui" else data
        alpha = kwargs.get("alpha")
        if alpha is not None:
            if np.ndim(alpha) == 2:
                alpha = alpha[::step, ::step]
            colours = np.dstack([colours[..., :3], np.broadcast_to(alpha, data.shape[:2])])
        u = np.minimum(np.arange(data.shape[1] + 1) * step, columns) - 0.5
        v = np.minimum(np.arange(data.shape[0] + 1) * step, rows) - 0.5
        plane = str(self.opt("plane", style) or "z")
        grid = list(np.meshgrid(u, v))
        grid.insert("xyz".index(plane), np.full_like(grid[0], float(self.opt("plane_at", style) or 0.0)))
        ax.plot_surface(*grid, facecolors=colours, shade=False, rcount=data.shape[0] + 1,
                        ccount=data.shape[1] + 1, linewidth=0)
        if mappable is not None and bool(self.opt("colorbar", style)):
            self.add_colorbar(ax, mappable, style)

    def _shape_image(self, ax: Any, image: Any, size: tuple[int, int], style: dict[str, Any]) -> Any:
        """Turn, slant and clip the picture as asked; the transform it was turned by, None when it was not."""
        rows, columns = size
        middle = ((columns - 1) / 2.0, (rows - 1) / 2.0)
        turn = float(self.opt("rotate", style) or 0.0)
        slant = float(self.opt("shear", style) or 0.0)
        placed = None
        if turn or slant:
            move = (Affine2D().translate(-middle[0], -middle[1]).skew_deg(slant, 0.0).rotate_deg(turn)
                    .translate(*middle))
            placed = move + ax.transData
            image.set_transform(placed)
            corners = move.transform([(x, y) for x in (-0.5, columns - 0.5) for y in (-0.5, rows - 0.5)])
            ax.set_xlim(corners[:, 0].min(), corners[:, 0].max())
            ax.set_ylim(corners[:, 1].min(), corners[:, 1].max())
            ax._chartlibre_keep_aspect_box = True  # filling the axes would cut the turned picture

        shape = str(self.opt("clip", style) or "none")
        where = placed if placed is not None else ax.transData
        if shape == "circle":
            image.set_clip_path(Circle(middle, min(rows, columns) / 2.0, transform=where))
        elif shape == "ellipse":
            image.set_clip_path(Ellipse(middle, columns, rows, transform=where))
        elif shape == "rounded":
            corner = min(rows, columns) * 0.15
            image.set_clip_path(FancyBboxPatch((-0.5 + corner, -0.5 + corner), columns - 2 * corner,
                                               rows - 2 * corner, boxstyle=f"round,pad={corner}", transform=where))
        return placed

    def _name_cells(self, ax: Any, names: list[str], rows: list[str]) -> None:
        """The column names under the picture and the row names beside it, as far as they fit; no grid."""
        if names:
            step = -(-len(names) // self.MAX_COLUMN_LABELS)  # every step-th name: more would overlap
            ax.set_xticks(np.arange(0, len(names), step), names[::step])
            if len(names) > 8:
                ax.tick_params(axis="x", rotation=45)
        if rows and len(rows) <= 60:
            ax.set_yticks(np.arange(len(rows)), rows)
        ax.grid(False)
