"""Help > Check for Updates: is there a newer ChartLibre, what is new in it, and Update.

The check and the download run off the GUI thread (app.utils.background); this only shows where they are.
Update downloads and checks the new version while ChartLibre is still open, asks the main window to close
(so an unsaved project is asked about as at any quit), and only then starts the helper that puts the new
files in place - app.utils.updates says how, for each way ChartLibre can be installed.
"""
from __future__ import annotations

from PySide6.QtCore import Qt, Signal, Slot
from PySide6.QtWidgets import QApplication, QLabel, QProgressBar, QTextBrowser, QWidget

from app import APP_NAME, APP_VERSION
from app.dialogs.two_panels_dialog_base import PanelDialog
from app.styles.style import load_icon
from app.utils import updates
from app.utils.background import BackgroundTask
from app.utils.i18n import tr
from app.utils.logger import applogger

#: The dialog's largest size: it must fit a 1280 x 720 screen with the title bar and the Dock or taskbar.
MAX_WIDTH, MAX_HEIGHT = 640, 520


class UpdateDialog(PanelDialog):
    """The latest version on GitHub against this one, its release notes, and Update."""

    _progress = Signal(int, int)

    def __init__(self, parent: QWidget | None = None, release: updates.Release | None = None,
                 kind: str | None = None) -> None:
        super().__init__(parent, title=tr("Check for Updates"), icon=load_icon("check_updates"))
        self.setMaximumSize(MAX_WIDTH, MAX_HEIGHT)
        self.kind = kind or updates.install_kind()
        self.release: updates.Release | None = None
        self._task: BackgroundTask | None = None
        card = self.add_card(APP_NAME, "updateCard", stretch=1)
        layout = card.layout()
        self.status = QLabel(card)
        self.status.setWordWrap(True)
        self.status.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        layout.addWidget(self.status)
        self.notes = QTextBrowser(card)
        self.notes.setOpenExternalLinks(True)
        self.notes.setMinimumHeight(160)
        self.notes.hide()
        layout.addWidget(self.notes, 1)
        self.progress = QProgressBar(card)
        self.progress.hide()
        layout.addWidget(self.progress)
        self.kept = QLabel(tr("Your settings, your own charts, functions, styles and templates, and your packs "
                              "are kept. Projects are files of their own and are not touched."), card)
        self.kept.setWordWrap(True)
        self.kept.setProperty("muted", True)
        layout.addWidget(self.kept)
        self.update_button = self.add_action("install_update", self._update, default=True)
        self.update_button.setEnabled(False)
        self.add_action("dismiss", self.reject)
        self._progress.connect(self._show_progress)
        self.resize(MAX_WIDTH, 420)
        if release is None:
            self.check()
        else:
            self._checked(release)

    # -- the check --------------------------------------------------------
    def check(self) -> None:
        """Ask GitHub for the latest release, off the GUI thread."""
        self.status.setText(tr("Looking for a newer version on GitHub…"))
        self._run(lambda _stop: updates.fetch_latest(), self._checked)

    def _run(self, function, done) -> None:
        self._task = BackgroundTask(function)
        self._task.finished.connect(done)
        self._task.failed.connect(self._failed)
        self._task.start()

    @Slot(object)
    def _checked(self, release: updates.Release) -> None:
        self.release = release
        if not updates.is_newer(release):
            self.status.setText(tr("ChartLibre {version} is the latest version.").format(version=APP_VERSION))
            self.kept.hide()
            return
        self.status.setText(tr("ChartLibre {new} is available. You have {current}.").format(
            new=release.version, current=APP_VERSION) + "\n" + self._how())
        self.notes.setMarkdown(release.notes or tr("No release notes."))
        self.notes.show()
        self.update_button.setEnabled(True)

    def _how(self) -> str:
        """What Update will do, for this way of installing ChartLibre."""
        return {
            "git": tr("This is a copy of the repository: Update runs git pull."),
            "windows-setup": tr("Update downloads the new installer and runs it once ChartLibre has closed; "
                                "open ChartLibre again when it has finished."),
        }.get(self.kind, tr("Update downloads the new version, checks it, and installs it once ChartLibre "
                            "has closed; ChartLibre then opens again."))

    @Slot(object)
    def _failed(self, error: object) -> None:
        applogger.warning("Update: %s", error)
        self.progress.hide()
        self.status.setText(str(error) if isinstance(error, updates.UpdateFailed)
                            else tr("The update did not succeed: {error}").format(error=error))
        self.update_button.setEnabled(self.release is not None and updates.is_newer(self.release))

    # -- the update -------------------------------------------------------
    def _update(self) -> None:
        if self.release is None:
            return
        self.update_button.setEnabled(False)
        release, kind = self.release, self.kind
        if kind == "git":
            self.status.setText(tr("Running git pull…"))
            self._run(lambda _stop: updates.git_pull(), self._pulled)
            return
        self.status.setText(tr("Downloading ChartLibre {version}…").format(version=release.version))
        self.progress.setRange(0, 0)
        self.progress.show()
        self._run(lambda _stop: updates.prepare(release, kind, self._progress.emit), self._prepared)

    @Slot(int, int)
    def _show_progress(self, done: int, total: int) -> None:
        if total:
            self.progress.setRange(0, 1000)
            self.progress.setValue(int(1000 * done / total))

    @Slot(object)
    def _pulled(self, output: str) -> None:
        self.status.setText(tr("Updated. The new version is used the next time ChartLibre starts.")
                            + ("\n" + output if output else ""))

    @Slot(object)
    def _prepared(self, prepared: updates.Prepared) -> None:
        self.progress.hide()
        self.status.setText(tr("ChartLibre {version} is ready. ChartLibre now closes to install it.").format(
            version=self.release.version if self.release else ""))
        self.accept()
        window = self.parent()  # the main window, through Settings when opened from there
        while isinstance(window, QWidget) and isinstance(window.parent(), QWidget):
            window = window.parent()
        # The main window's own close: an unsaved project is asked about, and may be kept open.
        if isinstance(window, QWidget) and window.isVisible() and not window.close():
            applogger.info("Update postponed: the window was not closed.")
            return
        import os

        updates.start_helper(prepared, os.getpid())
        QApplication.quit()
