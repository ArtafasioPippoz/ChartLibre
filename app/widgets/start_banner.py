"""The small window shown while ChartLibre loads.

The first start after an installation compiles every module and, on Windows, waits for the antivirus to read each
file: many seconds with nothing on screen, or a window that does not answer. The banner says what is happening and
keeps answering the system: while it is up, each import lets Qt handle its events first. On the main thread, as
imports must be (app/utils/warm_up.py).
"""
from __future__ import annotations

import importlib.util
import subprocess
import sys
import time
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QLabel, QProgressBar, QVBoxLayout, QWidget

from app import APP_NAME
from app.utils.i18n import tr
from app.utils.logger import applogger

#: Seconds between two turns of the event loop during the imports.
TURN_S: float = 0.05
#: Seconds given to the list of fonts; past them Matplotlib makes it itself, when it is imported.
FONTS_TIMEOUT_S: float = 120.0


def is_first_start() -> bool:
    """Whether Python has still to compile the application: nothing was opened since it was installed."""
    window = Path(__file__).resolve().parents[1] / "main_window" / "main_window.py"
    try:
        return not Path(importlib.util.cache_from_source(str(window))).exists()
    except NotImplementedError:  # this Python keeps no compiled files
        return False


def prepare_fonts() -> None:
    """Have Matplotlib's list of the computer's fonts made by a process of its own, with Qt answering meanwhile.

    Made once and kept in Matplotlib's cache. It is one long step, 12 s on a Mac, that no import interrupts.
    """
    try:
        process = subprocess.Popen([sys.executable, "-c", "import matplotlib.font_manager"],
                                   stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                   creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except OSError as exc:
        applogger.debug("The list of fonts is left to Matplotlib's import: %s", exc)
        return
    deadline = time.monotonic() + FONTS_TIMEOUT_S
    while process.poll() is None:
        if time.monotonic() > deadline:
            process.kill()
            process.wait()
            return
        QApplication.processEvents()
        time.sleep(0.02)


class _TurnOnImport:
    """An import finder that finds nothing: it only gives Qt a turn, at most every TURN_S."""

    def __init__(self) -> None:
        self._last = 0.0
        self._busy = False

    def find_spec(self, name: str, path=None, target=None) -> None:
        # Not in the middle of PySide6's own imports: a repaint may need the very type being made.
        if self._busy or name.startswith(("PySide6", "shiboken6")) or time.monotonic() - self._last < TURN_S:
            return None
        self._busy = True
        try:
            QApplication.processEvents()
        finally:
            self._busy = False
            self._last = time.monotonic()
        return None


class StartBanner(QWidget):
    """The application's name, a line of text and a moving bar; there is nothing to click."""

    def __init__(self, first_start: bool) -> None:
        super().__init__(None, Qt.WindowType.Window | Qt.WindowType.FramelessWindowHint)
        self.setAttribute(Qt.WidgetAttribute.WA_QuitOnClose, False)
        self.setWindowTitle(APP_NAME)
        name = QLabel(APP_NAME, self)
        font = name.font()
        font.setPointSizeF(font.pointSizeF() * 1.8)
        font.setBold(True)
        name.setFont(font)
        self.message = QLabel(self)
        self.message.setWordWrap(True)
        bar = QProgressBar(self)
        bar.setRange(0, 0)
        bar.setTextVisible(False)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(28, 24, 28, 24)
        layout.setSpacing(12)
        for widget in (name, self.message, bar):
            layout.addWidget(widget)
        self.setFixedWidth(420)
        self._finder = _TurnOnImport()
        self.message.setText(
            tr("Preparing ChartLibre for its first start. This can take a minute; the next starts are quicker.")
            if first_start else tr("Starting…"))
        self.adjustSize()

    def start(self) -> None:
        """Show the banner in the middle of the screen, and keep it alive during the imports."""
        screen = QApplication.primaryScreen()
        if screen is not None:
            self.move(screen.availableGeometry().center() - self.rect().center())
        self.show()
        QApplication.processEvents()
        if self._finder not in sys.meta_path:
            sys.meta_path.insert(0, self._finder)

    def stop(self) -> None:
        """Take the banner away; start() brings it back."""
        if self._finder in sys.meta_path:
            sys.meta_path.remove(self._finder)
        self.hide()
