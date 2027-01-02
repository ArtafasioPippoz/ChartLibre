"""A Preview written for real and taken away by hand, for an analysis open beside the main window.

The other analyses draw theirs inside a savepoint: rolled back, it would take with it what the user changed
meanwhile in the main window. Here what the drawing added is noted - tables, figures, axes, series - and only that
is removed.
"""
from __future__ import annotations

from typing import Any


class LivePreview:
    """What a Preview adds to the project between its making and finish()."""

    def __init__(self, repo: Any, figure_id: int | None) -> None:
        """*figure_id*: the figure it may be drawn on, when not on one of its own."""
        self._repo = repo
        self._tables = set(repo.list_table_names())
        self._figures = {int(figure) for figure, _name in repo.load_figures_from_db()}
        self._target = figure_id if figure_id in self._figures else None
        self._axes, self._series = self._content()
        descriptor = repo.load_figure_descriptor(self._target) if self._target is not None else None
        self._grid = (int(descriptor.nrows or 1), int(descriptor.ncols or 1)) if descriptor is not None else None
        self._undo = {entry.entry_id for entry in repo.undo_entries()}
        self._added_tables: set[str] = set()
        self._added_series: set[int] = set()
        self._added_axes: set[int] = set()

    def _content(self) -> tuple[set[int], set[int]]:
        """The axes of the target figure, and their series."""
        if self._target is None:
            return set(), set()
        axes = {int(row["id"]) for row in self._repo.get_axes(self._target) or []}
        return axes, {int(row["id"]) for axis in axes for row in self._repo.get_series(axis)}

    def finish(self) -> None:
        """All is written: what is there and was not is the preview's."""
        self._added_tables = set(self._repo.list_table_names()) - self._tables
        axes, series = self._content()
        self._added_axes, self._added_series = axes - self._axes, series - self._series

    def _reads_ours(self, axis_id: int) -> bool:
        return any(f'"{table}"' in str(row["sql_query"] or "")
                   for row in self._repo.get_series(axis_id) for table in self._added_tables)

    def remove(self) -> None:
        """Take it away. What the user deleted meanwhile, or an Undo took back, is not looked for.

        Its rows are known by the tables they read, not by their ids alone: after an Undo an id may be another's.
        """
        repo = self._repo
        figures = {int(figure) for figure, _name in repo.load_figures_from_db()}
        for figure in figures - self._figures:
            if any(self._reads_ours(int(row["id"])) for row in repo.get_axes(figure) or []):
                repo.delete_figure(figure)
        if self._target in figures:
            axes, _series = self._content()
            ours = [axis for axis in self._added_axes & axes if self._reads_ours(axis)]
            for axis in ours:
                repo.delete_axis(axis)
            if ours and self._grid is not None and self._content()[0] <= self._axes:
                repo.set_figure_grid(self._target, nrows=self._grid[0], ncols=self._grid[1])
            for axis in self._axes & axes:
                if self._reads_ours(axis):
                    for row in repo.get_series(axis):
                        if int(row["id"]) in self._added_series:
                            repo.delete_series(int(row["id"]))
        if {entry.entry_id for entry in repo.undo_entries()} - self._undo:
            # Undoing what the user did meanwhile brings back the charts as they were then, this one among them:
            # its tables, hidden, stay for it to read.
            return
        for table in self._added_tables & set(repo.list_table_names()):
            repo.delete_table(table, undo=False)
