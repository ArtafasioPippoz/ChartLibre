"""Preferences > Packages: the list of packs, the switches written at Save, trust asked once, add, remove,
the libraries, the manual page and the demos of a pack."""
from __future__ import annotations

import pandas as pd
import pytest
from PySide6.QtCore import Qt

from app.utils import packs
from app.widgets import packs_panel
from app.widgets.packs_panel import PacksPanel
from test_packs import folders, make_pack  # noqa: F401 - the fixture


def check(panel: PacksPanel, row: int, on: bool) -> None:
    panel.list.item(row).setCheckState(Qt.CheckState.Checked if on else Qt.CheckState.Unchecked)


def test_a_switch_is_written_at_save_not_before(qapp, folders):
    make_pack(packs.BUILTIN_DIR, manifest={"default": True, "version": "1.0", "description": "Readers."})
    panel = PacksPanel()
    item = panel.list.item(0)
    assert item.text().splitlines() == ["Lab pack  1.0", "Adds: file readers (1)"]
    assert item.checkState() == Qt.CheckState.Checked
    assert not panel.restart_needed()
    check(panel, 0, False)
    assert packs.is_switched_on(packs.find()[0]) and panel.restart_needed()
    panel.save()
    assert not panel.restart_needed()
    assert not packs.is_switched_on(packs.find()[0])


def test_the_chosen_pack_shows_its_description_and_its_example_picture(qapp, folders):
    import zipfile

    from PySide6.QtCore import QBuffer, QIODevice
    from PySide6.QtGui import QColor, QImage

    image = QImage(40, 20, QImage.Format.Format_RGB32)
    image.fill(QColor("red"))
    buffer = QBuffer()
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    image.save(buffer, "PNG")
    make_pack(packs.BUILTIN_DIR, "plain", manifest={"description": "Readers."})
    make_pack(packs.USER_DIR, "pic", manifest={"description": "With a picture."})
    with zipfile.ZipFile(packs.USER_DIR / "pic.clpack", "a") as archive:
        archive.writestr(packs.PREVIEW, bytes(buffer.data()))
    panel = PacksPanel()
    shown = {}
    for row in range(panel.list.count()):
        panel.list.setCurrentRow(row)
        pack = panel.list.item(row).data(Qt.ItemDataRole.UserRole)
        shown[pack.id] = (panel.description.text(), not panel.preview.isHidden(), not panel.detail.isHidden())
    assert shown == {"plain": ("Readers.", False, True), "pic": ("With a picture.", True, True)}


def test_a_pack_of_the_user_asks_for_trust_once_and_no_leaves_it_off(qapp, folders, monkeypatch):
    make_pack(packs.USER_DIR, manifest={"author": "A lab"})
    asked = []
    answer = [False]
    monkeypatch.setattr(packs_panel, "ask", lambda _parent, key, **fields: asked.append((key, fields)) or answer[0])
    panel = PacksPanel()
    check(panel, 0, True)
    assert asked[0][0] == "pack.trust" and asked[0][1]["author"] == "A lab"
    assert panel.list.item(0).checkState() == Qt.CheckState.Unchecked
    answer[0] = True
    check(panel, 0, True)
    check(panel, 0, False)
    check(panel, 0, True)
    assert len(asked) == 2  # accepted in this window: not asked again
    assert not packs.is_enabled(packs.find()[0])  # nothing until Save
    panel.save()
    assert packs.is_enabled(packs.find()[0])


def test_a_file_is_added_and_listed_and_a_bad_one_is_said(qapp, folders, monkeypatch, tmp_path):
    said = []
    monkeypatch.setattr(packs_panel, "show_message", lambda _parent, key, **fields: said.append((key, fields)))
    monkeypatch.setattr(packs_panel, "ask", lambda *_args, **_fields: True)
    panel = PacksPanel()
    assert panel.list.count() == 0 and not panel.empty_note.isHidden()
    bad = tmp_path / "bad.clpack"
    bad.write_text("no zip")
    panel.add_file(bad)
    assert said[0][0] == "pack.not_added" and panel.list.count() == 0
    panel.add_file(make_pack(tmp_path / "downloads"))
    assert panel.list.count() == 1 and (packs.USER_DIR / "lab.clpack").is_file()
    assert panel.restart_needed()


def test_a_pack_that_cannot_be_used_has_no_check_box_and_says_why(qapp, folders):
    make_pack(packs.BUILTIN_DIR, manifest={"needs_app": "99.0"})
    panel = PacksPanel()
    item = panel.list.item(0)
    assert "needs ChartLibre 99.0" in item.text()
    assert not item.flags() & Qt.ItemFlag.ItemIsUserCheckable


def test_remove_is_for_the_users_packs_and_asks_first(qapp, folders, monkeypatch):
    make_pack(packs.BUILTIN_DIR, "ours")
    make_pack(packs.USER_DIR, "theirs")
    answer = [False]
    monkeypatch.setattr(packs_panel, "ask", lambda *_a, **_k: answer[0])
    panel = PacksPanel()
    panel.list.setCurrentRow(0)
    assert not panel.remove_button.isEnabled()
    panel.list.setCurrentRow(1)
    panel.remove_button.click()
    assert panel.list.count() == 2 and not panel.restart_needed()
    answer[0] = True
    panel.remove_button.click()
    assert [pack.id for pack in packs.find()] == ["ours"] and panel.restart_needed()


def test_the_libraries_a_pack_lacks_are_installed_from_its_row(qapp, folders, monkeypatch):
    make_pack(packs.BUILTIN_DIR, manifest={"packages": ["no-such-library"]})
    tried, said = [], []
    failure = ["no wheel"]
    monkeypatch.setattr(packs, "install_libraries", lambda names, on_step=None: tried.append(names) or failure[0])
    monkeypatch.setattr(packs_panel, "show_message", lambda _parent, key, **fields: said.append(key))
    panel = PacksPanel()
    panel.list.setCurrentRow(0)
    assert panel.install_button.isEnabled()
    panel.install_button.click()
    assert tried == [["no-such-library"]] and said == ["pack.libraries_failed"] and not panel.restart_needed()
    failure[0] = ""
    panel.install_button.click()
    assert said == ["pack.libraries_failed"] and panel.restart_needed()


def test_a_packs_manual_page_and_folder(qapp, folders):
    import zipfile

    from PySide6.QtWidgets import QTextBrowser

    make_pack(packs.BUILTIN_DIR, "plain")
    make_pack(packs.USER_DIR, "written")
    with zipfile.ZipFile(packs.USER_DIR / "written.clpack", "a") as archive:
        archive.writestr(packs.DOC, "# Lab readers\n\nWhat they read.")
    panel = PacksPanel()
    assert panel.folder_to_open() == packs.USER_DIR  # none chosen
    panel.list.setCurrentRow(0)
    assert panel.doc_button.isHidden() and panel.folder_to_open() == packs.BUILTIN_DIR
    panel.list.setCurrentRow(1)
    assert not panel.doc_button.isHidden()
    window = panel.doc_window(packs.find()[1])
    assert "What they read." in window.findChild(QTextBrowser).toPlainText()


def test_a_packs_demo_is_listed_with_the_demos(folders, tmp_path):
    from app.data.demos import copy_demo_project, demo_projects
    from app.data.sqlite_repo import SqliteRepo

    make_pack(packs.BUILTIN_DIR, manifest={"default": True})
    project = tmp_path / "Lab demo.dhub"
    repo = SqliteRepo(db_path=project)
    repo.import_dataframe(pd.DataFrame({"x": [1, 2]}), table_name="t", normalize_columns=False)
    repo.close()
    import zipfile

    with zipfile.ZipFile(packs.BUILTIN_DIR / "lab.clpack", "a") as archive:
        archive.write(project, "demo/Lab demo.dhub")
    assert "Lab demo" not in [demo.file_name for demo in demo_projects()]
    packs.sync()
    demo = next(demo for demo in demo_projects() if demo.file_name == "Lab demo")
    assert copy_demo_project(demo, tmp_path / "copy" / "Lab demo.dhub").is_file()
    packs.set_switched_on("lab", False)
    packs.sync()
    assert "Lab demo" not in [demo.file_name for demo in demo_projects()]


def test_the_settings_window_has_the_page_and_fits_a_laptop(qapp, folders):
    from app.dialogs.settings_dialog import SettingsDialog

    for index in range(6):
        make_pack(packs.BUILTIN_DIR, f"pack{index}", manifest={"default": True, "description": "Words. " * 12})
    dialog = SettingsDialog()
    try:
        names = [dialog._sidebar.item(row).text() for row in range(dialog._sidebar.count())]
        assert "Packages" in names
        dialog._sidebar.setCurrentRow(names.index("Packages"))
        dialog.show()
        qapp.processEvents()
        assert dialog.width() <= 1280 and dialog.height() <= 720
        assert dialog._packs_panel.list.count() == 6
    finally:
        dialog.close()
