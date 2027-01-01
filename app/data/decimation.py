"""Which rows of a large series to draw, when "Fast" is on: the algorithms of Settings > Charts.

"stride" keeps one row in every N and is done inside SQLite (SqliteRepo.downsampled_series_frame); the others
need the values, so the series is read whole and thinned here, before matplotlib sees it.
"""
from __future__ import annotations

import numpy as np


def _stride(count: int, budget: int) -> np.ndarray:
    return np.arange(0, count, max(1, -(-count // budget)))


def _numbers(values: np.ndarray | None) -> np.ndarray | None:
    """*values* as floats, None when they are not numbers (text, dates written as text)."""
    if values is None:
        return None
    try:
        return np.asarray(values, dtype=float)
    except (TypeError, ValueError):
        return None


def _min_max(y: np.ndarray, budget: int) -> np.ndarray:
    """The lowest and the highest row of each of budget / 2 intervals of rows: every peak stays."""
    edges = np.linspace(0, len(y), max(1, budget // 2) + 1).astype(int)
    low = np.where(np.isnan(y), np.inf, y)
    high = np.where(np.isnan(y), -np.inf, y)
    kept = [0, len(y) - 1]
    for start, stop in zip(edges[:-1], edges[1:]):
        if stop > start:
            kept.append(start + int(np.argmin(low[start:stop])))
            kept.append(start + int(np.argmax(high[start:stop])))
    return np.unique(kept)


def _lttb(x: np.ndarray, y: np.ndarray, budget: int) -> np.ndarray:
    """Largest Triangle Three Buckets (Steinarsson 2013): the point of each interval that changes the shape most."""
    count = len(y)
    if budget < 3:
        return np.array([0, count - 1])
    y = np.nan_to_num(y)
    x = np.nan_to_num(x)
    edges = np.linspace(1, count - 1, budget - 1).astype(int)
    kept = np.empty(budget, dtype=int)
    kept[0], kept[-1] = 0, count - 1
    last = 0
    for bucket in range(budget - 2):
        start, stop = edges[bucket], edges[bucket + 1]
        following = edges[bucket + 2] if bucket + 2 < len(edges) else count
        mean_x, mean_y = x[stop:following].mean(), y[stop:following].mean()
        area = np.abs((x[last] - mean_x) * (y[start:stop] - y[last])
                      - (x[last] - x[start:stop]) * (mean_y - y[last]))
        last = start + int(np.argmax(area))
        kept[bucket + 1] = last
    return kept


def decimated_rows(x: np.ndarray | None, y: np.ndarray | None, count: int, budget: int, method: str) -> np.ndarray:
    """The rows to draw, in order, out of *count*: about *budget* of them, chosen by *method*.

    A method that needs numbers the series does not have falls back to "stride".
    """
    if count <= budget:
        return np.arange(count)
    if method == "random":  # the same rows at every redraw
        return np.sort(np.random.default_rng(0).choice(count, size=budget, replace=False))
    values = _numbers(y)
    if values is None or method not in ("minmax", "lttb"):
        return _stride(count, budget)
    if method == "minmax":
        return _min_max(values, budget)
    positions = _numbers(x)
    return _lttb(np.arange(count, dtype=float) if positions is None else positions, values, budget)
