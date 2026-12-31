"""Regression test for the TablePreviewPanel right-click menu.

``_show_context_menu`` used to build its menu from ``_model()``, a helper
that only ever returns a ``LazyTableModel`` (the real-table model). The
guard at the top of the method, ``if model is None: return``, therefore made
the *entire* menu disappear whenever the panel was previewing a saved query
instead - queries are shown through the read-only ``DataFrameTableModel``,
so ``_model()`` returned None for them even though a table was clearly
loaded on screen. Right-clicking a query preview silently did nothing.

The fix keeps the table-writing items (delete column, hide rows, ensure
hide/cluster columns, ...) table-only, since a query has nothing in the repo
for them to write to, but the menu itself - with its own entries - must
still appear.
"""
from __future__ import annotations

from pathlib import Path

import pandas as pd
import pytest
from PySide6.QtCore import QEvent, QItemSelectionModel, QPoint, Qt
from PySide6.QtWidgets import QApplication, QWidget

from app.data.sqlite_repo import SqliteRepo
from app.widgets.table_preview import TablePreviewPanel


def _repo_with_table_and_query(db_path: Path) -> SqliteRepo:
    repo = SqliteRepo(db_path=db_path)
    repo.import_dataframe(
        pd.DataFrame({"a": [1, 2, 3], "b": [4, 5, 6]}),
        table_name="t1",
        normalize_columns=False,
    )
    repo.save_query("q1", "SELECT * FROM t1")
    return repo


def test_context_menu_appears_for_a_real_table(qapp, tmp_db_path: Path) -> None:
    repo = _repo_with_table_and_query(tmp_db_path)
    host = QWidget()
    panel = TablePreviewPanel(parent=host, repo=repo)
    panel.set_context(repo, "t1")

    # _build_context_menu is the part of _show_context_menu that runs before
    # QMenu.exec() opens its own (blocking) local event loop, so it is the
    # part a headless test can call directly.
    menu = panel._build_context_menu(QPoint(0, 0))
    assert menu is not None
    assert menu is not None

    texts = {action.text() for action in menu.actions() if not action.isSeparator()}
    assert "Copy" in texts  # beside the Data title too, but looked for here
    # The whole table - edit, export, reload - is the table list's, right
    # above this panel; the preview works on the cells selected in it.
    assert not texts & {"Edit table...", "Refresh data table", "Export rows..."}


def test_context_menu_still_appears_for_a_saved_query(qapp, tmp_db_path: Path) -> None:
    """The bug: this used to return None (no menu shown at all)."""
    repo = _repo_with_table_and_query(tmp_db_path)
    host = QWidget()
    panel = TablePreviewPanel(parent=host, repo=repo)
    panel.set_context(repo, "q1")

    menu = panel._build_context_menu(QPoint(0, 0))
    assert menu is not None

    assert menu is not None, "the context menu must not disappear for a saved query"
    texts = {action.text() for action in menu.actions() if not action.isSeparator()}
    assert "Copy" in texts  # beside the Data title too, but looked for here
    # Table-writing actions do not apply to a query: it has no rowid to
    # address a cell by, and nothing in the repo backs a "hide" or
    # "cluster" column for it.
    assert "Edit table..." not in texts
    assert "Add column from SQL expression..." not in texts


def test_the_table_tools_are_in_the_menu_and_copy_writes_the_clipboard(qapp, tmp_db_path: Path) -> None:
    repo = _repo_with_table_and_query(tmp_db_path)
    host = QWidget()
    panel = TablePreviewPanel(parent=host, repo=repo)
    panel.set_context(repo, "t1")
    model = panel.view.model()
    panel.view.setCurrentIndex(model.index(0, 0))

    menu = panel._build_context_menu(QPoint(0, 0))
    assert menu is not None
    texts = {action.text() for action in menu.actions() if not action.isSeparator()}
    assert "Copy" in texts  # beside the Data title too, but looked for here
    assert "Export selected rows..." not in texts  # one cell is not a block to export
    assert "Duplicate table" not in texts  # the table list's, not the preview's
    assert "Histogram of 'a'" not in texts  # the chart button beside the Data title
    # Moved into Edit table..., with the rest of the editing.
    assert not texts & {
        "Group and aggregate...", "Add column from SQL expression...", "Delete column 'a'..."
    }

    selection = panel.view.selectionModel()
    for row in (0, 1):
        for col in (0, 1):
            selection.select(model.index(row, col), QItemSelectionModel.SelectionFlag.Select)
    panel._copy_selection()
    assert qapp.clipboard().text() == "1\t4\n2\t5"


def test_a_selected_block_can_be_exported(qapp, tmp_db_path: Path) -> None:
    repo = _repo_with_table_and_query(tmp_db_path)
    host = QWidget()
    panel = TablePreviewPanel(parent=host, repo=repo)
    panel.set_context(repo, "t1")
    model = panel.view.model()
    selection = panel.view.selectionModel()
    for row in (0, 1):
        selection.select(model.index(row, 0), QItemSelectionModel.SelectionFlag.Select)
    menu = panel._build_context_menu(QPoint(0, 0))
    assert menu is not None
    # Exporting a block is a button of the Data title now (main_window's data bar), not a menu item.
    assert "Export selected rows..." not in {action.text() for action in menu.actions()}


def test_create_query_from_selection_selects_those_columns_and_rows(qapp, tmp_db_path: Path) -> None:
    repo = _repo_with_table_and_query(tmp_db_path)
    host = QWidget()
    panel = TablePreviewPanel(parent=host, repo=repo)
    panel.set_context(repo, "t1")
    model = panel.view.model()
    panel.view.setCurrentIndex(model.index(0, 0))
    texts = {action.text() for action in panel._build_context_menu(QPoint(0, 0)).actions()}
    assert "Create query from selection" in texts

    asked: list[str] = []
    panel.query_requested.connect(asked.append)
    selection = panel.view.selectionModel()
    selection.clearSelection()
    for row in (0, 2):  # rows 1 and 3 of column b
        selection.select(model.index(row, 1), QItemSelectionModel.SelectionFlag.Select)
    panel._request_query()
    assert repo.query_df(asked[-1])["b"].tolist() == [4, 6]
    assert list(repo.query_df(asked[-1]).columns) == ["b"]

    selection.clearSelection()
    for row in range(3):
        for col in range(model.columnCount()):
            selection.select(model.index(row, col), QItemSelectionModel.SelectionFlag.Select)
    panel._request_query()
    assert asked[-1].strip() == 'SELECT *\nFROM "t1"'


def test_create_query_from_selection_reads_the_rows_marked_selected(qapp, tmp_db_path: Path) -> None:
    """Points marked on a chart are WHERE "Selected" = 1, whatever row the right-click was on."""
    repo = _repo_with_table_and_query(tmp_db_path)
    host = QWidget()
    panel = TablePreviewPanel(parent=host, repo=repo)
    repo.select_rows("t1", [1, 3])
    panel.set_context(repo, "t1")
    asked: list[str] = []
    panel.query_requested.connect(asked.append)
    model = panel.view.model()
    column = next(i for i in range(model.columnCount()) if model.column_name(i) == "b")
    panel.view.setCurrentIndex(model.index(1, column))  # an unmarked row
    panel._request_query()
    assert asked == ['SELECT "b"\nFROM "t1"\nWHERE "Selected" = 1']
    assert repo.query_df(asked[0])["b"].tolist() == [4, 6]


#: A right-click on no cell: the selection stays what the menu acts on.
OUTSIDE_CELLS = QPoint(-1, -1)


def _select_rows(panel: TablePreviewPanel, rows: list[int]) -> None:
    model = panel.view.model()
    selection = panel.view.selectionModel()
    selection.clearSelection()
    for row in rows:
        selection.select(model.index(row, 0), QItemSelectionModel.SelectionFlag.Select)


def _action(menu, text: str):
    return next(action for action in menu.actions() if action.text() == text)


def test_selected_rows_are_hidden_and_shown_again_from_the_menu(qapp, tmp_db_path: Path) -> None:
    from PySide6.QtCore import Qt

    repo = _repo_with_table_and_query(tmp_db_path)
    host = QWidget()
    panel = TablePreviewPanel(parent=host, repo=repo)
    panel.set_context(repo, "t1")
    redrawn: list[bool] = []
    panel.refresh.connect(lambda: redrawn.append(True))

    _select_rows(panel, [0, 2])
    menu = panel._build_context_menu(OUTSIDE_CELLS)
    assert not _action(menu, "Show selected rows").isEnabled()  # nothing selected is hidden yet
    _action(menu, "Hide selected rows").trigger()
    assert sorted(repo.hidden_rowids("t1")) == [1, 3] and redrawn

    model = panel.view.model()
    hide = [model.column_name(c) for c in range(model.columnCount())].index("Hide")
    assert model.index(0, hide).data() == "1"
    assert model.index(0, 0).data(Qt.ItemDataRole.ForegroundRole) is not None  # greyed
    assert model.index(1, 0).data(Qt.ItemDataRole.ForegroundRole) is None

    _select_rows(panel, [2])
    menu = panel._build_context_menu(OUTSIDE_CELLS)
    assert _action(menu, "Show selected rows").isEnabled()
    _action(menu, "Show selected rows").trigger()
    assert repo.hidden_rowids("t1") == [1]


def test_set_rows_hidden_counts_only_the_rows_it_changed(tmp_db_path: Path) -> None:
    repo = _repo_with_table_and_query(tmp_db_path)
    assert repo.set_rows_hidden("t1", [1, 2], True) == 2
    assert repo.set_rows_hidden("t1", [1, 2, 3], True) == 1
    assert repo.set_rows_hidden("t1", [2], False) == 1
    assert sorted(repo.hidden_rowids("t1")) == [1, 3]


def test_selected_rows_are_marked_and_unmarked_from_the_menu(qapp, tmp_db_path: Path) -> None:
    repo = _repo_with_table_and_query(tmp_db_path)
    host = QWidget()
    panel = TablePreviewPanel(parent=host, repo=repo)
    panel.set_context(repo, "t1")
    changed: list[list[str]] = []
    panel.selected_rows_changed.connect(changed.append)

    _select_rows(panel, [0, 2])
    menu = panel._build_context_menu(OUTSIDE_CELLS)
    assert not _action(menu, "Unselect").isEnabled()  # none of them is Selected yet
    _action(menu, "Mark as Selected").trigger()
    assert repo.selected_row_ids("t1") == [1, 3] and changed == [["t1"]]

    _select_rows(panel, [2])
    menu = panel._build_context_menu(OUTSIDE_CELLS)
    assert _action(menu, "Unselect").isEnabled()
    _action(menu, "Unselect").trigger()
    assert repo.selected_row_ids("t1") == [1]


def test_set_rows_selected_counts_only_the_rows_it_changed(tmp_db_path: Path) -> None:
    repo = _repo_with_table_and_query(tmp_db_path)
    assert repo.set_rows_selected("t1", [1, 2], True) == 2
    assert repo.set_rows_selected("t1", [1, 2, 3], True) == 1
    assert repo.set_rows_selected("t1", [2], False) == 1
    assert repo.selected_row_ids("t1") == [1, 3]


def test_statistics_of_a_column_opens_the_statistics_analysis(qapp, repo) -> None:
    import pandas as pd
    from PySide6.QtCore import QPoint

    from app.widgets.table_preview import TablePreviewPanel

    repo.import_dataframe(pd.DataFrame({"a": [1.0, 2.0]}), table_name="t", normalize_columns=False)
    panel = TablePreviewPanel(None, repo=repo)
    panel.set_context(repo, "t")
    qapp.processEvents()
    model = panel.view.model()
    column = next(c for c in range(model.columnCount()) if model._columns[c] == "a")
    panel.view.setCurrentIndex(model.index(0, column))
    asked: list = []
    panel.statistics_requested.connect(lambda table, col: asked.append((table, col)))
    menu = panel._build_context_menu(QPoint(0, 0))
    entry = next(a for a in menu.actions() if a.text().startswith("Statistics of"))
    entry.trigger()
    assert asked == [("t", "a")]
    assert not any("unused generated" in a.text() for a in menu.actions())  # the Tables list's


def test_a_right_click_opens_the_menu_once(qapp, tmp_db_path: Path, monkeypatch) -> None:
    from PySide6.QtCore import QPointF
    from PySide6.QtGui import QContextMenuEvent, QMouseEvent

    repo = _repo_with_table_and_query(tmp_db_path)
    host = QWidget()
    panel = TablePreviewPanel(parent=host, repo=repo)
    panel.set_context(repo, "t1")
    opened = []
    monkeypatch.setattr(panel, "_show_context_menu", lambda pos: opened.append(pos))
    viewport = panel.view.viewport()
    press = QMouseEvent(QEvent.Type.MouseButtonPress, QPointF(5, 5), QPointF(5, 5), Qt.MouseButton.RightButton,
                        Qt.MouseButton.RightButton, Qt.KeyboardModifier.NoModifier)
    QApplication.sendEvent(viewport, press)
    QApplication.sendEvent(viewport, QContextMenuEvent(QContextMenuEvent.Reason.Mouse, QPoint(5, 5), viewport.mapToGlobal(QPoint(5, 5))))
    assert len(opened) == 1


def test_copy_says_what_it_copied_and_whole_columns_bring_their_header(qapp, tmp_db_path: Path, monkeypatch) -> None:
    from app.utils.logger import applogger

    repo = _repo_with_table_and_query(tmp_db_path)
    host = QWidget()
    panel = TablePreviewPanel(parent=host, repo=repo)
    panel.set_context(repo, "t1")
    said = []
    monkeypatch.setattr(applogger, "info", lambda msg, *args, **kwargs: said.append(msg))
    model = panel.view.model()
    selection = panel.view.selectionModel()

    selection.select(model.index(0, 0), QItemSelectionModel.SelectionFlag.ClearAndSelect)
    selection.select(model.index(1, 0), QItemSelectionModel.SelectionFlag.Select)
    panel._copy_selection()
    assert said[-1] == "Copied 2 cells"

    panel.view.selectColumn(1)
    panel._copy_selection()
    rows = model.rowCount()
    assert qapp.clipboard().text().splitlines()[0] == str(model.column_name(1))
    assert len(qapp.clipboard().text().splitlines()) == rows + 1
    assert said[-1] == "Copied 1 column"

    panel.view.selectRow(0)
    panel._copy_selection()
    assert qapp.clipboard().text() == "1\t4"  # every column on view of the row, no header
    assert said[-1] == "Copied 1 row"


def test_the_service_columns_are_out_of_view_unless_asked_for(qapp, tmp_db_path: Path) -> None:
    from app.widgets.table_preview import SHOW_SERVICE_KEY, set_value

    repo = SqliteRepo(db_path=tmp_db_path)
    repo.import_dataframe(pd.DataFrame({"Hide": [0, 0, 1], "a": [1, 2, 3], "ClusterId": [1, 1, 2], "b": [4, 5, 6]}),
                          table_name="t1", normalize_columns=False)
    host = QWidget()
    panel = TablePreviewPanel(parent=host, repo=repo)
    set_value(SHOW_SERVICE_KEY, False)
    try:
        panel.set_context(repo, "t1")

        def shown() -> set[str]:
            model = panel.view.model()
            return {model.column_name(c) for c in range(model.columnCount()) if not panel.view.isColumnHidden(c)}

        assert shown() == {"a", "b"} and panel.dimensions() == "3 \u00d7 2"
        queries: list[str] = []
        panel.query_requested.connect(queries.append)
        panel.view.selectAll()
        assert set(panel.selected_columns()) == {"a", "b"}  # what is not seen is not chosen
        action = next(a for a in panel._build_context_menu(QPoint(0, 0)).actions() if a.text() == "Show service columns")
        assert action.isCheckable() and not action.isChecked()
        action.trigger()
        assert shown() == {"Hide", "Selected", "a", "ClusterId", "b"} and panel.dimensions() == "3 \u00d7 2"
        panel.set_context(repo, "t1")  # kept for the next table
        assert "Hide" in shown()
    finally:
        set_value(SHOW_SERVICE_KEY, False)
        repo.close()


def test_a_column_of_numbers_opens_wide_enough_to_read_them(qapp, tmp_db_path: Path) -> None:
    from PySide6.QtWidgets import QStyleOptionViewItem

    repo = SqliteRepo(db_path=tmp_db_path)
    values = [0.0, 1 / 3, -0.012345678912, 1.234567e-7, -98765.4321, 2.0]
    repo.import_dataframe(pd.DataFrame({"y": values, "n": [1, 2, 3, 4, 5, 123456], "z": values}),
                          table_name="t1", normalize_columns=False)
    host = QWidget()
    panel = TablePreviewPanel(parent=host, repo=repo)
    host.resize(500, 400)
    panel.resize(500, 400)
    panel.set_context(repo, "t1")
    view, model = panel.view, panel.view.model()
    delegate = view.itemDelegate()
    for name in ("y", "n"):
        column = next(c for c in range(model.columnCount()) if model.column_name(c) == name)
        for row in range(model.rowCount()):
            option = QStyleOptionViewItem()
            option.initFrom(view)
            option.rect = view.visualRect(model.index(row, column))
            delegate.initStyleOption(option, model.index(row, column))
            assert option.text != "#" and float(option.text) == pytest.approx(
                float(model.index(row, column).data()), rel=0.1)
    repo.close()
