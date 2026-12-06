"""A matplotlib SVG made ready for QtSvg, which paints the report's PDF figures.

QtSvg draws an SVG on any QPainter - on a QPdfWriter as vector paths - but
ignores ``clip-path``, and matplotlib clips every plotted line and patch to
its axes that way. So the figure is cut into runs: consecutive drawing
elements that share one clip (or none), each run an SVG of its own holding
those elements alone (with every ``<defs>``, which later text reuses). The
painter draws the runs in order, each under its clip set on the painter -
a vector clip in the PDF too. Nothing here needs Qt.

A figure that needs what QtSvg cannot draw - ``<filter>``, which matplotlib
uses for Gouraud shading - is reported as such, for the caller to draw it
another way.
"""
from __future__ import annotations

import copy
import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass

_SVG = "http://www.w3.org/2000/svg"
_XLINK = "http://www.w3.org/1999/xlink"
ET.register_namespace("", _SVG)
ET.register_namespace("xlink", _XLINK)

#: Elements QtSvg cannot draw as matplotlib means them.
UNSUPPORTED = ("filter",)

#: A figure with more drawing elements than this - path vertices and markers,
#: as :func:`drawing_size` counts them - makes a heavy vector PDF, slow to
#: write and to open: the report suggests PNG for it. A scatter of 100,000
#: points is well over; the busiest figure of the renderer showcase is about
#: 17,000.
HEAVY_FIGURE_ELEMENTS = 50_000

_VERTEX = re.compile(rb"(?<![A-Za-z])[MLQC] (?=[-+]?[\d.])")


@dataclass(frozen=True, slots=True)
class Clip:
    """A clip region in the SVG's own user units: a rectangle, or a path's
    ``d`` with the ``transform`` written on it."""

    rect: tuple[float, float, float, float] | None = None
    path: str = ""
    transform: str = ""


@dataclass(frozen=True, slots=True)
class Run:
    """One run of the figure: an SVG to paint whole, and the clip to paint it under."""

    svg: bytes
    clip: Clip | None


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _clip_id(element: ET.Element) -> str | None:
    match = re.fullmatch(r"\s*url\(#([^)]+)\)\s*", element.get("clip-path", ""))
    return match.group(1) if match else None


def drawing_size(svg: bytes) -> int:
    """About how many elements *svg* draws: path vertices (the M, L, Q and C
    matplotlib writes) and markers (``<use>``)."""
    return svg.count(b"<use") + len(_VERTEX.findall(svg))


def unsupported(svg: bytes) -> bool:
    """Whether *svg* uses an element QtSvg cannot draw as matplotlib means it."""
    return any(f"<{name}".encode() in svg for name in UNSUPPORTED)


def _drop_empty_paths(root: ET.Element) -> None:
    """Remove ``<path>`` elements without an outline - an empty glyph of a
    control character, an empty line - and every ``<use>`` of them: QtSvg
    logs a warning for each, and they draw nothing."""
    empty: set[str] = set()
    for parent in list(root.iter()):
        for child in list(parent):
            if _local(child.tag) == "path" and not (child.get("d") or "").strip():
                if child.get("id"):
                    empty.add(child.get("id"))
                parent.remove(child)
    if empty:
        for parent in list(root.iter()):
            for child in list(parent):
                if _local(child.tag) == "use" and (child.get(f"{{{_XLINK}}}href") or "").lstrip("#") in empty:
                    parent.remove(child)


def _clips(root: ET.Element) -> dict[str, Clip]:
    found: dict[str, Clip] = {}
    for clip_path in root.iter(f"{{{_SVG}}}clipPath"):
        shapes = list(clip_path)
        if len(shapes) != 1:
            continue
        shape = shapes[0]
        if _local(shape.tag) == "rect":
            values = [float(shape.get(name, "0")) for name in ("x", "y", "width", "height")]
            found[clip_path.get("id", "")] = Clip(rect=(values[0], values[1], values[2], values[3]),
                                                  transform=shape.get("transform", ""))
        elif _local(shape.tag) == "path":
            found[clip_path.get("id", "")] = Clip(path=shape.get("d", ""), transform=shape.get("transform", ""))
    return found


def split_runs(svg: bytes) -> list[Run]:
    """Cut *svg* into the runs that paint it, in drawing order.

    A drawing element is one that carries a ``clip-path`` (kept whole, with
    its children) or a leaf outside any ``<defs>``; groups between them are
    kept in every run, for their transforms and styles. A clip that is not a
    single rectangle or path is left out - its elements are drawn unclipped.
    """
    root = ET.fromstring(svg)
    _drop_empty_paths(root)
    clips = _clips(root)

    # Each drawing element, by identity, -> the run it belongs to.
    run_of: dict[int, int] = {}
    keys: list[str | None] = []

    def assign(element: ET.Element) -> None:
        for child in element:
            name = _local(child.tag)
            if name in ("defs", "clipPath", "style", "metadata", "title"):
                continue
            clip = _clip_id(child)
            if clip is not None or len(child) == 0:
                key = clip if clip in clips else None
                if not keys or keys[-1] != key:
                    keys.append(key)
                run_of[id(child)] = len(keys) - 1
            else:
                assign(child)

    assign(root)
    if not keys:
        return [Run(svg=ET.tostring(root), clip=None)]

    def filtered(element: ET.Element, run: int) -> ET.Element:
        kept = ET.Element(element.tag, element.attrib)
        kept.text, kept.tail = element.text, element.tail
        for child in element:
            if _local(child.tag) in ("defs", "clipPath", "style", "metadata", "title"):
                kept.append(copy.deepcopy(child))
            elif id(child) in run_of:
                if run_of[id(child)] == run:
                    copied = copy.deepcopy(child)
                    copied.attrib.pop("clip-path", None)  # the painter clips it
                    kept.append(copied)
                else:  # another run's: only the glyphs it defines, which later text uses
                    kept.extend(copy.deepcopy(defs) for defs in child.iter(f"{{{_SVG}}}defs"))
            else:
                kept.append(filtered(child, run))
        return kept

    return [
        Run(svg=ET.tostring(filtered(root, run)), clip=clips.get(key) if key is not None else None)
        for run, key in enumerate(keys)
    ]
