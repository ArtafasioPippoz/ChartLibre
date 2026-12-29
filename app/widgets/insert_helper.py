"""Tables, Columns, Functions: three drop-down lists that write a name into the text being typed.

For the SymPy workpad and the assistant: nobody remembers how a table or a column is spelt, nor which
functions a session has. A choice is sent as text (``insert``) and the panel puts it at the cursor. The lists
are filled when they open, from the project as it is then.
"""
from __future__ import annotations

from collections.abc import Callable, Sequence
from typing import Any

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QHBoxLayout, QWidget

from app.utils.i18n import _
from app.widgets.pick_list import PickList

#: A function offered: what the list shows, what is written, what it does (the item's tooltip) and, optionally,
#: its icon (an action id).
Function = tuple[str, str, str] | tuple[str, str, str, str]
#: Lists stay readable: a project with more than this shows the first ones.
MAX_TABLES, MAX_COLUMNS = 40, 80


class InsertHelper(QWidget):
    """A row of three drop-down lists over a text box; *repo()* is the open project.

    *current_table()* is the table selected in the window: with one, Columns lists only its columns.
    """

    #: The text to put at the cursor.
    insert = Signal(str)

    def __init__(self, parent: QWidget | None, *, repo: Callable[[], Any],
                 functions: Callable[[], Sequence[Function]], quote: bool = False,
                 current_table: Callable[[], str | None] | None = None) -> None:
        super().__init__(parent)
        self._repo, self._functions, self._quote = repo, functions, quote
        self._current_table = current_table
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(6)
        self.tables_list = PickList(self, _("Tables"), _("Write a table's name"), self._fill_tables)
        self.columns_list = PickList(self, _("Columns"), _("Write a column's name"), self._fill_columns)
        self.functions_list = PickList(self, _("Functions"), _("What can be used here"), self._fill_functions)
        for pick in (self.tables_list, self.columns_list, self.functions_list):
            pick.picked.connect(self.insert.emit)
            row.addWidget(pick)
        row.addStretch(1)

    def _name(self, name: str) -> str:
        return repr(name) if self._quote else name

    def table_names(self) -> list[str]:
        return [str(name) for name in self._repo().list_user_tables()["Table"]][:MAX_TABLES]

    def column_names(self, table: str) -> list[str]:
        return [str(name) for name in self._repo().get_columns(table)
                if not str(name).startswith("_") and str(name) not in ("Hide", "Selected")][:MAX_COLUMNS]

    def _fill_tables(self, pick: PickList) -> None:
        for table in self.table_names():
            pick.add(table, self._name(table), icon="database_info")

    def _fill_columns(self, pick: PickList) -> None:
        tables = self.table_names()
        selected = self._current_table() if self._current_table is not None else None
        if selected in tables:  # a table is selected in the window: only its columns
            tables = [selected]
        for table in tables:
            # One table: its columns. Several: each table's name over its columns.
            if len(tables) > 1:
                pick.add_header(table)
            for column in self.column_names(table):
                pick.add(column if len(tables) == 1 else f"    {column}", self._name(column), icon="column_info")

    def _fill_functions(self, pick: PickList) -> None:
        for label, text, tooltip, *icon in self._functions():
            if not label:
                pick.add_separator()
                continue
            pick.add(label, text, tooltip, icon[0] if icon else "function_creator")
