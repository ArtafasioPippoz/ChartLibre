"""The Project page: the check of the database is on it, no longer in the settings."""
from __future__ import annotations

from pathlib import Path

from PySide6.QtWidgets import QPushButton

from app.data.sqlite_repo import SqliteRepo
from app.main_window.main_window import MainWindow


def test_the_database_is_optimized_from_the_project_page(qapp, tmp_path: Path) -> None:
    from app.dialogs.settings_dialog import SettingsDialog

    repo = SqliteRepo(db_path=tmp_path / "p.dhub")
    window = MainWindow(repo, tmp_path / "p.dhub")
    page = window._project_info_panel
    repo._con.execute("CREATE TABLE big AS WITH RECURSIVE n(i) AS (SELECT 1 UNION ALL SELECT i + 1 FROM n WHERE i < 20000) "
                      "SELECT i, hex(randomblob(20)) AS t FROM n")
    repo._con.commit()
    repo._con.execute("DROP TABLE big")
    repo._con.commit()
    page.show_database_facts()
    assert "could be reclaimed" in page.space_label.text() and page.space_bar.share > 0
    page.optimize_button.click()
    assert repo.database_pragma_info().reclaimable_bytes == 0
    assert "could be reclaimed" not in page.space_label.text() and page.space_bar.share == 0  # said at once
    settings = SettingsDialog(window)
    assert not any("database" in button.text() for button in settings.findChildren(QPushButton))
    settings.close()
    window.close()
    repo.close()


def _panel(tmp_path: Path, **info: str):
    from app.widgets.project_info_panel import ProjectInfoPanel

    repo = SqliteRepo(db_path=tmp_path / "Field study.dhub")
    repo.set_project_info(info)
    return repo, ProjectInfoPanel(repo)


def test_a_reference_is_read_whole_and_opens_to_be_edited(qapp, tmp_path: Path) -> None:
    from app.data.sqlite_repo import dump_references, parse_references

    repo, panel = _panel(tmp_path, references=dump_references(
        [{"citation": "Anscombe 1973", "doi": "10.1080/1"}, {"citation": "Tukey <1977>"}]))
    first, second = panel._rows
    assert first.citation.text() == "Anscombe 1973" and "https://doi.org/10.1080/1" in first.links.text()
    assert not panel.remove_reference_button.isEnabled()
    second.pressed.emit()
    assert second.is_open and not first.is_open and second.citation.isHidden() and not second.fields["doi"].isHidden()
    second.fields["url"].setText("https://example.org/a&b")
    first.pressed.emit()  # the other closes, what was typed shown
    assert first.is_open and not second.is_open and "a&amp;b" in second.links.text()
    panel.add_reference_button.click()
    assert len(panel._rows) == 3
    second.pressed.emit()  # nothing typed in the new one: gone
    assert panel._rows == [first, second]
    panel.remove_reference_button.click()
    panel.save()
    assert parse_references(repo.project_info()["references"]) == [{"citation": "Anscombe 1973", "doi": "10.1080/1"}]
    panel.set_repo(repo)
    assert len(panel._rows) == 1
    repo.close()


def test_the_page_names_the_project_and_counts_what_it_keeps(qapp, tmp_path: Path) -> None:
    repo, panel = _panel(tmp_path)
    assert panel.name_label.whole_text() == "Field study" and panel.folder_button.toolTip().endswith("Field study.dhub")
    assert panel._no_references.isHidden() is False and panel.pictures_row.value == ""
    repo.add_image("mark", b"<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 1 1'/>")
    panel.show_database_facts()
    assert panel.pictures_row.value == "1"
    asked = []
    panel.history_requested.connect(lambda: asked.append("history"))
    panel.pictures_requested.connect(lambda: asked.append("pictures"))
    panel.history_row.click()
    panel.pictures_row.click()
    assert asked == ["history", "pictures"]
    short = panel.notes_edit.height()
    panel.notes_edit.setPlainText("\n".join("line" for _ in range(40)))
    assert short < panel.notes_edit.height() < 40 * panel.notes_edit.fontMetrics().lineSpacing()
    repo.close()


def test_chart_properties_are_not_a_row_of_the_bar(qapp, tmp_path: Path, monkeypatch) -> None:
    """They are at the right of the chart, whatever the style of the rows."""
    for mac in (True, False):
        monkeypatch.setattr(MainWindow, "_mac_rail", staticmethod(lambda mac=mac: mac))
        repo = SqliteRepo(db_path=tmp_path / f"{mac}.dhub")
        window = MainWindow(repo, repo.db_path)
        bar = window._left_panel
        assert bar.button("chart_properties") is None
        assert "Data analysis" in bar.sections()
        window.close()
        repo.close()
