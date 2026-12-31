"""The Table Operations window: Operation, Data and Query pages; what changed last is what Preview runs."""
from __future__ import annotations

import pandas as pd
import pytest

from app.data.sqlite_repo import SqliteRepo
from app.dialogs.query_builder_dialog import DATA_PAGE, OPERATION_PAGE, QUERY_PAGE, STATE_KEY, QueryBuilderDialog
from app.dialogs.query_operations import FORMS
from app.utils.dialog_state import clear_state


@pytest.fixture
def window(qapp, repo: SqliteRepo):
    clear_state(STATE_KEY)
    repo.import_dataframe(pd.DataFrame({"g": ["a", "b", "a"], "v": [3.0, 1.0, 2.0]}), table_name="t",
                          normalize_columns=False)
    repo.import_dataframe(pd.DataFrame({"g": ["a", "c"], "code": ["x", "y"]}), table_name="names",
                          normalize_columns=False)
    dialog = QueryBuilderDialog(repo, table="t")
    yield dialog
    dialog.close()
    clear_state(STATE_KEY)


def test_an_icon_for_each_operation_and_a_click_goes_on_to_its_data(window, qapp) -> None:
    from PySide6.QtTest import QTest

    assert window.tabs.currentIndex() == OPERATION_PAGE
    buttons = window.operations.buttons()
    assert len(buttons) == len(FORMS)
    pictures = [button.icon().pixmap(40, 40).toImage() for button in buttons]
    assert all(a != b for i, a in enumerate(pictures) for b in pictures[i + 1:])
    buttons[3].click()
    assert window.operation == "stack" and window._shown is window.form("stack")
    QTest.qWait(250)
    assert window.tabs.currentIndex() == DATA_PAGE


def test_select_reads_the_roles_the_test_and_the_order(window) -> None:
    form = window.form("select")
    assert form.table.currentText() == "t"
    form.roles.set_casting({"columns": ["v", "g"]})
    form.where_column.setCurrentText("g")
    form.value.setText("a")
    form.order_column.setCurrentText("v")
    assert window.preview()
    assert window.sql == 'SELECT "v", "g"\nFROM "t"\nWHERE "g" = \'a\'\nORDER BY "v" ASC'
    assert window._result_view.model().rowCount() == 2


def test_the_page_changed_last_is_the_one_run(window) -> None:
    window._editor.setPlainText('SELECT g FROM "t" LIMIT 1')
    assert window.preview() and window.sql == 'SELECT g FROM "t" LIMIT 1'  # by hand: as it is
    window.form("select").order_column.setCurrentText("v")
    window.tabs.setCurrentIndex(QUERY_PAGE)  # the Data page's, written as the page opens
    assert window.sql.endswith('ORDER BY "v" ASC')
    window._editor.undo()
    assert window.sql == 'SELECT g FROM "t" LIMIT 1'  # and Undo brings the other back


def test_join_starts_on_the_shared_column_and_keeps_the_rows_its_icon_says(window) -> None:
    window.set_operation("join")
    form = window.form("join")
    form.set_table("t")
    form.right.setCurrentText("names")
    assert form.pairs() == [("g", "g")]
    rows = {}
    for button in form.kinds.buttons():
        button.click()
        assert window.preview(), window._status.text()
        rows[button.text()] = window._result_view.model().rowCount()
    assert rows == {"Inner": 2, "Left": 3, "Right": 3, "Full": 4}
    form.left_columns.setCurrentRow(1)
    form.right_columns.setCurrentRow(1)
    form.match_button.click()
    assert form.pairs() == [("g", "g"), ("v", "code")]


def test_a_missing_role_is_said_and_nothing_is_saved(window, repo: SqliteRepo) -> None:
    window.set_operation("split")
    assert not window.preview() and "Split by" in window._status.text()
    assert not window.save() and list(repo.list_queries()) == []


def test_another_operation_keeps_the_table(window) -> None:
    window.set_operation("join")
    window.form("join").set_table("names")
    window.set_operation("group")
    assert window.form("group").table.currentText() == "names"


def test_a_saved_query_opens_on_its_statement_and_ok_leaves_it_as_it_was(window, repo: SqliteRepo) -> None:
    repo.save_query("mine", 'SELECT g FROM "t"')
    again = QueryBuilderDialog(repo, query_name="mine")
    try:
        assert again.tabs.currentIndex() == QUERY_PAGE and "mine" in again.windowTitle()
        assert again._result_view.model().rowCount() == 3
        again.accept()
        assert again.result() == 1 and repo.get_query("mine").sql == 'SELECT g FROM "t"'
    finally:
        again.close()


def test_ok_makes_the_table_named_and_described_and_cancel_makes_nothing(window, repo: SqliteRepo) -> None:
    window.set_operation("group")
    assert window._name.text() == "t_group" and window._as_table.isChecked()
    window._notes.setText("means by g")
    window.reject()
    assert repo.source_kind("t_group") == "" and list(repo.list_queries()) == []
    window.accept()
    assert window.created_table_name == "t_group" and repo.source_kind("t_group") == "table"
    tables = repo.list_user_tables().set_index("Table")
    assert tables.loc["t_group", "Notes"] == "means by g"
    repo.undo_last()
    assert repo.source_kind("t_group") == ""


def test_a_query_keeps_its_description_and_a_typed_name_stays(window, repo: SqliteRepo) -> None:
    window._name.setText("mine")
    window._name.textEdited.emit("mine")
    window.set_operation("stack")
    assert window._name.text() == "mine"
    window._as_table.setChecked(False)
    window._notes.setText("long")
    assert window.save() and repo.source_kind("mine") == "query"
    assert repo.list_data_sources().set_index("Table").loc["mine", "Notes"] == "long"
    again = QueryBuilderDialog(repo, query_name="mine")
    assert again._notes.text() == "long" and not again._as_table.isChecked()
    again.close()


@pytest.mark.parametrize("sql", [
    'DELETE FROM "t"', 'DROP TABLE "t"', 'SELECT 1; DELETE FROM "t"', 'PRAGMA user_version = 5',
    'WITH x AS (SELECT 1) DELETE FROM "t"', 'WITH x AS (SELECT 1 AS a) SELECT a FROM x', "ATTACH 'x.db' AS x",
    "SELECT load_extension('x')", "SELECT '/*'; DROP TABLE \"t\"; SELECT '*/'", "SELECT 1) ; DROP TABLE t --", "",
])
def test_a_user_query_only_reads_and_starts_with_select(window, repo: SqliteRepo, monkeypatch, sql: str) -> None:
    import app.dialogs.query_builder_dialog as module

    monkeypatch.setattr(module, "show_message", lambda *_a, **_k: None)
    window.set_operation("user")
    assert not window.tabs.isTabEnabled(DATA_PAGE)
    window._editor.setPlainText(sql)
    assert not window.preview() and window._status.text().startswith("Error")
    window._name.setText("bad")
    for as_table in (True, False):
        window._as_table.setChecked(as_table)
        assert not window.save()
    assert repo.source_kind("bad") == "" and repo.row_count("t") == 3
    with pytest.raises(ValueError):
        if sql.startswith("WITH x AS (SELECT 1 AS a)"):
            raise ValueError  # it only reads: refused by the window alone, which asks for a SELECT
        repo.create_table_from_query("bad", sql)


def test_user_query_starts_from_the_operation_before(window) -> None:
    window.set_operation("user")
    assert window.sql == 'SELECT *\nFROM "t"' and window.preview()
