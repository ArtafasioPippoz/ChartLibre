"""
Static discovery and dynamic loading of axis renderers.

Renderer classes are found by AST-scanning ``app/charts`` - and, for a
renderer the Renderer Helper (Developer menu) scaffolded, ``user/charts``
alongside it, see ``app.utils.config.USER_CHARTS_DIR`` - at import time.
The classes themselves are loaded from disk on demand and cached.
"""

from __future__ import annotations

from functools import cache
from pathlib import Path

from app.utils import packs
from app.utils.logger import applogger
from app.scanners.plugin_family import PluginFamily
from app.utils.config import USER_CHARTS_DIR

# Chart types that have been renamed, old name -> current name.
#
# Why this exists: chart_type is stored per axis in the database, so renaming a
# renderer orphans figures already built with the old name unless aliases are
# resolved here.
CHART_TYPE_ALIASES: dict[str, str] = {
    "Horizontal Histogram": "Histogram",
}


#: Classes that directly inherit from BaseAxisRenderer, built-in first, so a
#: name collision (which the Renderer Helper already refuses to create)
#: resolves to the built-in one rather than silently shadowing it.
FAMILY = PluginFamily(
    label="chart types (axis renderers)",
    base_class="BaseAxisRenderer",
    builtin_root=Path(__file__).resolve().parent.parent / "charts",
    user_root=USER_CHARTS_DIR,
    pack_folder="charts",
    module_prefix="_dynamic_axis_renderer",
    string_attrs=("Category", "Description", "Keywords", "Projection"),
    string_list_attrs=("RequiredRoles", "OptionalRoles", "Goals"),
    require_name=True,
)


def import_class_from_file(renderer: dict):
    """
    Return the renderer class described by a discovery entry.
    """
    return FAMILY.load(renderer)


def get_renderer(name: str) -> dict | None:
    """
    Return the discovery entry whose ``Name`` matches, else None.

    Renamed chart types are resolved through CHART_TYPE_ALIASES, so figures
    saved under a previous name keep rendering.
    """
    wanted = str(name or "").strip()

    entry = next(
        (renderer for renderer in renderers if renderer["value"] == wanted),
        None,
    )

    if entry is not None:
        return entry

    alias = CHART_TYPE_ALIASES.get(wanted)

    if alias is None:
        return None

    applogger.info(
        "Chart type %r was renamed to %r; resolving through the alias table.",
        wanted,
        alias,
    )

    return next(
        (renderer for renderer in renderers if renderer["value"] == alias),
        None,
    )


def ignored_series_styles(name: str) -> frozenset[str]:
    """What of a series' style - "line", "marker" - the chart type *name* does not draw (its SeriesStyles).

    The application's charts and its own packs' answer for what they declare, which is nothing unless they say so.
    A user's chart, or another pack's, is taken at its word only if it declares SeriesStyles: left unsaid, nothing
    is held against it. Nothing either for a chart type that is unknown.
    """
    entry = get_renderer(name)
    if entry is None:
        return frozenset()
    renderer = import_class_from_file(entry)
    declared = any("SeriesStyles" in vars(kind) for kind in renderer.__mro__ if kind.__name__ != "BaseAxisRenderer")
    if not declared and not _shipped(entry):
        return frozenset()
    return frozenset({"line", "marker"} - set(getattr(renderer, "SeriesStyles", ())))


def unset_drawn_series_styles(name: str) -> frozenset[str]:
    """What of a series' style - "line", "marker" - the chart type *name* draws when the style leaves it unset
    (its SeriesStylesUnsetDrawn): nothing for a chart type that is unknown or says nothing."""
    entry = get_renderer(name)
    if entry is None:
        return frozenset()
    return frozenset(getattr(import_class_from_file(entry), "SeriesStylesUnsetDrawn", ()))


def series_style_words(name: str) -> tuple[dict[str, tuple[str, str, tuple[str, ...]]], dict[str, str], str]:
    """The chart type *name*'s SeriesStyleParts, SeriesDrawAs and SeriesPreview: what a series' line and marker are
    in it, in English, and what the preview draws ("" where it draws neither)."""
    entry = get_renderer(name)
    if entry is None:
        return {}, {}, "line"
    renderer = import_class_from_file(entry)
    kind = str(getattr(renderer, "SeriesPreview", "line")) if ignored_series_styles(name) != {"line", "marker"} else ""
    return dict(getattr(renderer, "SeriesStyleParts", {})), dict(getattr(renderer, "SeriesDrawAs", {})), kind


def _shipped(entry: dict) -> bool:
    """Whether a discovery entry is the application's own chart, or one of a pack that came with it."""
    if not Path(entry["path"]).resolve().is_relative_to(FAMILY.builtin_root):
        return False  # a user's chart
    return not entry.get("pack") or entry["pack"] in _shipped_packs()


@cache
def _shipped_packs() -> frozenset[str]:
    return frozenset(pack.id for pack in packs.find() if pack.builtin)


# Scanned once at import time; the renderer set is fixed for the process.
renderers: list[dict] = FAMILY.discover()
