"""Deciding whether x/y/z rows are on a grid, and getting them out as arrays.

Several chart types draw the same quantity two different ways depending on how
it was sampled: values on a complete x/y grid go to one Matplotlib call, and
values at scattered points go to another that triangulates them.  Which of the
two is in front of you is the part worth getting right, and worth having in
one place: a set of points that is only *nearly* a grid must not be treated as
one, or the renderer quietly draws through cells nobody measured.

:func:`pivot_to_grid` is that decision.  ``SurfaceAxisRenderer`` and
``ContourAxisRenderer`` both ask it, and both refuse the frame and name their
scattered counterpart when it says no.  :func:`finite_xyz` is the other half:
the scattered path, which needs the raw points rather than a grid.
"""
from __future__ import annotations

import math

import numpy as np
import pandas as pd

from app.data.series_frame import SeriesFrame
from app.utils.logger import applogger
from app.utils.coercion import column_of, to_numbers
from app.utils.config import get_constant

#: The largest grid this will pivot, in cells.
#:
#: Four million is a 2000 x 2000 map, which contour draws in about a second.
#: Past that the cost is in Matplotlib rather than here, and a chart nobody
#: can wait for is not a chart - so the frame is refused with a message
#: naming the way out rather than drawn eventually.
MAX_GRID_CELLS: int = get_constant("max_grid_cells", 4_000_000)


def pivot_to_grid(
    df: SeriesFrame | pd.DataFrame,
    *,
    x_role: str = "x",
    y_role: str = "y",
    z_role: str = "z",
    gaps: bool = False,
) -> tuple[np.ndarray, np.ndarray, np.ndarray] | None:
    """Pivot x/y/z rows into ``(X, Y, Z)`` grids, or None if they are not a grid.

    "A grid" means a complete Cartesian product: every distinct x value paired
    with every distinct y value, exactly once.  Spacing is not part of the
    test - an unevenly sampled but complete grid is still a grid, and both
    ``plot_surface`` and ``contour`` accept one - but completeness is: a single
    missing pair leaves a cell with no measurement in it, and there is no
    honest value to put there.  None is returned in that case rather than a
    grid with a guess in it, so the caller can point at the scattered renderer
    instead.

    Rows whose x, y or z does not parse as a number are dropped first, so a
    text column mapped to the wrong role reads as "not a grid" rather than
    raising.  Duplicate (x, y) pairs are averaged: repeated measurements at one
    site are a real thing, and their mean is the one summary that does not
    depend on row order.

    *gaps*: a pair that is there with no z - a function at its pole - is a cell
    left empty (NaN), for a chart that draws around it; a pair that is not
    there is still not a grid.
    """
    frame = pd.DataFrame(
        {
            "x": to_numbers(column_of(df, x_role)),
            "y": to_numbers(column_of(df, y_role)),
            "z": to_numbers(column_of(df, z_role)),
        }
    ).dropna(subset=["x", "y"] if gaps else None)
    if frame.empty or not frame["z"].notna().any():
        return None

    x_values = np.sort(frame["x"].unique())
    y_values = np.sort(frame["y"].unique())
    # One row or one column is a line, not a surface, and neither
    # plot_surface nor contour can do anything with it.
    if x_values.size < 2 or y_values.size < 2:
        return None

    cells = int(x_values.size) * int(y_values.size)

    # Answer "is this a grid?" by counting, before allocating anything.
    #
    # This is the whole reason the function is usable on real data. A
    # complete Cartesian product of the distinct x and y values needs one row
    # per cell, so a frame with fewer rows than cells cannot be one - and
    # scattered data is exactly that case, badly: 10 000 points with no two
    # sharing a coordinate means 10 000 x 10 000, and pivot_table would build
    # all hundred million of them, spend three and a half seconds and a
    # gigabyte of memory, and then be told there are holes in it. Thirty
    # thousand points took the machine with it.
    #
    # Duplicates are averaged, so more rows than cells is fine; fewer never
    # is.
    if cells > len(frame):
        return None

    if cells > MAX_GRID_CELLS:
        applogger.warning(
            "This is a %d x %d grid - %s cells, past the %s this draws "
            "without stalling. Aggregate it in the series SQL (GROUP BY a "
            "rounded x and y) or plot a subset.",
            x_values.size,
            y_values.size,
            f"{cells:,}",
            f"{MAX_GRID_CELLS:,}",
        )
        return None

    pivot = frame.pivot_table(index="y", columns="x", values="z", aggfunc="mean")
    pivot = pivot.reindex(index=y_values, columns=x_values)
    # Counting cannot catch every hole: duplicates at one site can make the
    # totals agree while some other pair is missing entirely.
    if gaps:
        holes = len(frame.drop_duplicates(["x", "y"])) < cells
    else:
        holes = bool(pivot.isna().to_numpy().any())
    if holes:
        return None

    x_grid, y_grid = np.meshgrid(x_values, y_values)
    return x_grid, y_grid, pivot.to_numpy(dtype=float)


def finite_xyz(
    df: SeriesFrame,
    *,
    x_role: str = "x",
    y_role: str = "y",
    z_role: str = "z",
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Return x/y/z as three float arrays with the non-finite rows removed.

    The scattered counterpart to :func:`pivot_to_grid`: no grid is required,
    only points.  NaN and infinity are dropped rather than passed on, because
    a triangulation cannot place a point it has no coordinate for and a
    non-finite z makes every contour level it participates in meaningless.
    """
    x = to_numbers(column_of(df, x_role)).to_numpy(dtype=float)
    y = to_numbers(column_of(df, y_role)).to_numpy(dtype=float)
    z = to_numbers(column_of(df, z_role)).to_numpy(dtype=float)
    finite = np.isfinite(x) & np.isfinite(y) & np.isfinite(z)
    return x[finite], y[finite], z[finite]


def grid_thinning_mask(
    df: SeriesFrame | pd.DataFrame,
    *,
    max_cells: int,
    x_role: str = "x",
    y_role: str = "y",
    z_role: str = "z",
) -> np.ndarray | None:
    """Which rows of a grid to keep so that at most *max_cells* cells are drawn.

    Every k-th distinct x and every k-th distinct y is kept, for the smallest k
    that brings the cell count under *max_cells*. What survives is still a
    complete Cartesian product, so :func:`pivot_to_grid` accepts it: the same
    surface, on fewer lines.

    Returns a boolean mask over the rows of *df*, or None when nothing needs
    thinning: the grid is small enough already, it is not a grid, or it has a
    hole. A hole is left to :func:`pivot_to_grid` to refuse - thinning round it
    would draw the part of the grid on the kept lines and hide the missing
    measurement. A column not cast yet (no z while the chart is being set up) is the renderer's to report:
    None here too.
    """
    if any(role not in df.columns for role in (x_role, y_role, z_role)):
        return None
    x = to_numbers(column_of(df, x_role)).to_numpy(dtype=float)
    y = to_numbers(column_of(df, y_role)).to_numpy(dtype=float)
    z = to_numbers(column_of(df, z_role)).to_numpy(dtype=float)
    rows = np.flatnonzero(np.isfinite(x) & np.isfinite(y) & np.isfinite(z))
    if rows.size == 0:
        return None
    xs, x_index = np.unique(x[rows], return_inverse=True)
    ys, y_index = np.unique(y[rows], return_inverse=True)
    # More cells than points cannot be a complete grid: pivot_to_grid says so.
    if xs.size * ys.size > rows.size:
        return None
    step = _thinning_step(xs.size, ys.size, max_cells)
    if step <= 1:
        return None
    present = np.zeros((ys.size, xs.size), dtype=bool)
    present[y_index, x_index] = True
    if not present.all():
        return None
    kept_x = np.arange(0, xs.size, step)
    kept_y = np.arange(0, ys.size, step)
    kept = np.isin(x_index, kept_x) & np.isin(y_index, kept_y)
    mask = np.zeros(len(df), dtype=bool)
    mask[rows[kept]] = True
    applogger.info(
        "Grid of %d x %d drawn as %d x %d: every %d-th row and column, at most %d cells.",
        xs.size,
        ys.size,
        kept_x.size,
        kept_y.size,
        step,
        max_cells,
    )
    return mask


def _thinning_step(nx: int, ny: int, max_cells: int) -> int:
    """The smallest step k with ceil(nx / k) * ceil(ny / k) <= max_cells."""
    step = max(1, math.ceil(math.sqrt(nx * ny / max(1, max_cells))))
    while -(-nx // step) * -(-ny // step) > max_cells:
        step += 1
    return step
