"""The style's property cycle, axes.prop_cycle: its text in the style editor and the model its editor changes.

The text is the one a .mplstyle file holds - ``cycler('color', ['0072B2', ...]) + cycler('linestyle', [...])`` -
with colours as bare hex, without "#" (Matplotlib's style reader adds it), read back by :func:`parse_cycler_text`.

:class:`CycleSpec` is the cycle as a table: a column per property (colour, line style, marker, ...), a row per step
of the cycle, every column as long as the others; what the cycler editor shows and changes, without Qt.
"""
from __future__ import annotations

import ast
from dataclasses import dataclass, field
from typing import Any, cast

import cycler as _cycler
import matplotlib as mpl
from matplotlib.colors import to_hex
from matplotlib.rcsetup import validate_cycler

# ---------------------------------------------------------------------------
# Colours as the style file writes them
# ---------------------------------------------------------------------------

_HEX = set("0123456789aAbBcCdDeEfF")


def strip_hash(s: str) -> str:
    """Remove leading ``#`` from a CSS hex color string; no-op otherwise."""
    if not isinstance(s, str):
        return s
    t = s.strip()
    if t.startswith("#") and len(t) in (4, 5, 7, 9) and all(c in _HEX for c in t[1:]):
        return t[1:]
    return s


def add_hash(s: str) -> str:
    """Add ``#`` to a bare CSS hex string for use in rcParams."""
    if not isinstance(s, str):
        return s
    t = s.strip()
    if t.startswith("#"):
        return t
    if len(t) in (3, 4, 6, 8) and all(c in _HEX for c in t):
        return "#" + t
    return s


def _item_to_str(prop: str, value: object) -> str:
    """One cycler entry as text: a colour tuple as bare hex, not "(0.1, 0.2, 0.3)".

    A cycler can hold colours as RGB(A) tuples (a style written by another tool,
    or Matplotlib's own conversion). Written as the tuple's repr they could not be
    read back - "invalid RGBA argument" - so they are written as hex.
    """
    if prop == "color" and isinstance(value, (list, tuple)) and len(value) in (3, 4):
        try:
            return strip_hash(to_hex(tuple(float(v) for v in value), keep_alpha=len(value) == 4))
        except (TypeError, ValueError):
            pass
    return strip_hash(str(value))


def _item_for_text(prop: str, value: object) -> object:
    """One cycler entry for the text: a number stays a number (a width, a size), the rest as text."""
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return value
    return _item_to_str(prop, value)


def _color_from_text(text: object) -> str:
    """A cycler colour read from the text: bare hex, a name, or an RGB(A) tuple written out."""
    raw = str(text).strip()
    if raw[:1] in ("(", "["):
        try:
            parsed = ast.literal_eval(raw)
            if isinstance(parsed, (list, tuple)) and len(parsed) in (3, 4):
                return to_hex(tuple(float(v) for v in parsed), keep_alpha=len(parsed) == 4)
        except (ValueError, SyntaxError, TypeError):
            pass
    return add_hash(raw)


# ---------------------------------------------------------------------------
# Text <-> Cycler
# ---------------------------------------------------------------------------

def _ordered(props: object) -> list[str]:
    """Properties in one order, colour first: Cycler.keys is a set, and the text must not change between runs."""
    return sorted((str(p) for p in cast(Any, props)), key=lambda p: (p != "color", p))


def cycler_to_text(cyc: _cycler.Cycler) -> str:
    """The style-file text of a cycler: a sum of one cycler(prop, [...]) per property, colour first."""
    return " + ".join(
        f"cycler('{p}', {[_item_for_text(p, d[p]) for d in cyc]!r})" for p in _ordered(cyc.keys)
    )


def _entry(prop: str, value: object) -> object:
    """One entry of a cycler read from the text: a colour as Matplotlib takes it, a number as a number."""
    if prop == "color":
        return _color_from_text(value)
    return value


def _one_cycler(prop: object, values: object) -> _cycler.Cycler:
    """cycler(prop, values) for one property, its colours made readable; ValueError if it is not one."""
    if not isinstance(prop, str) or not prop.strip() or not isinstance(values, (list, tuple)) or not values:
        raise ValueError("not a property and a list of values")
    name = prop.strip()
    return _cycler.cycler(name, [_entry(name.lower(), v) for v in values])


def _cycler_from_node(node: ast.AST) -> _cycler.Cycler:
    """The cycler an expression of cycler(...) calls, added or multiplied, stands for; ValueError otherwise."""
    if isinstance(node, ast.BinOp) and isinstance(node.op, (ast.Add, ast.Mult)):
        left, right = _cycler_from_node(node.left), _cycler_from_node(node.right)
        return left + right if isinstance(node.op, ast.Add) else left * right
    if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "cycler"):
        raise ValueError("not a cycler() call")
    if len(node.args) == 2 and not node.keywords:
        prop_node = node.args[0]
        # An unquoted name, cycler(color, [...]), was read before and is kept.
        prop = prop_node.id if isinstance(prop_node, ast.Name) else ast.literal_eval(prop_node)
        return _one_cycler(prop, ast.literal_eval(node.args[1]))
    if not node.args and node.keywords:
        parts = [_one_cycler(kw.arg, ast.literal_eval(kw.value)) for kw in node.keywords]
        result = parts[0]
        for part in parts[1:]:
            result = result + part
        return result
    raise ValueError("cycler() takes a property and a list, or property=list")


def parse_cycler_text(raw: str) -> _cycler.Cycler | None:
    """The cycler a style-file text stands for; None if it is not one.

    "cycler('color', [...])", a sum or product of them (a colour and a line style
    in turn, as the journal styles have), or the keyword form cycler(color=[...]);
    the values strings or numbers.
    """
    try:
        return _cycler_from_node(ast.parse(str(raw).strip(), mode="eval").body)
    except (SyntaxError, ValueError, TypeError):
        return None


# ---------------------------------------------------------------------------
# The model the cycler editor changes
# ---------------------------------------------------------------------------

#: The properties the editor offers, in its order; any other Line2D property a style holds is kept as it is.
PROPERTIES: tuple[str, ...] = ("color", "linestyle", "marker", "linewidth", "markersize", "alpha")

#: What a property's column starts with when it is added.
_FIRST_VALUE: dict[str, object] = {
    "linestyle": "-", "marker": "o", "linewidth": 1.5, "markersize": 6.0, "alpha": 1.0,
}

#: The line styles and markers a new step takes in turn, so that a step added to such a column differs from the
#: one before (two series alike in everything but colour cannot be told apart in print).
_NEXT_OF: dict[str, tuple[object, ...]] = {
    "linestyle": ("-", "--", "-.", ":"),
    "marker": ("o", "s", "^", "D", "v", "x", "+", "*"),
}


def _default_colors() -> list[str]:
    """Matplotlib's own colour cycle (tab10), as hex, the colours a new colour column or a new step takes.

    As hex, not as stored: the default cycle may hold RGB tuples.
    """
    default = cast(Any, mpl.rcParamsDefault)["axes.prop_cycle"]
    return [to_hex(c) for c in default.by_key().get("color", [])] or ["#1f77b4"]


@dataclass
class CycleSpec:
    """A property cycle as a table: ``columns[prop]`` is that property's values, one per step, all one length."""

    columns: dict[str, list[object]] = field(default_factory=dict)

    # --- reading and writing --------------------------------------------------
    @classmethod
    def from_cycler(cls, cyc: _cycler.Cycler) -> CycleSpec:
        """The table of a cycler; a product (a * b) is written out step by step, as Matplotlib cycles it."""
        steps = list(cyc)
        return cls({p: [step[p] for step in steps] for p in _ordered(cyc.keys)})

    @classmethod
    def from_text(cls, text: str) -> CycleSpec | None:
        """The table of a style-file text; None if the text is not a cycler."""
        cyc = parse_cycler_text(text)
        return None if cyc is None else cls.from_cycler(cyc)

    def to_cycler(self) -> _cycler.Cycler:
        """The cycler of the table: one cycler per property, added; ValueError if the table is empty."""
        if not self.columns or not len(self):
            raise ValueError("a cycle needs at least one property and one step")
        parts = [_one_cycler(p, values) for p, values in self.columns.items()]
        result = parts[0]
        for part in parts[1:]:
            result = result + part
        return result

    def to_text(self) -> str:
        """The style-file text of the table."""
        return cycler_to_text(self.to_cycler())

    def error(self) -> str | None:
        """Why Matplotlib would refuse this cycle (an unknown property, a value it cannot read); None if it takes it."""
        try:
            validate_cycler(self.to_cycler())
        except (ValueError, TypeError) as exc:
            return str(exc)
        return None

    # --- shape ----------------------------------------------------------------
    def __len__(self) -> int:
        """The number of steps."""
        return len(next(iter(self.columns.values()))) if self.columns else 0

    @property
    def properties(self) -> list[str]:
        return list(self.columns)

    def value(self, step: int, prop: str) -> object:
        return self.columns[prop][step]

    def set_value(self, step: int, prop: str, value: object) -> None:
        self.columns[prop][step] = value

    # --- columns --------------------------------------------------------------
    def _new_value(self, prop: str, step: int) -> object:
        """What step *step* of a new or longer column of *prop* takes."""
        if prop == "color":
            colors = _default_colors()
            return colors[step % len(colors)]
        if prop in _NEXT_OF:
            choices = _NEXT_OF[prop]
            return choices[step % len(choices)]
        return _FIRST_VALUE.get(prop, "")

    def add_property(self, prop: str) -> None:
        """A column for *prop*, its steps filled with values that tell them apart; no-op if it is there."""
        if prop in self.columns:
            return
        self.columns[prop] = [self._new_value(prop, i) for i in range(len(self) or 1)]

    def remove_property(self, prop: str) -> None:
        """Take *prop*'s column away; the last column stays, a cycle needs one."""
        if prop in self.columns and len(self.columns) > 1:
            del self.columns[prop]

    # --- steps ----------------------------------------------------------------
    def insert_step(self, index: int | None = None) -> int:
        """A new step at *index* (at the end if None); the index it took.

        Each column takes its next value: a colour of Matplotlib's cycle not yet in the column, the next line
        style or marker; a number repeats the step before.
        """
        at = len(self) if index is None else max(0, min(index, len(self)))
        for prop, values in self.columns.items():
            values.insert(at, self._step_value(prop, values, at))
        return at

    def _step_value(self, prop: str, values: list[object], at: int) -> object:
        if prop == "color":
            used = {strip_hash(str(v)).lower() for v in values}
            for color in _default_colors():
                if strip_hash(color).lower() not in used:
                    return color
            return values[at - 1] if at else values[0]
        if prop in _NEXT_OF:
            choices = list(_NEXT_OF[prop])
            before = values[at - 1] if at and values else None
            if before in choices:
                return choices[(choices.index(before) + 1) % len(choices)]
            return choices[0]
        if values:
            return values[at - 1] if at else values[0]
        return _FIRST_VALUE.get(prop, "")

    def remove_step(self, index: int) -> None:
        """Take step *index* away; the last step stays, a cycle needs one."""
        if len(self) > 1 and 0 <= index < len(self):
            for values in self.columns.values():
                del values[index]

    def move_step(self, index: int, to: int) -> None:
        """Move step *index* to place *to*, every column together."""
        n = len(self)
        if not (0 <= index < n and 0 <= to < n) or index == to:
            return
        for values in self.columns.values():
            values.insert(to, values.pop(index))

    def set_colors(self, colors: list[str]) -> None:
        """Make the colour column these colours: the cycle takes their number of steps, the other columns
        repeating their own values in turn to fill a longer cycle."""
        if not colors:
            return
        n = len(colors)
        for prop, values in list(self.columns.items()):
            if prop != "color":
                self.columns[prop] = [values[i % len(values)] for i in range(n)]
        self.columns["color"] = list(colors)
        if list(self.columns)[0] != "color":  # colour first, as the text writes it
            self.columns = {"color": self.columns["color"]} | {
                p: v for p, v in self.columns.items() if p != "color"}


def colormap_colors(name: str, count: int) -> list[str]:
    """*count* colours sampled evenly from the colormap *name*, as hex: a cycle taken from a gradient.

    A qualitative map (tab10, Set1 ...) gives its own colours in order, not samples between them.
    """
    cmap = mpl.colormaps[name]
    count = max(1, int(count))
    listed = getattr(cmap, "colors", None)
    if listed is not None and getattr(cmap, "N", 256) <= 32:  # qualitative: its own colours, in order
        return [to_hex(listed[i % len(listed)]) for i in range(count)]
    if count == 1:
        return [to_hex(cmap(0.5))]
    return [to_hex(cmap(i / (count - 1))) for i in range(count)]
