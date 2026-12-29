"""SQL workpad, in ChartLibre Developer: SQL on a project file, writing on a copy until Apply.

It was a page of the app's rail; it is a tool for people who write SQL against the project's own tables, so it
lives here, where a project file is picked (the same SqlWorkpadPanel and SqlSession as before).
"""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QSize
from PySide6.QtWidgets import QWidget

from app.widgets.sql_workpad_panel import SqlWorkpadPanel
from dev.developer.project_dialog import ProjectDialog


class SqlWorkpadDialog(ProjectDialog):
    """Pick a project, then run SQL on it; Apply keeps the changes, closing throws the copy away."""

    def __init__(self, parent: QWidget | None = None, path: Path | None = None) -> None:
        super().__init__(parent, "SQL workpad", QSize(760, 680))
        self.panel = SqlWorkpadPanel(self, repo=lambda: self._repo)
        self.body.addWidget(self.panel, 1)
        if path is not None:
            self.open_project(path)

    def _choose(self) -> None:
        if not self.panel.running:  # the window answers Stop while a statement runs, and nothing else
            super()._choose()

    def _close_project(self) -> None:
        self.panel.discard()  # its copy, never kept unasked
        super()._close_project()

    def done(self, result: int) -> None:  # noqa: N802 - Qt's name
        if self.panel.running:  # a statement is running: stopped first, the window closes at the next try
            self.panel.stop()
            return
        super().done(result)
