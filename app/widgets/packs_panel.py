"""Preferences > Packages: the extension packs, each switched on or off (app.utils.packs)."""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QDesktopServices, QPixmap
from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QProgressDialog,
    QPushButton,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

from app.utils import packs
from app.utils.i18n import tr
from app.utils.messages import ask, show_message

#: What a pack adds, family by family, in the words of the interface.
FAMILY_WORDS = {
    "charts": "chart types",
    "data_operations": "analyses",
    "importers": "file readers",
    "functions": "fit functions",
    "ai_providers": "assistant providers",
    packs.LESSONS: "lessons",
}


def describe(pack: packs.Pack) -> str:
    """The lines of a pack's row: its name and version, what it adds or what is wrong (what it is: the detail below)."""
    lines = [f"{tr(pack.name)}  {pack.version}".rstrip()]
    if pack.error:
        lines.append(tr("Not usable: {why}").format(why=tr(pack.error)))
        return "\n".join(lines)
    adds = ", ".join(f"{tr(FAMILY_WORDS[family])} ({count})" for family, count in packs.contents(pack).items())
    if adds:
        lines.append(tr("Adds: {what}").format(what=adds))
    missing = packs.missing_packages(pack)
    if missing:
        lines.append(tr("Needs the libraries: {names}").format(names=", ".join(missing)))
    return "\n".join(lines)


class PacksPanel(QWidget):
    """The list of packs with a check box each. Nothing is written until save(), like the rest of Preferences;
    adding and removing a file, and installing its libraries, happen at once: they change the disk."""

    PREVIEW_WIDTH = 180

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        #: pack id -> the switch as the user left it, where it differs from what is stored.
        self._changed: dict[str, bool] = {}
        #: The user's packs accepted in this window, trusted for good at save().
        self._accepted: dict[str, packs.Pack] = {}
        #: A pack was added or removed, or a library installed: it shows at the next start only.
        self._files_changed = False

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.list = QListWidget(self)
        self.list.setWordWrap(True)
        self.list.setAlternatingRowColors(True)
        self.list.setMinimumHeight(170)
        self.list.setSpacing(3)
        self.list.itemChanged.connect(self._switched)
        self.list.currentItemChanged.connect(lambda *_: self._show_detail())
        layout.addWidget(self.list, 1)

        # The chosen pack as the chart picker shows a chart: its example picture beside what it is.
        self.detail = QWidget(self)
        detail_row = QHBoxLayout(self.detail)
        detail_row.setContentsMargins(0, 0, 0, 0)
        self.preview = QLabel(self.detail)
        self.preview.setAlignment(Qt.AlignmentFlag.AlignTop)
        self.description = QLabel(self.detail)
        self.description.setWordWrap(True)
        self.description.setAlignment(Qt.AlignmentFlag.AlignTop)
        detail_row.addWidget(self.preview)
        detail_row.addWidget(self.description, 1)
        self.detail.setVisible(False)

        self.empty_note = QLabel(tr("No packs yet. A pack is a .clpack file that adds analyses, chart types or "
                                    "file readers."), self)
        self.empty_note.setProperty("muted", True)
        self.empty_note.setWordWrap(True)
        layout.addWidget(self.empty_note)

        buttons = QHBoxLayout()
        self.add_button = QPushButton(tr("Add from a file…"), self)
        self.add_button.clicked.connect(self._add)
        buttons.addWidget(self.add_button)
        self.remove_button = QPushButton(tr("Remove"), self)
        self.remove_button.setToolTip(tr("Delete a pack you added. A pack that came with ChartLibre can only be "
                                         "switched off."))
        self.remove_button.clicked.connect(self._remove)
        buttons.addWidget(self.remove_button)
        self.install_button = QPushButton(tr("Install the libraries"), self)
        self.install_button.clicked.connect(self._install_libraries)
        buttons.addWidget(self.install_button)
        buttons.addStretch(1)
        self.doc_button = QPushButton(tr("Manual page"), self)
        self.doc_button.clicked.connect(self._show_doc)
        buttons.addWidget(self.doc_button)
        self.folder_button = QPushButton(tr("Open folder"), self)
        self.folder_button.clicked.connect(self._open_folder)
        buttons.addWidget(self.folder_button)
        layout.addWidget(self.detail)
        layout.addLayout(buttons)  # under the description of the chosen pack
        self.refresh()

    # ------------------------------------------------------------------
    def refresh(self) -> None:
        """List the pack files as they are now, keeping the switches not saved yet."""
        self.list.blockSignals(True)
        self.list.clear()
        for pack in packs.find():
            item = QListWidgetItem(describe(pack))
            item.setData(Qt.ItemDataRole.UserRole, pack)
            flags = Qt.ItemFlag.ItemIsSelectable | Qt.ItemFlag.ItemIsEnabled
            if not pack.error:
                flags |= Qt.ItemFlag.ItemIsUserCheckable
                on = self._changed.get(pack.id, packs.is_switched_on(pack) and self._may_run(pack))
                item.setCheckState(Qt.CheckState.Checked if on else Qt.CheckState.Unchecked)
            item.setFlags(flags)
            item.setToolTip(str(pack.path))
            self.list.addItem(item)
        self.list.blockSignals(False)
        self.empty_note.setVisible(self.list.count() == 0)
        self.list.setVisible(self.list.count() > 0)
        self._show_detail()

    def _show_detail(self) -> None:
        """The description and the example picture of the chosen pack; nothing when it has neither."""
        pack = self._current()
        self.remove_button.setEnabled(pack is not None and not pack.builtin)
        self.install_button.setEnabled(pack is not None and not pack.error and bool(packs.missing_packages(pack)))
        self.doc_button.setVisible(pack is not None and bool(packs.doc_text(pack)))
        text = tr(pack.description) if pack is not None and pack.description else ""
        picture = QPixmap()
        data = packs.preview_bytes(pack) if pack is not None else None
        if data:
            picture.loadFromData(data)
        if not picture.isNull():
            picture = picture.scaledToWidth(self.PREVIEW_WIDTH * 2, Qt.TransformationMode.SmoothTransformation)
            picture.setDevicePixelRatio(2.0)  # sharp on a Retina screen, as the chart picker's
        self.preview.setPixmap(picture)
        self.preview.setVisible(not picture.isNull())
        self.description.setText(text)
        self.description.setVisible(bool(text))
        self.detail.setVisible(bool(text) or not picture.isNull())

    def _may_run(self, pack: packs.Pack) -> bool:
        return packs.is_trusted(pack) or self._accepted.get(pack.id) is not None

    def _current(self) -> packs.Pack | None:
        item = self.list.currentItem()
        return item.data(Qt.ItemDataRole.UserRole) if item is not None else None

    def _switched(self, item: QListWidgetItem) -> None:
        pack: packs.Pack = item.data(Qt.ItemDataRole.UserRole)
        on = item.checkState() == Qt.CheckState.Checked
        if on and not self._may_run(pack):
            # Python from outside the application: asked once per file, like a pickled model.
            if not ask(self, "pack.trust", name=pack.name, author=pack.author or tr("unknown")):
                self.list.blockSignals(True)
                item.setCheckState(Qt.CheckState.Unchecked)
                self.list.blockSignals(False)
                return
            self._accepted[pack.id] = pack
        self._changed[pack.id] = on

    def _add(self) -> None:
        path, _filter = QFileDialog.getOpenFileName(
            self, tr("Add a pack"), "", tr("ChartLibre packs (*{suffix})").format(suffix=packs.SUFFIX))
        if path:
            self.add_file(Path(path))

    def add_file(self, path: Path) -> None:
        try:
            packs.add(path)
        except (packs.PackError, OSError) as exc:
            show_message(self, "pack.not_added", name=path.name, why=tr(str(exc)))
            return
        self._files_changed = True
        self.refresh()

    def _remove(self) -> None:
        pack = self._current()
        if pack is None or pack.builtin or not ask(self, "pack.remove", name=pack.name):
            return
        packs.remove(pack)
        self._changed.pop(pack.id, None)
        self._accepted.pop(pack.id, None)
        self._files_changed = True
        self.refresh()

    def _install_libraries(self) -> None:
        pack = self._current()
        names = packs.missing_packages(pack) if pack is not None else []
        if not names:
            return
        # A window of its own while pip runs, as at start: it is modal, so nothing else is clicked meanwhile.
        box = QProgressDialog(tr("Installing the libraries the packs need…"), "", 0, 0, self)
        box.setCancelButton(None)
        box.setWindowModality(Qt.WindowModality.ApplicationModal)
        box.setMinimumDuration(0)
        box.show()
        try:
            why = packs.install_libraries(names, QApplication.processEvents)
        finally:
            box.close()
        row = self.list.currentRow()
        if why:
            show_message(self, "pack.libraries_failed", names=", ".join(names), why=why)
        else:
            self._files_changed = True
        self.refresh()
        self.list.setCurrentRow(row)

    def doc_window(self, pack: packs.Pack) -> QDialog:
        """The pack's manual page (docs/pack.md), in a window of its own."""
        window = QDialog(self)
        window.setWindowTitle(tr(pack.name))
        window.resize(720, 560)
        column = QVBoxLayout(window)
        text = QTextBrowser(window)
        text.setOpenExternalLinks(True)
        text.setMarkdown(packs.doc_text(pack))
        column.addWidget(text)
        close = QDialogButtonBox(QDialogButtonBox.StandardButton.Close, window)
        close.rejected.connect(window.reject)
        column.addWidget(close)
        return window

    def _show_doc(self) -> None:
        pack = self._current()
        if pack is not None:
            self.doc_window(pack).exec()

    def folder_to_open(self) -> Path:
        """Where the chosen pack's file is; the user's packs folder when none is chosen."""
        pack = self._current()
        return pack.path.parent if pack is not None else packs.USER_DIR

    def _open_folder(self) -> None:
        folder = self.folder_to_open()
        folder.mkdir(parents=True, exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(folder)))

    # ------------------------------------------------------------------
    def restart_needed(self) -> bool:
        """A file or a library changed, or a switch differs from what is stored: the app has to start again to show it."""
        stored = {pack.id: packs.is_switched_on(pack) for pack in packs.find()}
        return self._files_changed or any(on != stored.get(pack_id, False) for pack_id, on in self._changed.items())

    def save(self) -> None:
        """Write the switches that changed, and trust the packs accepted here."""
        for pack in self._accepted.values():
            if self._changed.get(pack.id):
                packs.trust(pack)
        for pack_id, on in self._changed.items():
            packs.set_switched_on(pack_id, on)
        self._changed.clear()
        self._accepted.clear()
        self._files_changed = False
