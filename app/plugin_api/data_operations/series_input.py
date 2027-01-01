"""Reading one series' data for a data operation, and checking it: the SQL, the columns, x and y (or a
surface), and what the operation requires of them (its INPUT_* flags).

The functions taking *self* are methods of DataOperationDialogBase, which takes them in its class body: the bases
of the analysis windows derive straight from QDialog."""
from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, cast

import numpy as np
import pandas as pd

from app.data.data_source import parse_roles, resolve_role_column, row_value
from app.plugin_api.charts.grids import pivot_to_grid
from app.utils.coercion import coerce_axis, to_numeric_axis
from app.utils.i18n import _
from app.utils.logger import applogger
from app.utils.series_validation import SeriesIssue, clean_xy, errors, validate_xy

if TYPE_CHECKING:
    from app.plugin_api.data_operations.dialog_base import DataOperationDialogBase


def xy_columns(frame: pd.DataFrame, roles: Mapping[str, Any]) -> tuple[str, str]:
    """The x and y columns of a series' query: the ones its roles name, else the first two numeric ones."""
    columns = [str(column) for column in frame.columns]
    numeric = [str(column) for column in frame.columns if pd.api.types.is_numeric_dtype(frame[column])]
    x_col = resolve_role_column(columns, roles, "x") or ""
    y_col = resolve_role_column(columns, roles, "y") or ""
    if x_col not in columns:
        x_col = numeric[0] if numeric else columns[0]
    if y_col not in columns:
        y_col = numeric[1] if len(numeric) > 1 else x_col
    return x_col, y_col


def validate_input_xy(
    self: DataOperationDialogBase,
    x: Any,
    y: Any,
    *,
    label: str = "",
    raise_on_error: bool = True,
    repairable: bool = False,
) -> list[SeriesIssue]:
    """Check one series against this operation's requirements.

    Warnings are logged and the caller continues; errors are logged and,
    by default, raised - so an operation that does not check the return
    value still cannot run on data that would give a wrong answer.

    Pass ``raise_on_error=False`` to collect problems across several series
    and report them together, which is what the multi-series dialogs want:
    one bad series should not hide the six good ones.
    """
    issues = validate_xy(
        x,
        y,
        minimum_points=self.INPUT_MINIMUM_POINTS,
        require_sorted_x=self.INPUT_REQUIRES_SORTED_X,
        require_unique_x=self.INPUT_REQUIRES_UNIQUE_X,
        require_uniform_x=self.INPUT_REQUIRES_UNIFORM_X,
        require_varying_y=self.INPUT_REQUIRES_VARYING_Y,
        repairable=repairable,
        label=label,
    )

    for issue in issues:
        if issue.severity == "warning":
            applogger.warning(
                issue.message
            )

    blocking = errors(issues)
    if blocking and raise_on_error:
        # One message, not one per issue: a dialog that pops three boxes
        # for one bad series trains the user to dismiss them unread.
        applogger.error(
            " ".join(issue.message for issue in blocking),
            raise_error=True,
        )

    return issues


def prepare_input_xy(
    self: DataOperationDialogBase,
    x: Any,
    y: Any,
    *,
    label: str = "",
) -> tuple[np.ndarray, np.ndarray]:
    """Validate, then return the series cleaned to this operation's needs.

    The repair follows the declared requirements: an operation that needs
    sorted x gets sorted x, one that needs unique x gets duplicates
    averaged, and every operation gets non-finite points dropped.  Anything
    changed is reported, because quietly discarding a user's points is its
    own kind of wrong answer.
    """
    # repairable=True: clean_xy below fixes exactly what the declared
    # requirements ask for, so a problem it is about to solve is a warning
    # rather than a reason to stop.
    self.validate_input_xy(x, y, label=label, repairable=True)

    x_clean, y_clean, report = clean_xy(
        x,
        y,
        sort_x=self.INPUT_REQUIRES_SORTED_X,
        merge_duplicate_x=self.INPUT_REQUIRES_UNIQUE_X,
    )

    if report.changed:
        prefix = f"{label}: " if label else ""
        applogger.warning(
            f"{prefix}{report.describe()}.",
        )

    return x_clean, y_clean


def series_xy(self: DataOperationDialogBase, row: Any, name: str) -> tuple[np.ndarray, np.ndarray]:
    """Run one selected series' SQL and return its x/y, cleaned.

    Byte-identical copies of this lived in the calculus, control-chart
    and peaks dialogs, and a fourth was about to be written for the root
    finder. Every operation needs the same three
    steps and makes the same two decisions, so both live here:

    *Which columns.* The series' own roles first, since that is what the
    chart draws. A role naming a column the query no longer returns
    falls back to the first two numeric columns rather than raising: the
    query is edited far more often than the roles are, and the numbers
    are usually still there under different names.

    *What to do with the rows.* :meth:`prepare_input_xy`, which repairs
    exactly what this operation's INPUT_* flags declare it needs and
    reports whatever it changed.
    """
    frame, roles = self._series_frame(row)
    x_col, y_col = xy_columns(frame, roles)
    return self.prepare_input_xy(
        self.numeric_x(frame[x_col], name),
        self.numeric_y(frame[y_col]),
        label=name,
    )


def _series_frame(self: DataOperationDialogBase, row: Any) -> tuple[pd.DataFrame, Mapping[str, Any]]:
    """Run one series' SQL: its rows as a frame, and its roles. Raises when there is no query or no rows."""
    sql_query = str(row_value(row, "sql_query", "query", "sql", default="")).strip()
    if not sql_query:
        raise ValueError("the series has no SQL query")

    frame = self._repo.query_df(sql_query)
    if frame.empty:
        raise ValueError("the series query returned no rows")
    roles = parse_roles(row_value(row, "roles", default={}))
    if self._frame_change is not None:
        frame = self._frame_change(row, frame, roles)
    return frame, roles


def numeric_x(self: DataOperationDialogBase, column: Any, name: str = "") -> np.ndarray:
    """Return an x column as floats, timestamps included, and remember.

    Not ``pd.to_numeric``: a timestamp column run through that becomes
    all-NaN, and the operation then reports "0 usable points" about a
    series of sixty perfectly good ones. Every operation but the
    outlier one did that to every dated series -
    ``app/utils/coercion`` was written for exactly this and only that
    one dialog was calling it.

    Whether the column *was* temporal is remembered against the series
    name, so :meth:`restore_temporal_x` can put the result back on the
    axis it came from rather than at x = 1 700 000 000.
    """
    if name:
        _coerced, is_temporal = coerce_axis(column)
        self._temporal_x_sources[name] = bool(is_temporal)
    return to_numeric_axis(column)


def series_origin(self: DataOperationDialogBase, row: Any) -> str:
    """Return a short, human caption for what shape one series' data is.

    Purely informational: no operation decides what it can compute from
    this string, only the roles it reads directly.  It exists so a user
    opening, say, the peaks or roots dialog on a series with a ``z`` role
    is told - before pressing anything - whether they are about to search
    a 2D curve, a 3D grid, an interpolated 3D surface, or a vector field.

    Deciding "on a grid" vs. "scattered" needs the actual data (a SQL
    query), which is why this is relatively expensive and is meant to be
    called only when the selection changes - see
    ``connect_common_signals`` - not on every redraw.
    """
    roles = parse_roles(row_value(row, "roles", default={}))
    has_z = bool(roles.get("z"))
    has_u = bool(roles.get("u"))
    has_v = bool(roles.get("v"))

    if has_u and has_v:
        # Informational only: nothing in this task actually computes
        # curl/divergence yet, this just tells the user what they see.
        return _("vector field (x, y, u, v)")

    if not has_z:
        return _("2D (x, y)")

    try:
        name = self._series_display_name(row)
        x, y, z = self.series_xyz(row, name)
        frame = pd.DataFrame({"x": x, "y": y, "z": z})
        grid = pivot_to_grid(frame)
    except Exception:
        # Any failure to read/pivot the data still leaves a true fact
        # standing: there is a z role, so this is 3D of some kind. Which
        # kind is a detail the label can afford to get wrong here - the
        # operation itself will raise a clear error if it matters.
        return _("3D scattered (x, y, z)")

    return _("3D on a grid (x, y, z)") if grid is not None else _("3D scattered (x, y, z)")


def _update_origin_label(self: DataOperationDialogBase) -> None:
    """Show ``series_origin`` for the current selection, if there is one.

    Wired next to ``mark_results_stale`` in ``connect_common_signals``:
    the same event (selection changed) that invalidates a preview is the
    one point where the caption needs recomputing.
    """
    selector = self.series_selector
    rows = self.selected_series()
    if not rows:
        selector.set_origin_text("")
        return
    try:
        selector.set_origin_text(self.series_origin(rows[0]))
    except Exception:
        applogger.exception("Failed to describe the selected series' data shape.")
        selector.set_origin_text("")


def series_xyz(self: DataOperationDialogBase, row: Any, name: str) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Run one selected series' SQL and return its x/y/z, as parallel arrays.

    The scattered (not-yet-gridded) reading of a 3D series: one point per
    row, same idea as smoothing_dialog's ``_series_choice_from_row`` but
    centralised here so every 3D-aware operation reads its data the same
    way. x and y go through ``numeric_x``/``numeric_y`` (timestamp-aware,
    same as the 2D case); z is a computed/measured quantity, never a
    chart axis a result has to land back on, so it goes through
    ``to_numeric_axis`` directly.

    Raises a clear error when the series has no ``z`` role, or when that
    role no longer names a real column - callers are expected to have
    already decided (via ``series_origin`` or the roles themselves) that
    this series is 3D before calling this, not to find out from the
    exception.
    """
    frame, roles = self._series_frame(row)
    columns = [str(column) for column in frame.columns]
    z_col = str(roles.get("z") or "")
    if not z_col or z_col not in columns:
        raise ValueError("the series has no z role")

    x_col, y_col = xy_columns(frame, roles)
    x_values = np.asarray(self.numeric_x(frame[x_col], name), dtype=float).reshape(-1)
    y_values = np.asarray(self.numeric_y(frame[y_col]), dtype=float).reshape(-1)
    z_values = np.asarray(to_numeric_axis(cast(pd.Series, frame[z_col])), dtype=float).reshape(-1)
    return x_values, y_values, z_values


def series_grid_xyz(
    self: DataOperationDialogBase,
    row: Any,
    name: str,
    *,
    resolution: int = 120,
) -> tuple[np.ndarray, np.ndarray, np.ndarray, bool]:
    """Return ``(X, Y, Z, interpolated)`` grids for one 3D series.

    Preference order, and why it is this order:

    1. **Exact.** ``pivot_to_grid`` (``app/plugin_api/charts/grids.py``) recognises a
       complete Cartesian product of the distinct x and y values and
       returns it untouched - no smoothing, no invented values. This is
       always tried first and always preferred, because it is the only
       answer that is exactly what was measured.
    2. **Honest interpolation.** When the points are not a complete grid
       (which is the common case for anything sampled freehand, or
       jittered), a regular ``resolution`` x ``resolution`` grid is built
       over the data's own x/y span and filled with
       ``scipy.interpolate.griddata(..., method="linear")``. Linear
       interpolation inside the convex hull of the original points is a
       defensible estimate; *outside* it, ``griddata`` correctly refuses
       to guess and leaves ``NaN`` - which this function deliberately
       does not paper over. A caller that averages, contours or searches
       this grid has to skip those cells rather than be handed a number
       that was invented to fill a hole no data ever supported.

    Never a third option: there is no "reasonable default" for a cell
    with no support and no neighbours close enough to interpolate from -
    that would be fabricated precision, which is worse than leaving it
    as ``NaN`` and saying so via the returned ``interpolated`` flag.
    """
    x, y, z = self.series_xyz(row, name)
    frame = pd.DataFrame({"x": x, "y": y, "z": z})

    grid = pivot_to_grid(frame)
    if grid is not None:
        x_grid, y_grid, z_grid = grid
        return x_grid, y_grid, z_grid, False

    finite = np.isfinite(x) & np.isfinite(y) & np.isfinite(z)
    x_finite, y_finite, z_finite = x[finite], y[finite], z[finite]
    if x_finite.size < 4 or np.unique(x_finite).size < 2 or np.unique(y_finite).size < 2:
        raise ValueError("not enough points to interpolate a surface")

    x_lin = np.linspace(float(np.min(x_finite)), float(np.max(x_finite)), int(resolution))
    y_lin = np.linspace(float(np.min(y_finite)), float(np.max(y_finite)), int(resolution))
    x_grid, y_grid = np.meshgrid(x_lin, y_lin)

    from scipy.interpolate import griddata  # here, not at import: 0.5 s of startup

    z_grid = griddata(
        (x_finite, y_finite),
        z_finite,
        (x_grid, y_grid),
        method="linear",
    )
    z_grid = np.asarray(z_grid, dtype=float)
    if not np.any(np.isfinite(z_grid)):
        raise ValueError("not enough points to interpolate a surface")

    return x_grid, y_grid, z_grid, True


def numeric_y(self: DataOperationDialogBase, column: Any) -> np.ndarray:
    """Return a y column as floats, timestamps included.

    Nothing to remember: a result's y is a computed quantity - a
    derivative, a residual, a count - and is written as the number it
    is even when the source was a duration or a time of day.
    """
    return to_numeric_axis(column)
