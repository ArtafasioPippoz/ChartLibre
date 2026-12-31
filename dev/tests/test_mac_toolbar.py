"""The Mac's own style: the sidebar button, the search over the panels, the Tables views, a status bar on demand."""
from __future__ import annotations

import sys

import pytest
from PySide6.QtCore import QSize

from app.data.sqlite_repo import SqliteRepo
from app.main_window.main_window import MainWindow
from app.utils.logger import applogger

pytestmark = pytest.mark.skipif(sys.platform != "darwin", reason="the Mac's own style")


@pytest.fixture
def window(qapp, tmp_path, monkeypatch):
    monkeypatch.setattr(MainWindow, "_mac_rail", classmethod(lambda cls: True))
    monkeypatch.setattr("app.styles.icons._MAC_LOOK", True)
    repo = SqliteRepo(db_path=tmp_path / "p.dhub")
    window = MainWindow(repo=repo, db_path=repo.db_path)
    window.show()
    qapp.processEvents()
    window.resize(1500, 720)
    window.set_inspector_shown(False)  # as an earlier window may have left it
    window._set_side_hidden(False)
    window._left_panel.select("tables")
    qapp.processEvents()
    yield window
    window.hide()
    window.deleteLater()
    repo.close()


def test_the_sidebar_button_hides_the_whole_left_side_and_stays_in_reach(window, qapp):
    button = window._custom_title_bar.sidebar_button
    before = window._main_split.sizes()[0]
    button.click()
    qapp.processEvents()
    assert window._left_panel.isHidden() and button.isVisible() and window._jump_bar.isAncestorOf(button)
    button.click()
    qapp.processEvents()
    assert window._left_panel.isVisible() and window._left_panel.isAncestorOf(button)
    assert window._main_split.sizes()[0] == before


def test_the_search_brings_the_left_side_back(window):
    window._custom_title_bar.sidebar_button.click()
    window.focus_search()
    assert window._left_panel.isVisible() and window._rail_search.field.isVisible()


def test_the_search_is_over_the_rail_and_a_lens_stands_for_it(window, qapp):
    side, lens = window._left_panel, window._custom_title_bar.search_button
    assert side.bar.isAncestorOf(window._rail_search) and lens.isHidden()
    window._custom_title_bar.sidebar_button.click()
    qapp.processEvents()
    assert lens.isVisible()
    lens.click()
    assert side.isVisible() and lens.isHidden() and window._rail_search.field.isVisible()


@pytest.fixture
def tables(window, qapp):
    import pandas as pd

    frame = pd.DataFrame({"a": [1.0, 2.0], "b": [3.0, 4.0]})
    for name in ("beta", "alpha", "_fit_alpha"):
        window._repo.import_dataframe(frame, table_name=name, normalize_columns=False)
    window._repo.save_query("chosen", "SELECT a FROM alpha")
    window._table_panel.reload()
    qapp.processEvents()
    return window


def test_the_capsule_names_the_table_and_steps_through_the_groups(tables, qapp):
    bar, panel = tables._table_bar, tables._table_panel
    assert tables._preview.table == "alpha"  # not what an analysis wrote, though listed first
    assert bar._names == ["alpha", "beta", "chosen", "_fit_alpha"] and not bar.previous.isEnabled()
    for name in ("beta", "chosen", "_fit_alpha"):
        bar.following.click()
        assert tables._preview.table == panel.current == bar.title.accessibleName() == name
    assert not bar.following.isEnabled()


def test_the_capsule_menu_finds_a_table(tables):
    menu = tables._table_bar.menu
    menu._open()
    names = [menu.view.item(row).text() for row in range(menu.view.count())]
    assert names == ["Tables", "alpha", "beta", "Saved queries", "chosen", "Generated tables", "_fit_alpha"]
    menu.field.setText("fit")
    menu.field.returnPressed.emit()
    assert tables._preview.table == "_fit_alpha"
    menu.field.setText("nothing like this")
    assert menu.view.count() == 0


def test_the_notes_are_the_tables_own(tables):
    info, repo = tables._table_info, tables._repo

    def notes(name):
        frame = repo.list_user_tables().set_index("Table")
        return frame["Notes"].fillna("")[name]

    info.set_open(True)
    info.notes.setPlainText("of alpha")
    tables._table_bar.following.click()  # before the pause that writes them
    assert notes("alpha") == "of alpha" and not notes("beta") and info.notes.toPlainText() == ""
    tables._table_bar.previous.click()
    assert info.notes.toPlainText() == "of alpha" and info.summary.whole_text().startswith("2 × 2")
    tables._table_panel.select_table("chosen")
    assert info.notes.isReadOnly() and info.source.text() == "SELECT a FROM alpha"


def test_one_menu_has_everything_and_delete_last(tables):
    texts = [action.text() for action in tables._table_menu().actions() if not action.isSeparator()]
    assert texts[0] == "Copy" and texts[-1] == "Delete…" and len(texts) == len(set(texts))
    assert {"Rows", "Column", "Rename", "Export…"} <= set(texts)
    assert not {"Show generated tables", "Manage tables…"} & set(texts)


def _editing(window, table="alpha"):
    window._table_panel.select_table(table)
    window._table_panel.edit_selected()
    return window._table_editor


def _values(window, sql):
    return [tuple(row) for row in window._repo.query_df(sql).itertuples(index=False)]


def test_a_table_is_edited_where_it_is(tables, qapp):
    from PySide6.QtCore import Qt

    bar = _editing(tables)
    assert bar.isVisible() and tables._table_bar.isHidden() and tables._tables_toolbar.isHidden()
    assert not any(key.isEnabled() for key in tables._table_keys)
    model = tables._preview.view.model()
    assert model.setData(model.index(0, 0), "9", Qt.ItemDataRole.EditRole)
    bar._add_row()
    assert "2" in bar.count_label.whole_text()
    bar.done_button.click()
    qapp.processEvents()
    assert bar.isHidden() and tables._table_bar.isVisible() and tables._tables_toolbar.isVisible()
    assert tables._preview.table == "alpha" and tables._preview.view.model().rowCount() == 3
    assert _values(tables, "SELECT a FROM alpha")[0] == (9.0,)
    assert not tables._preview.view.model().flags(model.index(0, 0)) & Qt.ItemFlag.ItemIsEditable


def test_cancel_puts_the_table_back(tables, qapp, monkeypatch):
    from PySide6.QtWidgets import QMessageBox

    before = _values(tables, "SELECT a, b FROM alpha")
    answers = [QMessageBox.StandardButton.No, QMessageBox.StandardButton.Yes]
    monkeypatch.setattr(QMessageBox, "question", staticmethod(lambda *_a, **_k: answers.pop(0)))
    bar = _editing(tables)
    bar._sort(descending=True)
    bar._add_row()
    bar.cancel_button.click()
    assert bar.table == "alpha"  # not confirmed: still there
    tables._on_undo()  # Cmd+Z takes the session back, as Cancel
    qapp.processEvents()
    assert bar.table is None and _values(tables, "SELECT a, b FROM alpha") == before


def test_every_operation_of_the_editor_is_in_the_panel(tables):
    from app.dialogs.table_editor_dialog import TableEditorDialog

    bar = _editing(tables)
    listed = [action for _title, ids in bar.MENUS for action in ids if action]
    assert sorted(listed) == sorted(a for _title, ids in TableEditorDialog.TOOL_SECTIONS for a in ids)
    assert sorted(listed) == sorted(bar._actions())
    rows = bar.menu_buttons["Rows"].menu()
    rows.aboutToShow.emit()
    texts = [action.text() for action in rows.actions() if not action.isSeparator()]
    assert texts[2:] == ["Hide", "Select", "Remove the cluster numbers", "Show row numbers", "Delete rows"]
    hide = next(action.menu() for action in rows.actions() if action.text() == "Hide")
    assert {"Equal to...", "Show every row", "Swap hidden and shown"} <= {action.text() for action in hide.actions()}


def test_the_red_arrow_puts_the_table_back_and_stays(tables, qapp, monkeypatch):
    from PySide6.QtWidgets import QMessageBox

    bar, before = _editing(tables), _values(tables, "SELECT a, b FROM alpha")
    assert not bar.restore_button.isEnabled()  # nothing to undo yet
    bar._add_row()
    assert bar.restore_button.isEnabled()
    monkeypatch.setattr(QMessageBox, "question", lambda *_a, **_k: QMessageBox.StandardButton.Yes)
    bar.restore_button.click()
    assert _values(tables, "SELECT a, b FROM alpha") == before
    assert bar.table == "alpha" and not bar.restore_button.isEnabled()


def test_hide_in_the_rows_menu_marks_the_rows(tables, monkeypatch):
    said: list[str] = []
    bar = _editing(tables)
    monkeypatch.setattr(bar, "_say", said.append)
    bar.view.setCurrentIndex(bar._model.index(0, 0))
    rows = bar.menu_buttons["Rows"].menu()
    rows.aboutToShow.emit()
    hide = next(action.menu() for action in rows.actions() if action.text() == "Hide")
    next(a for a in hide.actions() if a.text() == "Hide rows equal to selected cell").trigger()
    assert _values(tables, "SELECT Hide FROM alpha ORDER BY a") == [(1,), (0,)]
    assert said == ["1 row(s) hidden."]


def test_leaving_the_table_keeps_what_was_written(tables, qapp):
    bar = _editing(tables)
    bar._add_row()
    tables._table_panel.select_table("beta")
    qapp.processEvents()
    assert bar.table is None and tables._preview.table == "beta" and tables._table_bar.isVisible()
    assert tables._repo.row_count("alpha") == 3 and tables._repo.row_count("beta") == 2


def test_a_double_click_starts_the_editing_and_a_query_has_none(tables, qapp):
    view = tables._preview.view
    tables._table_panel.select_table("chosen")
    view.doubleClicked.emit(view.model().index(0, 0))
    assert not tables._preview.editing
    tables._table_panel.select_table("alpha")
    view.doubleClicked.emit(view.model().index(1, 1))
    assert tables._preview.editing and view.currentIndex().row() == 1
    assert [a.text() for a in tables._preview._build_context_menu(view.visualRect(view.currentIndex()).center()).actions()
            if a.menu()][:3] == ["Rows", "Columns", "Data"]


def test_the_project_is_copied_with_or_without_moving_to_the_copy(tables, qapp, monkeypatch, tmp_path):
    monkeypatch.setattr(tables, "_ask_for_missing_project_info", lambda: None)
    # The fixture's generated table belongs to no operation: the check at closing would ask about it.
    monkeypatch.setattr(tables, "_offer_repair", lambda *_a, **_k: None)
    first = tables._db_path
    assert tables._copy_project(tmp_path / "aside.dhub", switch=False)
    assert (tmp_path / "aside.dhub").exists() and tables._db_path == first
    assert not tables._copy_project(first, switch=True) and first.exists()
    assert tables._copy_project(tmp_path / "named.dhub", switch=True)
    qapp.processEvents()
    assert tables._db_path == tmp_path / "named.dhub" and "alpha" in tables._repo.list_table_names()
    file_menu = dict(tables._app_menu_items())["File"]
    texts = [item.text for item in file_menu if item is not None]
    assert "Export…" in texts and "Save" not in texts and "Save As..." not in texts


def test_the_charts_that_read_a_table_are_named(tables):
    con = tables._repo._con
    con.execute("INSERT INTO __figure_descriptors__ (id, name) VALUES (7, 'One')")
    con.execute("INSERT INTO __axis_descriptors__ (id, figure_id, axis_index, chart_type) VALUES (7, 7, 0, 'line')")
    for place, table in enumerate(("alpha", "alpha", "_fit_alpha")):
        con.execute("INSERT INTO __series_descriptors__ (axis_id, series_index, sql_query) VALUES (7, ?, ?)",
                    (place, f'SELECT a, b FROM "{table}"'))
    assert tables._repo.charts_reading("alpha") == tables._repo.charts_reading("_fit_alpha") == ["One"]
    assert tables._repo.charts_reading("beta") == tables._repo.charts_reading("alph") == []


def test_notes_being_typed_stay_with_their_project(tables, tmp_path):
    first = tables._repo.db_path
    tables._table_info.notes.setPlainText("the first project's")
    tables._leave_table_notes()
    assert "the first project's" in set(tables._repo.list_user_tables()["Notes"])
    tables._table_info.keep_notes()  # nothing left to write
    assert tables._table_info._entry is None and tables._repo.db_path == first


def test_the_status_bar_is_there_only_with_something_to_say(window, qapp):
    bar = window.statusBar()
    window._on_status_action("dismiss")
    assert bar.isHidden()
    applogger.info("not news")
    qapp.processEvents()
    assert bar.isHidden()
    bar.showMessage("Database saved.", 4_000)
    assert bar.isVisible()
    window._on_status_action("dismiss")
    assert bar.isHidden()
    applogger.error("The chart could not be drawn.")
    qapp.processEvents()
    assert bar.isVisible() and window._status_state.text() == "The chart could not be drawn."
    window._on_status_action("dismiss")
    assert bar.isHidden()


def test_the_one_toolbar_makes_charts_and_tables_and_edits(window, monkeypatch):
    from PySide6.QtWidgets import QToolButton

    calls: list[str] = []
    monkeypatch.setattr(window._table_panel, "edit_selected", lambda: calls.append("table"))
    monkeypatch.setattr(window._preview, "chart", lambda: calls.append("column chart"))
    monkeypatch.setattr(window._preview, "column_info", lambda: calls.append("column"))
    monkeypatch.setattr(window, "_on_import_data", lambda: calls.append("import"))
    monkeypatch.setattr(window, "_on_import_clipboard", lambda: calls.append("clipboard"))
    monkeypatch.setattr(window, "_on_query_builder", lambda: calls.append("operations"))
    monkeypatch.setattr(window, "open_chart_builder", lambda: calls.append("chart builder"))
    buttons = window._tables_toolbar.findChildren(QToolButton)
    assert len(buttons) == len(window.TABLES_SYMBOLS) + 1  # the Chart builder, first
    pictures = [button.icon().pixmap(20, 20).toImage() for button in buttons]
    assert all(not picture.isNull() for picture in pictures)
    assert all(a != b for i, a in enumerate(pictures) for b in pictures[i + 1:])
    for place in (0, 2, 3, 4, 6, 7, 8):
        buttons[place].click()
    assert calls == ["chart builder", "column chart", "import", "clipboard", "table", "operations", "column"]
    texts = [[action.text() for action in window._new_table_menu(files=files).actions()] for files in (True, False)]
    assert "Import from file" in texts[0] and "Import from file" not in texts[1]


def test_a_menu_item_says_what_it_does_in_a_tooltip_only(window, qapp):
    from PySide6.QtCore import QEvent, QPoint
    from PySide6.QtGui import QAction
    from PySide6.QtGui import QHelpEvent
    from PySide6.QtWidgets import QToolTip

    from app.styles.style import MenuItem, create_menu

    window._on_status_action("dismiss")
    menu = create_menu(window, [MenuItem(text="Rename", tooltip="Rename the table", callback=lambda: None),
                                MenuItem(text="Plain", tooltip="", callback=lambda: None)])
    menu.popup(QPoint(50, 50))
    shown = []
    for action in menu.actions():
        menu.setActiveAction(action)
        qapp.processEvents()
        assert window.statusBar().isHidden()
        at = menu.actionGeometry(action).center()
        QToolTip.hideText()
        qapp.sendEvent(menu, QHelpEvent(QEvent.Type.ToolTip, at, menu.mapToGlobal(at)))
        shown.append(QToolTip.text())
    menu.close()
    assert shown[0] == "Rename the table" and shown[1] != "Plain"


def test_the_menus_keys_answer(window, qapp, monkeypatch):
    """The keys the menus show: a key two actions own answers to neither."""
    from PySide6.QtGui import QKeySequence
    from PySide6.QtTest import QTest

    from app.main_window import main_window

    pressed: list[str] = []
    calls = {"_on_import_data": "Ctrl+Shift+I", "_on_project_report": "Ctrl+P", "_on_query_builder": "Ctrl+Shift+B",
             "_on_database_info": "Ctrl+I", "_on_settings": "Ctrl+,", "_on_user_manual": "Ctrl+?",
             "focus_search": "Ctrl+K", "_on_new_file": "Ctrl+N"}
    for name in calls:
        monkeypatch.setattr(window, name, lambda *_args, n=name: pressed.append(n))
    window._build_app_menu()
    assert main_window.IS_MACOS
    window.activateWindow()
    qapp.processEvents()
    for name, keys in calls.items():
        chord = QKeySequence(keys)[0]
        QTest.keyClick(window, chord.key(), chord.keyboardModifiers())
        qapp.processEvents()
        assert pressed == [name], keys
        pressed.clear()
    owned = [a.shortcut().toString() for a in window.actions() if not a.shortcut().isEmpty()]
    assert len(owned) == len(set(owned))


def test_the_menus_keys_answer_over_the_data(tables, qapp):
    from PySide6.QtGui import QKeySequence
    from PySide6.QtTest import QTest

    before = len(tables._repo.list_user_tables())
    tables.activateWindow()
    tables._preview.view.setFocus()
    qapp.processEvents()
    chord = QKeySequence(tables._table_panel.KEYS["duplicate"])[0]
    QTest.keyClick(tables._preview.view, chord.key(), chord.keyboardModifiers())
    qapp.processEvents()
    assert len(tables._repo.list_user_tables()) == before + 1  # once


def test_every_bar_is_on_one_line_and_the_right_button_stays_put(window, qapp):
    """The two sidebar buttons, the search and the arrows: one centre, with the left side shown and hidden."""
    from PySide6.QtCore import QPoint

    def centre(widget):
        # From the content's top: the tests' menu bar is in the window, the Mac's is not.
        point = widget.mapTo(window, QPoint(widget.width() // 2, widget.height() // 2))
        return point - QPoint(0, window._jump_bar.mapTo(window, QPoint(0, 0)).y())

    left, right = window._custom_title_bar.sidebar_button, window._inspector_button
    qapp.processEvents()
    lines = {centre(w).y() for w in (left, right, window._table_bar.title,
                                     window._jump_bar._previous)}
    assert max(lines) - min(lines) <= 1 and 25 <= min(lines) <= 27
    before = centre(right)
    left.click()
    for _ in range(3):
        qapp.processEvents()
    assert centre(right) == before and abs(centre(left).y() - before.y()) <= 1


def test_a_combo_box_opens_as_a_rounded_menu(window, qapp):
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QComboBox

    from app.styles.themes import _frameless_combo_popups

    _frameless_combo_popups()
    combo = QComboBox(window)
    combo.addItems(["Centre", "Left", "Right"])
    combo.insertSeparator(1)
    combo.show()
    combo.showPopup()
    qapp.processEvents()
    card = combo.view().window()
    assert card.testAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
    assert combo.view().sizeHintForRow(0) >= 26 > combo.view().sizeHintForRow(1)
    combo.hidePopup()


def test_the_pages_of_chart_properties_have_their_own_symbols(qapp):
    from app.styles.icons import page_symbol

    def blues(kind):
        image = page_symbol(kind).pixmap(24, 24).toImage()
        colours = [image.pixelColor(x, y) for x in range(image.width()) for y in range(image.height())]
        assert any(c.alpha() > 200 for c in colours)
        return sum(c.alpha() > 200 and c.blue() > 200 and c.red() < 60 for c in colours)

    assert all(blues(kind) for kind in ("figure", "axis", "series", "animation"))
    assert page_symbol("axis").pixmap(24, 24).toImage() != page_symbol("series").pixmap(24, 24).toImage()
    assert page_symbol("overlays").isNull()  # drawn as before


def test_edges_are_solid_so_that_circles_have_no_dots():
    from PySide6.QtGui import QColor

    from app.styles.themes import _solid_edges

    assert _solid_edges("border: 1px solid rgba(0, 0, 0, 0.10);", QColor("#ffffff")) == "border: 1px solid rgb(230, 230, 230);"
    kept = "background: rgba(0, 0, 0, 0.10); border-bottom: 1px solid rgba(0, 0, 0, 0.10);"
    assert _solid_edges(kept, QColor("#ffffff")) == kept


def test_the_bars_capsules_are_all_as_tall(window, qapp):
    from PySide6.QtWidgets import QFrame

    from app.widgets.sf_widgets import CAPSULE_HEIGHT

    qapp.processEvents()
    pills = [p for p in window.findChildren(QFrame, "chartNavPill") if p.isVisible()]
    assert len(pills) >= 4
    assert all(p.parentWidget().height() >= CAPSULE_HEIGHT for p in pills)  # none cut by what holds it
    assert {p.height() for p in pills} | {window._jump_bar._title.height(),
                                          window._custom_title_bar.sidebar_button.height()} == {CAPSULE_HEIGHT}


def test_in_full_screen_our_own_lights_take_the_place_of_the_hidden_ones(qapp):
    from PySide6.QtWidgets import QWidget

    from app.main_window.full_screen_lights import FullScreenLights

    host = QWidget()
    done: list[str] = []
    lights = FullScreenLights(host, lambda: done.append("close"), lambda: done.append("leave"))
    assert lights.isHidden() and not lights.minimize_light.isEnabled()
    lights.close_light.click()
    lights.leave_light.click()
    assert done == ["close", "leave"]


def test_the_column_button_has_its_own_drawing_in_the_bars_size(qapp):
    from app.styles.icons import badged_symbol, bar_icon

    drawn = badged_symbol("column", "gear")
    assert not drawn.isNull() and drawn.pixmap(22, 22).toImage() != badged_symbol("table", "ellipsis").pixmap(22, 22).toImage()
    icon = bar_icon("table_more")
    assert icon.isNull() or icon.actualSize(QSize(18, 18)) == QSize(18, 18)


def test_a_card_heading_is_cut_and_never_widens_the_panel(qapp):
    from PySide6.QtWidgets import QPushButton

    from app.styles.widgets import TitledCard

    card = TitledCard(None, "Data")
    card.add_header_widget(QPushButton("x", card))
    card.set_heading("a_table_with_a_very_long_name_" * 4, "300 \u00d7 4")
    card.resize(240, 200)
    card.show()
    qapp.processEvents()
    name, note = card._heading
    assert card.width() == 240 and name.text().endswith("\u2026") and name.whole_text().startswith("a_table")
    assert note.text() == "300 \u00d7 4" and note.isVisible()
    card.set_heading("t")
    assert name.text() == "t" and not note.isVisible()
    card.close()


def test_a_destructive_item_is_red_and_white_when_chosen(qapp, monkeypatch):
    from app.styles import widgets
    from app.styles.metrics import MenuItem

    monkeypatch.setattr(widgets, "mac_look", lambda: True)
    from PySide6.QtWidgets import QWidget

    host = QWidget()
    menu = widgets.create_menu(host, [MenuItem("Copy"), None, MenuItem("Delete", destructive=True)])
    menu.popup(menu.pos())
    qapp.processEvents()

    def reds(action):
        image = menu.grab(menu.actionGeometry(action)).toImage()
        return sum(c.red() > 200 and c.green() < 120 for c in (
            image.pixelColor(x, y) for x in range(image.width()) for y in range(image.height())))

    copy, _line, delete = menu.actions()
    assert reds(delete) and not reds(copy)
    menu.setActiveAction(delete)
    assert not reds(delete)
    menu.close()


def test_a_menu_made_for_one_press_is_let_go(tables, qapp, monkeypatch):
    from PySide6.QtCore import QEvent, QPoint
    from PySide6.QtGui import QAction
    from PySide6.QtWidgets import QMenu

    from app.styles.widgets import TidyMenu

    monkeypatch.setattr(TidyMenu, "exec", lambda self, *_a: None)
    bar = _editing(tables)

    def alive():
        qapp.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        return len(tables.findChildren(QMenu)), len(tables.findChildren(QAction))

    before = alive()
    for _time in range(3):
        bar.context_menu().run_once(QPoint(0, 0))
        tables._new_table_menu(files=False).run_below(bar.restore_button)
    assert alive() == before
    for button in bar.menu_buttons.values():
        button.menu().aboutToShow.emit()
    filled = alive()
    for button in bar.menu_buttons.values():
        button.menu().aboutToShow.emit()
    assert alive() == filled


def test_a_cell_being_typed_is_kept_on_leaving_and_let_go_on_cancel(tables, qapp):
    from PySide6.QtWidgets import QLineEdit

    bar, view = _editing(tables), tables._preview.view

    def typed(text):
        bar.edit_cell(0, 0)
        view.findChildren(QLineEdit)[-1].setText(text)

    typed("7")
    bar.cancel()  # nothing was written: no question either
    assert bar.table is None and _values(tables, "SELECT a FROM alpha")[0] == (1.0,)
    bar = _editing(tables)
    typed("8")
    tables._finish_table_work(closing=False)
    assert bar.table is None and _values(tables, "SELECT a FROM alpha")[0] == (8.0,)


def test_a_table_is_chosen_with_a_key_still_down(tables, qapp):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest

    panel = tables._table_panel
    QTest.keyPress(tables, Qt.Key.Key_Control, Qt.KeyboardModifier.ControlModifier)
    try:
        for _time in range(2):
            panel.select_table("beta")
            assert panel.selected_sources() == [("beta", "table")]
    finally:
        QTest.keyRelease(tables, Qt.Key.Key_Control)


def test_a_new_project_ends_the_editing_of_the_old_ones_table(tables, qapp, monkeypatch, tmp_path):
    from app.main_window import main_window as module

    monkeypatch.setattr(module.QFileDialog, "getSaveFileName", lambda *_a, **_k: (str(tmp_path / "new.dhub"), ""))
    monkeypatch.setattr(module, "set_last_database", lambda _path: None)
    monkeypatch.setattr(tables, "_settle_untitled_project", lambda: "discard")
    monkeypatch.setattr(tables, "_delete_project_file", lambda *_a, **_k: None)
    monkeypatch.setattr(tables, "_on_project_info", lambda: None)
    old, bar = tables._repo, _editing(tables)
    tables._on_new_file()
    try:
        assert bar.table is None and not tables._preview.editing and tables._table_panel.entries() == []
    finally:
        tables._repo.close()
        assert tables._repo is not old
