"""Project tables: every table of a project file - the app's own "__...__" ones too - with a preview of its rows.

This was the Database Info list in the app's Project panel; a person using the app has the Tables page, and only
somebody working on the code wants the inventory with the internal tables, so it lives here. Read-only: the file
is opened as any project is (its undo store and WAL files are made and removed as usual).
"""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QSize, Qt
from PySide6.QtWidgets import QLabel, QSplitter, QTableWidget, QTableWidgetItem, QWidget

from app.data.sqlite_repo import SqliteRepo
from app.styles.style import TitledCard
from app.widgets.sf_widgets import mark_banded
from app.widgets.table_preview import style_data_table
from dev.developer.project_dialog import ProjectDialog

from libreui.widgets.data_table import data_table

PREVIEW_ROWS = 200


class TablesInventoryDialog(ProjectDialog):
    """Pick a project, see its tables (rows, link) and the first rows of the one selected."""

    def __init__(self, parent: QWidget | None = None, path: Path | None = None) -> None:
        super().__init__(parent, "Project tables", QSize(960, 600))
        splitter = QSplitter(Qt.Orientation.Horizontal, self)

        self.tables = data_table(["Table", "Rows", "Linked"], parent=self)
        mark_banded(self.tables)
        self.tables.itemSelectionChanged.connect(self._show_preview)
        splitter.addWidget(self._card("Tables", self.tables))

        self.preview = QTableWidget(0, 0, self)
        self.preview.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        style_data_table(self.preview)  # as the Data page's table
        self.caption = QLabel("", self)
        self.caption.setProperty("muted", True)
        splitter.addWidget(self._card("Rows", self.preview, self.caption))
        splitter.setStretchFactor(1, 1)
        splitter.setSizes([320, 620])
        self.body.addWidget(splitter, 1)
        if path is not None:
            self.open_project(path)

    def _card(self, title: str, *widgets: QWidget) -> TitledCard:
        """A frame that fills its side, the first of *widgets* taking the height."""
        titled = TitledCard(self, title)
        titled.layout().setStretchFactor(titled.card, 1)
        for widget in widgets:
            titled.card.layout().addWidget(widget)
        titled.card.layout().setStretchFactor(widgets[0], 1)
        return titled

    def show_project(self, repo: SqliteRepo) -> None:
        """The tables of the project just opened."""
        frame = repo.list_user_tables(include_internal=True)
        records = frame.to_dict("records")
        self.tables.setRowCount(len(records))
        for row, record in enumerate(records):
            name = str(record.get("Table", ""))
            self.tables.setItem(row, 0, QTableWidgetItem(name))
            rows_item = QTableWidgetItem(f"{repo.row_count(name):,}")
            rows_item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            self.tables.setItem(row, 1, rows_item)
            self.tables.setItem(row, 2, QTableWidgetItem("Yes" if record.get("has_link") else ""))
        if records:
            self.tables.selectRow(0)

    def _show_preview(self) -> None:
        row = self.tables.currentRow()
        item = self.tables.item(row, 0) if row >= 0 else None
        if item is None or self._repo is None:
            return
        name = item.text()
        frame = self._repo.query_df(f'SELECT * FROM "{name}" LIMIT {PREVIEW_ROWS}')
        self.preview.setRowCount(len(frame.index))
        self.preview.setColumnCount(len(frame.columns))
        self.preview.setHorizontalHeaderLabels([str(column) for column in frame.columns])
        for r, values in enumerate(frame.itertuples(index=False)):
            for c, value in enumerate(values):
                self.preview.setItem(r, c, QTableWidgetItem("" if value is None else str(value)))
        total = self._repo.row_count(name)
        self.caption.setText(f"{name}: the first {len(frame.index):,} of {total:,} rows")
