"""Changes to a figure's axis layout, computed with no Qt and no database.

Sharing a scale is stored on each axis (``sharex``, ``sharey``) in the two forms render_figure reads: ``True``
shares with the first axis of the grid, an axis id shares with that axis. ``True`` alone cannot follow an axis
that moves - whatever is first takes its place - so every move, delete or check goes through here: the groups
are read, changed, and written back in the form the new order needs.

Everywhere, *axes* is ``(axis_id, options)`` for every axis of the figure, in grid order.
"""
from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

#: The options that say which axes are drawn on one scale. ``sharez`` is not one: the renderer reads it apart.
SHARE_KEYS: tuple[str, ...] = ("sharex", "sharey")

Axes = Sequence[tuple[int, Mapping[str, Any]]]


def _axis_id(value: object) -> int | None:
    """*value* as the id of an axis; a boolean (which Python counts as an integer) is not one."""
    return value if isinstance(value, int) and not isinstance(value, bool) else None


def _grid_order(axes: Axes) -> list[int]:
    """The ids that have a grid cell of their own: a twin is drawn over its target and shares nothing itself."""
    options = {int(axis_id): values for axis_id, values in axes}
    targets = {axis_id: values.get("twin_of") for axis_id, values in options.items()}
    twins = {axis_id for axis_id, target in targets.items()
             if _axis_id(target) in options and target != axis_id and targets[target] is None}  # pyright: ignore[reportArgumentType]
    return [axis_id for axis_id in options if axis_id not in twins]


def sharing_groups(axes: Axes, key: str) -> list[set[int]]:
    """The groups of two or more axes drawn on one *key* scale, in grid order of their first axis."""
    options = {int(axis_id): values for axis_id, values in axes}
    order = _grid_order(axes)
    groups: list[set[int]] = []
    for axis_id in order:
        value = options[axis_id].get(key)
        source = order[0] if value is True else _axis_id(value)
        if source not in order or source == axis_id:
            continue
        joined = {axis_id, source}
        for group in [group for group in groups if group & joined]:
            joined |= group
            groups.remove(group)
        groups.append(joined)
    return sorted(groups, key=lambda group: min(order.index(axis_id) for axis_id in group))


def _values_for(order: Sequence[int], groups: Sequence[set[int]]) -> dict[int, bool | int]:
    """What each member of *groups* stores when the axes are in *order*."""
    values: dict[int, bool | int] = {}
    for group in groups:
        members = [axis_id for axis_id in order if axis_id in group]
        if len(members) < 2:
            continue
        shared = True if order[0] in group else members[0]
        values.update({axis_id: shared for axis_id in members})
    return values


def _differences(axes: Axes, key: str, wanted: Mapping[int, bool | int | None]) -> dict[int, bool | int | None]:
    options = {int(axis_id): values for axis_id, values in axes}
    return {axis_id: value for axis_id, value in wanted.items()
            if axis_id in options and (type(options[axis_id].get(key)), options[axis_id].get(key)) != (type(value), value)}


def keep_sharing(before: Axes, after: Axes) -> dict[int, dict[str, bool | int | None]]:
    """The share options to write so the axes of *after* share what they shared *before*.

    *after* is the same figure with its axes moved, or some of them gone. Returns {axis id: {key: value}}
    for the axes whose options must change, None removing the key.
    """
    changes: dict[int, dict[str, bool | int | None]] = {}
    for key in SHARE_KEYS:
        groups = sharing_groups(before, key)
        stored = {int(axis_id) for axis_id, values in before if values.get(key)}
        # An axis that said "share" with nobody to share with must not find somebody by moving.
        wanted: dict[int, bool | int | None] = dict.fromkeys(stored.union(*groups))
        wanted.update(_values_for(_grid_order(after), groups))
        for axis_id, value in _differences(after, key, wanted).items():
            changes.setdefault(axis_id, {})[key] = value
    return changes


def set_sharing(axes: Axes, key: str, axis_id: int, on: bool) -> dict[int, bool | int | None]:
    """The *key* values to write when *axis_id* is made to share (*on*) or to stop sharing.

    It joins the figure's first group, or starts one with the first axis. Returns {axis id: value} for the
    axes whose value changes, None removing the key.
    """
    order = _grid_order(axes)
    groups = sharing_groups(axes, key)
    touched = {axis_id}.union(*groups)
    if on:
        if not groups:
            if not order or order[0] == axis_id:
                return _differences(axes, key, {axis_id: True})
            groups = [{order[0]}]
        if not any(axis_id in group for group in groups):
            groups[0].add(axis_id)
        touched = touched.union(*groups)
    else:
        groups = [group - {axis_id} for group in groups]
    wanted: dict[int, bool | int | None] = dict.fromkeys(touched)
    wanted.update(_values_for(order, groups))
    return _differences(axes, key, wanted)
