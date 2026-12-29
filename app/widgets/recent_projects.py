"""The File page: one list of the projects opened lately and of the demos, with New, Open… and Export… over it.

The two are sections of one list, each under its own title and apart by a grey line; the demos' categories are lesser
headings, which a click closes. A click on a project opens its row: its picture, and what the file says of itself,
read without opening the project. Open, under the list, or a double click opens it. The recent projects come from
user.json, which changes between visits to the page: :meth:`ProjectsPanel.refresh` reads them again.
"""
from __future__ import annotations

import html
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QModelIndex, QPersistentModelIndex, QPointF, QRect, QRectF, QSize, Qt, Signal
from PySide6.QtGui import (
    QColor,
    QFont,
    QFontMetrics,
    QKeyEvent,
    QMouseEvent,
    QPainter,
    QPainterPath,
    QPalette,
    QPen,
    QPixmap,
    QResizeEvent,
)
from PySide6.QtWidgets import (
    QAbstractItemView,
    QFrame,
    QHBoxLayout,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QStyledItemDelegate,
    QStyleOptionViewItem,
    QVBoxLayout,
    QWidget,
)

from app.data.demos import DEMO_CATEGORIES, DemoProject, demo_projects
from app.styles.metrics import IS_MACOS
from app.styles.style import (
    action_presentation,
    apply_fusion_for_item_view_styling,
    create_action_button,
    dress_search_field,
    mark_destructive_button,
    stdSizeAndlayout,
)
from app.utils.config import get_recent_databases, get_value, set_value
from app.utils.i18n import _
from app.widgets.capsule import Capsule, text_button

#: A row's picture, and the tallest one of the row that is open.
THUMB_SIZE = QSize(54, 34)
PREVIEW_HEIGHT = 170

#: Lines of the notes the open row shows; the tooltip has them all.
NOTE_LINES = 8

#: user.json: the demo categories closed.
CLOSED_KEY = "file_page_closed"

#: macOS: the file's bytes are in the cloud, and reading them would wait for the network.
_SF_DATALESS = 0x40000000


@dataclass(frozen=True)
class Row:
    """A row of the list. *kind*: "section", "category", "note" (words alone) or "project", the one kind chosen."""

    kind: str
    title: str
    detail: str = ""
    #: A demo, or the path of a recent project; a category's own name.
    data: object = None
    #: A section after the first has the line over it.
    line: bool = False
    closed: bool = False


@dataclass(frozen=True)
class Details:
    """What an open row shows under its picture."""

    facts: str = ""
    notes: str = ""
    picture: bytes | None = None
    openable: bool = True


def describe(data: object) -> Details:
    """What the project of a row says of itself, read without opening it."""
    if isinstance(data, DemoProject):
        return Details("", _(data.description), data.preview_bytes)
    from app.data.sqlite_repo import parse_references, read_project_info
    from app.utils.project_preview import project_preview_bytes
    from app.widgets.project_info_panel import readable_date

    path = Path(str(data))
    if not path.is_file():
        return Details(notes=_("This file is no longer there: {path}").format(path=path), openable=False)
    info = read_project_info(path)
    stat = path.stat()
    facts = []
    if info.get("author"):
        facts.append(info["author"])
    if info.get("created"):
        facts.append(_("Created {date}").format(date=readable_date(info["created"], with_time=False)))
    modified = readable_date(datetime.fromtimestamp(stat.st_mtime).isoformat(), with_time=False)
    facts.append(_("Saved {date} · {size:.1f} MB").format(date=modified, size=stat.st_size / 1e6))
    references = parse_references(info.get("references"))
    if references:
        facts.append(_("{count} reference(s)").format(count=len(references)))
    return Details("\n".join(facts), " ".join(info.get("notes", "").split()),
                   project_preview_bytes(path, info.get("preview_path")))


def _row_picture(data: object) -> bytes | None:
    """The picture for a row that is not open: none for a file whose bytes are in the cloud."""
    if isinstance(data, DemoProject):
        return data.preview_bytes
    from app.utils.project_preview import project_preview_bytes

    path = Path(str(data))
    try:
        if getattr(path.stat(), "st_flags", 0) & _SF_DATALESS:
            return None
        return project_preview_bytes(path)
    except OSError:
        return None


def _demo_words(demo: DemoProject, shared: Counter[str]) -> tuple[str, str]:
    """A demo's name in two: "Classify", "Telling the penguin species apart". Where its category has several with
    the same beginning, what tells them apart is the title."""
    name = _(demo.file_name)
    head, dash, tail = name.partition(" - ")
    if not dash:
        return name, ""
    tail = tail[:1].upper() + tail[1:]
    return (tail, head) if shared[head] > 1 else (head, tail)


class _RowPainter(QStyledItemDelegate):
    """Draws the rows, and says how tall they are; the open one is the one selected."""

    def __init__(self, view: ProjectRows) -> None:
        super().__init__(view)
        self._view = view

    # -- Sizes

    @staticmethod
    def _font(base: QFont, step: float = 0.0, *, bold: bool = False) -> QFont:
        font = QFont(base)
        if base.pointSizeF() > 0:
            font.setPointSizeF(base.pointSizeF() + step)
        elif base.pixelSize() > 0:
            font.setPixelSize(round(base.pixelSize() + step))
        font.setBold(bold)
        return font

    def _notes_rect(self, width: int, text: str, font: QFont) -> int:
        """The height of *text*, wrapped, no more than NOTE_LINES of it."""
        if not text:
            return 0
        metrics = QFontMetrics(font)
        whole = metrics.boundingRect(QRect(0, 0, width, 10_000), int(Qt.TextFlag.TextWordWrap), text).height()
        return min(whole, metrics.lineSpacing() * NOTE_LINES)

    def sizeHint(self, option: QStyleOptionViewItem,  # noqa: N802 - Qt override
                 index: QModelIndex | QPersistentModelIndex) -> QSize:
        row: Row = index.data(Qt.ItemDataRole.UserRole)
        width = max(self._view.viewport().width(), 80)
        base = self._view.font()
        line = QFontMetrics(base).height()
        if row.kind == "section":
            return QSize(width, line + (38 if row.line else 18))
        if row.kind == "category":
            return QSize(width, line + 12)
        if row.kind == "note":
            return QSize(width, line + 14)
        if not self._view.is_open(index):
            return QSize(width, max(THUMB_SIZE.height() + 12, 2 * line + 10))
        details = self._view.details
        small = self._font(base, -1)
        inner = width - 28
        height = 24 + line + 2
        picture = self._view.big_picture(inner)
        if not picture.isNull():
            height += round(picture.height() / picture.devicePixelRatio()) + 8
        if details.facts:
            height += QFontMetrics(small).lineSpacing() * len(details.facts.split("\n")) + 4
        return QSize(width, height + self._notes_rect(inner, details.notes, small))

    # -- Drawing

    def paint(self, painter: QPainter, option: QStyleOptionViewItem,
              index: QModelIndex | QPersistentModelIndex) -> None:
        row: Row = index.data(Qt.ItemDataRole.UserRole)
        palette = self._view.palette()
        ink = palette.color(QPalette.ColorRole.Text)
        muted = QColor(ink)
        muted.setAlphaF(0.62)
        faint = QColor(ink)
        faint.setAlphaF(0.22)
        base = self._view.font()
        painter.save()
        painter.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)
        box = QRect(option.rect)
        if row.kind == "section":
            if row.line:
                painter.fillRect(box.left() + 6, box.top() + 12, box.width() - 12, 1, faint)
                box.setTop(box.top() + 20)
            self._words(painter, box.adjusted(8, 0, -8, 0), row, self._font(base, 3, bold=True), ink, muted)
        elif row.kind == "category":
            self._chevron(painter, QPointF(box.left() + 13, box.center().y() + 1), row.closed, muted)
            self._words(painter, box.adjusted(22, 0, -8, 0), row, self._font(base, -1, bold=True), muted, muted)
        elif row.kind == "note":
            painter.setPen(muted)
            painter.setFont(base)
            painter.drawText(box.adjusted(8, 0, -8, 0), int(Qt.AlignmentFlag.AlignVCenter), row.title)
        elif self._view.is_open(index):
            self._open_row(painter, box, row, ink, muted)
        else:
            if self._view.hovered(index):
                ground = QColor(ink)
                ground.setAlphaF(0.05)
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(ground)
                painter.drawRoundedRect(box.adjusted(2, 1, -2, -1), 7, 7)
            picture = QRect(box.left() + 8, box.center().y() - THUMB_SIZE.height() // 2, THUMB_SIZE.width(),
                            THUMB_SIZE.height())
            self._picture(painter, picture, self._view.thumbnail(row.data), faint)
            text = box.adjusted(8 + THUMB_SIZE.width() + 10, 0, -8, 0)
            small = self._font(base, -1.5)
            title, detail = QFontMetrics(base), QFontMetrics(small)
            top = text.center().y() - (title.height() + (detail.height() if row.detail else 0)) // 2
            painter.setFont(base)
            painter.setPen(ink)
            painter.drawText(QRect(text.left(), top, text.width(), title.height()), 0,
                             title.elidedText(row.title, Qt.TextElideMode.ElideRight, text.width()))
            painter.setFont(small)
            painter.setPen(muted)
            painter.drawText(QRect(text.left(), top + title.height(), text.width(), detail.height()), 0,
                             detail.elidedText(row.detail, Qt.TextElideMode.ElideRight, text.width()))
        painter.restore()

    @staticmethod
    def _words(painter: QPainter, box: QRect, row: Row, font: QFont, ink: QColor, muted: QColor) -> None:
        """A heading, its count at the right."""
        painter.setFont(font)
        painter.setPen(ink)
        painter.drawText(box, int(Qt.AlignmentFlag.AlignVCenter), row.title)
        plain = QFont(font)
        plain.setBold(False)
        painter.setFont(plain)
        painter.setPen(muted)
        painter.drawText(box, int(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight), row.detail)

    @staticmethod
    def _chevron(painter: QPainter, at: QPointF, closed: bool, ink: QColor) -> None:
        painter.setPen(QPen(ink, 1.6, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        points = ((-1.5, -3.5), (2, 0), (-1.5, 3.5)) if closed else ((-3.5, -1.5), (0, 2), (3.5, -1.5))
        painter.drawPolyline([QPointF(at.x() + x, at.y() + y) for x, y in points])

    @staticmethod
    def _picture(painter: QPainter, box: QRect, picture: QPixmap, edge: QColor) -> None:
        """*picture* in *box*, or an empty frame where there is none."""
        path = QPainterPath()
        path.addRoundedRect(QRectF(box), 4, 4)
        if not picture.isNull():
            painter.save()
            painter.setClipPath(path)
            painter.drawPixmap(box, picture)
            painter.restore()
        painter.setPen(QPen(edge, 1))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawPath(path)

    def _open_row(self, painter: QPainter, box: QRect, row: Row, ink: QColor, muted: QColor) -> None:
        """The row that is open: a card with the accent's edge - picture, name, facts, notes."""
        palette, base = self._view.palette(), self._view.font()
        painter.setPen(QPen(palette.color(QPalette.ColorRole.Highlight), 1.5))
        # The window's: the list's own ground is the sheet's see-through grey.
        painter.setBrush(self._view.window().palette().color(QPalette.ColorRole.Base))
        painter.drawRoundedRect(QRectF(box).adjusted(3, 3, -3, -3), 9, 9)
        inner = box.adjusted(14, 12, -14, -12)
        top = inner.top()
        picture = self._view.big_picture(inner.width())
        if not picture.isNull():
            size = picture.size() / picture.devicePixelRatio()
            painter.drawPixmap(inner.left() + (inner.width() - size.width()) // 2, top, picture)
            top += size.height() + 8
        metrics = QFontMetrics(self._font(base, bold=True))
        painter.setFont(self._font(base, bold=True))
        painter.setPen(ink)
        title = row.title if isinstance(row.data, Path) or not row.detail else f"{row.title} - {row.detail}"
        painter.drawText(QRect(inner.left(), top, inner.width(), metrics.height()), 0,
                         metrics.elidedText(title, Qt.TextElideMode.ElideRight, inner.width()))
        top += metrics.height() + 2
        small = self._font(base, -1)
        painter.setFont(small)
        details = self._view.details
        if details.facts:
            height = QFontMetrics(small).lineSpacing() * len(details.facts.split("\n"))
            painter.setPen(muted)
            painter.drawText(QRect(inner.left(), top, inner.width(), height), 0, details.facts)
            top += height + 4
        if details.notes:
            painter.setPen(ink)
            notes = QRect(inner.left(), top, inner.width(), self._notes_rect(inner.width(), details.notes, small))
            painter.setClipRect(notes)
            painter.drawText(notes, int(Qt.TextFlag.TextWordWrap), details.notes)


class ProjectRows(QListWidget):
    """The list: its rows, the one that is open, and the pictures already read."""

    open_requested = Signal(object)
    #: A category's heading was clicked: its name.
    category_clicked = Signal(str)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.details = Details()
        self._thumbnails: dict[tuple[bool, object], QPixmap] = {}  #: by (a demo, its path)
        self._big: tuple[int, QPixmap] | None = None
        self._pressed: object = None
        self._hover = -1
        self.setObjectName("projectList")
        self.setFrameShape(QFrame.Shape.NoFrame)
        apply_fusion_for_item_view_styling(self)
        self.setItemDelegate(_RowPainter(self))
        self.setMouseTracking(True)
        self.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.setResizeMode(QListWidget.ResizeMode.Adjust)
        self.setMinimumHeight(120)
        self.itemSelectionChanged.connect(self._show_selected)

    # -- Its rows

    def set_rows(self, rows: list[Row]) -> None:
        """Show *rows*, the project that was open still so where it is among them."""
        chosen, place = self.selected(), self.verticalScrollBar().value()
        self.blockSignals(True)
        try:
            self.clear()
            for row in rows:
                item = QListWidgetItem(row.title, self)
                item.setData(Qt.ItemDataRole.UserRole, row)
                if row.kind != "project":
                    item.setFlags(Qt.ItemFlag.NoItemFlags)  # the arrow keys pass over it
        finally:
            self.blockSignals(False)
        projects = [place for place, row in enumerate(rows) if row.kind == "project"]
        same = next((at for at in projects if rows[at].data == chosen), None) if chosen is not None else None
        if projects:
            self.setCurrentRow(projects[0] if same is None else same)
        self._show_selected()
        if same is not None:
            self.verticalScrollBar().setValue(place)
        elif rows:
            self.scrollToTop()

    def row(self, at: int) -> Row:
        return self.item(at).data(Qt.ItemDataRole.UserRole)

    def rows(self) -> list[Row]:
        return [self.row(at) for at in range(self.count())]

    def selected(self) -> object:
        """The data of the row that is open; None without one."""
        items = self.selectedItems()
        return items[0].data(Qt.ItemDataRole.UserRole).data if items else None

    def select(self, data: object) -> None:
        self.setCurrentRow(next(at for at, row in enumerate(self.rows()) if row.kind == "project" and row.data == data))

    def is_open(self, index: QModelIndex | QPersistentModelIndex) -> bool:
        return self.selectionModel().isSelected(QModelIndex(index))

    def hovered(self, index: QModelIndex | QPersistentModelIndex) -> bool:
        return index.row() == self._hover

    def _show_selected(self) -> None:
        data = self.selected()
        self.details = describe(data) if data is not None else Details()
        self._big = None
        items = self.selectedItems()
        if items:
            items[0].setToolTip(f"<p>{html.escape(self.details.notes)}</p>" if self.details.notes else "")
        self.doItemsLayout()  # the open row is taller: the rows after it move
        if items:
            self.scrollToItem(items[0])

    # -- Pictures

    def thumbnail(self, data: object) -> QPixmap:
        """The small picture of *data*, read when its row is first seen."""
        key = (isinstance(data, DemoProject), data.source_path if isinstance(data, DemoProject) else data)
        if key not in self._thumbnails:
            self._thumbnails[key] = self._scaled(_row_picture(data), THUMB_SIZE)
        return self._thumbnails[key]

    def big_picture(self, width: int) -> QPixmap:
        """The open row's picture, for a row *width* wide."""
        if self._big is None or self._big[0] != width:
            self._big = (width, self._scaled(self.details.picture, QSize(width, PREVIEW_HEIGHT)))
        return self._big[1]

    def _scaled(self, png: bytes | None, size: QSize) -> QPixmap:
        picture = QPixmap()
        if not png or not picture.loadFromData(png):
            return QPixmap()
        ratio = self.devicePixelRatioF()
        picture = picture.scaled(size * ratio, Qt.AspectRatioMode.KeepAspectRatio,
                                 Qt.TransformationMode.SmoothTransformation)
        picture.setDevicePixelRatio(ratio)
        return picture

    def forget_pictures(self) -> None:
        """Read the recent projects' pictures again: they may have been drawn anew."""
        self._thumbnails = {key: picture for key, picture in self._thumbnails.items() if key[0]}

    # -- Mouse and keyboard

    def mousePressEvent(self, event: QMouseEvent) -> None:  # noqa: N802 - Qt override
        item = self.itemAt(event.position().toPoint())
        row: Row | None = item.data(Qt.ItemDataRole.UserRole) if item is not None else None
        self._pressed = row.data if row is not None and row.kind == "project" else None
        if row is not None and row.kind == "category" and event.button() == Qt.MouseButton.LeftButton:
            self.category_clicked.emit(str(row.data))
            return
        if self._pressed is not None:  # elsewhere, the open row stays so
            super().mousePressEvent(event)

    def mouseDoubleClickEvent(self, event: QMouseEvent) -> None:  # noqa: N802 - Qt override
        # The project of the first click: it opened that row, and another may be under the pointer since.
        if self._pressed is not None:
            self.open_requested.emit(self._pressed)
        else:
            self.mousePressEvent(event)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:  # noqa: N802 - Qt override
        # Not the view's own: a press held and moved would open every row it passes.
        self._set_hover(self.indexAt(event.position().toPoint()).row())

    def leaveEvent(self, event) -> None:  # noqa: N802 - Qt override
        self._set_hover(-1)
        super().leaveEvent(event)

    def _set_hover(self, at: int) -> None:
        if at != self._hover:
            self._hover = at
            self.viewport().update()

    def keyPressEvent(self, event: QKeyEvent) -> None:  # noqa: N802 - Qt override
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and self.selected() is not None:
            self.open_requested.emit(self.selected())
        else:
            super().keyPressEvent(event)

    def resizeEvent(self, event: QResizeEvent) -> None:  # noqa: N802 - Qt override
        super().resizeEvent(event)
        if event.size().width() != event.oldSize().width():
            self.scheduleDelayedItemsLayout()  # the notes wrap elsewhere


class ProjectsPanel(QFrame):
    """The page: New, Open… and Export…, the search, the list, and under it Open and Clear list."""

    #: Open was pressed, or a project double-clicked.
    recent_requested = Signal(object)  # its path
    demo_requested = Signal(object)  # the DemoProject
    clear_requested = Signal()

    def __init__(self, parent: QWidget | None = None, *, new: Callable[[], object], open_file: Callable[[], object],
                 export: Callable[[], object]) -> None:
        super().__init__(parent)
        self.setObjectName("fileProjectsPanel")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(10)

        icons = {action: action_presentation(action) for action in ("new", "open")}
        start, out = Capsule(self, spacing=2), Capsule(self, spacing=2)
        self.new_button = start.add(text_button(start, icons["new"][0], icons["new"][1], icons["new"][2], new))
        start.add_line()
        self.open_file_button = start.add(
            text_button(start, icons["open"][0], icons["open"][1] + "…", icons["open"][2], open_file))
        self.export_button = out.add(text_button(
            out, action_presentation("save")[0], _("Export…"),
            _("A report (HTML, PDF), the data in Excel, or a copy of the project"), export))
        top = QHBoxLayout()
        top.setSpacing(8)
        top.addWidget(start)
        top.addStretch(1)
        top.addWidget(out)
        layout.addLayout(top)

        self.search = dress_search_field(QLineEdit(self), _("Search"))
        self.search.textChanged.connect(self._fill)
        layout.addWidget(self.search)

        self.list = ProjectRows(self)
        self.list.itemSelectionChanged.connect(self._update_buttons)
        self.list.open_requested.connect(self._open)
        self.list.category_clicked.connect(self._toggle)
        layout.addWidget(self.list, 1)

        buttons = QHBoxLayout()
        stdSizeAndlayout(buttons)
        self.open_button = create_action_button(parent=self, action_id="open", action=self.open_selected,
                                                layout=buttons)
        self.open_button.setToolTip(_("Open this project"))
        self.open_button.setProperty("primary", True)
        # On the line of the red one, which is laid out so too (mark_destructive_button).
        self.open_button.setAttribute(Qt.WidgetAttribute.WA_LayoutUsesWidgetRect, IS_MACOS)
        clear_icon, _text, _tooltip = action_presentation("clear")
        self.clear_button = create_action_button(
            parent=self, action_id="clear", action=self.clear_requested.emit, layout=buttons,
            presentation=(clear_icon, _("Clear list"), _("Forget the list of recently opened projects")))
        # Red: the one button here a misclick cannot undo.
        mark_destructive_button(self.clear_button)
        buttons.addStretch(1)
        layout.addLayout(buttons)
        closed = get_value(CLOSED_KEY, [])
        self._closed = {str(name) for name in closed} if isinstance(closed, list) else set()
        self._recent: list[Path] = []
        self.refresh()

    def refresh(self) -> None:
        """Read the recent projects again."""
        self._recent = [Path(path) for path in get_recent_databases()]
        self.list.forget_pictures()
        self._fill()

    def _fill(self) -> None:
        words = self.search.text().casefold().split()

        def found(*texts: str) -> bool:
            text = " ".join(texts).casefold()
            return all(word in text for word in words)

        home = str(Path.home())
        rows: list[Row] = []
        for path in self._recent:
            folder = str(path.parent)
            if folder.startswith(home):
                folder = "~" + folder[len(home):]
            if found(path.stem, folder):
                rows.append(Row("project", path.stem, folder, path))
        if rows or not words:
            rows = [Row("section", _("Recent")), *(rows or [Row("note", _("No recent projects"))])]

        demos: list[Row] = []
        catalogue, count = demo_projects(), 0
        for name in DEMO_CATEGORIES:
            group = [demo for demo in catalogue if demo.category == name]
            shared = Counter(_(demo.file_name).partition(" - ")[0] for demo in group)
            group = [demo for demo in group if found(_(demo.file_name), _(demo.category), _(demo.description))]
            if not group:
                continue
            count += len(group)
            closed = name in self._closed and not words  # a search looks in them all
            demos.append(Row("category", _(name), str(len(group)), name, closed=closed))
            if not closed:
                demos += [Row("project", *_demo_words(demo, shared), demo) for demo in group]
        if demos:
            demos.insert(0, Row("section", _("Demo"), str(count), line=bool(rows)))
        self.list.set_rows(rows + demos or [Row("note", _("No project matches the search"))])
        self._update_buttons()

    def _toggle(self, category: str) -> None:
        if self.search.text().strip():
            return
        self._closed ^= {category}
        set_value(CLOSED_KEY, sorted(self._closed))
        self._fill()

    def _update_buttons(self) -> None:
        self.open_button.setEnabled(self.list.selected() is not None and self.list.details.openable)
        self.clear_button.setEnabled(bool(self._recent))

    def open_selected(self) -> None:
        if self.list.selected() is not None:
            self._open(self.list.selected())

    def _open(self, data: object) -> None:
        (self.demo_requested if isinstance(data, DemoProject) else self.recent_requested).emit(data)
