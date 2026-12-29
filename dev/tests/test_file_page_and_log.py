"""The File page's rows and Settings' log option (the developer tools went to dev/ChartLibreDeveloper.py)."""
from __future__ import annotations

from pathlib import Path


from app.data.sqlite_repo import SqliteRepo
from app.main_window import main_window as main_window_module
from app.utils import config


def test_the_file_page_has_new_open_and_export_over_the_projects(qapp, tmp_path: Path) -> None:
    """Import is on New table, Project info with Settings: the File page keeps the project's own steps."""
    from PySide6.QtWidgets import QFrame, QToolButton

    repo = SqliteRepo(db_path=tmp_path / "f.dhub")
    window = main_window_module.MainWindow(repo=repo, db_path=repo.db_path)
    try:
        assert window.findChild(QFrame, "fileImportCard") is None
        assert window.findChild(QFrame, "fileProjectInfoCard") is None
        page = window.findChild(QFrame, "fileProjectsPanel")
        assert [b.text() for b in page.findChildren(QToolButton, "barTextButton")] == ["New", "Open…", "Export…"]
        # Project info is on the Project page, with what else is about the open project.
        assert window.findChild(QFrame, "projectInfoCard") is not None
        assert window._left_panel.button("project_info") is None
    finally:
        window.close()
        repo.close()


def test_settings_offers_to_clear_the_log_at_start(qapp) -> None:
    """Settings > Advanced: "Clear the log at start", kept in user.json; ChartLibre.py empties the log when it is on."""
    from app.dialogs.settings_dialog import SettingsDialog

    dialog = SettingsDialog()
    try:
        assert not dialog._clear_log_check.isChecked()  # off unless asked
        dialog._clear_log_check.setChecked(True)
        dialog._save()
    finally:
        dialog.close()
    assert config.clear_log_at_start()
    assert "clear_log_at_start()" in Path(__file__).resolve().parents[2].joinpath("ChartLibre.py").read_text()
    config.set_value(config.CLEAR_LOG_KEY, False)


def _panel(recent: list[Path], monkeypatch):
    from app.widgets import recent_projects

    monkeypatch.setattr(recent_projects, "get_recent_databases", lambda: recent)
    return recent_projects.ProjectsPanel(new=lambda: None, open_file=lambda: None, export=lambda: None)


def test_recent_and_demo_are_two_sections_apart_by_a_line(qapp, tmp_path: Path, monkeypatch) -> None:
    """The list is drawn by Fusion; its bars were too, a black square one. The search field has the lens."""
    view = _panel([tmp_path / "a.dhub"], monkeypatch)
    assert view.list.property("fusionDrawn") is True  # what the sheets draw the bars by
    assert view.search.objectName() == "catalogSearchField" and len(view.search.actions()) >= 1
    rows = view.list.rows()
    assert [(row.title, row.line) for row in rows if row.kind == "section"] == [("Recent", False), ("Demo", True)]
    assert rows[1].data == tmp_path / "a.dhub" and rows[3].kind == "category"
    # The file is gone: it can be read about, not opened.
    assert "no longer there" in view.list.details.notes and not view.open_button.isEnabled()
    assert view.clear_button.isEnabled()
    empty = _panel([], monkeypatch)
    assert empty.list.rows()[1].kind == "note" and not empty.clear_button.isEnabled()
    assert empty.open_button.isEnabled()  # the first demo


def test_a_category_closes_and_a_search_looks_in_it_too(qapp, tmp_path: Path, monkeypatch) -> None:
    view = _panel([tmp_path / "penguin notes.dhub"], monkeypatch)
    before = view.list.count()
    category = next(row for row in view.list.rows() if row.title == "Guided Analysis")
    view.list.category_clicked.emit(category.data)
    assert view.list.count() == before - int(category.detail)
    assert _panel([], monkeypatch)._closed == {"Guided Analysis"}  # kept
    view.search.setText("PENGUIN")
    found = [row for row in view.list.rows() if row.kind == "project"]
    assert isinstance(found[0].data, Path) and any(row.title == "Classify" for row in found)
    view.search.setText("nothing is called so")
    assert [row.kind for row in view.list.rows()] == ["note"] and not view.open_button.isEnabled()
    view.search.clear()
    view.list.category_clicked.emit(category.data)
    assert view.list.count() == before


def test_a_double_click_opens_the_project_first_pressed(qapp, tmp_path: Path, monkeypatch) -> None:
    """The first click opens the row, and the rows after it move: another may be under the second."""
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest

    view = _panel([tmp_path / "a.dhub", tmp_path / "b.dhub", tmp_path / "c.dhub"], monkeypatch)
    view.resize(360, 700)
    view.show()
    qapp.processEvents()
    opened = []
    view.recent_requested.connect(opened.append)
    place = view.list.visualItemRect(view.list.item(3)).center()
    QTest.mouseClick(view.list.viewport(), Qt.MouseButton.LeftButton, pos=place)
    assert view.list.selected() == tmp_path / "c.dhub" and opened == []
    QTest.mouseDClick(view.list.viewport(), Qt.MouseButton.LeftButton, pos=place)
    assert opened == [tmp_path / "c.dhub"]
    view.close()
