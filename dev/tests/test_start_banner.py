"""The window shown while ChartLibre loads (app.widgets.start_banner)."""
from __future__ import annotations

import importlib
import sys

from PySide6.QtCore import QTimer

from app.widgets import start_banner


def test_qt_gets_its_turns_during_an_import(qapp, tmp_path, monkeypatch) -> None:
    (tmp_path / "banner_probe_module.py").write_text("VALUE = 1\n")
    monkeypatch.syspath_prepend(tmp_path)
    monkeypatch.setattr(start_banner, "TURN_S", 0.0)
    banner = start_banner.StartBanner(first_start=True)
    banner.start()
    try:
        turns: list[int] = []
        QTimer.singleShot(0, lambda: turns.append(1))
        assert importlib.import_module("banner_probe_module").VALUE == 1
        assert banner.isVisible() and turns
    finally:
        banner.stop()
    assert not banner.isVisible() and banner._finder not in sys.meta_path


def test_it_comes_back_after_the_first_question(qapp) -> None:
    banner = start_banner.StartBanner(first_start=False)
    for _turn in range(2):
        banner.start()
        banner.start()  # twice is once
        assert sys.meta_path.count(banner._finder) == 1
        banner.stop()
    assert banner._finder not in sys.meta_path


def test_the_first_start_is_the_one_with_nothing_compiled(monkeypatch, tmp_path) -> None:
    monkeypatch.setattr(sys, "pycache_prefix", str(tmp_path))
    assert start_banner.is_first_start()
    from importlib.util import cache_from_source
    from pathlib import Path

    compiled = Path(cache_from_source(str(Path(start_banner.__file__).parents[1] / "main_window" / "main_window.py")))
    compiled.parent.mkdir(parents=True)
    compiled.touch()
    assert not start_banner.is_first_start()


def test_the_message_fits_the_window(qapp) -> None:
    banner = start_banner.StartBanner(first_start=True)
    assert banner.message.text() and banner.height() < 400


def test_qt_gets_its_turns_while_the_fonts_are_listed(qapp, monkeypatch) -> None:
    real = start_banner.subprocess.Popen
    monkeypatch.setattr(start_banner.subprocess, "Popen",
                        lambda command, **options: real([sys.executable, "-c", "import time; time.sleep(0.3)"], **options))
    turns: list[int] = []
    timer = QTimer()
    timer.timeout.connect(lambda: turns.append(1))
    timer.start(20)
    start_banner.prepare_fonts()
    assert len(turns) > 3


def test_fonts_that_take_too_long_are_left_to_matplotlib(qapp, monkeypatch) -> None:
    made = []
    real = start_banner.subprocess.Popen

    def slow(command, **options):
        made.append(real([sys.executable, "-c", "import time; time.sleep(60)"], **options))
        return made[-1]

    monkeypatch.setattr(start_banner.subprocess, "Popen", slow)
    monkeypatch.setattr(start_banner, "FONTS_TIMEOUT_S", 0.1)
    start_banner.prepare_fonts()
    assert made[0].poll() is not None
