"""The Project page: what the open project is, who made it, its sources, its file.

From the top: its picture, name and folder; author and notes; the bibliographic references; the database, with what
Optimize could give back; the operations applied and the pictures kept. It edits the project's own
``__project_info__`` entries (app/data/repo/project_info.py). Every change is saved a moment after it is made (no
Apply, no modal window); the author typed here is also remembered for this computer, so a new project starts with
it already filled in.
"""
from __future__ import annotations

import html
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QDate, QDateTime, QEvent, QLocale, QSize, Qt, QTime, QTimer, QUrl, Signal
from PySide6.QtGui import QDesktopServices, QMouseEvent, QPixmap, QResizeEvent
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from app.data.sqlite_repo import (
    DatabaseError,
    SqliteRepo,
    dump_references,
    parse_references,
)
from app.utils.logger import applogger
from app.styles.icons import drawn_symbol
from app.styles.style import CardFrame, TitledCard, action_presentation
from app.styles.widgets import ElidedLabel
from app.utils.config import get_value, set_value
from app.utils.i18n import _
from app.widgets.capsule import Capsule
from app.widgets.sf_widgets import SFLinkRow, SFShareBar

#: user.json key: the author last typed, offered to the next new project.
AUTHOR_SETTING = "project_author"


def readable_date(iso: str, *, with_time: bool = True) -> str:
    """An ISO 8601 timestamp as local date (and time) written as this computer writes them, or the text
    unchanged. Not strftime's %x: without a C locale set it is the American 10/25/26, in an Italian window."""
    try:
        moment = datetime.fromisoformat(iso).astimezone()
    except (TypeError, ValueError):
        return iso
    day = QDate(moment.year, moment.month, moment.day)
    if not with_time:
        return QLocale().toString(day, QLocale.FormatType.ShortFormat)
    return QLocale().toString(QDateTime(day, QTime(moment.hour, moment.minute, moment.second)),
                              QLocale.FormatType.ShortFormat)


def default_author() -> str:
    """The author remembered on this computer, or an empty string."""
    return str(get_value(AUTHOR_SETTING, "") or "")


def _human_size(num_bytes: int) -> str:
    """*num_bytes* as "12.3 MB" - the units a person actually reads."""
    size = float(num_bytes)
    for unit in ("B", "KB", "MB", "GB"):
        if size < 1024.0:
            return f"{size:.0f} {unit}" if unit == "B" else f"{size:.1f} {unit}"
        size /= 1024.0
    return f"{size:.1f} TB"


def _muted(label: QLabel) -> QLabel:
    label.setProperty("muted", True)
    return label


class NotesEdit(QPlainTextEdit):
    """The notes: as tall as what is written, between LEAST and MOST lines."""

    LEAST, MOST = 4, 8

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.textChanged.connect(self._fit)
        self._fit()

    def _fit(self) -> None:
        lines = min(max(round(self.document().size().height()), self.LEAST), self.MOST)
        height = lines * self.fontMetrics().lineSpacing() + 2 * round(self.document().documentMargin()) + 12
        if height != self.height():
            self.setFixedHeight(height)

    def resizeEvent(self, event: QResizeEvent) -> None:  # noqa: N802 - Qt override
        super().resizeEvent(event)
        if event.size().width() != event.oldSize().width():
            self._fit()  # the lines wrap elsewhere

    def changeEvent(self, event: QEvent) -> None:  # noqa: N802 - Qt override
        super().changeEvent(event)
        if event.type() == QEvent.Type.FontChange:
            self._fit()


class ReferenceRow(QFrame):
    """One reference: its citation, whole, and its links under it; the one that is open has a field for each."""

    #: (key of the entry, words of its field)
    FIELDS = (("citation", "Citation"), ("doi", "DOI"), ("url", "Link"))

    pressed = Signal()
    edited = Signal()

    def __init__(self, entry: dict[str, str], parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("referenceRow")
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(8, 7, 8, 7)
        layout.setSpacing(4)
        self.citation = QLabel(self)
        self.citation.setWordWrap(True)
        self.citation.setTextFormat(Qt.TextFormat.PlainText)
        self.links = QLabel(self)
        self.links.setOpenExternalLinks(True)
        self.fields = {key: QLineEdit(entry.get(key, ""), self) for key, _name in self.FIELDS}
        layout.addWidget(self.citation)
        layout.addWidget(self.links)
        for key, name in self.FIELDS:
            field = self.fields[key]
            field.setPlaceholderText(_(name))
            field.setAccessibleName(_(name))
            field.setToolTip(_(name))
            field.setCursorPosition(0)
            field.textEdited.connect(lambda _text: self.edited.emit())
            layout.addWidget(field)
        self.set_open(False)

    def entry(self) -> dict[str, str]:
        """What is typed, the empty fields left out."""
        typed = {key: field.text().strip() for key, field in self.fields.items()}
        return {key: text for key, text in typed.items() if text}

    @property
    def is_open(self) -> bool:
        return bool(self.property("open"))

    def set_open(self, shown: bool) -> None:
        self.setProperty("open", shown)
        entry = self.entry()
        self.citation.setText(entry.get("citation") or _("New reference"))
        links = []
        if entry.get("doi"):
            doi = entry["doi"].removeprefix("https://doi.org/")
            links.append((f"https://doi.org/{doi}", doi))
        if entry.get("url", "").startswith(("http://", "https://")):
            links.append((entry["url"], entry["url"]))
        self.links.setText("<br>".join(f'<a href="{html.escape(url)}">{html.escape(text)}</a>' for url, text in links))
        self.citation.setVisible(not shown)
        self.links.setVisible(not shown and bool(links))
        for field in self.fields.values():
            field.setVisible(shown)
        self.style().unpolish(self)
        self.style().polish(self)

    def mousePressEvent(self, event: QMouseEvent) -> None:  # noqa: N802 - Qt override
        if event.button() == Qt.MouseButton.LeftButton:
            self.pressed.emit()

    def keyPressEvent(self, event) -> None:  # noqa: N802 - Qt override
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space) and not self.is_open:
            self.pressed.emit()
        else:
            super().keyPressEvent(event)


class ProjectInfoPanel(QWidget):
    """The Project page's cards; author, notes and references are edited in place."""

    saved = Signal()
    #: The database is to be checked and compacted.
    optimize_requested = Signal()
    history_requested = Signal()
    pictures_requested = Signal()

    PREVIEW_SIZE = QSize(136, 85)

    def __init__(self, repo: SqliteRepo, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._repo = repo
        self._loading = False
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(600)
        self._timer.timeout.connect(self.save)
        self._rows: list[ReferenceRow] = []

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(12)
        for card in (self._build_header(), self._build_information(), self._build_references(),
                     self._build_database(), self._build_more()):
            root.addWidget(card)

        self.set_repo(repo)
        self.author_edit.textEdited.connect(self._changed)
        self.notes_edit.textChanged.connect(self._changed)

    # -- The cards

    def _build_header(self) -> QWidget:
        """The project's picture, its name, when it was made and its folder."""
        card = CardFrame(self, "projectHeaderCard", orientation=Qt.Orientation.Horizontal, margins=(10, 10, 10, 10),
                         spacing=12)
        # The first figure, as the lists of projects show it.
        self.preview_label = QLabel(card)
        self.preview_label.setFixedSize(self.PREVIEW_SIZE)
        self.preview_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.preview_label.setToolTip(_("The project's first figure, drawn again each time the project is saved."))
        words = QVBoxLayout()
        words.setSpacing(3)
        self.name_label = ElidedLabel("", card)
        self.name_label.setObjectName("projectName")
        self.created_label = _muted(QLabel("", card))
        self.created_label.setToolTip(_("When the project was created. A project older than this record "
                                        "shows the date its file was created."))
        self.folder_button = QToolButton(card)
        self.folder_button.setObjectName("folderLink")
        self.folder_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.folder_button.setAutoRaise(True)
        self.folder_button.clicked.connect(self._open_folder)
        words.addStretch(1)
        words.addWidget(self.name_label)
        words.addWidget(self.created_label)
        words.addWidget(self.folder_button, 0, Qt.AlignmentFlag.AlignLeft)
        words.addStretch(1)
        card.layout().addWidget(self.preview_label)
        card.layout().addLayout(words, 1)
        return card

    def _build_information(self) -> QWidget:
        titled = TitledCard(self, _("Project information"), "projectInfoCard")
        card = titled.card
        author = QHBoxLayout()
        author.setSpacing(10)
        self.author_edit = QLineEdit(card)
        self.author_edit.setPlaceholderText(_("Your name, or your group's"))
        self.notes_edit = NotesEdit(card)
        self.notes_edit.setPlaceholderText(_("What the project is about, where the data came from, what is left to do..."))
        author_label, notes_label = _muted(QLabel(_("Author"), card)), _muted(QLabel(_("Notes"), card))
        author_label.setBuddy(self.author_edit)
        notes_label.setBuddy(self.notes_edit)
        author.addWidget(author_label)
        author.addWidget(self.author_edit, 1)
        card.layout().addLayout(author)
        card.layout().addWidget(notes_label)
        card.layout().addWidget(self.notes_edit)
        return titled

    def _build_references(self) -> QWidget:
        titled = TitledCard(self, _("References"), "projectReferencesCard", margins=(4, 4, 4, 4), spacing=2)
        titled.title_label.setToolTip(_("The sources of the data and methods: a citation, and if it has them a DOI "
                                        "(10.xxxx/...) and a web link. Reports list them with their links."))
        pill = Capsule(titled)
        self.add_reference_button = pill.add_button(drawn_symbol("plus"), _("Add a reference"),
                                                    lambda: self._add_reference({}, edit=True))
        pill.add_line()
        self.remove_reference_button = pill.add_button(drawn_symbol("minus"), _("Delete the open reference"),
                                                       self._remove_reference)
        heading = QHBoxLayout()
        layout = titled.layout()
        layout.removeWidget(titled.title_label)
        heading.addWidget(titled.title_label, 1)
        heading.addWidget(pill)
        layout.insertLayout(0, heading)
        self._references = titled.card.layout()
        self._no_references = _muted(QLabel(_("No references yet: add the sources of the data with +."), titled.card))
        self._no_references.setWordWrap(True)
        self._no_references.setContentsMargins(8, 8, 8, 8)
        self._references.addWidget(self._no_references)
        return titled

    def _build_database(self) -> QWidget:
        """The file's size and what it holds, what Optimize could give back, and Optimize."""
        titled = TitledCard(self, _("Database"), "projectDatabaseCard")
        card = titled.card
        facts, below = QHBoxLayout(), QHBoxLayout()
        self.size_label = QLabel("", card)
        self.contents_label = _muted(QLabel("", card))
        self.space_bar = SFShareBar(card)
        self.space_label = _muted(QLabel("", card))
        self.space_label.setWordWrap(True)
        self.optimize_button = QPushButton(_("Optimize…"), card)
        self.optimize_button.setToolTip(_("Check the open project's database, offer to fix what is wrong, then "
                                          "compact the file."))
        self.optimize_button.clicked.connect(lambda _checked=False: self.optimize_requested.emit())
        facts.addWidget(self.size_label)
        facts.addStretch(1)
        facts.addWidget(self.contents_label)
        below.addWidget(self.space_label, 1)
        below.addWidget(self.optimize_button)
        card.layout().addLayout(facts)
        card.layout().addWidget(self.space_bar)
        card.layout().addLayout(below)
        return titled

    def _build_more(self) -> QWidget:
        titled = TitledCard(self, _("More"), "projectMoreCard", margins=(0, 0, 0, 0), spacing=0)
        self.history_row = self._link_row("project_history", self.history_requested, titled.card)
        self.pictures_row = self._link_row("project_images", self.pictures_requested, titled.card)
        line = QFrame(titled.card)
        line.setObjectName("cardHairline")
        line.setFixedHeight(1)
        for widget in (self.history_row, line, self.pictures_row):
            titled.card.layout().addWidget(widget)
        return titled

    def _link_row(self, action_id: str, signal, card: QWidget) -> SFLinkRow:
        icon, text, tooltip = action_presentation(action_id)
        row = SFLinkRow(text.rstrip(".…"), icon, card)  # the chevron says that it opens
        row.setToolTip(tooltip)
        row.clicked.connect(lambda _checked=False: signal.emit())
        return row

    # -- What they show

    def set_repo(self, repo: SqliteRepo) -> None:
        """Show *repo*'s project information (a project was opened or created)."""
        self._timer.stop()
        self._repo = repo
        info = repo.project_info()
        self._loading = True
        try:
            path = Path(str(repo.db_path or ""))
            self.name_label.set_whole_text(path.stem)
            folder, home = str(path.parent), str(Path.home())
            self.folder_button.setText(self.folder_button.fontMetrics().elidedText(
                "~" + folder[len(home):] if folder.startswith(home) else folder, Qt.TextElideMode.ElideMiddle, 200))
            self.folder_button.setToolTip(str(path))
            made = readable_date(info.get("created", ""), with_time=False)
            self.created_label.setText(_("Created {date}").format(date=made or _("unknown")))
            self.author_edit.setText(info.get("author", ""))
            self.notes_edit.setPlainText(info.get("notes", ""))
            self.show_database_facts()
            while self._rows:
                self._drop(self._rows[-1])
            for entry in parse_references(info.get("references")):
                self._add_reference(entry)
            self._show_references()
            self._show_preview(info.get("preview_path"))
        finally:
            self._loading = False

    def show_database_facts(self) -> None:
        """The file's size, its tables and rows, the space it could give back; the operations and the pictures."""
        try:
            size = Path(str(self._repo.db_path)).stat().st_size
        except OSError:
            size = 0
        self.size_label.setText(_human_size(size) if size else _("unknown"))
        contents, spare = "", 0
        try:
            info = self._repo.database_pragma_info()
            contents = _("{tables} table(s), {rows} row(s) total").format(tables=f"{info.table_count:,}",
                                                                          rows=f"{info.total_rows:,}")
            spare = info.reclaimable_bytes
            self.history_row.set_value(str(len(self._repo.operations()) or ""))
            self.pictures_row.set_value(str(len(self._repo.image_names()) or ""))
        except Exception:
            applogger.exception("Could not read what the project's database holds.")
        self.contents_label.setText(contents)
        self.space_bar.set_share(spare / size if size else 0.0)
        self.space_label.setText(_("{amount} could be reclaimed").format(amount=_human_size(spare)) if spare
                                 else _("Nothing to reclaim"))

    def showEvent(self, event) -> None:  # noqa: N802 - Qt override
        super().showEvent(event)
        self.show_database_facts()  # tables came and went since it was last seen

    def _open_folder(self) -> None:
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(Path(str(self._repo.db_path)).parent)))

    def _changed(self, *_args) -> None:
        if not self._loading:
            self._timer.start()

    def focus_author(self) -> None:
        """A new project: the cursor in the Author field."""
        self.author_edit.setFocus()

    def _show_preview(self, entry: str | None) -> None:
        from app.utils.project_preview import project_preview_bytes

        self.preview_label.clear()
        picture = QPixmap()
        png = self._repo.project_preview() or (
            project_preview_bytes(Path(str(self._repo.db_path)), entry) if self._repo.db_path else None
        )
        if png:
            picture.loadFromData(png)
        if picture.isNull():
            self.preview_label.hide()  # nothing to show until the project is saved: no empty box
            return
        self.preview_label.show()
        ratio = self.devicePixelRatioF()
        scaled = picture.scaled(self.PREVIEW_SIZE * ratio, Qt.AspectRatioMode.KeepAspectRatio,
                                Qt.TransformationMode.SmoothTransformation)
        scaled.setDevicePixelRatio(ratio)
        self.preview_label.setPixmap(scaled)

    # -- The references

    def _add_reference(self, entry: dict[str, str], *, edit: bool = False) -> None:
        row = ReferenceRow(entry, self)
        row.pressed.connect(lambda: self._open_reference(row))
        row.edited.connect(self._changed)
        self._rows.append(row)
        self._references.addWidget(row)
        if edit:
            self._open_reference(row)

    def _open_reference(self, chosen: ReferenceRow | None) -> None:
        """*chosen*'s fields in the place of its words, the others' closed."""
        for row in list(self._rows):
            if row is not chosen and row.is_open:
                if row.entry():
                    row.set_open(False)
                else:  # added, and nothing typed in it
                    self._drop(row)
        if chosen is not None and not chosen.is_open:
            chosen.set_open(True)
            chosen.fields["citation"].setFocus()
        self._show_references()

    def _remove_reference(self) -> None:
        for row in [row for row in self._rows if row.is_open]:
            self._drop(row)
            self._changed()
        self._show_references()

    def _drop(self, row: ReferenceRow) -> None:
        self._rows.remove(row)
        self._references.removeWidget(row)
        row.hide()
        row.deleteLater()

    def _show_references(self) -> None:
        self._no_references.setVisible(not self._rows)
        self.remove_reference_button.setEnabled(any(row.is_open for row in self._rows))

    def references(self) -> list[dict[str, str]]:
        """The references as typed, those with no citation left out."""
        return [entry for row in self._rows if (entry := row.entry()).get("citation")]

    def save(self) -> None:
        """Store the entries now (the timer does it a moment after a change)."""
        self._timer.stop()
        author = self.author_edit.text().strip()
        try:
            self._repo.set_project_info({
                "author": author,
                "notes": self.notes_edit.toPlainText(),
                "references": dump_references(self.references()),
            })
        except DatabaseError as exc:
            applogger.exception("Could not save the project info: %s", exc)
            return
        if author:
            set_value(AUTHOR_SETTING, author)
        self.saved.emit()
