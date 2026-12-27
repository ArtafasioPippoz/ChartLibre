"""Figure templates (G-18, I-08, H-03): a figure's layout and settings, saved to use again.

A template is a saved layout preset that also remembers what a preset does not:
the chart type at each position, each axis' settings (scales, limits, ticks,
breaks, labels, spans, sharing) and the figure's size, DPI, panel letters,
border and layout mode. It keeps no data (no series, queries or roles) and no
look: colours, fonts and lines are the figure's style (.mplstyle).

Templates are JSON files in ``Templates/`` at the application's root. Applying
one matches axes by position: the figure's first axis takes the template's
first, and so on; axes the template has and the figure lacks are added empty,
axes the figure has beyond the template's keep their settings and go after
them. A chart type is applied only where the axis' series have the columns it
needs - otherwise the axis keeps its type and a note says so.

No Qt: Figure properties calls this, and records the undo step around it.
"""
from __future__ import annotations

import json
import re
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from app.plugin_api.charts import layout_edit
from app.utils.config import TEMPLATES_DIR
from app.utils.figure_metrics import (
    OPT_FIGURE_DPI,
    OPT_FIGURE_HEIGHT_CM,
    OPT_FIGURE_WIDTH_CM,
)
from app.utils.logger import applogger

VERSION = 1
SUFFIX = ".json"

#: The figure options a template carries: the layout and size, not the name, title or style.
FIGURE_KEYS: tuple[str, ...] = (
    "background_color", "axes_background_color", "transparent_background",
    "border", "border_color", "border_style", "font_scale", "scale_to_grid", "layout_mode", "panel_labels", "panel_label_position", "margins",
    "watermark_text", "watermark_image", "watermark_place", "watermark_alpha", "watermark_angle", "watermark_size",
    "watermark_scale", "watermark_color", "watermark_behind",
    "downsample_threshold", "shared_vertical_space", "shared_horizontal_space",
    OPT_FIGURE_WIDTH_CM, OPT_FIGURE_HEIGHT_CM, OPT_FIGURE_DPI,
)
#: Axis options that are content or state, not settings: left out of a template.
AXIS_SKIPPED: frozenset[str] = frozenset({"generated_by", "source_name"})


def to_template(descriptor: Any, name: str = "") -> dict[str, Any]:
    """The template of a FigureDescriptor: its layout and settings, no data, no style."""
    options = dict(descriptor.options or {})
    axes = sorted(descriptor.axes, key=lambda axis: int(axis.index))
    position_of = {int(axis.id): int(axis.index) for axis in axes}
    out_axes = []
    for axis in axes:
        axis_options = {key: value for key, value in dict(axis.options or {}).items()
                        if key not in AXIS_SKIPPED and not key.startswith("_")}
        if axis_options.get("twin_of") is not None:
            # An axis id means nothing in another figure: kept as the position it points at.
            axis_options["twin_of"] = position_of.get(int(axis_options["twin_of"]))
        for key in layout_edit.SHARE_KEYS:
            if type(axis_options.get(key)) is int:  # the id of the axis shared with, not True
                axis_options[key] = position_of.get(axis_options[key])
        out_axes.append({"position": int(axis.index), "chart_type": str(axis.name or ""),
                         "title": axis.title or "", "x_label": axis.x_label or "",
                         "y_label": axis.y_label or "", "z_label": axis.z_label or "",
                         "options": axis_options})
    return {
        "version": VERSION, "name": name or str(descriptor.name or ""),
        "nrows": int(descriptor.nrows or 1), "ncols": int(descriptor.ncols or 1),
        "figure": {key: options[key] for key in FIGURE_KEYS if key in options},
        "axes": out_axes,
    }


def layout_of(template: Mapping[str, Any]) -> layout_edit.FigureLayout:
    """The layout *template* describes, its axes numbered from 1 in grid order: what its thumbnail draws."""
    wanted = sorted(template.get("axes") or (), key=lambda axis: int(axis.get("position", 0)))
    ids = {int(spec.get("position", 0)): number for number, spec in enumerate(wanted, start=1)}
    axes = []
    for number, spec in enumerate(wanted, start=1):
        options = dict(spec.get("options") or {})
        for key in ("twin_of", *layout_edit.SHARE_KEYS):
            if type(options.get(key)) is int:  # a position in a template, an axis id in a figure
                options[key] = ids.get(options[key])
        axes.append((number, int(spec.get("position", 0)), options))
    return layout_edit.FigureLayout(max(1, int(template.get("nrows", 1))), max(1, int(template.get("ncols", 1))),
                                    tuple(axes))


def first_axes(template: Mapping[str, Any], count: int) -> dict[str, Any]:
    """*template* with only its first *count* axes, the rows and columns nobody is left in taken away at the end:
    what applying it to a figure of *count* axes lays out when no empty panel is wanted."""
    wanted = sorted(template.get("axes") or (), key=lambda axis: int(axis.get("position", 0)))[:max(count, 0)]
    ncols = max(1, int(template.get("ncols", 1)))
    cells = [divmod(int(spec.get("position", 0)), ncols) for spec in wanted]
    spans = [layout_edit.span(spec.get("options") or {}) for spec in wanted]
    rows = max((row + span[0] for (row, _col), span in zip(cells, spans)), default=1)
    columns = max((col + span[1] for (_row, col), span in zip(cells, spans)), default=1)
    moved = {int(spec.get("position", 0)): row * columns + col for spec, (row, col) in zip(wanted, cells)}
    axes = []
    for spec in wanted:
        options = dict(spec.get("options") or {})
        for key in ("twin_of", *layout_edit.SHARE_KEYS):
            if type(options.get(key)) is int:  # a position: it follows the axis, or goes with it
                if options[key] in moved:
                    options[key] = moved[options[key]]
                else:
                    del options[key]
        axes.append({**spec, "position": moved[int(spec.get("position", 0))], "options": options})
    return {**template, "nrows": rows, "ncols": columns, "axes": axes}


def _fits(chart_type: str, series: list[Any]) -> bool:
    """Whether every series has the columns *chart_type* requires (an empty axis takes any type)."""
    if not series:
        return True
    from app.scanners.axis_renderer_scanner import get_renderer

    entry = get_renderer(chart_type)
    if entry is None:
        return False
    required = set(entry.get("required") or ())
    from app.data.data_source import parse_roles

    return all(required <= set(parse_roles(one.roles)) for one in series)


def apply_template(repo: Any, figure_id: int, template: Mapping[str, Any], *,
                   delete_extra: bool = False) -> list[str]:
    """Lay figure *figure_id* out as *template* says; the notes on what could not be applied.

    Axes the template has and the figure lacks are added empty (see ``first_axes`` for not adding them). Axes
    the figure has beyond the template's are kept in the free cells and in rows below, one cell each, or with
    *delete_extra* deleted with their series.
    """
    notes: list[str] = []
    descriptor = repo.load_figure_descriptor(int(figure_id))
    if descriptor is None:
        raise ValueError(f"figure {figure_id} not found")
    wanted = sorted(template.get("axes") or (), key=lambda axis: int(axis.get("position", 0)))
    existing = sorted(descriptor.axes, key=lambda axis: int(axis.index))
    nrows, ncols = max(1, int(template.get("nrows", 1))), max(1, int(template.get("ncols", 1)))
    extra = existing[len(wanted):]
    if delete_extra and extra:
        for axis in extra:
            repo.delete_axis(int(axis.id))
        notes.append(f"{len(extra)} axes beyond the template's were deleted.")
        existing, extra = existing[:len(wanted)], []

    # The template's axes onto the figure's, in order; the ones missing made empty.
    ids: list[int] = []
    for order, spec in enumerate(wanted):
        chart_type = str(spec.get("chart_type") or "")
        if order < len(existing):
            axis = existing[order]
            if chart_type and chart_type != axis.name:
                if _fits(chart_type, list(axis.series)):
                    repo.update_axis_chart_type(axis_id=int(axis.id), chart_type=chart_type)
                else:
                    notes.append(f"Axis {order + 1} kept {axis.name}: its series lack the columns "
                                 f"{chart_type} needs.")
            ids.append(int(axis.id))
        else:
            ids.append(int(repo.create_axis_descriptor(
                figure_id=int(figure_id), axis_index=10_000 + order, chart_type=chart_type or "Scatter Plot",
                title="", x_label="", y_label="", options={})))
    position_to_id = {int(spec.get("position", 0)): axis_id for spec, axis_id in zip(wanted, ids)}

    placements: list[tuple[int, int, dict[str, Any]]] = []
    for spec, axis_id in zip(wanted, ids):
        options = dict(spec.get("options") or {})
        if options.get("twin_of") is not None:
            options["twin_of"] = position_to_id.get(int(options["twin_of"]))
        for key in layout_edit.SHARE_KEYS:
            if type(options.get(key)) is int:
                options[key] = position_to_id.get(options[key])
        current = repo.get_axis_options(axis_id)
        # The template's settings replace the axis' own; anything else of the axis' stays.
        overrides = {**{key: None for key in current if key not in options and key not in AXIS_SKIPPED
                        and not key.startswith("_") and key not in _KEPT_AXIS_KEYS}, **options}
        placements.append((axis_id, int(spec.get("position", 0)), overrides))
        repo.update_axis_descriptor(axis_id=axis_id, title=str(spec.get("title") or ""),
                                    x_label=str(spec.get("x_label") or ""), y_label=str(spec.get("y_label") or ""),
                                    z_label=str(spec.get("z_label") or ""))
    if extra:
        nrows = _place_extra(placements, extra, wanted, nrows, ncols)
        notes.append(f"{len(extra)} axes beyond the template's were kept, after its own.")
    repo.apply_axis_layout(figure_id=int(figure_id), nrows=nrows, ncols=ncols, placements=placements)

    figure_options = dict(repo.get_figure_options(int(figure_id)) or {})
    for key in FIGURE_KEYS:
        figure_options.pop(key, None)
    figure_options.update(dict(template.get("figure") or {}))
    repo.set_figure_options(int(figure_id), figure_options)
    return notes


def _place_extra(placements: list[tuple[int, int, dict[str, Any]]], extra: list[Any], wanted: list[Any],
                 nrows: int, ncols: int) -> int:
    """Add to *placements* the figure's axes the template has no panel for; the rows the grid then needs.

    Each takes one cell, a free one of the template's grid or one of a row below, so the template's own layout
    stays as it is. A twin keeps to its target and takes none.
    """
    options = [(axis_id, overrides) for axis_id, _position, overrides in placements]
    options += [(int(axis.id), dict(axis.options or {})) for axis in extra]
    twins = layout_edit.twin_targets(options)
    used: set[tuple[int, int]] = set()
    for (axis_id, position, _overrides), spec in zip(placements, wanted):
        if axis_id not in twins:
            block = layout_edit.Block(axis_id, *divmod(position, ncols), *layout_edit.span(spec.get("options") or {}))
            used |= block.cells()
    cells: dict[int, tuple[int, int]] = {}
    for axis in extra:
        if int(axis.id) in twins:
            continue
        free = next(((row, col) for row in range(nrows) for col in range(ncols) if (row, col) not in used), None)
        if free is None:
            free, nrows = (nrows, 0), nrows + 1
        used.add(free)
        cells[int(axis.id)] = free
    placements.extend((int(axis.id), 0, {"row_span": None, "col_span": None}) for axis in extra)
    # Every position again: a twin's own is past the cells, where no cell added here can meet it.
    twin_position = nrows * ncols
    for number, (axis_id, position, overrides) in enumerate(placements):
        if axis_id in twins:
            position, twin_position = twin_position, twin_position + 1
        elif axis_id in cells:
            position = cells[axis_id][0] * ncols + cells[axis_id][1]
        placements[number] = (axis_id, position, overrides)
    return nrows


#: Axis options a template leaves to the axis even when it does not set them (what the series drawn there need).
_KEPT_AXIS_KEYS: frozenset[str] = frozenset({"label"})


def _file_name(name: str) -> str:
    stem = re.sub(r"[^\w\- .]+", "_", name, flags=re.UNICODE).strip(" .") or "template"
    return stem + SUFFIX


def save(template: Mapping[str, Any], folder: Path = TEMPLATES_DIR) -> Path:
    """Write *template* to <folder>/<its name>.json; the path."""
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / _file_name(str(template.get("name") or "template"))
    path.write_text(json.dumps(dict(template), indent=2, ensure_ascii=False), encoding="utf-8")
    return path


def load(path: Path) -> dict[str, Any]:
    """A template read from *path*; a ValueError when it is not one."""
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        failure = ValueError(f"{Path(path).name} is not a template: {exc}")
        applogger.warning("%s", failure, exc_info=exc)
        raise failure from exc
    if not isinstance(data, dict) or "axes" not in data or int(data.get("version", 0)) > VERSION:
        raise ValueError(f"{Path(path).name} is not a template this version reads.")
    return data


def available(folder: Path = TEMPLATES_DIR) -> list[tuple[str, Path]]:
    """(name, path) of every template in *folder*, by name."""
    found = []
    for path in sorted(folder.glob(f"*{SUFFIX}")) if folder.is_dir() else []:
        try:
            found.append((str(load(path).get("name") or path.stem), path))
        except ValueError:
            continue
    return sorted(found, key=lambda item: item[0].lower())
