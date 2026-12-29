"""Editing a table where it is: the Mac's Tables panel becomes the editor of the table on view.

While it lasts this bar stands in the place of the table's capsule and of the toolbar: Cancel, the table's name with
how much changed, Done; under them every operation, by what it acts on. The operations are the editor window's own
(``table_editor_dialog.TableEditing``), and so is what Cancel means: each change is written as it is made, and the
table is put back as it was.
"""
from __future__ import annotations

from PySide6.QtCore import QModelIndex, QPoint, Qt, Signal
from PySide6.QtWidgets import (
    QAbstractItemView,
    QHBoxLayout,
    QTableView,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from app.data.sqlite_repo import SqliteRepo
from app.dialogs.table_editor_dialog import TableEditing
from app.styles.icons import action_presentation, bar_icon, colored_icon
from app.styles.style import MenuItem, TidyMenu, create_menu
from app.styles.widgets import ElidedLabel
from app.utils.i18n import _
from app.widgets.capsule import Capsule, menu_button, pill_button
from app.widgets.table_preview import row_numbers_item


class TableEditBar(TableEditing, QWidget):
    """The bar; it borrows the panel's *view* from ``start`` to ``ended``."""

    #: The session is over: whether the table changed.
    ended = Signal(bool)
    #: The view has a model of the editor's again (it opened, or the columns changed).
    model_changed = Signal()
    #: Another table was made from this one (Group and aggregate).
    table_created = Signal(str)

    #: The menus: a title and its operations; None, a line.
    MENUS: tuple[tuple[str, tuple[str | None, ...]], ...] = (
        ("Rows", ("table_add_row", "table_insert_row", None, "table_delete_rows")),
        ("Columns", ("table_cast_column", "table_computed_column", "table_rename_column", None,
                     "table_add_column", "table_insert_column", None, "table_delete_column")),
        ("Data", ("table_group_aggregate", None, "table_find_replace", "table_fill_missing", "table_dates", None,
                  "table_sort_ascending", "table_sort_descending")),
    )

    def __init__(self, view: QTableView, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.view = view
        self._editing = False
        self._triggers = view.editTriggers()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)
        top = QHBoxLayout()
        top.setSpacing(8)
        self.cancel_button = pill_button(self, _("Cancel"), _("Undo every change made here and close"), self.cancel)
        self.done_button = pill_button(self, _("Done"), _("Keep every change made here"), self.keep)
        self.done_button.setProperty("done", True)
        names = QVBoxLayout()
        names.setSpacing(0)
        self.name_label, self.count_label = ElidedLabel("", self), ElidedLabel("", self)
        self.name_label.setObjectName("editTitle")
        self.count_label.setObjectName("cardSubtitle")
        for label in (self.name_label, self.count_label):
            label.setAlignment(Qt.AlignmentFlag.AlignCenter)
            names.addWidget(label)
        top.addWidget(self.cancel_button)
        top.addLayout(names, 1)
        top.addWidget(self.done_button)
        layout.addLayout(top)

        pill = Capsule(self, spacing=0)
        self.menu_buttons: dict[str, QToolButton] = {}
        for title, _ids in self.MENUS:
            button = menu_button(pill, _(title))
            button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            menu = TidyMenu(button)
            menu.aboutToShow.connect(lambda menu=menu, title=title: menu.refill(self._items(title), icons=False))
            button.setMenu(menu)
            self.menu_buttons[title] = button
            pill.add(button)
        pill.row.addStretch(1)
        _icon, _text, tooltip = action_presentation("table_restore")
        self.restore_button = pill.add_button(colored_icon(bar_icon("table_restore"), "#dc2626", 18), tooltip,
                                              self._restore)
        layout.addWidget(pill)
        view.horizontalHeader().sectionClicked.connect(self._on_heading)
        self.hide()

    # -- The session

    @property
    def table(self) -> str | None:
        """The table being edited, None while there is none."""
        return self._table if self._editing else None

    @property
    def changed(self) -> bool:
        """Whether the session changed the table."""
        return self._editing and self._undo_entry is not None

    def start(self, repo: SqliteRepo, table: str) -> None:
        """Make *table*, on view already, writable."""
        if self._editing:
            return
        self._editing = True
        chosen = self.view.currentIndex()
        row, column = max(chosen.row(), 0), max(chosen.column(), 0)
        self.name_label.set_whole_text(table)
        self._begin(repo, table)
        self.view.setEditTriggers(
            QAbstractItemView.EditTrigger.DoubleClicked | QAbstractItemView.EditTrigger.EditKeyPressed
            | QAbstractItemView.EditTrigger.AnyKeyPressed | QAbstractItemView.EditTrigger.SelectedClicked)
        self._show_counts()
        self.show()
        self.model_changed.emit()
        if self._model.rowCount() and self._model.columnCount():  # an operation on a column has one from the start
            self.view.setCurrentIndex(self._model.index(row, column))

    def keep(self) -> None:
        """Done: the changes are written already."""
        self._write_open_cell()
        self._end(self._undo_entry is not None)

    def cancel(self) -> None:
        """The table as it was, once confirmed; the session goes on if it is not. A cell being typed is let go."""
        if self.view.state() == QAbstractItemView.State.EditingState:
            self._model.closed = True  # the cell's field, losing the focus, would give its text to the model
            self.view.reset()
            self._model.closed = False
        changed = self._undo_entry is not None
        if self._discard():
            self._end(changed)

    def _write_open_cell(self) -> None:
        """A cell still being typed is written, as leaving it does."""
        if self.view.state() == QAbstractItemView.State.EditingState:
            self.view.setFocus()  # the cell's field loses it, and gives its text to the model

    def _end(self, changed: bool) -> None:
        if not self._editing:
            return
        self._editing = False
        self._undo_entry = None
        self.view.setEditTriggers(self._triggers)
        self.hide()
        self.ended.emit(changed)

    def _show_counts(self) -> None:
        self.count_label.set_whole_text(
            _("Changes: {count}").format(count=self._steps) if self._undo_entry is not None else _("Edit table"))
        self.count_label.setToolTip(self._counts_text())
        self.restore_button.setEnabled(self.changed)

    def reload(self) -> None:
        """The new model, on the row and the column where the last one was."""
        index, across, down = self.view.currentIndex(), self.view.horizontalScrollBar(), self.view.verticalScrollBar()
        row, column, at = index.row(), index.column(), (across.value(), down.value())
        super().reload()
        self.model_changed.emit()
        if row >= 0 and self._model.rowCount() and self._model.columnCount():
            self.view.setCurrentIndex(self._model.index(min(row, self._model.rowCount() - 1),
                                                        min(column, self._model.columnCount() - 1)))
        across.setValue(at[0])
        down.setValue(at[1])

    def _size_columns(self) -> None:
        """The panel does it, told by model_changed."""

    def _group_aggregate(self) -> None:
        before = set(self._repo.list_table_names())
        super()._group_aggregate()
        for name in sorted(set(self._repo.list_table_names()) - before):
            self.table_created.emit(name)

    # -- The menus

    def _items(self, title: str) -> list[MenuItem | None]:
        calls = self._actions()
        items: list[MenuItem | None] = []
        for action_id in next(ids for name, ids in self.MENUS if name == title):
            if action_id is None:
                items.append(None)
                continue
            icon, text, tooltip = action_presentation(action_id)
            items.append(MenuItem(text=text, tooltip=tooltip, icon=icon, destructive="delete" in action_id,
                                  callback=lambda _checked=False, call=calls[action_id]: call()))
        if title == "Rows":  # what marks them without changing their data: before Delete, which stays the last
            items[-2:-2] = [None, *self._managed_items(), None, row_numbers_item(self.view)]
        return items

    def context_menu(self) -> TidyMenu:
        """Every operation, for a right click on the cells."""
        return create_menu(self, [MenuItem(text=_(title), submenu=self._items(title)) for title, _ids in self.MENUS],
                           icons=False)

    def _on_heading(self, section: int) -> None:
        """A press on a column's heading, while editing: what can be done with it."""
        if not self._editing:
            return
        if self._model.rowCount():
            self.view.setCurrentIndex(self._model.index(0, section))
            self.view.selectColumn(section)
        header = self.view.horizontalHeader()
        menu = self.menu_buttons["Columns"].menu()
        menu.popup(header.mapToGlobal(QPoint(header.sectionViewportPosition(section), header.height())))

    def edit_cell(self, row: int, column: int) -> None:
        """Open the cell at *row*, *column* to be typed in."""
        index: QModelIndex = self._model.index(row, column)
        if index.isValid():
            self.view.setCurrentIndex(index)
            self.view.edit(index)
