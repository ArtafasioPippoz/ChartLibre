"""The Table Operations window: join, stack, split... a table's columns, as a saved query or a new table.

Three pages on the left, in the order of the work: Operation (an icon each,
as JMP's Tables menu), Data (the table, its columns cast into roles, the
options) and Query (the SQL they make, to read or to change by hand). The
result is always on the right, and under it what OK makes of it: a new table or a
saved query, its name and its description. User query has no Data page: its
statement is typed.

A saved query is stored as text in ``__queries__`` and executed every time it is
read. It is deliberately *not* a SQLite VIEW: a view would freeze the statement
into the schema, would need a migration to change, and would make a query
indistinguishable from a table in ``sqlite_master`` - which is exactly the
distinction the table list has to show.

Preview writes the statement from the Data page when that is what changed
last, and runs the one on the Query page as it is when that was. Validation is
a ``LIMIT 0`` probe, so it is instant even against a table with millions of
rows; only Preview reads data. Saved queries are listed, renamed and deleted in
the table list.
"""
from __future__ import annotations

from typing import Any, cast

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QBoxLayout,
    QButtonGroup,
    QCheckBox,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QSizePolicy,
    QStackedWidget,
    QTableView,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from app.data.sqlite_repo import SqliteRepo
from app.dialogs.query_operations import FORMS, OperationForm, choice_button
from app.dialogs.two_panels_dialog_base import Column, ColumnsDialog
from app.utils.logger import applogger
from app.styles.style import (
    TitledCard,
    create_action_button,
    field_label,
    load_icon,
    mark_editor_panel,
)
from app.utils.config import get_constant
from app.utils.dialog_state import (
    restore_window_geometry,
    save_dialog_state,
    save_window_geometry,
    stored_dialog_state,
)
from app.utils.i18n import _
from app.utils.messages import ask, show_message
from app.widgets.table_preview import DataFrameTableModel, add_copy, style_data_table

# Rows fetched by Preview.  Enough to see whether the query is right, few enough
# that pressing it on a full-table select is not a mistake.
PREVIEW_ROW_LIMIT: int = get_constant("query_builder_preview_row_limit", 500)

# user.json key for the remembered operation and geometry of this window.
STATE_KEY: str = "table_operations"

#: The pages, in their order.
OPERATION_PAGE, DATA_PAGE, QUERY_PAGE = range(3)
#: The operation whose statement is typed by hand.
USER_QUERY = "user"
#: The operations' icons in a row of the Operation page.
ICONS_PER_ROW = 3


class QueryBuilderDialog(ColumnsDialog):
    """Rearrange tables into a saved query or a new table, and see the result."""

    def __init__(
        self,
        repo: SqliteRepo,
        *,
        query_name: str | None = None,
        initial_sql: str | None = None,
        table: str | None = None,
        parent: QWidget | None = None,
    ) -> None:
        """Open on *table*, or on an existing saved query, or on a statement made elsewhere."""
        super().__init__(
            parent,
            title=_("Table Operations"),
            icon=load_icon("query_builder"),
            size="large",
            columns=(Column(minimum=360, stretch=0), Column(minimum=300, stretch=1)),
            resizable=True,
        )
        self._repo = repo
        #: The saved query being changed, if any.
        self._current_name: str | None = None
        #: The name is the user's: it no longer follows the operation and the table.
        self._named = False
        self.created_table_name: str | None = None
        #: The Data page changed after the statement was written: the next Preview writes it again.
        self._stale = True
        self._writing = False

        self._build_settings()
        self._build_result()
        self.add_action("preview", self.preview, left=True)
        self._ok = self.add_action("apply", self.accept, default=True)
        self.add_action("close", self.reject)

        restore_window_geometry(self, STATE_KEY)
        state = stored_dialog_state(STATE_KEY)
        # A saved query unless asked otherwise, each time: its rows follow the tables and take no space.
        self._as_table.setChecked(False)
        self._on_as_table()
        remembered = str(state.get("operation", ""))
        self.set_operation(remembered if remembered in self._forms else FORMS[0].KEY)
        if table:
            self._form.set_table(table)

        if query_name:
            self.load_query(query_name)
        elif initial_sql:
            # A statement made elsewhere (the preview's selection): shown and run, not yet saved.
            self.set_operation(USER_QUERY)
            self._editor.setPlainText(initial_sql)
            self.tabs.setCurrentIndex(QUERY_PAGE)
            self.run()

    # ------------------------------------------------------------------
    # The window
    # ------------------------------------------------------------------
    def _build_settings(self) -> None:
        """The left column: the pages Operation, Data and Query, in the frame of every analysis' settings."""
        card = self.add_column_card(0, _("Settings"), "operationSettingsCard", stretch=1)
        cast(QBoxLayout, card.layout()).setContentsMargins(6, 6, 6, 6)
        self._settings_title = cast(TitledCard, card.parentWidget()).title_label
        self.tabs = QTabWidget(card)
        self.tabs.setObjectName("operationTabs")
        self.tabs.setDocumentMode(True)
        self.tabs.setElideMode(Qt.TextElideMode.ElideNone)
        self.tabs.tabBar().setExpanding(True)
        self.tabs.addTab(self._scrolled(self._operation_page()), _("Operation"))
        self.tabs.addTab(self._data_page(), _("Data"))
        self.tabs.addTab(self._query_page(), _("Query"))
        self.tabs.currentChanged.connect(self._on_page)
        cast(QBoxLayout, card.layout()).addWidget(self.tabs, 1)
        if self.splitter is not None:
            self.splitter.setChildrenCollapsible(False)
            self.splitter.setSizes([390, 600])

    def _scrolled(self, page: QWidget) -> QWidget:
        """*page* as an analysis' own pages: scrolled where the window is too short for it."""
        # Here, not above: the analyses' base reads the table list, which opens this window.
        from app.plugin_api.data_operations.dialog_base import DataOperationDialogBase

        return DataOperationDialogBase._scrolled(page, self)

    def _operation_page(self) -> QWidget:
        """An icon for each operation, and what the chosen one does."""
        page = QWidget(self)
        layout = QVBoxLayout(page)
        layout.setSpacing(12)
        grid = QGridLayout()
        grid.setSpacing(4)
        self.operations = QButtonGroup(self)
        for place, form in enumerate(FORMS):
            button = choice_button(page, form.KEY, _(form.NAME), _(form.DESCRIPTION), size=28)
            self.operations.addButton(button, place)
            grid.addWidget(button, place // ICONS_PER_ROW, place % ICONS_PER_ROW)
        # A click, not a change: pressing the one already chosen goes on to its data too.
        self.operations.idClicked.connect(self._on_operation_clicked)
        layout.addLayout(grid)
        self._description = QLabel("", page)
        self._description.setWordWrap(True)
        self._description.setProperty("muted", True)
        layout.addWidget(self._description)
        layout.addStretch(1)
        return page

    def _data_page(self) -> QWidget:
        """The chosen operation's form, under its name."""
        page = QWidget(self)
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        self._stack = QStackedWidget(page)
        #: The forms by operation, each made the first time it is chosen.
        self._forms: dict[str, OperationForm | None] = {form.KEY: None for form in FORMS}
        layout.addWidget(self._stack, 1)
        return page

    def _query_page(self) -> QWidget:
        """The statement, to read or to change."""
        page = QWidget(self)
        layout = QVBoxLayout(page)
        self._editor = QPlainTextEdit(page)
        self._editor.setPlaceholderText(_("SELECT x, y FROM my_table WHERE ..."))
        self._editor.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self._editor.textChanged.connect(self._on_text_changed)
        mark_editor_panel(self._editor)
        layout.addWidget(self._editor, 1)
        row = QHBoxLayout()
        row.addStretch(1)
        clear = create_action_button(parent=page, action_id="clear", action=self._editor.clear, layout=row)
        clear.setToolTip(_("Empty the editor"))
        layout.addLayout(row)
        return page

    def _build_result(self) -> None:
        """The right column: the first rows of the result, and what there is to say about them."""
        card = self.add_column_card(1, _("Result preview"), "operationResultsCard", stretch=1)
        self._result_view = QTableView(card)
        style_data_table(self._result_view)  # the look of the Data page's table
        add_copy(self._result_view)  # Cmd+C and a right-click Copy
        layout = cast(QBoxLayout, card.layout())
        layout.addWidget(self._result_view, 1)
        self._status = QLabel("", card)
        self._status.setWordWrap(True)
        self._status.setProperty("muted", True)
        layout.addWidget(self._status)

        card = self.add_column_card(1, _("Save as"), "operationOutputCard")
        grid = QGridLayout()
        self._name = QLineEdit(card)
        self._name.setToolTip(_("The new table's name, or the saved query's."))
        self._name.textEdited.connect(self._on_named)
        self._notes = QLineEdit(card)
        self._notes.setPlaceholderText(_("optional"))
        self._notes.setToolTip(_("Shown as its notes in the table list."))
        self._as_table = QCheckBox(_("Save as table"), card)
        self._as_table.setToolTip(_("On: a new table, its rows fixed. Off: a saved query, its rows computed each time it "
                                    "is read, so it follows its tables."))
        self._as_table.toggled.connect(self._on_as_table)
        grid.addWidget(QLabel(field_label(_("Name")), card), 0, 0)
        grid.addWidget(self._name, 0, 1)
        grid.addWidget(self._as_table, 0, 2)
        grid.addWidget(QLabel(field_label(_("Description")), card), 1, 0)
        grid.addWidget(self._notes, 1, 1, 1, 2)
        grid.setColumnStretch(1, 1)
        cast(QBoxLayout, card.layout()).addLayout(grid)

    def _on_named(self, text: str) -> None:
        self._named = bool(text.strip())  # emptied: it follows the operation again

    def _on_as_table(self, *_args: object) -> None:
        self._ok.setToolTip(_("Create the table") if self._as_table.isChecked() else _("Save the query"))

    def _suggest_name(self) -> None:
        """A free name from the table and the operation, until one is typed."""
        if self._named:
            return
        table = self._shown_table
        base = f"{table}_{self.operation}" if table else "query"
        name, index = base, 2
        while self._repo.source_kind(name):
            name, index = f"{base}_{index}", index + 1
        self._name.setText(name)

    # ------------------------------------------------------------------
    # The operation
    # ------------------------------------------------------------------
    @property
    def _form(self) -> OperationForm:
        """The chosen operation's form."""
        return self.form(self.operation)

    @property
    def operation(self) -> str:
        """The chosen operation's id."""
        return FORMS[self.operations.checkedId()].KEY

    def form(self, key: str) -> OperationForm:
        """The form of the operation *key*."""
        form = self._forms[key]
        if form is None:
            form = next(each for each in FORMS if each.KEY == key)(self._repo, self._stack)
            form.changed.connect(self._on_form_changed)
            self._forms[key] = form
            self._stack.addWidget(self._scrolled(form))
        return form

    def set_operation(self, key: str) -> None:
        """Choose the operation *key*, on the table the one before was reading.

        User query starts from the statement of the one before, to change by hand.
        """
        place = next(i for i, form in enumerate(FORMS) if form.KEY == key)
        before = self._stack.currentIndex() >= 0 and self.operations.checkedId() >= 0
        table = self._shown_table if before else ""
        if key == USER_QUERY and before and self._stale and self._shown.KEY != USER_QUERY:
            self._write()
        self.operations.button(place).setChecked(True)
        form = self.form(key)
        if table:
            form.set_table(table)
        self._stack.setCurrentIndex(self._stack.indexOf(self._page_of(form)))
        self._shown = form
        self._description.setText(_(FORMS[place].DESCRIPTION))
        self._settings_title.setText(f"{_('Settings')} - {_(FORMS[place].NAME)}")  # in view on every page
        self.tabs.setTabEnabled(DATA_PAGE, key != USER_QUERY)
        self._on_form_changed()

    @property
    def _shown_table(self) -> str:
        """The table the form on view reads."""
        return self._shown.current_table()

    def _page_of(self, form: QWidget) -> QWidget:
        """The stack's page that holds *form*: its scroll area."""
        return next(page for i in range(self._stack.count()) if (page := self._stack.widget(i)).isAncestorOf(form))

    def _on_operation_clicked(self, place: int) -> None:
        self.set_operation(FORMS[place].KEY)
        # A moment to see the icon take the choice, then on to its data.
        page = QUERY_PAGE if self.operation == USER_QUERY else DATA_PAGE
        QTimer.singleShot(150, self, lambda: self.tabs.setCurrentIndex(page))

    def _on_form_changed(self) -> None:
        self._stale = self.operation != USER_QUERY  # its statement is the one typed
        self._status.setText(_("Press Preview to see the result."))
        self._suggest_name()

    def _on_page(self, page: int) -> None:
        """The Query page opens on what the Data page says now."""
        if page == QUERY_PAGE and self._stale:
            self._write()

    def _write(self) -> bool:
        """The operation's statement into the editor; False, and why, when a choice is missing."""
        try:
            sql = self._shown.sql()
        except Exception as exc:
            # A choice still to make (ValueError), or a column the statement could not be made from.
            applogger.info("%s: no statement yet: %s", self.operation, exc)
            self._status.setText(f"Error - {exc}")
            return False
        self._writing = True
        try:
            # Typed over, not replaced: Undo brings a statement changed by hand back.
            cursor = self._editor.textCursor()
            cursor.select(cursor.SelectionType.Document)
            cursor.insertText(sql)
        finally:
            self._writing = False
        self._stale = False
        return True

    def preview(self) -> bool:
        """What the pages say now, run: the first rows of the result."""
        return (not self._stale or self._write()) and self.run()

    # ------------------------------------------------------------------
    # State
    # ------------------------------------------------------------------
    @property
    def sql(self) -> str:
        """Return the SQL currently in the editor."""
        return self._editor.toPlainText().strip()

    def load_query(self, name: str) -> None:
        """Open a saved query on the Query page, and show its rows."""
        saved = self._repo.get_query(name)
        if saved is None:
            applogger.warning("Saved query '%s' not found.", name)
            return
        self._current_name = saved.name
        self._named = True
        self._name.setText(saved.name)
        self._notes.setText(str(saved.settings.get("description") or ""))
        self._as_table.setChecked(False)
        self.set_operation(USER_QUERY)
        self.setWindowTitle(f"{_('Table Operations')} - {saved.name}")
        self._editor.setPlainText(saved.sql)
        self.tabs.setCurrentIndex(QUERY_PAGE)
        self.run()

    def _on_text_changed(self) -> None:
        self._status.setText("")
        if not self._writing:
            self._stale = False  # changed by hand: run as it is

    # ------------------------------------------------------------------
    # Actions
    # ------------------------------------------------------------------
    def validate(self) -> bool:
        """Check the statement without reading rows; report either way.

        One statement that only reads: a saved query's rules (validate_query,
        with SQLite itself refusing what writes), and typed by hand it starts
        with SELECT - but for a query saved earlier that starts with WITH.
        """
        if self.operation == USER_QUERY and not self._starts_with_select():
            self._status.setText("Error - " + _("A user query must start with SELECT."))
            return False
        ok, message = self._repo.validate_query(self.sql)
        self._status.setText(("OK - " if ok else "Error - ") + message)
        return ok

    def _starts_with_select(self) -> bool:
        first = self.sql.split(None, 1)[0].lower() if self.sql else ""
        if first == "with" and self._current_name:
            saved = self._repo.get_query(self._current_name)
            return saved is not None and saved.sql.strip().lower().startswith("with")
        return first == "select"

    def run(self) -> bool:
        """Execute the statement and show the first rows."""
        if not self.validate():
            return False

        try:
            frame = self._repo.query_df(
                f"SELECT * FROM ({self.sql.rstrip(';')}) AS _preview "
                f"LIMIT {PREVIEW_ROW_LIMIT}"
            )
        except Exception as exc:
            applogger.exception("Query preview failed")
            self._status.setText(f"Error - {exc}")
            return False

        self._result_view.setModel(DataFrameTableModel(frame, parent=self._result_view))
        self._status.setText(
            f"{len(frame)} row(s) shown"
            + (f" (limited to {PREVIEW_ROW_LIMIT})" if len(frame) >= PREVIEW_ROW_LIMIT else "")
        )
        return True

    def save(self) -> bool:
        """Create the table, or save the query, under the name given; False, and why, when it cannot be."""
        if self._stale and not self._write():
            return False
        if not self.validate():
            show_message(self, "query.invalid", error=self._status.text())
            return False
        name, notes = self._name.text().strip(), self._notes.text().strip()
        if not name:
            show_message(self, "query.needs_a_name")
            return False
        try:
            return self._create_table(name, notes) if self._as_table.isChecked() else self._save_query(name, notes)
        except Exception as exc:
            applogger.exception("Failed to save '%s'", name)
            show_message(self, "query.save_failed", error=exc)
            return False

    def _create_table(self, name: str, notes: str) -> bool:
        self.created_table_name = self._repo.create_table_from_query(name, self.sql, notes=notes)
        applogger.info("Created table '%s' from a query.", self.created_table_name)
        return True

    def _save_query(self, name: str, notes: str) -> bool:
        """The query under *name*: asked first when that is another query's."""
        if self._repo.source_kind(name) in ("table", "function"):
            show_message(self, "query.name_is_a_table", name=name)
            return False
        before = self._repo.get_query(name)
        if before is not None and name != self._current_name and not ask(self, "query.confirm_overwrite", name=name):
            return False
        settings = {**(before.settings if before is not None else {}), "description": notes}
        self._repo.save_query(name, self.sql, settings)
        self._current_name = name
        applogger.info("Saved query '%s'.", name)
        return True

    def accept(self) -> None:
        """Create the table or save the query, and close only if that was done: a
        statement that does not run, or a name taken, leaves the window open to fix it."""
        self._remember_state()
        if self.save():
            super().accept()

    def reject(self) -> None:
        self._remember_state()
        super().reject()

    def closeEvent(self, event) -> None:
        self._remember_state()
        super().closeEvent(event)

    def _remember_state(self) -> None:
        """Persist the operation and the window geometry."""
        save_dialog_state(self, STATE_KEY, {"operation": self.operation})
        save_window_geometry(self, STATE_KEY)

    def settings(self) -> dict[str, Any]:
        """Return the dialog state, for callers that want to reopen it."""
        return {"name": self._current_name, "sql": self.sql}
