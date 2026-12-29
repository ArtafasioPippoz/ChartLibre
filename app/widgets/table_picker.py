"""The Mac's Tables panel, over the data: the table shown in a pop-up capsule, and what is known of it in a fold.

One table is on view at a time, as one chart is: ``TableBar`` names it as the charts' own bar does, and its menu finds
the others; ``TableInfo`` holds what the list of tables says in its columns - the source, the notes - and the charts
that draw it. The list itself (``table_list.TableListPanel``) stays the owner of the tables and of the current one.
"""
from __future__ import annotations

from dataclasses import dataclass, replace

from PySide6.QtCore import QSize, Qt, QTimer, Signal
from PySide6.QtGui import QFontMetrics, QIcon, QKeyEvent, QResizeEvent
from PySide6.QtWidgets import (
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPlainTextEdit,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
    QWidgetAction,
)

from app.styles.icons import colored_icon, symbol_icon
from app.styles.style import TidyMenu, dress_search_field
from app.styles.widgets import ElidedLabel
from app.utils.i18n import _
from app.widgets.capsule import bar_button, menu_button
from app.widgets.chart_jump_bar import arrow_pill, jump_arrow
from app.widgets.sf_widgets import CAPSULE_HEIGHT, LIST_ROW, mark_list

#: The grey of a table an analysis wrote, readable on the light and on the dark ground.
_GENERATED_GREY = "#8E8E93"
#: How many rows the menu shows before it scrolls, and how wide it is.
_MENU_ROWS = 14
_MENU_WIDTH = 320


@dataclass(frozen=True)
class TableEntry:
    """A table, a saved query or a stored function of the project, as the panel names it."""

    name: str
    kind: str = "table"  # "table", "query" or "function"
    generated: bool = False
    source: str = ""  # the file, the address, the SQL or the formula
    notes: str = ""


def entry_icon(entry: TableEntry) -> QIcon:
    """The kind's symbol: a grid, a lens for a query, f for a function; grey for what an analysis wrote."""
    symbol, theme = {"query": ("text.magnifyingglass", "system-search"), "function": ("function", "accessories-calculator")}.get(
        entry.kind, ("tablecells", "view-grid"))
    icon = symbol_icon(symbol, theme)
    return colored_icon(icon, _GENERATED_GREY, 16) if entry.generated and not icon.isNull() else icon


def group_of(entry: TableEntry) -> int:
    """The place of *entry*'s group in the menu, and in the arrows' order: what an analysis wrote is last."""
    return 3 if entry.generated else {"query": 1, "function": 2}.get(entry.kind, 0)


class _Finder(QLineEdit):
    """The menu's search field: the arrows and Return act on the list under it."""

    moved = Signal(int)

    def keyPressEvent(self, event: QKeyEvent) -> None:  # noqa: N802 - Qt override
        step = {Qt.Key.Key_Down: 1, Qt.Key.Key_Up: -1}.get(Qt.Key(event.key()))
        if step is not None:
            self.moved.emit(step)
        else:
            super().keyPressEvent(event)
            if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
                event.accept()  # else the menu takes it too


class TableMenu(TidyMenu):
    """Every table, query and function in groups, found by name."""

    chosen = Signal(str)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._entries: list[TableEntry] = []
        self._current = ""
        body = QWidget(self)
        body.setFixedWidth(_MENU_WIDTH)
        layout = QVBoxLayout(body)
        layout.setContentsMargins(6, 4, 6, 4)
        layout.setSpacing(6)
        self.field = _Finder(body)
        dress_search_field(self.field, _("Search…"))
        self.field.textChanged.connect(self._fill)
        self.field.moved.connect(self._move)
        self.field.returnPressed.connect(lambda: self._choose(self.view.currentItem()))
        self.view = QListWidget(body)
        self.view.setObjectName("tableMenuList")
        self.view.setIconSize(QSize(16, 16))
        self.view.setTextElideMode(Qt.TextElideMode.ElideMiddle)
        self.view.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.view.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.view.setAccessibleName(_("Tables"))
        mark_list(self.view)
        self.view.itemClicked.connect(self._choose)
        layout.addWidget(self.field)
        layout.addWidget(self.view)
        action = QWidgetAction(self)
        action.setDefaultWidget(body)
        self.addAction(action)
        self.aboutToShow.connect(self._open)

    def set_entries(self, entries: list[TableEntry], current: str) -> None:
        self._entries, self._current = entries, current

    def _open(self) -> None:
        self.field.clear()
        self._fill()
        self.view.setFixedHeight(min(max(self.view.count(), 1), _MENU_ROWS) * LIST_ROW + 10)
        QTimer.singleShot(0, self.field, self.field.setFocus)

    def _fill(self, _text: str = "") -> None:
        words = self.field.text().casefold().split()
        self.view.clear()
        titles = (_("Tables"), _("Saved queries"), _("Functions"), _("Generated tables"))
        found = [entry for entry in self._entries
                 if all(word in f"{entry.name} {entry.notes}".casefold() for word in words)]
        for group, title in enumerate(titles):
            entries = [entry for entry in found if group_of(entry) == group]
            if not entries:
                continue
            heading = QListWidgetItem(title)
            heading.setFlags(Qt.ItemFlag.NoItemFlags)
            font = self.view.font()
            font.setBold(True)
            heading.setFont(font)
            self.view.addItem(heading)
            for entry in entries:
                item = QListWidgetItem(entry_icon(entry), entry.name)
                item.setData(Qt.ItemDataRole.UserRole, entry.name)
                item.setToolTip(entry.notes or entry.source)
                self.view.addItem(item)
                if entry.name == self._current:
                    self.view.setCurrentItem(item)
        if words or self.view.currentItem() is None:
            self.view.setCurrentRow(1 if self.view.count() > 1 else -1)
        current = self.view.currentItem()
        if current is not None:
            self.view.scrollToItem(current)

    def _move(self, step: int) -> None:
        row = self.view.currentRow() + step
        while 0 <= row < self.view.count():
            if self.view.item(row).data(Qt.ItemDataRole.UserRole):
                self.view.setCurrentRow(row)
                return
            row += step

    def _choose(self, item: QListWidgetItem | None) -> None:
        name = item.data(Qt.ItemDataRole.UserRole) if item is not None else None
        if name:
            self.close()
            self.chosen.emit(str(name))


class TableBar(QFrame):
    """‹ › and a pop-up capsule naming the table on view, as the charts' own bar beside it."""

    chosen = Signal(str)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setFixedHeight(CAPSULE_HEIGHT)  # 8 down the panel: its centre on the line of the chart's title
        self._names: list[str] = []
        self._name = ""
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(8)
        self.previous = jump_arrow(self, "chart_previous", lambda: self._step(-1), tooltip=_("Previous table"))
        self.following = jump_arrow(self, "chart_next", lambda: self._step(1), tooltip=_("Next table"))
        row.addWidget(arrow_pill(self, self.previous, self.following))
        self.title = menu_button(self, name="chartJumpTitle")
        self.title.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self.title.setIconSize(QSize(16, 16))
        self.title.setFixedHeight(CAPSULE_HEIGHT)
        self.title.setMinimumWidth(60)
        self.title.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        self.menu = TableMenu(self.title)
        self.menu.chosen.connect(self.chosen)
        self.title.setMenu(self.menu)
        row.addWidget(self.title, 1)

    def set_entries(self, entries: list[TableEntry], current: str) -> None:
        """Every table of the project, and the one on view."""
        self.menu.set_entries(entries, current)
        self._names = [entry.name for entry in sorted(entries, key=group_of)]
        shown = next((entry for entry in entries if entry.name == current), None)
        self._name = shown.name if shown is not None else _("Tables")
        self.title.setIcon(entry_icon(shown) if shown is not None else QIcon())
        self.title.setAccessibleName(self._name)
        self.title.setEnabled(bool(entries))
        place = self._names.index(current) if current in self._names else -1
        self.previous.setEnabled(place > 0)
        self.following.setEnabled(0 <= place < len(self._names) - 1)
        self._cut()

    def _step(self, step: int) -> None:
        if self._name in self._names:
            place = self._names.index(self._name) + step
            if 0 <= place < len(self._names):
                self.chosen.emit(self._names[place])

    def _cut(self) -> None:
        font = self.title.font()
        font.setBold(True)  # as the sheet draws it
        room = self.title.width() - 70  # the icon, the paddings and the chevron
        shown = QFontMetrics(font).elidedText(self._name, Qt.TextElideMode.ElideMiddle, max(room, 20))
        self.title.setText(f" {shown}")
        self.title.setToolTip(self._name if shown != self._name else "")

    def resizeEvent(self, event: QResizeEvent) -> None:  # noqa: N802 - Qt override
        super().resizeEvent(event)
        self._cut()


class _Heading(QFrame):
    """The fold's one line, pressed anywhere."""

    pressed = Signal()

    def mousePressEvent(self, event) -> None:  # noqa: N802 - Qt override
        if event.button() == Qt.MouseButton.LeftButton:
            self.pressed.emit()


class TableInfo(QFrame):
    """What is known of the table on view: its size and source on one line; open, the charts and the notes too."""

    notes_changed = Signal(str, str)  # the table, its notes
    opened = Signal(bool)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("tableInfo")
        self._entry: TableEntry | None = None
        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 0, 10, 0)
        layout.setSpacing(0)
        heading = _Heading(self)
        heading.setFixedHeight(30)
        heading.pressed.connect(lambda: self.set_open(not self.is_open))
        line = QHBoxLayout(heading)
        line.setContentsMargins(0, 0, 0, 0)
        line.setSpacing(6)
        self.arrow = bar_button(heading, QIcon(), _("Source and notes"), lambda: self.set_open(not self.is_open),
                                icon_size=11, side=20)
        self.arrow.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.summary = ElidedLabel("", heading)
        self.summary.setObjectName("cardSubtitle")
        line.addWidget(self.arrow)
        line.addWidget(self.summary, 1)
        layout.addWidget(heading)

        self.body = QWidget(self)
        grid = QGridLayout(self.body)
        grid.setContentsMargins(4, 2, 0, 10)
        grid.setHorizontalSpacing(10)
        grid.setVerticalSpacing(6)
        grid.setColumnStretch(1, 1)
        self.source, self.charts = QLabel(self.body), QLabel(self.body)
        for label in (self.source, self.charts):
            label.setWordWrap(True)
            label.setTextFormat(Qt.TextFormat.PlainText)
            label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            label.setMinimumWidth(0)
            label.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.notes = QPlainTextEdit(self.body)
        self.notes.setObjectName("tableNotes")
        self.notes.setFixedHeight(54)
        self.notes.setTabChangesFocus(True)
        self.notes.setAccessibleName(_("Notes"))
        for row, (title, field) in enumerate(((_("Source"), self.source), (_("Charts"), self.charts),
                                              (_("Notes"), self.notes))):
            name = QLabel(title, self.body)
            name.setObjectName("cardSubtitle")
            grid.addWidget(name, row, 0, Qt.AlignmentFlag.AlignTop)
            grid.addWidget(field, row, 1)
        layout.addWidget(self.body)
        #: The notes are written a moment after the last key, not at each.
        self._later = QTimer(self)
        self._later.setSingleShot(True)
        self._later.setInterval(600)
        self._later.timeout.connect(self.keep_notes)
        self.notes.textChanged.connect(self._later.start)
        self.set_open(False)

    @property
    def is_open(self) -> bool:
        return not self.body.isHidden()

    def set_open(self, is_open: bool) -> None:
        self.body.setVisible(is_open)
        self.arrow.setIcon(symbol_icon("chevron.down" if is_open else "chevron.right",
                                       "go-down" if is_open else "go-next"))
        self.opened.emit(is_open)

    def keep_notes(self) -> None:
        """The notes written, if they changed."""
        self._later.stop()
        entry, text = self._entry, self.notes.toPlainText().strip()
        if entry is not None and entry.kind == "table" and text != entry.notes.strip():
            self._entry = replace(entry, notes=text)
            self.notes_changed.emit(entry.name, text)

    def forget(self) -> None:
        """The project changes: what is on view is no longer its own, and is not written into the next one."""
        self._later.stop()
        self._entry = None

    def set_entry(self, entry: TableEntry | None, dimensions: str, source: str, charts: list[str]) -> None:
        """Show *entry*: *source* in short beside its *dimensions*, and the names of the *charts* that draw it."""
        same = entry is not None and self._entry is not None and entry.name == self._entry.name
        if not same or self._later.isActive():
            self.keep_notes()
        self._entry = entry
        self.setVisible(entry is not None)
        if entry is None:
            return
        self.summary.set_whole_text(" · ".join(part for part in (dimensions, source) if part))
        self.source.setText(entry.source or "–")
        self.charts.setText(", ".join(charts) or "–")
        if self.notes.toPlainText().strip() != entry.notes.strip() and not (same and self.notes.hasFocus()):
            self.notes.blockSignals(True)
            self.notes.setPlainText(entry.notes)
            self.notes.blockSignals(False)
        self.notes.setReadOnly(entry.kind != "table")  # a function's is its description, a query has none
