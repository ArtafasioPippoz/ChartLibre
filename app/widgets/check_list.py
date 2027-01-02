"""A scrolling list of things to tick, with buttons that tick a set of them at once (all, none, the usual ones)."""
from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from typing import Any

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QHBoxLayout, QListWidget, QListWidgetItem, QPushButton, QVBoxLayout, QWidget

#: Rows in sight; the half one says that there are more.
ROWS_SHOWN = 6.5


class CheckList(QWidget):
    """*choices* are (label, value) pairs; *presets* (button, values) pairs. Words come translated."""

    changed = Signal()

    def __init__(self, choices: Sequence[tuple[str, Any]], parent: QWidget | None = None, *,
                 presets: Sequence[tuple[str, Sequence[Any]]] = (), tooltips: Mapping[Any, str] | None = None) -> None:
        super().__init__(parent)
        column = QVBoxLayout(self)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(6)
        self.list = QListWidget(self)
        self.list.setSelectionMode(QListWidget.SelectionMode.NoSelection)
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        for label, value in choices:
            item = QListWidgetItem(label, self.list)
            item.setData(Qt.ItemDataRole.UserRole, value)
            item.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsUserCheckable)
            item.setCheckState(Qt.CheckState.Unchecked)
            item.setToolTip((tooltips or {}).get(value, "") or label)
        row = max(self.list.sizeHintForRow(0), 18)
        self.list.setFixedHeight(round(row * min(ROWS_SHOWN, len(choices))) + 2 * self.list.frameWidth())
        column.addWidget(self.list)
        buttons = QHBoxLayout()
        buttons.setSpacing(6)
        self.buttons: list[QPushButton] = []
        for label, values in presets:
            button = QPushButton(label, self)
            button.setAutoDefault(False)
            button.clicked.connect(lambda _checked=False, ticked=tuple(values): self._tick(ticked))
            buttons.addWidget(button)
            self.buttons.append(button)
        buttons.addStretch(1)
        column.addLayout(buttons)
        self.list.itemChanged.connect(lambda _item: self.changed.emit())

    def _items(self) -> list[QListWidgetItem]:
        return [self.list.item(row) for row in range(self.list.count())]

    def value(self) -> list[Any]:
        """The values ticked, in the list's order."""
        return [item.data(Qt.ItemDataRole.UserRole) for item in self._items()
                if item.checkState() == Qt.CheckState.Checked]

    def set_value(self, values: Iterable[Any]) -> None:
        """Tick *values* and nothing else, saying nothing."""
        wanted = set(values)
        blocked = self.list.blockSignals(True)
        for item in self._items():
            ticked = item.data(Qt.ItemDataRole.UserRole) in wanted
            item.setCheckState(Qt.CheckState.Checked if ticked else Qt.CheckState.Unchecked)
        self.list.blockSignals(blocked)
        self.list.viewport().update()

    def _tick(self, values: Sequence[Any]) -> None:
        before = self.value()
        self.set_value(values)
        if self.value() != before:
            self.changed.emit()  # once, not once a row
