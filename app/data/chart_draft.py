"""The chart builder's core: a chart drafted in a window and written live, with no Qt in it.

New Chart and the chart builder share it. A *draft* is what a person has chosen so far - the chart type, the
source, the roles of each series and, for the builder, where the new axis goes. ``problems`` says what still keeps
it from being a chart; ``write_axes`` and ``write_series`` put it into the project; ``LiveEdit`` takes it back.

A live edit is undone the way the table editor's Cancel undoes one: ``snapshot_for_undo`` before the first write,
``undo_entry`` of that one entry to revert. Not a database savepoint, as an analysis' Preview uses: an axis created
inside one has destroyed data before (see fit_dialog/dialog.py).
"""
from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any, cast

from app.data.data_source import DataSource, quote_identifier
from app.plugin_api.charts.base import BaseAxisRenderer
from app.scanners.axis_renderer_scanner import get_renderer, import_class_from_file
from app.utils.config import get_constant
from app.utils.i18n import _
from app.utils.logger import applogger


@dataclass(slots=True)
class SeriesDraft:
    """In-memory series configuration edited in New Chart or the chart builder."""
    name: str
    sql: str
    roles: dict[str, str | None] = field(default_factory=dict)
    user_named: bool = False
    #: A column to split the series by: one series per value it takes.
    group_by: str | None = None


#: Most series one "Group by" may make: past this the column is an identifier or a measurement, not a grouping,
#: and the legend unreadable.
MAX_GROUPS: int = get_constant("chart_max_groups", 50)

#: Where a new axis goes beside another: the sides the builder offers.
SIDES: tuple[str, ...] = ("below", "above", "left", "right")


@dataclass(slots=True)
class ChartDraft:
    """A chart being drafted: its type, its source, its series and where its axis goes."""
    chart_type: str
    table: str = ""
    series: list[SeriesDraft] = field(default_factory=list)
    #: The figure the axis goes into; None for a figure still to be made.
    figure_id: int | None = None
    side: str = "below"


#: Chart types with no meaningful x/y scale of their own - a table has nothing to tick or draw a frame around. The
#: renderer's own ax.axis("off") call is undone again by _apply_axis_runtime_options's unconditional set_axis_on()
#: afterwards, so the descriptor has to ask for it explicitly through the one option that survives that: without
#: this, a newly created Table axis showed a bare 0-1 frame around it.
CHART_TYPES_WITHOUT_AXIS_CHROME: frozenset[str] = frozenset({"Table"})

#: Chart types that need a 3D Matplotlib axes rather than the ordinary 2D one every other renderer draws on.
#: render_figure.py's _subplot_kwargs_for_axis already reads a generic "projection" option for every axis, so this
#: is the only place that had to name which renderers want it.
CHART_TYPES_NEEDING_3D_AXES: frozenset[str] = frozenset(
    {
        "Surface Plot",
        "Surface Plot (Scattered)",
        "Scatter Plot (3D)",
        "3D Line Plot",
        "3D Bar Chart",
        "Volume Slices",
        "Voxels",
    }
)


# ----------------------------------------------------------------------
# The renderer's roles
# ----------------------------------------------------------------------
def renderer_class(chart_type: str) -> type[BaseAxisRenderer] | None:
    """The renderer class of *chart_type*, plugins' included; None for a name no renderer has."""
    renderer = get_renderer(chart_type) if chart_type else None
    if renderer is None:
        return None
    return cast(type[BaseAxisRenderer] | None, import_class_from_file(renderer))


def role_names(renderer: type[BaseAxisRenderer] | None, kind: str) -> list[str]:
    """The renderer's "required" or "optional" roles; "all" is both, required first."""
    if renderer is None:
        return []
    if kind == "required":
        return list(renderer.RequiredRoles)
    if kind == "optional":
        return list(renderer.OptionalRoles)
    names: list[str] = []
    for role in [*renderer.RequiredRoles, *renderer.OptionalRoles]:
        if role not in names:
            names.append(role)
    return names


def role_value(draft: SeriesDraft, role: str) -> str | None:
    """A draft's column for *role*, the role's name matched without regard to case."""
    if role in draft.roles:
        return draft.roles.get(role)
    role_lower = role.lower()
    for key, value in draft.roles.items():
        if key.lower() == role_lower:
            return value
    return None


def missing_roles(renderer: type[BaseAxisRenderer] | None, draft: SeriesDraft) -> list[str]:
    """The renderer's required roles *draft* has no column for, in the renderer's order."""
    return [role for role in role_names(renderer, "required") if not role_value(draft, role)]


#: What a role's name means in most charts: the hover text of a role the renderer does not describe (RoleHelp).
COMMON_ROLE_HELP: dict[str, str] = {
    "x": "The horizontal position of each point.",
    "y": "The vertical position of each point.",
    "z": "The height, or the third coordinate, of each point.",
    "value": "The values the chart summarises.",
    "color": "The colour of each mark, from this column's values.",
    "size": "The size of each mark, from this column's values.",
    "group": "One part of the chart per value of this column.",
    "category": "One part of the chart per value of this column.",
    "label": "The text written by each mark.",
    "text": "The text written by each mark.",
    "weight": "How much each row counts, instead of 1.",
    "xerr": "The horizontal error bar of each point, both sides.",
    "yerr": "The vertical error bar of each point, both sides.",
    "xerror": "The horizontal error bar of each point, both sides.",
    "yerror": "The vertical error bar of each point, both sides.",
    "uplims": "True where the y value is an upper limit.",
    "lolims": "True where the y value is a lower limit.",
    "xuplims": "True where the x value is an upper limit.",
    "xlolims": "True where the x value is a lower limit.",
    "xerr_low": "The horizontal error bar's left part.",
    "xerr_high": "The horizontal error bar's right part.",
    "yerr_low": "The vertical error bar's lower part.",
    "yerr_high": "The vertical error bar's upper part.",
    "rotation": "The angle each mark is turned by, in degrees.",
    "picture": "An image drawn at each point, from a file name or a link.",
    "start": "Where each bar or segment starts.",
    "end": "Where each bar or segment ends.",
    "duration": "How long each bar or segment lasts.",
    "u": "The horizontal part of each arrow.",
    "v": "The vertical part of each arrow.",
    "time": "The time of each row.",
    "date": "The date of each row.",
}


def role_tooltip(renderer: type[BaseAxisRenderer] | None, role: str) -> str:
    """What a role's button says on hover: whether the chart needs it, and what it does with the column - in the
    renderer's own words (RoleHelp, plugins' included), else in the words its name has in most charts."""
    required = role.lower() in {name.lower() for name in role_names(renderer, "required")}
    head = (_("{role}: required") if required else _("{role}: optional")).format(role=role)
    own = getattr(renderer, "RoleHelp", None) or {}
    help_text = own.get(role) or next((text for name, text in own.items() if name.lower() == role.lower()), "") \
        or COMMON_ROLE_HELP.get(role.lower(), "")
    return f"{head}. {_(help_text)}" if help_text else head


def series_roles(draft: SeriesDraft) -> dict[str, str]:
    """Only the assigned roles, as the series descriptor stores them."""
    return {role: value for role, value in draft.roles.items() if isinstance(value, str) and value}


def max_series(renderer: type[BaseAxisRenderer] | None) -> int | None:
    """The renderer's series limit per axis, or None for no limit.

    Read from the renderer class rather than from a list of chart-type names kept here: the renderers that draw one
    series already say so in their own code.
    """
    limit = getattr(renderer, "MaxSeries", None)
    if limit is None:
        return None
    try:
        limit = int(limit)
    except (TypeError, ValueError):
        applogger.warning("Renderer %r declares an unusable MaxSeries=%r; treating it as unlimited.",
                          getattr(renderer, "__name__", renderer), limit)
        return None
    return limit if limit > 0 else None


def axis_groups(renderer: type[BaseAxisRenderer] | None, drafts: Sequence[SeriesDraft]) -> list[list[SeriesDraft]]:
    """*drafts* split into the groups that each share one axes, as the renderer's series limit allows."""
    limit = max_series(renderer)
    if limit is None or not drafts:
        return [list(drafts)] if drafts else []
    return [list(drafts[start:start + limit]) for start in range(0, len(drafts), limit)]


def problems(draft: ChartDraft) -> list[str]:
    """What keeps *draft* from being written, one line each ("Series 1: Scatter Plot needs x"); empty when none."""
    renderer = renderer_class(draft.chart_type)
    if renderer is None:
        return [_("No chart type named {name}").format(name=draft.chart_type or "-")]
    if not draft.series:
        return [_("No series yet")]
    found: list[str] = []
    for series in draft.series:
        missing = missing_roles(renderer, series)
        if missing:
            found.append(_("{series}: {chart} needs {roles}").format(
                series=series.name, chart=_(draft.chart_type), roles=", ".join(missing)))
        elif not series.sql.strip():
            found.append(_("{series}: no query").format(series=series.name))
    return found


# ----------------------------------------------------------------------
# Writing
# ----------------------------------------------------------------------
def series_sql(source: DataSource | None, roles: Mapping[str, str | None]) -> str:
    """The series query: each assigned role's column under the role's name, from *source*; "" with no source.

    The FROM fragment comes from the data source, so a saved query becomes an inline subquery and a table becomes
    a quoted name: the stored SQL keeps working whatever the source was.
    """
    if source is None:
        return ""
    parts = [f"{quote_identifier(column)} AS {quote_identifier(alias)}"
             for alias, column in roles.items() if isinstance(column, str) and column]
    return f"SELECT {', '.join(parts) if parts else '*'} FROM {source.from_clause()}"


class GroupError(Exception):
    """A Group by column that cannot split its series: *reason*, or "" when it has too many values."""

    def __init__(self, column: str, reason: str = "") -> None:
        super().__init__(reason or column)
        self.column = column
        self.reason = reason


def split_by_group(repo: Any, source: str, drafts: Sequence[SeriesDraft], *, limit: int) -> list[SeriesDraft]:
    """Each draft with a Group by column as one draft per value of it in *source*; the others as they are.

    Every copy is the draft's own query with ``WHERE "column" = value`` added (and the Hide filter, when the table
    has one), the same roles, and the value as its name - after the draft's own when there are several.
    """
    result: list[SeriesDraft] = []
    for draft in drafts:
        column = draft.group_by
        if not column:
            result.append(draft)
            continue
        try:
            values = repo.distinct_values(source, column, limit=limit)
        except Exception as exc:
            raise GroupError(column, str(exc)) from exc
        if len(values) > limit:
            raise GroupError(column)
        hide = repo.source_has_hide_column(source)
        for value in values:
            try:
                sql = repo.sql_with_value_filter(draft.sql, column, value)
                if hide:
                    sql = repo.sql_with_hide_filter(sql)
            except ValueError as exc:
                raise GroupError(column, str(exc)) from exc
            label = _("(empty)") if repo.sql_literal(value) == "NULL" else str(value)
            name = label if len(drafts) == 1 else f"{draft.name}: {label}"
            result.append(SeriesDraft(name=name, sql=sql, roles=dict(draft.roles), user_named=True, group_by=column))
    return result


def default_axis_options(chart_type: str) -> dict[str, Any] | None:
    """The options a new axis of *chart_type* starts with: no frame for a table, a 3D projection for a surface, no
    moving average over a time series (the renderer's own default stays on: saved charts keep what they show)."""
    if chart_type == "Time Series":
        return {"show_rolling": False}
    if chart_type in CHART_TYPES_WITHOUT_AXIS_CHROME:
        return {"hide_axis": True}
    if chart_type in CHART_TYPES_NEEDING_3D_AXES:
        return {"projection": "3d"}
    return None


def default_series_style(chart_type: str) -> dict[str, Any]:
    """The style a new series of *chart_type* starts with: a time series is a line, its values in their order (the
    renderer alone draws points: saved charts keep what they show)."""
    return {"linestyle": "-"} if chart_type == "Time Series" else {}


def axis_title_from_series(drafts: Sequence[SeriesDraft]) -> str:
    """A readable axis title from the series' names."""
    names = [draft.name.strip() for draft in drafts if draft.name.strip()]
    if not names:
        return ""
    if len(names) == 1:
        return names[0]
    return ", ".join(names[:3]) + ("..." if len(names) > 3 else "")


def axis_label_for_role(drafts: Sequence[SeriesDraft], role: str) -> str:
    """An axis label: the first column given to *role*."""
    for draft in drafts:
        value = role_value(draft, role)
        if value:
            return value
    return ""


def write_axes(repo: Any, figure_id: int, chart_type: str, groups: Sequence[Sequence[SeriesDraft]], *,
               titles: Sequence[str] | None = None, typed_name: str = "", grow: bool = True,
               grid: bool = False) -> list[int]:
    """One new axis per group, at the end of the figure; their ids, in order.

    The grid is grown once for the whole set rather than per axis - unless not *grow*: the caller then places the
    axes itself (``place_new_axis``), and a row added here would stay behind empty. A single axis keeps
    *typed_name*; several cannot - one field names one axis - so each takes the title of its series. *grid*: the
    axes start with their grid on, as a chart made in one step (analysis_api.make_chart) does.
    """
    first_index = int(repo.next_axis_index(figure_id))
    if grow:
        repo.ensure_figure_grid_capacity(figure_id=figure_id, needed_axes=first_index + len(groups))
    axis_ids: list[int] = []
    for offset, group in enumerate(groups):
        title = titles[offset] if titles else axis_title_from_series(group)
        if len(groups) == 1 and typed_name and not titles:
            title = typed_name
        axis_ids.append(int(repo.create_axis_descriptor(
            figure_id=figure_id,
            axis_index=first_index + offset,
            chart_type=chart_type,
            title=title,
            x_label=axis_label_for_role(group, "x"),
            y_label=axis_label_for_role(group, "y"),
            z_label=axis_label_for_role(group, "z"),
            options=({"grid": True, **(default_axis_options(chart_type) or {})} if grid
                     else default_axis_options(chart_type)),
        )))
    return axis_ids


def write_series(repo: Any, axis_ids: Sequence[int], groups: Sequence[Sequence[SeriesDraft]],
                 chart_type: str = "") -> int:
    """Each group's series on its axis, a *chart_type* one, after the series it has; how many were written."""
    written = 0
    for axis_id, group in zip(axis_ids, groups):
        for draft in group:
            repo.create_series_descriptor(
                axis_id=axis_id,
                series_index=repo.next_series_index(axis_id),
                name=draft.name,
                sql_query=draft.sql,
                roles=series_roles(draft),
                style={"label": draft.name, **default_series_style(chart_type)},
            )
            written += 1
    return written


def place_new_axis(repo: Any, figure_id: int, axis_id: int, beside_id: int | None, side: str) -> None:
    """Put the new axis *axis_id* on *side* of the axis *beside_id* - the figure's last when None or not one of
    its axes - with a row or a column added when there is no free cell there; alone, in the first cell."""
    from app.plugin_api.charts import layout_edit

    descriptor = repo.load_figure_descriptor(int(figure_id))
    if descriptor is None:
        return
    figure = layout_edit.FigureLayout.of(descriptor)
    others = [axis for axis in figure.axes if axis[0] != int(axis_id)]
    if not others:
        repo.apply_axis_layout(figure_id=int(figure_id), nrows=1, ncols=1, placements=[(int(axis_id), 0, {})])
        return
    if beside_id is None or int(beside_id) not in {axis[0] for axis in others}:
        beside_id = max(others, key=lambda axis: axis[1])[0]
    plan = layout_edit.place_beside(figure, int(axis_id), int(beside_id), side)
    repo.apply_axis_layout(figure_id=int(figure_id), nrows=plan.nrows, ncols=plan.ncols,
                           placements=[(p.axis_id, p.axis_index, p.options) for p in plan.axes])


class LiveEdit:
    """Changes to the charts made while a window is open, kept as one Undo step or taken back.

    ``begin`` records the chart tables before the first change; ``revert`` restores them (Cancel), ``keep`` leaves
    the changes as the one Undo step the snapshot is (OK). Either ends the edit; ``begin`` again starts another.
    """

    def __init__(self, repo: Any, label: str) -> None:
        self._repo = repo
        self._label = label
        self._entry: int | None = None

    @property
    def active(self) -> bool:
        return self._entry is not None

    def begin(self) -> bool:
        """Snapshot the chart tables, once per edit; whether there is something to revert to."""
        if self._entry is None:
            self._entry = self._repo.snapshot_for_undo(list(self._repo.DESCRIPTOR_TABLES), label=self._label)
        return self._entry is not None

    def revert(self) -> bool:
        """Put the chart tables back as they were at ``begin``; whether anything was undone."""
        entry, self._entry = self._entry, None
        return entry is not None and self._repo.undo_entry(int(entry)) is not None

    def keep(self) -> None:
        """End the edit with its changes kept, one step in Undo."""
        self._entry = None
