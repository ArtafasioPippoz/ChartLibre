"""CyclerButton: the style's property cycle in a property table - its colours side by side, and a click that opens
the cycler editor (app.dialogs.cycler_editor_dialog) on it."""
from __future__ import annotations

import shiboken6
from matplotlib.colors import to_hex
from PySide6.QtCore import Signal
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QPushButton, QWidget

from app.styles.prop_cycle import parse_cycler_text
from app.utils.i18n import _
from app.widgets.drop_down_controls.color_combo import cycle_swatch_icon

#: How many of the cycle's colours its icon shows: more would be slivers too thin to tell apart.
_ICON_COLOURS = 6


def cycle_preview_icon(text: str) -> QIcon:
    """The colours of a cycle written as text, side by side; an empty icon when it has none or does not read."""
    cyc = parse_cycler_text(text) if (text or "").strip() else None
    if cyc is None:
        return QIcon()
    colours: list[str] = []
    for colour in cyc.by_key().get("color", [])[:_ICON_COLOURS]:
        try:
            colours.append(to_hex(colour))
        except ValueError:
            continue
    return cycle_swatch_icon(tuple(colours)) if colours else QIcon()


class CyclerButton(QPushButton):
    """A cycle's colours and the button that edits it; ``cycleChanged`` carries the new text."""

    cycleChanged = Signal(str)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._text = ""
        self.clicked.connect(self.open_editor)
        self._refresh()

    def cycle_text(self) -> str:
        return self._text

    def set_cycle_text(self, text: str) -> None:
        self._text = (text or "").strip()
        self._refresh()

    def open_editor(self) -> None:
        """The cycler editor on the cycle; OK keeps what it made, Cancel goes back."""
        from app.dialogs.cycler_editor_dialog import CyclerEditorDialog

        dialog = CyclerEditorDialog(self._text, self)
        accepted = dialog.exec()
        if not shiboken6.isValid(self) or not shiboken6.isValid(dialog):
            return  # the cell's editor went while the dialog was open: nothing left to set
        text = dialog.cycle_text()
        dialog.deleteLater()
        if accepted and text != self._text:
            self.set_cycle_text(text)
            self.cycleChanged.emit(text)

    def _refresh(self) -> None:
        self.setIcon(cycle_preview_icon(self._text))
        self.setText(_("Edit…"))
        self.setToolTip(_("The colours, line styles and markers the series take in turn: edit them as a table"))
