"""Every SVG drawing of ChartLibre, in one place.

Each value is bare SVG body on a 24 x 24 box - no ``<svg>`` element:
``app.styles.style.icon_from_svg_source`` (or ``svg_icon_document``) wraps it
in the standard stroke-only document and inks it in the theme's colour.

Sections: the application's mark, the title bar's caption glyphs, the action
catalogue's drawn icons (by action id; config.json gives the system glyphs),
the Analysis panel's tools, and one icon per analysis plugin (its ``Icon``).
An extension pack keeps drawing its own: ``Icon`` stays a plain string.
"""

# ruff: noqa: E501

# ---------------------------------------------------------------------------
# The application
# ---------------------------------------------------------------------------

#: An open bracket graduated like a ruler, with a small chart breaking out past it.
APP: str = '<path d="M11 5H7v14h4"/><path d="M4 9h3M4 15h3"/><path d="M10 16l5-6 4-5"/>'

# ---------------------------------------------------------------------------
# The chart's drawing tools (the Draw button's menu), by tool id
# ---------------------------------------------------------------------------

#: A shape's fill: a neutral grey at low opacity, so it reads on a light and a dark theme alike.
_FILL = 'fill="#808080" fill-opacity=".25"'

DRAW_TOOLS: dict[str, str] = {
    "edit": f'<path d="M4 18C8 4 16 4 20 14"/><rect x="2.5" y="16.5" width="3.5" height="3.5" {_FILL}/><rect x="18" y="12.5" width="3.5" height="3.5" {_FILL}/>',
    "path": '<path d="M4 18C6 6 14 4 17 12l3 7"/><circle cx="4" cy="18" r="1.6"/><circle cx="17" cy="12" r="1.6"/>',
    "area": f'<path d="M4 18C6 6 14 4 17 12l3 7z" {_FILL}/>',
    "rectangle": f'<rect x="3.5" y="6" width="17" height="12" rx="1" {_FILL}/>',
    "ellipse": f'<ellipse cx="12" cy="12" rx="9" ry="6.5" {_FILL}/>',
    "arrow": '<path d="M5 19L19 5M10 5h9v9"/>',
    "annotation": '<path d="M5 4.5h14a1.5 1.5 0 0 1 1.5 1.5v9a1.5 1.5 0 0 1-1.5 1.5h-8L7 20.5v-4H5A1.5 1.5 0 0 1 3.5 15V6A1.5 1.5 0 0 1 5 4.5z"/><path d="M8 9h8M8 12.5h5"/>',
    "ruler": '<path d="M3.5 17.5l14-14 3 3-14 14z"/><path d="M7.5 13.5l2 2M10.5 10.5l1.5 1.5M13.5 7.5l2 2"/>',
    "hline": '<path d="M3 12h18M3 8v8M21 8v8"/>',
    "vline": '<path d="M12 3v18M8 3h8M8 21h8"/>',
}

# ---------------------------------------------------------------------------
# Title bar (Windows): the four caption glyphs
# ---------------------------------------------------------------------------

CAPTION: dict[str, str] = {
    "minimize": '<path d="M5 12h14"/>',
    "maximize": '<rect x="5" y="5" width="14" height="14" rx="1"/>',
    "restore": '<path d="M8 8V5h11v11h-3"/><rect x="5" y="8" width="11" height="11" rx="1"/>',
    "close": '<path d="M6 6l12 12M18 6L6 18"/>',
}

# ---------------------------------------------------------------------------
# Action catalogue: drawn where no system set has the glyph (by action id)
# ---------------------------------------------------------------------------

#: The Tables page's buttons go in pairs drawn alike: one picture, told apart by its corner.
#: A chart: a line on its axes, the top right corner left free.
_CHART_BASE = '<path d="M3 3v18h18"/><path d="M6 17.5l3-4 3 2.5 3-3.5"/>'
#: A table: its grid, the bottom right corner left free.
_TABLE_BASE = ('<path d="M11.5 18.5H4A1.5 1.5 0 0 1 2.5 17V4A1.5 1.5 0 0 1 4 2.5h13A1.5 1.5 0 0 1 18.5 4v7.5"/>'
               '<path d="M2.5 7.8h16M2.5 13.2h9M7.8 2.5v16M13.2 2.5v9"/>')
#: A big blue plus: a new one. An amber wand, a full star at its tip, a sparkle by it: the builder. An amber
#: pencil: edit.
_PLUS_TOP = '<g stroke="#2f6fe0" stroke-width="2.8"><path d="M18.5 1.5v9M14 6h9"/></g>'
_PLUS_BOTTOM = '<g stroke="#2f6fe0" stroke-width="2.8"><path d="M18 13v9.5M13.25 17.75h9.5"/></g>'
_WAND = '<g stroke="#E8930C" stroke-width="2.6"><path d="M13 12.5l4-4"/></g><path d="M19.20 0.40L20.32 3.26L23.38 3.44L21.01 5.39L21.79 8.36L19.20 6.70L16.61 8.36L17.39 5.39L15.02 3.44L18.08 3.26z" fill="#E8930C" stroke="#E8930C" stroke-width="1" stroke-linejoin="round"/><g stroke="#E8930C" stroke-width="1.5"><path d="M12.5 1.5v3M11 3h3M23 10.5v.01"/></g>'
_PENCIL = '<g stroke="#E8930C" stroke-width="1.8"><path d="M19.5 11.5l3 3-7.5 7.5h-3v-3z"/><path d="M17.5 13.5l3 3"/></g>'

#: Whole drawings for the Mac's own style (icons.drawn_symbol), {ink} the theme's: "import", an arrow down into a box;
#: "more", three dots in a ring. Their lines are as thick as MAC_SYMBOLS' once thinned: 6 of a 116 wide box.
MAC_DRAWINGS: dict[str, str] = {
    "import": (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="31.5 5.5 116 116">'
        '<g fill="none" stroke="{ink}" stroke-width="6" stroke-linecap="round" stroke-linejoin="round">'
        '<path d="M77 37H69a12 12 0 0 0-12 12V80a12 12 0 0 0 12 12H110a12 12 0 0 0 12-12V49a12 12 0 0 0-12-12H102"/>'
        '<path d="M89.5 17V69M75 55l14.5 14.5L104 55"/></g></svg>'
    ),
    #: + and − of a list's own small group.
    "plus": (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 116 116">'
        '<path d="M58 24V92M24 58H92" stroke="{ink}" stroke-width="7" stroke-linecap="round"/></svg>'
    ),
    "minus": (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 116 116">'
        '<path d="M24 58H92" stroke="{ink}" stroke-width="7" stroke-linecap="round"/></svg>'
    ),
    "more": (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 116 116">'
        '<circle cx="58" cy="58" r="42" fill="none" stroke="{ink}" stroke-width="6"/><g fill="{ink}">'
        '<circle cx="39" cy="58" r="5"/><circle cx="58" cy="58" r="5"/><circle cx="77" cy="58" r="5"/></g></svg>'
    ),
    #: One column, its heading filled, with a gear: a column's properties (in badged_symbol's space, as the next).
    "column": (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="6 -86 116 116">'
        '<g transform="translate(14 -87)" fill="none" stroke="{ink}" stroke-width="6" stroke-linejoin="round">'
        '<path stroke="none" fill="{ink}" fill-opacity="0.22" d="M24 32V19a9 9 0 0 1 9-9H55a9 9 0 0 1 9 9V32Z"/>'
        '<rect x="24" y="10" width="40" height="82" rx="9"/><path d="M24 32H64"/>'
        '<path stroke-opacity="0.4" d="M27 52H61M27 72H61"/></g></svg>'
    ),
    #: A grid of two columns and three rows.
    "table": (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="6 -86 116 116">'
        '<g fill="none" stroke="{ink}" stroke-width="6">'
        '<rect x="13.3" y="-67.3" width="83.5" height="64.2" rx="9"/>'
        '<path d="M13 -45.9H97M13 -24.5H97M55 -67V-3"/></g></svg>'
    ),
    #: A clipboard: a new table from what it holds.
    "clipboard": (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="-11 -5.5 116 116">'
        '<g fill="none" stroke="{ink}" stroke-width="6" stroke-linecap="round" stroke-linejoin="round">'
        '<path d="M31 15H26a9 9 0 0 0-9 9V76a9 9 0 0 0 9 9H68a9 9 0 0 0 9-9V24a9 9 0 0 0-9-9H63"/>'
        '<rect x="33" y="7" width="28" height="15" rx="5"/></g></svg>'
    ),
}

#: The author's own symbols, drawn in Apple's SF Symbols app (its Regular weight): filled outlines on the symbol's
#: baseline, for the Mac's own style only. ``app.styles.icons.badged_symbol`` adds the badge at their corner.
MAC_SYMBOLS: dict[str, str] = {
    "chart": "M13.09 0.44L88.87 0.44C90.82 0.44 92.38-1.12 92.38-3.08C92.38-4.98 90.82-6.59 88.87-6.59L18.02-6.59C17.09-6.59 16.8-6.84 16.8-7.76L16.8-66.85C16.8-68.75 15.23-70.36 13.28-70.36C11.38-70.36 9.77-68.75 9.77-66.85L9.77-2.88C9.77-0.88 11.08 0.44 13.09 0.44ZM34.18-19.24C37.65-19.24 40.58-22.22 40.58-25.63C40.58-29 37.65-32.03 34.18-32.03C30.66-32.03 27.73-29 27.73-25.63C27.73-22.22 30.66-19.24 34.18-19.24ZM48.83-43.7C52.29-43.7 55.22-46.68 55.22-50.1C55.22-53.47 52.29-56.49 48.83-56.49C45.31-56.49 42.38-53.47 42.38-50.1C42.38-46.68 45.31-43.7 48.83-43.7ZM66.8-25.15C70.26-25.15 73.19-28.12 73.19-31.54C73.19-34.91 70.26-37.94 66.8-37.94C63.28-37.94 60.35-34.91 60.35-31.54C60.35-28.12 63.28-25.15 66.8-25.15ZM81.45-49.56C84.91-49.56 87.84-52.54 87.84-55.96C87.84-59.33 84.91-62.35 81.45-62.35C77.93-62.35 75-59.33 75-55.96C75-52.54 77.93-49.56 81.45-49.56Z",
    #: The axes, three points and the line through them: a series' properties.
    "series": "M9.77-2.88C9.77-0.88 11.08 0.44 13.09 0.44L88.87 0.44C90.82 0.44 92.38-1.12 92.38-3.08C92.38-4.98 90.82-6.59 88.87-6.59L18.02-6.59C17.09-6.59 16.8-6.84 16.8-7.76L16.8-66.85C16.8-68.75 15.23-70.36 13.28-70.36C11.38-70.36 9.77-68.75 9.77-66.85ZM38.18-35.16C42.19-35.16 45.36-38.38 45.36-42.38C45.36-46.34 42.19-49.56 38.18-49.56C34.18-49.56 31.01-46.34 31.01-42.38C31.01-38.38 34.18-35.16 38.18-35.16ZM56.15-21.48C60.16-21.48 63.38-24.71 63.38-28.66C63.38-32.67 60.16-35.89 56.15-35.89C52.2-35.89 48.97-32.67 48.97-28.66C48.97-24.71 52.2-21.48 56.15-21.48ZM85.11-38.57C89.06-38.57 92.29-41.8 92.29-45.75C92.29-49.76 89.06-52.98 85.11-52.98C81.1-52.98 77.93-49.76 77.93-45.75C77.93-41.8 81.1-38.57 85.11-38.57ZM16.55-27.59L38.77-40.48L54.54-27.2C55.81-26.12 57.08-26.03 58.5-26.86L85.69-42.72C86.87-43.46 87.3-45.02 86.57-46.24C85.89-47.46 84.33-47.85 83.11-47.17L56.74-31.79L41.02-45.02C39.75-46.09 38.53-46.19 37.06-45.36L14.01-32.03C12.84-31.35 12.35-29.79 13.13-28.56C13.77-27.34 15.33-26.95 16.55-27.59Z",
}

ACTIONS: dict[str, str] = {
    #: New Chart and the chart builder, on the Tables page: one chart, a plus or a wand.
    "chart_new": _CHART_BASE + _PLUS_TOP,
    "chart_builder": _CHART_BASE + _WAND,
    #: New table and Edit: one grid, a plus or a pencil.
    "table_new": _TABLE_BASE + _PLUS_BOTTOM,
    "table_edit": _TABLE_BASE + _PENCIL,
    "table_group_aggregate": '<path d="M17.5 4.5h-11l6 7.5-6 7.5h11"/>',
    "table_add_row": '<rect x="3" y="3.5" width="18" height="5" rx="1"/><rect x="3" y="10.5" width="10" height="5" rx="1"/><path d="M18.5 14v8M14.5 18h8"/>',
    "table_insert_row": '<path d="M12 2v6M9 5.5l3 3 3-3"/><rect x="3" y="11" width="18" height="4.5" rx="1"/><rect x="3" y="17.5" width="18" height="4.5" rx="1"/>',
    "table_dates": '<rect x="3" y="4.5" width="18" height="16.5" rx="2"/><path d="M3 9.5h18M8 2.5v4M16 2.5v4M8 14h2M14 14h2M8 17.5h2"/>',
    "table_delete_rows": '<g stroke="#D93025"><rect x="3" y="3.5" width="18" height="5" rx="1"/><rect x="3" y="10.5" width="10" height="5" rx="1"/><path d="M15.5 15.5l6 6M21.5 15.5l-6 6"/></g>',
    "table_add_column": '<rect x="3.5" y="3" width="5" height="18" rx="1"/><rect x="10.5" y="3" width="5" height="10" rx="1"/><path d="M18.5 14v8M14.5 18h8"/>',
    "table_insert_column": '<path d="M2 12h6M5.5 9l3 3-3 3"/><rect x="11" y="3" width="4.5" height="18" rx="1"/><rect x="17.5" y="3" width="4.5" height="18" rx="1"/>',
    "table_rename_column": '<rect x="3.5" y="3" width="5.5" height="18" rx="1"/><path d="M12.5 21l1-4 6.2-6.2a1.6 1.6 0 0 1 2.3 2.3L15.8 19.3z"/><path d="M12 5h8"/>',
    "table_computed_column": '<rect x="3.5" y="3" width="5.5" height="18" rx="1"/><path d="M21 4.5c-2.6-.6-4 .5-4.4 3L15 19.5c-.4 2.2-1.7 2.8-3 2.4"/><path d="M13.5 10.5h6"/>',
    "table_delete_column": '<g stroke="#D93025"><rect x="3.5" y="3" width="5" height="18" rx="1"/><rect x="10.5" y="3" width="5" height="10" rx="1"/><path d="M15.5 15.5l6 6M21.5 15.5l-6 6"/></g>',
    "table_cast_column": '<rect x="3.5" y="3" width="5.5" height="18" rx="1"/><path d="M12.5 4.5h8M16.5 4.5v7"/><path d="M12.5 17.5h9M18.5 14.5l3 3-3 3"/>',
    "table_sort_ascending": '<path d="M4 6.5h5M4 12h8M4 17.5h11"/><path d="M19 20V4M16 7l3-3 3 3"/>',
    "table_sort_descending": '<path d="M4 6.5h11M4 12h8M4 17.5h5"/><path d="M19 4v16M16 17l3 3 3-3"/>',
    "table_fill_missing": '<rect x="3" y="3" width="18" height="18" rx="2"/><path d="M3 9h18M3 15h18M9 3v18M15 3v18"/><path d="M12 10.5v3M10.5 12h3"/>',
}

# ---------------------------------------------------------------------------
# Analysis panel: tools that are not plugins
# ---------------------------------------------------------------------------

DOE: str = '<rect x="4" y="4" width="16" height="16" rx="2"/><circle cx="8" cy="8" r="1.4"/><circle cx="16" cy="8" r="1.4"/><circle cx="8" cy="16" r="1.4"/><circle cx="16" cy="16" r="1.4"/><circle cx="12" cy="12" r="1.4"/>'
PREDICT: str = '<circle cx="6" cy="17" r="1.6"/><circle cx="12" cy="11" r="1.6"/><circle cx="18" cy="6" r="1.6"/><path d="M4 20h16M4 20V4"/>'
PARETO: str = '<path d="M4 20V6M8 20V9M12 20v-7M16 20v-4M20 20v-2"/><path d="M4 6l4 -2 4 -1 4 -0.5 4 -0.3"/>'
ISHIKAWA: str = '<path d="M3 12h16l2 0"/><path d="M6 12l3-5M11 12l3-5M6 12l3 5M11 12l3 5"/><path d="M19 9l2 3-2 3"/>'

# ---------------------------------------------------------------------------
# Analysis plugins and dialogs: each one's ``Icon``
# ---------------------------------------------------------------------------

BASELINE: str = """
<path d="M3 17c3 0 3-10 6-10s3 10 6 10 3-6 6-6"/>
<path d="M3 19h18" stroke-dasharray="2 2"/>
"""

CALCULUS: str = """
<path d="M7 19c0-6 2-14 5-14"/>
<path d="M5 12h9"/>
<path d="M14 19h5"/>
"""

CHANGE: str = """
<path d="M3 17l4-2 3 1 3-5 3-1 5-6"/><path d="M3 21h18"/><circle cx="13" cy="11" r="1.6"/>
"""

CLUSTER: str = """
<circle cx="7" cy="8" r="2"/>
<circle cx="16.5" cy="7" r="2"/>
<circle cx="10" cy="16" r="2"/>
<circle cx="18" cy="15.5" r="2"/>
<path d="M8.8 9.5l5.9 4.8"/>
<path d="M15 8.3l-3.6 6.1"/>
<path d="M12 16h4"/>
"""

CONTROL_CHART: str = """
<path d="M3 8h18"/>
<path d="M3 16h18"/>
<path d="M3 12h18" stroke-dasharray="2 2"/>
<path d="M5 13l3-2 3 3 3-5 3 4 3-2"/>
"""

DECOMPOSITION: str = """
<circle cx="7" cy="7" r="2"/>
<circle cx="16" cy="6" r="2"/>
<circle cx="12" cy="13" r="2"/>
<circle cx="6" cy="17" r="2"/>
<circle cx="17" cy="17" r="2"/>
<path d="M12 13l-5-6M12 13l4-7M12 13l-6 4M12 13l5 4" stroke-dasharray="1 2"/>
"""

DIFFERENCES: str = """
<rect x="3" y="8" width="5" height="9" rx="1"/><rect x="10" y="4" width="5" height="9" rx="1"/>
<rect x="17" y="11" width="4" height="8" rx="1"/><path d="M2 21h20"/>
"""

DISCRIMINANT: str = """
<circle cx="6" cy="8" r="1.6"/><circle cx="8.5" cy="5" r="1.6"/><circle cx="5" cy="12.5" r="1.6"/>
<circle cx="17" cy="15" r="1.6"/><circle cx="19" cy="19" r="1.6"/><circle cx="15" cy="19.5" r="1.6"/>
<path d="M3 21L21 3"/>
"""

DISTRIBUTION: str = """
<path d="M4 20V14h3v6M8.5 20V8h3v12M13 20V5h3v15M17.5 20v-9h3v9"/><path d="M3 20h18"/>
"""

FACTOR_ANALYSIS: str = """
<circle cx="6" cy="6" r="2"/><circle cx="6" cy="18" r="2"/>
<rect x="15" y="3" width="5" height="3.5" rx="0.8"/><rect x="15" y="10.2" width="5" height="3.5" rx="0.8"/>
<rect x="15" y="17.5" width="5" height="3.5" rx="0.8"/>
<path d="M8 6.5l7-1.5M8 7l7 4.5M8 17l7-4.5M8 17.5l7 1.5"/>
"""

FILTER: str = """
<path d="M3 12h4l2-7 4 14 2-7h6"/>
"""

FIT: str = """
<path d="M4 18.5h16"/>
<path d="M4.5 18V5"/>
<path d="M6.5 15.5c2.2-5.6 5.2-7.8 11-7.6"/>
<circle cx="7" cy="15" r="1.2"/>
<circle cx="11" cy="10.8" r="1.2"/>
<circle cx="16.5" cy="8" r="1.2"/>
"""

AUTOFIT: str = """
<path d="M4 4v16h16"/><path d="M6.5 16.5c2.2-5.6 5.2-7.8 11-7.6"/>
<path d="M6.5 17L18 12.5"/><path d="M17 2.5l.8 1.9 1.9.8-1.9.8-.8 1.9-.8-1.9-1.9-.8 1.9-.8z"/>
"""

FIT_MODEL: str = """
<path d="M4 20V4"/><path d="M4 20h16"/>
<circle cx="8" cy="15" r="1"/><circle cx="11" cy="11" r="1"/><circle cx="15" cy="10" r="1"/><circle cx="18" cy="6" r="1"/>
<path d="M6 17L19 5"/>
"""

FIT_Y_BY_X: str = """
<path d="M4 4v16h16"/><circle cx="8" cy="15" r="1.2"/><circle cx="11" cy="12" r="1.2"/>
<circle cx="14" cy="11" r="1.2"/><circle cx="17" cy="7" r="1.2"/><path d="M6 17L19 6"/>
"""

FUNCTION: str = """
<path d="M4 20c4 0 4-16 8-16"/><path d="M12 4c4 0 4 16 8 16"/>
"""

GAGE: str = """
<path d="M4 18a8 8 0 1 1 16 0"/><path d="M12 18l4-6"/><path d="M8 18h8"/>
"""

GEOMETRY: str = """
<rect x="3" y="9" width="10" height="10" rx="1"/>
<path d="M14.5 4.5l6.2 6.2-6.2 6.2-6.2-6.2z"/>
"""

GP_REGRESSION: str = """
<path d="M4 16c3-8 6-8 8 0s5 8 8 0" stroke-dasharray="2 2"/>
<path d="M4 12c3-6 6-6 8 0s5 6 8 0"/>
<path d="M4 8c3-4 6-4 8 0s5 4 8 0" stroke-dasharray="2 2"/>
"""

IMPACT: str = """
<rect x="3" y="4" width="18" height="3.2" rx="1"/><rect x="3" y="10.4" width="11" height="3.2" rx="1"/>
<rect x="3" y="16.8" width="5" height="3.2" rx="1"/>
"""

IN_CONTROL: str = """
<path d="M3 6h18" stroke-dasharray="2 2"/><path d="M3 18h18" stroke-dasharray="2 2"/>
<path d="M3 12l3-2 3 3 3-4 3 2 3-1 3 2"/>
"""

INTERPOLATE: str = """
<path d="M4 18.5h16"/>
<path d="M4.5 18V5"/>
<path d="M6.5 15.5l4.2-4.2 3.2 2.4 4.2-6.2"/>
<circle cx="6.5" cy="15.5" r="1"/>
<circle cx="10.7" cy="11.3" r="1"/>
<circle cx="13.9" cy="13.7" r="1"/>
<circle cx="18.1" cy="7.5" r="1"/>
"""

SPC_STUDY: str = """
<path d="M3 4h18M3 11h18" stroke-dasharray="2 2"/><path d="M3 9l4-2 4 2 4-3 6 2"/>
<path d="M3 14h18M3 21h18" stroke-dasharray="2 2"/><path d="M3 18l4 1 4-2 4 2 6-1"/>
"""

METHOD_COMPARISON: str = """
<path d="M4 20L20 4" stroke-dasharray="2 2"/><circle cx="7" cy="16" r="1.3"/><circle cx="11" cy="12.5" r="1.3"/>
<circle cx="14" cy="10" r="1.3"/><circle cx="17" cy="6.5" r="1.3"/><path d="M3 21h18M3 3v18"/>
"""

MULTIVARIATE: str = """
<rect x="3" y="3" width="8" height="8" rx="1"/><rect x="13" y="13" width="8" height="8" rx="1"/>
<circle cx="16" cy="6" r="1.2"/><circle cx="18" cy="8" r="1.2"/><circle cx="6" cy="17" r="1.2"/><circle cx="8" cy="15" r="1.2"/>
"""

NORMALITY: str = """
<path d="M2 19c3 0 4-12 10-12s7 12 10 12"/><path d="M2 21h20"/>
"""

OUTLIER: str = """
<circle cx="7" cy="8" r="1.3"/>
<circle cx="10.5" cy="11" r="1.3"/>
<circle cx="8.5" cy="15" r="1.3"/>
<circle cx="14" cy="9" r="1.3"/>
<circle cx="16" cy="14" r="1.3"/>
<circle cx="19" cy="5.5" r="1.5"/>
<path d="M17.8 6.7l-2 2"/>
"""

PARTITION: str = """
<circle cx="12" cy="4.5" r="2"/><circle cx="6" cy="12" r="2"/><circle cx="18" cy="12" r="2"/>
<circle cx="3.5" cy="19.5" r="1.6"/><circle cx="9" cy="19.5" r="1.6"/>
<path d="M10.6 6l-3.2 4.4M13.4 6l3.2 4.4M5 13.8l-1 4M7 13.8l1.4 4"/>
"""

NEURAL: str = """
<circle cx="4" cy="7" r="2"/><circle cx="4" cy="17" r="2"/><circle cx="12" cy="4" r="2"/>
<circle cx="12" cy="12" r="2"/><circle cx="12" cy="20" r="2"/><circle cx="20" cy="12" r="2"/>
<path d="M5.8 6.2l4.4-1.6M5.8 8l4.4 3M5.8 16l4.4-3M5.8 17.8l4.4 1.6M13.8 5l4.6 5.6M14 12h4M13.8 19l4.6-5.6"/>
"""

PEAKS: str = """
<path d="M3 18l4-8 3 5 4-11 3 8 4-4"/>
<circle cx="14" cy="4" r="1.6"/>
"""

PLS: str = """
<path d="M3 18c2-9 4-12 6-6s3 6 5-2 3-6 7 1"/><path d="M3 21h18"/>
"""

PRINCIPAL_COMPONENTS: str = """
<circle cx="7" cy="16" r="1.3"/><circle cx="10" cy="13" r="1.3"/><circle cx="13" cy="11" r="1.3"/>
<circle cx="16" cy="8" r="1.3"/><circle cx="12" cy="14" r="1.3"/><circle cx="9" cy="10" r="1.3"/>
<path d="M4 20L20 4"/><path d="M8 6l8 12" stroke-dasharray="2 2"/>
"""

RANDOM_DATA: str = """
<rect x="4" y="4" width="16" height="16" rx="3"/><circle cx="8.5" cy="8.5" r="1.1"/>
<circle cx="15.5" cy="8.5" r="1.1"/><circle cx="12" cy="12" r="1.1"/><circle cx="8.5" cy="15.5" r="1.1"/>
<circle cx="15.5" cy="15.5" r="1.1"/>
"""

REGRESSION: str = """
<path d="M4 18c3-1 4-8 6-8s2 6 4 6 3-9 6-9"/>
<circle cx="6" cy="15" r="1"/>
<circle cx="12" cy="9" r="1"/>
<circle cx="16" cy="14" r="1"/>
"""

ROOTS: str = """
<path d="M3 12h18"/>
<path d="M3 19c4 0 5-14 9-14s5 10 9 10"/>
<circle cx="8.4" cy="12" r="1.8"/>
"""

SMOOTHING: str = """
<path d="M4 13c1.7-4 3.4 4 5.1 0s3.4-4 5.1 0 3.4 4 5.8-1"/>
<path d="M4 17c3.3-2.3 6.7-2.3 10 0 2 1.3 4 1.3 6 0"/>
"""

SPECTRAL: str = """
<path d="M4 18.5h16"/>
<path d="M4.5 18V5"/>
<path d="M7 16v-3"/>
<path d="M10 16V8"/>
<path d="M13 16v-6"/>
<path d="M16 16V6"/>
<path d="M19 16v-4"/>
"""

STATISTICS: str = """
<path d="M5 19h14"/>
<path d="M7 16v-5"/>
<path d="M12 16V7"/>
<path d="M17 16v-8"/>
<path d="M6 5h12"/>
"""

TIME_SERIES: str = """
<path d="M3 16l3-4 3 2 3-6 3 3"/><path d="M15 11l3-2 3 1" stroke-dasharray="2 2"/>
<path d="M15 8l6-2M15 14l6 2" stroke-dasharray="1 2"/><path d="M3 21h18"/>
"""

TRANSFORM: str = """
<path d="M4 15c4-8 5 8 9 0s5-8 7 0" transform="translate(0 -2)"/>
<path d="M4 19h16" opacity="0.4"/>
"""

VECTOR_FIELD: str = """
<path d="M4 18l5-5"/><path d="M9 13l-1 3"/><path d="M9 13l-3 1"/><path d="M12 8l6-3"/><path d="M18 5l-3 0"/>
<path d="M18 5l-1 3"/><path d="M14 18l5-1"/>
"""

WAFER_MAP: str = """
<path d="M12 3a9 9 0 1 0 1.2 .08L12 4.6z"/><path d="M7 8h10M7 12h10M7 16h10M9 6v12M12 4.6v14.4M15 6v12"/>
"""

CREATE_CHART: str = """
<path d="M4 19.5h16"/>
<path d="M4.5 19V5"/>
<path d="M7 15l3.2-3.2 2.5 2.5L18 8"/>
<path d="M15.5 8H18v2.5"/>
"""

ANALYSIS_DEFAULT: str = """
<rect x="5" y="5" width="14" height="14" rx="3"/>
<path d="M8.5 12h7"/>
<path d="M12 8.5v7"/>
"""

# ---------------------------------------------------------------------------
# Guided analysis: a small picture of the answer, by the question's catalogue key
# ---------------------------------------------------------------------------

QUESTIONS: dict[str, str] = {
    # Bars ranked from the longest down: the columns by how much they weigh.
    "analysis:What has the most impact?": f'<rect x="3" y="4" width="18" height="3.5" rx="1" {_FILL}/><rect x="3" y="10.25" width="12" height="3.5" rx="1" {_FILL}/><rect x="3" y="16.5" width="6" height="3.5" rx="1" {_FILL}/>',
    # Three box plots side by side, one higher than the others: the groups compared.
    "analysis:Are there differences?": f'<path d="M5 3v18M12 6v15M19 2v14"/><rect x="3" y="8" width="4" height="7" {_FILL}/><rect x="10" y="11" width="4" height="6" {_FILL}/><rect x="17" y="5" width="4" height="6" {_FILL}/>',
    # A line climbing over a time axis: the measure through time.
    "series:Has it changed over time?": '<path d="M3 20h18"/><path d="M3 16l4-3 4 2 4-6 6-4"/><circle cx="21" cy="5" r="1.3"/>',
}

#: The Guided analysis panel's common charts, by chart type: a small picture of each.
COMMON_CHARTS: dict[str, str] = {
    "Bar Chart": f'<path d="M3 21h18"/><rect x="4" y="11" width="4" height="10" {_FILL}/><rect x="10" y="5" width="4" height="16" {_FILL}/><rect x="16" y="14" width="4" height="7" {_FILL}/>',
    "Scatter Plot": '<path d="M3 3v18h18"/><circle cx="7" cy="16" r="1.3"/><circle cx="10" cy="13" r="1.3"/><circle cx="12" cy="15" r="1.3"/><circle cx="14" cy="9" r="1.3"/><circle cx="17" cy="10" r="1.3"/><circle cx="19" cy="5" r="1.3"/>',
    "Histogram": f'<path d="M3 21h18"/><path d="M3 21v-4h3v-6h3V5h3v5h3v6h3v5" {_FILL}/>',
    "Box Plot": f'<path d="M7 3v4M7 15v6M17 6v4M17 16v3"/><rect x="4" y="7" width="6" height="8" {_FILL}/><rect x="14" y="10" width="6" height="6" {_FILL}/><path d="M4 11h6M14 13h6"/>',
    "Shapes": f'<ellipse cx="8" cy="9" rx="6" ry="4" {_FILL}/><rect x="13" y="12" width="8" height="8" rx="2"/><circle cx="17" cy="6" r="3"/>',
    "Box Plot from Statistics": f'<path d="M12 3v4M12 17v4M9 3h6M9 21h6"/><rect x="7" y="7" width="10" height="10" {_FILL}/><path d="M7 11h10"/>',
    "Time Series": '<path d="M3 21h18"/><path d="M3 15l3-2 3 3 4-7 3 3 5-6"/>',
    "Pie Chart": f'<circle cx="12" cy="12" r="9"/><path d="M12 3v9h9a9 9 0 0 0-9-9z" {_FILL}/><path d="M12 12l-6.4 6.4"/>',
}
