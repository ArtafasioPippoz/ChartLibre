"""A text or a picture over (or behind) a whole figure: a watermark, a logo.

Kept in the figure's options - the picture too, as base64 PNG, so a project file carries it wherever it goes.
"""
from __future__ import annotations

import base64
import binascii
import io
from pathlib import Path
from typing import Any

import numpy as np
from matplotlib.colors import is_color_like
from matplotlib.figure import Figure
from matplotlib.image import BboxImage
from matplotlib.transforms import Bbox

from app.utils.logger import applogger

#: (value, label): where it sits.
PLACES: tuple[tuple[str, str], ...] = (
    ("center", "Center"), ("upper left", "Upper left"), ("upper right", "Upper right"),
    ("lower left", "Lower left"), ("lower right", "Lower right"), ("fill", "Fill the figure"),
)
#: The longer side a picture is kept at: enough to print, small enough for a project file.
MAX_PIXELS: int = 1200
_MARGIN: float = 0.02


def encode_picture(path: Path | str) -> str:
    """The picture at *path* as the text kept in the options; OSError or ValueError if it is not a picture."""
    from PIL import Image

    with Image.open(path) as picture:
        picture = picture.convert("RGBA")
        picture.thumbnail((MAX_PIXELS, MAX_PIXELS))
        buffer = io.BytesIO()
        picture.save(buffer, format="PNG")
    return base64.b64encode(buffer.getvalue()).decode("ascii")


def decode_picture(text: str) -> np.ndarray | None:
    """The pixels of a picture kept in the options; None when there is none or it cannot be read."""
    if not text:
        return None
    from PIL import Image

    try:
        with Image.open(io.BytesIO(base64.b64decode(text, validate=True))) as picture:
            return np.asarray(picture.convert("RGBA"))
    except (binascii.Error, OSError, ValueError):
        applogger.warning("A picture kept in the figure cannot be read: left out.")
        return None


def _number(options: dict[str, Any], key: str, default: float) -> float:
    try:
        value = float(options.get(key, default))
    except (TypeError, ValueError):
        return default
    return value if np.isfinite(value) else default


def apply_watermark(figure: Figure, options: dict[str, Any]) -> None:
    """Draw the figure's watermark text and picture, as its options say; nothing when neither is set."""
    text = str(options.get("watermark_text") or "").strip()
    picture = str(options.get("watermark_image") or "")
    if not text and not picture:
        return
    place = str(options.get("watermark_place") or "center")
    if place not in dict(PLACES):
        place = "center"
    alpha = min(max(_number(options, "watermark_alpha", 0.25), 0.0), 1.0)
    zorder = -1.0 if options.get("watermark_behind") else 100.0
    vertical, _, horizontal = place.partition(" ")
    ha = horizontal or "center"
    va = {"upper": "top", "lower": "bottom"}.get(vertical, "center")
    x = {"left": _MARGIN, "right": 1.0 - _MARGIN}.get(ha, 0.5)
    y = {"top": 1.0 - _MARGIN, "bottom": _MARGIN}.get(va, 0.5)

    pixels = decode_picture(picture)
    if pixels is not None:
        share = min(max(_number(options, "watermark_scale", 30.0), 1.0), 100.0) / 100.0
        rows, columns = pixels.shape[:2]

        def box(renderer: Any = None) -> Bbox:
            # Measured at each draw: the figure is resized without being rendered again.
            full = figure.bbox
            if place == "fill":
                return Bbox.from_bounds(full.x0, full.y0, full.width, full.height)
            width = full.width * share
            height = width * rows / columns
            left = full.x0 + x * full.width - {"left": 0.0, "right": width}.get(ha, width / 2)
            bottom = full.y0 + y * full.height - {"bottom": 0.0, "top": height}.get(va, height / 2)
            return Bbox.from_bounds(left, bottom, width, height)

        image = BboxImage(box, origin="upper", alpha=alpha, zorder=zorder, interpolation="antialiased")
        image.set_data(pixels)
        image.set_gid("watermark")
        image.set_clip_on(False)
        figure.add_artist(image)

    if text:
        colour = str(options.get("watermark_color") or "")
        size = _number(options, "watermark_size", 0.0)
        if place == "fill":
            x, y, ha, va = 0.5, 0.5, "center", "center"
        figure.text(x, y, text, ha=ha, va=va, rotation=_number(options, "watermark_angle", 0.0), alpha=alpha,
                    fontsize=size if size > 0 else 48.0, color=colour if is_color_like(colour) else "gray",
                    zorder=zorder, rotation_mode="anchor", gid="watermark")
