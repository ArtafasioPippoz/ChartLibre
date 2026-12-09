"""Markers beyond the combo's list: kept as the text typed, drawn as what matplotlib takes.

    "o", "s", "^"...           matplotlib's own codes, as they are
    "★", "A", "♣"              one character, drawn as mathtext "$★$" in DejaVu Sans
    "$\\clubsuit$"             matplotlib's mathtext, as it is
    "(5, 1, 0)"                matplotlib's (sides, style, angle): 0 polygon, 1 star, 2 asterisk
    "(5, 1, 0, 0.38)"          a star with an inner radius of its own (matplotlib's is 0.5), drawn as a path
    "M50,10 L90,90 L10,90 Z"   SVG path data, drawn as a path (charts.svg_path)

A character is accepted only when DejaVu Sans - the font shipped inside matplotlib, the same on macOS, Windows
and Linux - has it: a system font would draw it differently on each, or not at all (emoji), and the chart would
not look the same where the project is opened.
"""
from __future__ import annotations

import ast
from collections.abc import Mapping
from functools import cache
from typing import Any

from matplotlib.colors import is_color_like
from matplotlib.markers import MarkerStyle
from matplotlib.path import Path
from matplotlib.transforms import Affine2D

from app.plugin_api.charts import svg_path

_SPECIAL = {"$": r"\$", "\\": r"\backslash", "_": r"\_", "^": r"\^{}", "{": r"\{", "}": r"\}",
            "#": r"\#", "%": r"\%", "&": r"\&", "~": r"\sim", " ": r"\ "}


#: The marker list's arrow, pointing right: the one made to show a direction (charts.marker_rotation).
ARROW = "M0,38 L55,38 L55,15 L100,50 L55,85 L55,62 L0,62 Z"

#: The inner radius of matplotlib's own stars, as a fraction of the outer one.
STAR_INNER = 0.5


def shape_of(text: Any) -> tuple[int, int, float, float] | None:
    """(sides, style, angle, inner radius) of "(5, 1, 0)" or "(5, 1, 0, 0.38)"; None for anything else.

    2 to 24 sides; style 0 a polygon, 1 a star, 2 an asterisk. Only a star takes an inner radius, over 0 and up
    to 1.
    """
    if not isinstance(text, str) or not text.strip().startswith("("):
        return None
    try:
        value = ast.literal_eval(text.strip())
    except (ValueError, SyntaxError):
        return None
    if not (isinstance(value, tuple) and len(value) in (2, 3, 4) and all(isinstance(v, (int, float)) for v in value)
            and isinstance(value[0], int) and 2 <= value[0] <= 24 and value[1] in (0, 1, 2)):
        return None
    if len(value) == 4 and not (value[1] == 1 and 0 < value[3] <= 1):
        return None
    angle = float(value[2]) if len(value) > 2 else 0.0
    return value[0], int(value[1]), angle, float(value[3]) if len(value) == 4 else STAR_INNER


def shape_text(sides: int, style: int, angle: float = 0.0, inner: float = STAR_INNER) -> str:
    """The stored text of a shape: the inner radius only for a star whose own differs from matplotlib's."""
    parts = [str(int(sides)), str(int(style)), f"{angle:g}"]
    if style == 1 and abs(inner - STAR_INNER) > 1e-9:
        parts.append(f"{inner:g}")
    return f"({', '.join(parts)})"


@cache
def _dejavu_has(char: str) -> bool:
    import os

    import matplotlib
    from matplotlib.ft2font import FT2Font

    path = os.path.join(matplotlib.get_data_path(), "fonts", "ttf", "DejaVuSans.ttf")  # inside matplotlib itself
    return FT2Font(path).get_char_index(ord(char)) != 0


@cache
def _valid(marker: Any) -> bool:
    try:
        MarkerStyle(marker)
    except (ValueError, TypeError):
        return False
    if isinstance(marker, str) and marker.startswith("$"):
        from matplotlib.mathtext import MathTextParser

        try:
            MathTextParser("path").parse(marker)
        except ValueError:
            return False
    return True


#: matplotlib's tick and caret markers are the integers 0-11; the combo keeps them as text. "1"-"4" and "8" are
#: string codes of their own (tri, octagon), so they stay strings.
_INTEGER_CODES = {"0", "5", "6", "7", "9", "10", "11"}


def to_matplotlib(text: Any) -> Any:
    """What matplotlib draws for *text*; None when it is none of the forms above."""
    if not isinstance(text, str):
        return text
    stripped = text.strip()
    if stripped in _INTEGER_CODES:
        return int(stripped)
    if stripped.startswith("("):
        shape = shape_of(stripped)
        if shape is None:
            return None
        sides, _style, angle, inner = shape
        value = ast.literal_eval(stripped)
        if len(value) < 4:
            return value
        star: Path = Path.unit_regular_star(sides, inner)
        return Affine2D().rotate_deg(angle).transform_path(star)
    if len(stripped) == 1:
        if stripped in MarkerStyle.markers:  # matplotlib's own code, "^" and "_" among them: never as text
            return stripped
        if not (stripped.isprintable() and _dejavu_has(stripped)):
            return None
        return f"${_SPECIAL.get(stripped, stripped)}$"
    if svg_path.looks_like_path(stripped):
        return svg_path.marker_path(stripped)
    if stripped.startswith("$") and stripped.endswith("$") and len(stripped) > 2:
        return stripped if _valid(stripped) else None
    return stripped if stripped in MarkerStyle.markers else None


def drawn_or(text: Any, fallback: Any) -> Any:
    """The marker a chart that draws its own points takes from a series' style: *fallback* when the style says
    nothing, "default", a picture or what cannot be drawn; "" for "none"; else what *text* draws."""
    if not isinstance(text, str) or text.strip().lower() in ("", "default") or text.startswith("image:"):
        return fallback
    if text.strip().lower() == "none":
        return ""
    drawn = to_matplotlib(text)
    return fallback if drawn is None else drawn


#: A series' marker edge in the markers' own fill colour, whatever that is (Series properties > Marker > Edge:
#: Same as the fill, issue #43): matplotlib's word for it in a scatter.
FACE = "face"


def edge_of(style: Mapping[str, Any], *, face: bool = False) -> dict[str, Any]:
    """The keywords a drawn marker takes from a series' "markeredgecolor" and "markeredgewidth" (points, 0 no edge);
    nothing for what is absent or cannot be drawn, which the chart then decides.

    An edge the same as the fill (FACE) only for a chart that says it draws one (*face*): the others leave the
    edge to their own default - a line's markers, matplotlib's, take the colour of their fill already.
    """
    found: dict[str, Any] = {}
    colour = str(style.get("markeredgecolor") or "").strip()
    if colour.lower() == FACE:
        if face:
            found["markeredgecolor"] = FACE
    elif colour and is_color_like(colour):
        found["markeredgecolor"] = colour
    try:
        width = float(style["markeredgewidth"])
    except (KeyError, TypeError, ValueError):
        return found
    if 0 <= width < float("inf"):
        found["markeredgewidth"] = width
    return found


def is_custom(text: Any) -> bool:
    """Whether *text* is a marker of its own (not a code of matplotlib's) that can be drawn."""
    if isinstance(text, str) and text.startswith("image:") and len(text) > 6:
        return True  # a picture of the project (charts.picture_markers)
    return (isinstance(text, str) and text.strip() not in MarkerStyle.markers
            and to_matplotlib(text) is not None)
