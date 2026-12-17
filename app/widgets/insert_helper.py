"""Tables, Columns, Functions: three drop-down lists that write a name into the text being typed.

For the SymPy workpad and the assistant: nobody remembers how a table or a column is spelt, nor which
functions a session has. A choice is sent as text (``insert``) and the panel puts it at the cursor. The lists
are filled when they open, from the project as it is then.
"""
from __future__ import annotations

from collections.abc import Callable, Sequence
from typing import Any

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QStandardItemModel
from PySide6.QtWidgets import QComboBox, QHBoxLayout, QWidget

from app.styles.style import CONTEXT_MENU_ICONS, load_icon
from app.utils.i18n import _
from app.utils.logger import applogger

#: A function offered: what the list shows, what is written, what it does (the item's tooltip) and, optionally,
#: its icon (an action id).
Function = tuple[str, str, str] | tuple[str, str, str, str]
#: Lists stay readable: a project with more than this shows the first ones.
MAX_TABLES, MAX_COLUMNS = 40, 80


class PickList(QComboBox):
    """A standard drop-down list that is a menu: its title shows while closed, a choice runs and the title
    comes back. *fill(list)* adds the items each time the list opens; an item's data is the text to write
    (sent as ``picked``) or a callable, run."""

    #: The text of the item chosen.
    picked = Signal(str)

    def __init__(self, parent: QWidget | None, title: str, tooltip: str,
                 fill: Callable[[PickList], None] | None = None) -> None:
        super().__init__(parent)
        self._fill, self._title = fill, title
        self.setToolTip(tooltip)
        self.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.setMinimumContentsLength(max(6, len(title)))
        self.setMaxVisibleItems(20)
        self.activated.connect(self._chosen)
        self._reset()

    def _reset(self) -> None:
        """Empty but for the title: item 0, shown while closed in the text's own colour (a placeholder is
        grey, as if disabled), hidden in the open list."""
        self.clear()
        self.addItem(self._title)
        self.view().setRowHidden(0, True)
        self.setCurrentIndex(0)

    # -- Items -----------------------------------------------------------------

    def add(self, label: str, data: Any, tooltip: str = "", icon: str = "") -> None:
        if icon and CONTEXT_MENU_ICONS:
            self.addItem(load_icon(icon), label, data)
        else:
            self.addItem(label, data)
        if tooltip:
            self.setItemData(self.count() - 1, tooltip, Qt.ItemDataRole.ToolTipRole)
        self.setCurrentIndex(0)

    def add_header(self, label: str) -> None:
        """A title in the list, not chosen: the table its columns follow, say."""
        self.addItem(label)
        item = self._item(self.count() - 1)
        if item is not None:
            item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsSelectable & ~Qt.ItemFlag.ItemIsEnabled)
            font = item.font()
            font.setBold(True)
            item.setFont(font)
        self.setCurrentIndex(0)

    def add_separator(self) -> None:
        if self.count() > 1:
            self.insertSeparator(self.count())
        self.setCurrentIndex(0)

    def set_item_enabled(self, index: int, enabled: bool) -> None:
        item = self._item(index)
        if item is not None:
            flags = Qt.ItemFlag.ItemIsSelectable | Qt.ItemFlag.ItemIsEnabled
            item.setFlags(item.flags() | flags if enabled else item.flags() & ~flags)

    def labels(self) -> list[str]:
        """The items that can be chosen, as shown (the list filled first, as on opening)."""
        self.refill()
        return [self.itemText(i) for i in range(self.count()) if self._choosable(i)]

    def choose(self, label: str) -> None:
        """Choose the item shown as *label*, as a click does."""
        index = next(i for i in range(self.count()) if self.itemText(i) == label and self._choosable(i))
        self._chosen(index)

    def _item(self, index: int):
        model = self.model()
        return model.item(index) if isinstance(model, QStandardItemModel) else None

    def _choosable(self, index: int) -> bool:
        item = self._item(index)
        return index > 0 and self.itemData(index) is not None and (item is None or item.isEnabled())

    # -- Opening and choosing ---------------------------------------------------

    def refill(self) -> None:
        if self._fill is None:
            return
        self._reset()
        try:
            self._fill(self)
        except Exception:  # a project that cannot be read: an empty list, said in it
            applogger.exception("Could not fill the insert list.")
        if self.count() == 1:
            self.add_header(_("Nothing yet"))
        self.setCurrentIndex(0)

    def showPopup(self) -> None:
        self.refill()
        # The list as wide as its longest item, though the closed box is as wide as its title.
        view = self.view()
        view.setMinimumWidth(max(self.width(), view.sizeHintForColumn(0) + 32))
        super().showPopup()

    def _chosen(self, index: int) -> None:
        data = self.itemData(index) if index > 0 else None
        self.setCurrentIndex(0)
        if callable(data):
            data()
        elif data is not None:
            self.picked.emit(str(data))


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
