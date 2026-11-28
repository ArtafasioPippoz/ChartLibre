"""A marker drawn as a path, written as SVG path data: "M50,10 L90,90 L10,90 Z".

All of the path commands are read (M L H V C S Q T A Z, absolute and relative), so the "d" of any SVG can be
pasted. As a marker the path is centred on the middle of its bounding box, turned the right way up (SVG's y goes
down, a chart's goes up) and scaled so that its longer side is the marker's size.
"""
from __future__ import annotations

import math
import re
from collections.abc import Iterator, Sequence
from typing import Any

import numpy as np
from matplotlib.path import Path

MAX_LENGTH = 20_000
_START = re.compile(r"\s*[Mm]\s*[-+.\d]")
_NUMBER = re.compile(r"[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?")
_SEPARATORS = re.compile(r"[\s,]*")
_ARGUMENTS = {"M": 2, "L": 2, "H": 1, "V": 1, "C": 6, "S": 4, "Q": 4, "T": 2, "A": 7, "Z": 0}


def looks_like_path(text: Any) -> bool:
    """Whether *text* begins as SVG path data does ("M" and a number); it may still not be readable."""
    return isinstance(text, str) and _START.match(text) is not None


def _commands(text: str) -> Iterator[tuple[str, list[float]]]:
    """(command letter, its numbers), each repeated group as a command of its own; ValueError for anything else."""
    def skip(at: int) -> int:
        found = _SEPARATORS.match(text, at)
        return found.end() if found else at

    at, command = skip(0), ""
    while at < len(text):
        if text[at].upper() in _ARGUMENTS:
            command = text[at]
            at += 1
        elif not command or command in "Zz":
            raise ValueError("a number with no command")
        values: list[float] = []
        for index in range(_ARGUMENTS[command.upper()]):
            at = skip(at)
            if command in "Aa" and index in (3, 4):  # an arc's two flags may be written together: "0 011 1"
                if text[at:at + 1] not in ("0", "1"):
                    raise ValueError("an arc flag is 0 or 1")
                values.append(float(text[at]))
                at += 1
                continue
            found = _NUMBER.match(text, at)
            if found is None:
                raise ValueError("a number is missing")
            values.append(float(found.group()))
            at = found.end()
        yield command, values
        command = {"M": "L", "m": "l"}.get(command, command)  # more pairs after a move are lines
        at = skip(at)


def _arc(start: np.ndarray, values: Sequence[float], end: np.ndarray) -> list[np.ndarray]:
    """The cubic Bézier points (three a piece) of SVG's elliptical arc from *start* to *end*."""
    rx, ry = abs(values[0]), abs(values[1])
    if np.allclose(start, end):
        return []
    if rx == 0 or ry == 0:
        return [start, end, end]  # a straight line, as SVG says
    cos, sin = math.cos(math.radians(values[2])), math.sin(math.radians(values[2]))
    large, sweep = bool(values[3]), bool(values[4])
    dx, dy = (start - end) / 2
    x, y = cos * dx + sin * dy, -sin * dx + cos * dy
    grow = (x / rx) ** 2 + (y / ry) ** 2
    if grow > 1:  # radii too small to reach: enlarged until they do
        rx, ry = rx * math.sqrt(grow), ry * math.sqrt(grow)
    below = (rx * y) ** 2 + (ry * x) ** 2
    factor = math.sqrt(max(0.0, ((rx * ry) ** 2 - below) / below))
    if large == sweep:
        factor = -factor
    cx, cy = factor * rx * y / ry, -factor * ry * x / rx
    centre = np.array([cos * cx - sin * cy, sin * cx + cos * cy]) + (start + end) / 2
    first = math.atan2((y - cy) / ry, (x - cx) / rx)
    turn = math.atan2((-y - cy) / ry, (-x - cx) / rx) - first
    if sweep and turn < 0:
        turn += 2 * math.pi
    elif not sweep and turn > 0:
        turn -= 2 * math.pi
    pieces = max(1, math.ceil(abs(turn) / (math.pi / 2) - 1e-9))
    step = turn / pieces
    reach = 4 / 3 * math.tan(step / 4)
    matrix = np.array([[cos * rx, -sin * ry], [sin * rx, cos * ry]])
    points: list[np.ndarray] = []
    for piece in range(pieces):
        a, b = first + piece * step, first + (piece + 1) * step
        from_ = np.array([math.cos(a), math.sin(a)])
        to = np.array([math.cos(b), math.sin(b)])
        for unit in (from_ + reach * np.array([-from_[1], from_[0]]), to - reach * np.array([-to[1], to[0]]), to):
            points.append(centre + matrix @ unit)
    points[-1] = end
    return points


def _build(text: str) -> tuple[list[np.ndarray], list[int]]:
    vertices: list[np.ndarray] = []
    codes: list[int] = []
    current = start = np.zeros(2)
    cubic: np.ndarray | None = None  # the last control point, which S and T mirror
    quadratic: np.ndarray | None = None

    def add(code: int, *points: np.ndarray) -> None:
        vertices.extend(points)
        codes.extend([code] * len(points))

    for command, values in _commands(text):
        kind, relative = command.upper(), command.islower()
        base = current if relative else np.zeros(2)
        next_cubic = next_quadratic = None
        if kind == "Z":
            add(Path.CLOSEPOLY, start)
            current = start
        else:
            if codes and codes[-1] == Path.CLOSEPOLY and kind != "M":
                add(Path.MOVETO, current)  # drawing on after Z: a new outline from where it closed
            pairs = [base + np.array(values[i:i + 2]) for i in range(0, len(values) - 1, 2)]
            if kind == "M":
                current = start = pairs[0]
                add(Path.MOVETO, current)
            elif kind in ("L", "H", "V"):
                if kind == "L":
                    current = pairs[0]
                else:
                    axis = 0 if kind == "H" else 1
                    current = current.copy()
                    current[axis] = values[0] + (current[axis] if relative else 0.0)
                add(Path.LINETO, current)
            elif kind in ("C", "S"):
                if kind == "S":
                    pairs.insert(0, current if cubic is None else 2 * current - cubic)
                add(Path.CURVE4, *pairs)
                next_cubic, current = pairs[1], pairs[2]
            elif kind in ("Q", "T"):
                if kind == "T":
                    pairs.insert(0, current if quadratic is None else 2 * current - quadratic)
                add(Path.CURVE3, *pairs)
                next_quadratic, current = pairs[0], pairs[1]
            else:  # A
                end = base + np.array(values[5:7])
                points = _arc(current, values, end)
                if points:
                    add(Path.CURVE4, *points)
                current = end
        cubic, quadratic = next_cubic, next_quadratic
    return vertices, codes


def parse(text: Any) -> Path | None:
    """*text* as a path in its own coordinates; None when it is not path data or draws nothing."""
    if not looks_like_path(text) or len(text) > MAX_LENGTH:
        return None
    try:
        vertices, codes = _build(text.strip())
    except ValueError:
        return None
    points = np.array(vertices, dtype=float)
    if len(points) < 2 or not np.isfinite(points).all() or float(np.ptp(points, axis=0).max()) <= 0:
        return None
    return Path(points, codes)


def marker_path(text: Any) -> Path | None:
    """*text* as matplotlib draws a marker: centred, y upwards, from -1 to 1 along its longer side."""
    path = parse(text)
    if path is None:
        return None
    box = path.get_extents()
    half = max(box.width, box.height) / 2
    if not half > 0:
        return None
    centre = np.array([(box.x0 + box.x1) / 2, (box.y0 + box.y1) / 2])
    return Path((path.vertices - centre) / half * np.array([1.0, -1.0]), path.codes)


def points_of(text: Any) -> tuple[list[tuple[float, float]], bool] | None:
    """The corners of a path that is one outline of straight lines, and whether it is closed; None otherwise."""
    path = parse(text)
    if path is None:
        return None
    codes = [int(code) for code in path.codes]
    closed = codes[-1] == int(Path.CLOSEPOLY)
    inner = codes[1:-1] if closed else codes[1:]
    if any(code != Path.LINETO for code in inner):
        return None
    corners = path.vertices[:-1] if closed else path.vertices
    return [(float(x), float(y)) for x, y in corners], closed


def text_of(points: Sequence[tuple[float, float]], closed: bool) -> str:
    """The path data of an outline through *points*; "" for none."""
    if not points:
        return ""
    corners = " L".join(f"{round(x, 3):.10g},{round(y, 3):.10g}" for x, y in points)
    return f"M{corners}{' Z' if closed else ''}"
