"""Markers kept by name in the project (__markers__) and the option box's Saved choice."""
from __future__ import annotations

import pytest
from PySide6.QtWidgets import QInputDialog, QMessageBox

from app.data.sqlite_repo import SqliteRepo
from app.widgets.chart_properties.series_style_editors import LineStyleEditor, MarkerStyleEditor
from app.widgets.drop_down_controls.style_chooser import CUSTOM, PATH, SAVED, SHAPE, STANDARD

ARROW = "M50,5 L85,95 L50,75 L15,95 Z"
HEXAGON = "(6, 0, 0)"


def test_save_replace_remove_and_undo(repo) -> None:
    assert repo.saved_markers() == {}
    assert repo.save_marker(" arrow ", ARROW) == "arrow"
    repo.save_marker("Bee", HEXAGON)
    assert list(repo.saved_markers().items()) == [("arrow", ARROW), ("Bee", HEXAGON)]
    repo.save_marker("Bee", "★")
    assert repo.saved_markers()["Bee"] == "★"
    repo.undo_last()
    assert repo.saved_markers()["Bee"] == HEXAGON
    assert repo.remove_marker("Bee") and not repo.remove_marker("Bee")
    repo.undo_last()
    assert set(repo.saved_markers()) == {"arrow", "Bee"}
    assert "__markers__" not in repo.list_table_names()
    for name, marker in (("", ARROW), ("x", "  ")):
        with pytest.raises(ValueError):
            repo.save_marker(name, marker)


def test_the_first_save_can_be_undone(repo) -> None:
    repo.save_marker("arrow", ARROW)
    repo.undo_last()
    assert repo.saved_markers() == {}


def test_a_saved_marker_is_reloaded_with_the_project(tmp_db_path) -> None:
    first = SqliteRepo(db_path=tmp_db_path)
    first.save_marker("arrow", ARROW)
    first.close()
    again = SqliteRepo(db_path=tmp_db_path)
    assert again.saved_markers() == {"arrow": ARROW}
    again.close()


def _answer(monkeypatch, name: str, *, ok: bool = True) -> None:
    monkeypatch.setattr(QInputDialog, "getText", staticmethod(lambda *a, **k: (name, ok)))


def test_save_is_offered_for_a_marker_of_ones_own(qapp, repo) -> None:
    editor = MarkerStyleEditor(repo=lambda: repo)
    chooser = editor.chooser
    editor.load({"marker": "o"})
    assert chooser.save_button.isHidden()  # a standard one needs no keeping
    editor.load({"marker": ARROW})
    assert chooser._buttons[PATH].isChecked()
    assert not chooser.save_button.isHidden() and chooser.save_button.isEnabled()
    chooser._buttons[CUSTOM].setChecked(True)
    editor.load({"marker": "o"})
    assert chooser.save_button.isHidden()


def test_saving_choosing_and_removing(qapp, repo, monkeypatch) -> None:
    editor = MarkerStyleEditor(repo=lambda: repo)
    chooser = editor.chooser
    editor.load({"marker": ARROW})
    _answer(monkeypatch, "", ok=False)
    chooser.save_button.click()
    assert repo.saved_markers() == {}
    _answer(monkeypatch, "arrow")
    chooser.save_button.click()
    chooser._buttons[SHAPE].setChecked(True)
    _answer(monkeypatch, "star")
    chooser.save_button.click()
    assert repo.saved_markers() == {"arrow": ARROW, "star": "(5, 1, 0)"}

    editor.load({"marker": "o"})
    chooser._buttons[SAVED].setChecked(True)
    assert chooser.save_button.isHidden()
    assert editor.values()["marker"] == ARROW  # the first of the list
    index = chooser.saved_list.findText("star")
    chooser.saved_list.setCurrentIndex(index)
    chooser.saved_list.activated.emit(index)
    assert editor.values()["marker"] == "(5, 1, 0)"
    chooser.sync()
    assert chooser._buttons[SAVED].isChecked()  # picked there, it stays there
    chooser.remove_button.click()
    assert repo.saved_markers() == {"arrow": ARROW}
    assert editor.values()["marker"] == "(5, 1, 0)"  # the series keeps its marker
    chooser.sync()
    assert chooser._buttons[SHAPE].isChecked()


def test_replacing_a_name_asks_first(qapp, repo, monkeypatch) -> None:
    repo.save_marker("mine", "★")
    editor = MarkerStyleEditor(repo=lambda: repo)
    editor.load({"marker": ARROW})
    _answer(monkeypatch, "mine")
    answer = [QMessageBox.StandardButton.No]
    monkeypatch.setattr(QMessageBox, "question", staticmethod(lambda *a, **k: answer[0]))
    editor.chooser.save_button.click()
    assert repo.saved_markers() == {"mine": "★"}
    answer[0] = QMessageBox.StandardButton.Yes
    editor.chooser.save_button.click()
    assert repo.saved_markers() == {"mine": ARROW}


def test_save_takes_what_was_just_typed(qapp, repo, monkeypatch) -> None:
    editor = MarkerStyleEditor(repo=lambda: repo)
    chooser = editor.chooser
    editor.load({"marker": "★"})
    chooser._buttons[CUSTOM].setChecked(True)
    chooser._text.setText("(7, 1, 0)")  # no Return, and the pause after typing not over
    _answer(monkeypatch, "seven")
    chooser.save_button.click()
    assert repo.saved_markers() == {"seven": "(7, 1, 0)"}


def test_an_empty_list_changes_nothing(qapp, repo) -> None:
    editor = MarkerStyleEditor(repo=lambda: repo)
    editor.load({"marker": "o"})
    editor.chooser._buttons[SAVED].setChecked(True)
    assert editor.values()["marker"] == "o"
    assert not editor.chooser.saved_list.isEnabled() and not editor.chooser.remove_button.isEnabled()
    editor.chooser._buttons[STANDARD].setChecked(True)


def test_lines_and_editors_with_no_project_have_no_saved_choice(qapp) -> None:
    for editor in (LineStyleEditor(), MarkerStyleEditor()):
        assert SAVED not in editor.chooser._buttons and editor.chooser.save_button.isHidden()
