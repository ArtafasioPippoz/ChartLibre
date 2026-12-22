"""One shape per row: ellipses, circles, boxes or wedges placed and sized by columns."""
from __future__ import annotations

from typing import Any, ClassVar

import numpy as np
from matplotlib.collections import PatchCollection
from matplotlib.colors import to_rgba
from matplotlib.patches import Circle, Ellipse, FancyBboxPatch, PathPatch, Wedge
from matplotlib.transforms import Affine2D
from mpl_toolkits.mplot3d import art3d

from app.plugin_api.charts.base import BaseAxisRenderer, SeriesData
from app.utils.coercion import column_of, to_numbers
from app.utils.logger import applogger

SHAPES: tuple[str, ...] = ("ellipse", "circle", "box", "wedge")
BOX_STYLES: tuple[str, ...] = ("square", "round", "round4", "sawtooth", "roundtooth")
#: One patch per row: past this a chart of shapes is a solid block, and slow to draw.
MAX_SHAPES: int = 20_000


class ShapesAxisRenderer(BaseAxisRenderer):
    """Ellipses, circles, boxes or wedges, one per row, centred on x, y."""

    SeriesStyles: ClassVar[tuple[str, ...]] = ()
    RequiredRoles: ClassVar[list[str]] = ["x", "y", "width"]
    OptionalRoles: ClassVar[list[str]] = ["height", "angle", "sweep", "color", "label"]
    RoleHelp: ClassVar[dict[str, str]] = {
        "x": "The centre of each shape, across.",
        "y": "The centre of each shape, upwards.",
        "width": "The width, or the diameter of a circle or wedge, in the units of x.",
        "height": "The height of an ellipse or box; as the width when left out.",
        "angle": "The turn in degrees; where a wedge starts.",
        "sweep": "How many degrees a wedge spans.",
        "color": "A number mapped through the colormap, or a colour's name.",
        "label": "A text written at each centre.",
    }
    Name: str = "Shapes"
    WhenToUse: str = "Use it to draw regions, footprints or confidence ellipses whose size and place are data."
    Category: str = "Pairwise data"
    Description: str = "An ellipse, circle, box or wedge for each row."
    Keywords: str = "shapes ellipse circle rectangle box wedge patch forme ellisse cerchio riquadro spicchio"
    Goals: ClassVar[list[str]] = ["describe"]
    Link: str = "https://matplotlib.org/stable/gallery/shapes_and_collections/patch_collection.html"

    Kwargs: ClassVar[dict[str, Any]] = {
        "shape": {"default": "ellipse", "type": list(SHAPES), "group": "Shape", "description": "What each row draws."},
        "box_style": {"default": "round", "type": list(BOX_STYLES), "group": "Shape",
                      "description": "The corners and edge of a box."},
        "arrow": {"default": False, "type": bool, "group": "Shape",
                  "description": "An arrow from each centre to the edge, the way the angle points."},
        "facecolor": {"default": None, "type": str, "kind": "color", "group": "Appearance",
                      "description": "Fill colour, when there is no color column. Empty follows the series."},
        "edgecolor": {"default": "black", "type": str, "kind": "color", "group": "Appearance",
                      "description": "Outline colour."},
        "linewidth": {"default": 0.8, "type": float, "min": 0.0, "max": 20.0, "group": "Appearance",
                      "description": "Outline width."},
        "alpha": {"default": 0.6, "type": float, "min": 0.0, "max": 1.0, "step": 0.05, "group": "Appearance",
                  "description": "Opacity."},
        "cmap": {"default": "viridis", "type": str, "group": "Colour mapping",
                 "description": "Colormap for a numeric color column."},
        "colorbar": {"default": False, "type": bool, "group": "Colour mapping",
                     "description": "Add a colorbar for a numeric color column."},
        "equal_aspect": {"default": True, "type": bool, "group": "Layout",
                         "description": "Same length for one unit of x and of y, so a circle stays round."},
        "plane": {"default": "z", "type": ["z", "x", "y"], "group": "3D plane",
                  "description": "On a 3D axis (Projection: 3d): the direction across which the shapes lie."},
        "plane_at": {"default": 0.0, "type": float, "group": "3D plane",
                     "description": "Where that plane is, on a 3D axis."},
    }

    def render_axis(self, ax: Any, series: list[SeriesData], options: dict) -> None:
        options = options or {}
        drawn = 0
        equal = False
        for index, sd in enumerate(series):
            style = self.merge_style(options, sd.style or {})
            if not (sd.style or {}).get("visible", True) or not self.ensure_required_roles(sd.df):
                continue
            chosen = self.get_kwargs(style)
            numbers = {role: to_numbers(column_of(sd.df, role)).to_numpy(dtype=float)
                       for role in ("x", "y", "width", "height", "angle", "sweep") if role in sd.df.columns}
            width = numbers["width"]
            height = numbers.get("height", width)
            angle = np.nan_to_num(numbers.get("angle", np.zeros_like(width)))
            sweep = np.nan_to_num(numbers.get("sweep", np.full_like(width, 90.0)))
            keep = np.isfinite(numbers["x"]) & np.isfinite(numbers["y"]) & (width > 0) & (height > 0)
            rows = np.flatnonzero(keep)
            if len(rows) > MAX_SHAPES:
                applogger.warning("Shapes: %d rows, the first %d are drawn.", len(rows), MAX_SHAPES)
                rows = rows[:MAX_SHAPES]
            if not len(rows):
                continue
            shape = str(chosen.get("shape") or "ellipse")
            patches = [self._patch(shape, str(chosen.get("box_style") or "round"), numbers["x"][r], numbers["y"][r],
                                   width[r], height[r], angle[r], sweep[r]) for r in rows]

            values = sd.df["color"].iloc[rows] if "color" in sd.df.columns else None
            mapped = None if values is None else to_numbers(values).to_numpy(dtype=float)
            look: dict[str, Any] = {"edgecolor": chosen.get("edgecolor") or "none",
                                    "linewidth": chosen.get("linewidth"), "alpha": chosen.get("alpha")}
            if mapped is not None and np.isfinite(mapped).any():
                collection = PatchCollection(patches, cmap=chosen.get("cmap") or "viridis", **look)
                collection.set_array(mapped)
            else:
                faces: Any = chosen.get("facecolor") or self.series_color(style, index)
                if values is not None:
                    try:
                        faces = [to_rgba(str(value)) for value in values]
                    except ValueError:
                        applogger.warning("Shapes: the color column holds neither numbers nor colour names.")
                collection = PatchCollection(patches, facecolor=faces, **look)
            if getattr(ax, "name", "") == "3d":
                self._on_plane(ax, sd, patches, collection, rows, numbers, chosen)
                if chosen.get("colorbar") and collection.get_array() is not None:
                    self.add_colorbar(ax, collection, style)
                drawn += len(rows)
                continue
            collection.set_label(str((sd.style or {}).get("label") or sd.name))
            ax.add_collection(collection)

            for row in rows:
                if chosen.get("arrow"):
                    turn = np.radians(angle[row])
                    centre = (numbers["x"][row], numbers["y"][row])
                    tip = (centre[0] + width[row] / 2 * np.cos(turn), centre[1] + width[row] / 2 * np.sin(turn))
                    ax.annotate("", xy=tip, xytext=centre, arrowprops={"arrowstyle": "->", "color": "black"})
                if "label" in sd.df.columns:
                    ax.text(numbers["x"][row], numbers["y"][row], str(sd.df["label"].iloc[row]), ha="center",
                            va="center", fontsize="small")
            if chosen.get("colorbar") and collection.get_array() is not None:
                self.add_colorbar(ax, collection, style)
            equal = equal or bool(chosen.get("equal_aspect"))
            drawn += len(rows)
        if drawn and getattr(ax, "name", "") != "3d":
            ax.autoscale_view()
            if equal:
                ax.set_aspect("equal", adjustable="datalim")
        self.apply_annotations(ax, options)

    def _on_plane(self, ax: Any, sd: SeriesData, patches: list[Any], collection: Any, rows: Any,
                  numbers: dict[str, Any], chosen: dict[str, Any]) -> None:
        """The same shapes lying on a plane of a 3D axis, each a patch of its own; the arrows are left out."""
        plane = str(chosen.get("plane") or "z")
        at = float(chosen.get("plane_at") or 0.0)
        collection.update_scalarmappable()
        faces = collection.get_facecolor()

        def place(u: Any, v: Any) -> list[Any]:
            points = [u, v]
            points.insert("xyz".index(plane), np.full_like(u, at, dtype=float))
            return points

        for index, (patch, row) in enumerate(zip(patches, rows)):
            outline = patch.get_path().transformed(patch.get_patch_transform()).vertices
            ax.auto_scale_xyz(*place(outline[:, 0], outline[:, 1]), had_data=ax.has_data() or index > 0)
            flat = PathPatch(patch.get_path().transformed(patch.get_patch_transform()),
                             facecolor=faces[index % len(faces)], edgecolor=chosen.get("edgecolor") or "none",
                             linewidth=chosen.get("linewidth"), alpha=chosen.get("alpha"))
            ax.add_patch(flat)
            art3d.pathpatch_2d_to_3d(flat, z=at, zdir=plane)
            if "label" in sd.df.columns:
                centre = place(np.array(numbers["x"][row]), np.array(numbers["y"][row]))
                ax.text(*[float(value) for value in centre], str(sd.df["label"].iloc[row]), ha="center",
                        va="center", fontsize="small", zorder=1000)

    @staticmethod
    def _patch(shape: str, box_style: str, x: float, y: float, width: float, height: float, angle: float,
               sweep: float) -> Any:
        if shape == "circle":
            return Circle((x, y), width / 2)
        if shape == "wedge":
            return Wedge((x, y), width / 2, angle, angle + sweep)
        if shape != "box":
            return Ellipse((x, y), width, height, angle=angle)
        small = min(width, height)
        detail = {"square": "", "sawtooth": f",tooth_size={small * 0.08}",
                  "roundtooth": f",tooth_size={small * 0.08}"}.get(box_style, f",rounding_size={small * 0.2}")
        box = FancyBboxPatch((x - width / 2, y - height / 2), width, height, boxstyle=f"{box_style},pad=0{detail}")
        return PathPatch(Affine2D().rotate_deg_around(x, y, angle).transform_path(box.get_path()))
