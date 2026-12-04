"""The first start asks which extension packs to switch on (app.utils.packs).

Asked once, before any plugin family is scanned, so the answer applies to this very start. Someone who has
used ChartLibre already (a project remembered, or a switch set in Preferences) is not asked.
"""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QLabel, QPushButton, QWidget

from app import APP_NAME
from app.dialogs.two_panels_dialog_base import PanelDialog
from app.utils.config import WORKPAD_NAVIGATION_KEY, get_value, set_value
from app.utils.i18n import tr
from app.widgets.packs_panel import PacksPanel
from app.utils import packs

#: user.json: the question has been answered, whatever the answer.
ASKED_KEY = "packs_asked"
#: Proposed unticked: the assistant is under development and off by default (app.utils.assistant).
PROPOSED_OFF = ("assistant_providers",)


def is_needed() -> bool:
    """A first start, with at least one pack to choose."""
    if get_value(ASKED_KEY, False) or get_value(packs.STATE_KEY) or get_value("last_database") is not None:
        return False
    return any(not pack.error for pack in packs.find())


class FirstRunPacksDialog(PanelDialog):
    """The packs with a check box each, as Preferences > Packages lists them. Closing it keeps what is ticked."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent, title=APP_NAME, size=None)
        words = QLabel(tr("Which extension packs should be enabled? Each adds analyses, chart types or file "
                          "readers. You can change this at any time in Preferences, under Packages."), self)
        words.setWordWrap(True)
        self.body_layout.addWidget(words)
        self.panel = PacksPanel(self)
        self.body_layout.addWidget(self.panel, 1)
        for row in range(self.panel.list.count()):
            item = self.panel.list.item(row)
            if item.data(Qt.ItemDataRole.UserRole).id in PROPOSED_OFF:
                item.setCheckState(Qt.CheckState.Unchecked)
        go = QPushButton(tr("Continue"), self)
        go.setDefault(True)
        go.clicked.connect(self.accept)
        self.action_row.addWidget(go)
        self.resize(720, 620)

    def done(self, result: int) -> None:  # Continue, Escape and the window's close button alike
        self.panel.save()
        set_value(ASKED_KEY, True)
        super().done(result)


def ask_if_first_run() -> bool:
    """Show the question when this is a first start; True when it was shown."""
    if not is_needed():
        return False
    set_value(WORKPAD_NAVIGATION_KEY, False)  # a first install starts without the SymPy workpad
    FirstRunPacksDialog().exec()
    return True
