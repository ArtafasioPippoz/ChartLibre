"""H-10: a titled frame can open and close from its title."""
from __future__ import annotations

from pathlib import Path

import pandas as pd
from PySide6.QtCore import QEvent, QPointF, Qt
from PySide6.QtGui import QMouseEvent
from PySide6.QtWidgets import QApplication, QWidget

from app.styles.style import TitledCard


def test_a_collapsible_card_opens_and_closes_from_its_arrow_and_its_title(qapp) -> None:
    host = QWidget()
    card = TitledCard(host, "More options", collapsible=True, collapsed=True)
    host.show()
    qapp.processEvents()
    assert card.collapsed and not card.card.isVisibleTo(host)
    assert not card.disclosure.isChecked() and not card.disclosure.icon().isNull()
    card.disclosure.click()
    assert not card.collapsed and card.disclosure.isChecked()
    release = QMouseEvent(QEvent.Type.MouseButtonRelease, QPointF(2, 2), QPointF(2, 2),
                          Qt.MouseButton.LeftButton, Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier)
    QApplication.sendEvent(card.title_label, release)
    assert card.collapsed
    plain = TitledCard(host, "Always open")
    assert plain.disclosure is None and not plain.collapsed
    host.close()
