"""The first start's question about the extension packs (app.dialogs.first_run_packs_dialog)."""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

from app.dialogs import first_run_packs_dialog as first_run
from app.utils import packs

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture
def settings(monkeypatch) -> dict:
    stored: dict = {}
    for module in (first_run, packs):
        monkeypatch.setattr(module, "get_value", lambda name, default=None: stored.get(name, default))
        monkeypatch.setattr(module, "set_value", stored.__setitem__)
    return stored


@pytest.mark.parametrize("used", [{"packs_asked": True}, {"packs": {"medicine": False}}, {"last_database": ""}])
def test_someone_who_has_used_it_is_not_asked(settings, used) -> None:
    settings.update(used)
    assert not first_run.is_needed()


def test_a_first_start_is_asked_once_and_keeps_the_switches(qapp, settings) -> None:
    from PySide6.QtCore import Qt

    assert first_run.is_needed()
    dialog = first_run.FirstRunPacksDialog()
    items = {dialog.panel.list.item(row).data(Qt.ItemDataRole.UserRole).id: dialog.panel.list.item(row)
             for row in range(dialog.panel.list.count())}
    assert items["assistant_providers"].checkState() == Qt.CheckState.Unchecked
    items["medicine"].setCheckState(Qt.CheckState.Unchecked)
    assert dialog.minimumSizeHint().height() <= 720
    dialog.reject()  # closing keeps what is ticked
    assert settings["packs"] == {"assistant_providers": False, "medicine": False} and not first_run.is_needed()


def test_nothing_scans_the_plugins_before_the_question() -> None:
    """ChartLibre.py asks before the packs are installed: its imports must not reach a scanner."""
    code = ("import sys, ChartLibre, app.dialogs.first_run_packs_dialog; "
            "print([m for m in sys.modules if m.startswith('app.scanners') or m.startswith('app.main_window')])")
    done = subprocess.run([sys.executable, "-c", code], cwd=ROOT, capture_output=True, text=True, check=True)
    assert done.stdout.strip().splitlines()[-1] == "[]"


def test_a_first_install_starts_without_the_sympy_workpad(settings, monkeypatch) -> None:
    from app.utils import config

    monkeypatch.setattr(first_run.FirstRunPacksDialog, "exec", lambda self: 0)
    monkeypatch.setattr(config, "get_value", lambda name, default=None: settings.get(name, default))
    assert config.workpad_in_navigation()  # someone who had ChartLibre before keeps it
    assert first_run.ask_if_first_run() and not config.workpad_in_navigation()
