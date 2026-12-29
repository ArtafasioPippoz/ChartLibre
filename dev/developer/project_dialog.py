"""The window of a developer tool that works on one project file: Open project..., the file's path, the tool."""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QSize
from PySide6.QtWidgets import QFileDialog, QHBoxLayout, QLabel, QWidget

from app.data.sqlite_repo import SqliteRepo
from app.styles.style import create_action_button, load_icon

from libreui.dialogs.card_dialog import CardDialog  # after app.styles, which connects the package


class ProjectDialog(CardDialog):
    """Pick a project; a subclass fills ``body`` and says what to do with the project in :meth:`show_project`."""

    def __init__(self, parent: QWidget | None, title: str, size: QSize) -> None:
        super().__init__(parent, title, size)
        self._repo: SqliteRepo | None = None
        top = QHBoxLayout()
        create_action_button(parent=self, action_id="open", action=self._choose, layout=top,
                             presentation=(load_icon("open"), "Open project...", "Work on another project file"))
        self.path_label = QLabel("No project open", self)
        self.path_label.setProperty("muted", True)
        top.addWidget(self.path_label, 1)
        self.body.addLayout(top)

    def _choose(self) -> None:
        name, _filter = QFileDialog.getOpenFileName(self, "Open a project", str(Path.home()), "Projects (*.dhub)")
        if name:
            self.open_project(Path(name))

    def open_project(self, path: Path) -> None:
        """Work on the project file *path*, the previous one closed."""
        self._close_project()
        self._repo = SqliteRepo(db_path=Path(path))
        self.path_label.setText(str(path))
        self.show_project(self._repo)

    def show_project(self, repo: SqliteRepo) -> None:
        """What a subclass shows of the project just opened."""

    def _close_project(self) -> None:
        if self._repo is not None:
            self._repo.close()
            self._repo = None

    def done(self, result: int) -> None:  # noqa: N802 - Qt's name
        self._close_project()
        super().done(result)
