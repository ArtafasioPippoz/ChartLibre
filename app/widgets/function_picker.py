"""Choose a function: a search over a tree of them, each with its description and a small picture - or write one.

Fit Curve and Function show the same list with it. A formula and a function whose values come from a routine
have different colours (the legend below says which). The picture is drawn when its row is first seen, one at a
time while the window is idle, and kept for as long as the application runs.

New and Edit turn to a second page, the form of Functions and scripts (FitFunctionForm): saved, the function is
one of the project's and :attr:`FunctionPicker.saved` tells the window, which lists it and chooses it.
"""
from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import Any

import numpy as np
from PySide6.QtCore import QEvent, QModelIndex, QObject, QPersistentModelIndex, QPointF, QRect, QSize, Qt, QTimer
from PySide6.QtCore import Signal
from PySide6.QtGui import QColor, QImage, QPainter, QPalette, QPen, QPixmap, QPolygonF
from PySide6.QtWidgets import (
    QApplication,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QStackedLayout,
    QStyle,
    QStyledItemDelegate,
    QStyleOptionViewItem,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from app.functions import previews
from app.styles.style import mark_editor_panel
from app.utils.i18n import _
from app.utils.logger import applogger

#: The category of the project's own functions, listed first.
OWN = "Stored functions"


def _is_from_pack(model: Mapping[str, Any]) -> bool:
    """Whether *model* is a class of an installed extension pack: the pack's marker is in a folder above it."""
    from app.utils.packs import MARKER

    path = str(model.get("path", "") or "")
    return bool(path) and any((folder / MARKER).is_file() for folder in Path(path).resolve().parents)


def fit_catalog(repo: Any, curves: Any = None, surfaces: Any = None, *,
                packs: bool = True) -> dict[str, list[dict[str, Any]]]:
    """Fit Curve's functions by category: the library's formulas - curves and surfaces, from the scanners given
    or new ones -, the installed packs' models and the project's own (Stored functions). No complex one: it is
    no model of data.

    *packs* False leaves the packs' models out, for a list of formulas alone: they are Python classes, whose
    fitted curve is a table and not a function of the project.
    """
    from app.data_operations.sympy_store import catalog as stored_catalog
    from app.functions import complex_field, library
    from app.scanners.functions_scanner import FunctionScanner, SurfaceFunctionScanner

    def is_model(model: Mapping[str, Any]) -> bool:
        if model.get("path"):  # a Python class: a pack's is a model, the samples of app/functions are not
            return packs and _is_from_pack(model)
        entry = library.get(str(model.get("name", "")))
        return entry is not None and entry.get("kind") == "expression" and "plane" not in entry

    merged: dict[str, list[dict[str, Any]]] = {}
    for scanner in (curves or FunctionScanner(), surfaces or SurfaceFunctionScanner()):
        for category, models in scanner.catalog().items():
            if kept := [model for model in models if is_model(model)]:
                merged.setdefault(category, []).extend(kept)
                merged[category].sort(key=lambda item: str(item.get("name", "")).lower())
    try:
        stored = [item for item in stored_catalog(repo) if complex_field.unwrap(str(item.get("code_string", ""))) is None]
    except Exception:
        applogger.exception("Could not load stored SymPy functions")
        stored = []
    if stored:
        merged[OWN] = sorted(stored, key=lambda item: str(item.get("name", "")).lower())
    return dict(sorted(merged.items(), key=lambda item: item[0].lower()))
PAYLOAD_ROLE = Qt.ItemDataRole.UserRole
_WORDS_ROLE = Qt.ItemDataRole.UserRole + 1
_NUMERICAL_ROLE = Qt.ItemDataRole.UserRole + 2

_PICTURE = QSize(56, 32)
_MARGIN = 5
#: A row narrower than this has no picture: the words need the room.
_NARROW = 210
#: Formula and routine, on a light background and on a dark one.
_COLOURS = {False: ("#1f5fbf", "#b45309"), True: ("#7fb2ff", "#f5b255")}
#: Dark to light, for a surface.
_MAP = np.array([(68, 1, 84), (59, 82, 139), (33, 145, 140), (94, 201, 98), (253, 231, 37)], dtype=float)

#: The pictures drawn so far; None for a function that has none.
_PIXMAPS: dict[tuple, QPixmap | None] = {}


def _is_dark(palette: QPalette) -> bool:
    return palette.color(QPalette.ColorRole.Base).lightness() < 128


def _colour(palette: QPalette, numerical: bool) -> QColor:
    return QColor(_COLOURS[_is_dark(palette)][numerical])


def _key(payload: Mapping[str, Any], colour: QColor, ratio: float) -> tuple:
    return (str(payload.get("name", "")), str(payload.get("code_string", "")), tuple(payload.get("p0", ())),
            colour.name(), ratio)


def create_preview(payload: Mapping[str, Any], colour: QColor, ratio: float = 1.0) -> QPixmap | None:
    """The function's picture, a line for a curve and a map for a surface; None when it has none."""
    try:
        values = previews.sample(payload)
    except Exception as exc:  # a formula of the project that does not work: its row says nothing worse
        applogger.debug("No preview of %s: %s", payload.get("name"), exc)
        return None
    if values is None:
        return None
    values = previews.scaled(values)
    pixmap = QPixmap(_PICTURE * ratio)
    pixmap.setDevicePixelRatio(ratio)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
    if values.ndim == 2:
        place = np.nan_to_num(values[::-1], nan=0.0) * (len(_MAP) - 1)
        rgb = np.stack([np.interp(place, range(len(_MAP)), _MAP[:, c]) for c in range(3)], axis=-1)
        rgb = np.ascontiguousarray(rgb.astype(np.uint8))
        side = rgb.shape[0]
        image = QImage(rgb.data, side, side, 3 * side, QImage.Format.Format_RGB888)
        painter.drawImage(QRect((_PICTURE.width() - _PICTURE.height()) // 2, 0, _PICTURE.height(),
                                _PICTURE.height()), image)
    else:
        painter.setPen(QPen(colour, 1.4))
        across = np.linspace(2, _PICTURE.width() - 2, len(values))
        line: list[QPointF] = []
        for x, y in zip(across, values):
            if np.isfinite(y):
                line.append(QPointF(float(x), float(2 + (1 - y) * (_PICTURE.height() - 4))))
                continue
            painter.drawPolyline(QPolygonF(line))
            line = []
        painter.drawPolyline(QPolygonF(line))
    painter.end()
    return pixmap


class _FunctionDelegate(QStyledItemDelegate):
    """A function's row: its name in the colour of its kind, the description in grey under it, the picture."""

    def __init__(self, picker: FunctionPicker) -> None:
        super().__init__(picker)
        self._picker = picker

    def sizeHint(self, option: QStyleOptionViewItem, index: QModelIndex | QPersistentModelIndex) -> QSize:
        size = super().sizeHint(option, index)
        if index.data(PAYLOAD_ROLE) is None:
            return size
        lines = option.fontMetrics.height() + self._small(option).height()
        return QSize(120, max(lines, _PICTURE.height()) + 2 * _MARGIN)

    @staticmethod
    def _small(option: QStyleOptionViewItem) -> Any:
        from PySide6.QtGui import QFontMetrics

        return QFontMetrics(_FunctionDelegate._small_font(option))

    @staticmethod
    def _small_font(option: QStyleOptionViewItem) -> Any:
        from PySide6.QtGui import QFont

        font = QFont(option.font)
        if font.pointSizeF() > 0:
            font.setPointSizeF(font.pointSizeF() * 0.85)
        else:
            font.setPixelSize(max(9, round(font.pixelSize() * 0.85)))
        return font

    def paint(self, painter: QPainter, option: QStyleOptionViewItem,
              index: QModelIndex | QPersistentModelIndex) -> None:
        payload = index.data(PAYLOAD_ROLE)
        if payload is None:
            super().paint(painter, option, index)
            return
        row = QStyleOptionViewItem(option)
        self.initStyleOption(row, index)
        row.text = ""
        style = row.widget.style() if row.widget is not None else QApplication.style()
        style.drawControl(QStyle.ControlElement.CE_ItemViewItem, row, painter, row.widget)

        palette, numerical = option.palette, bool(index.data(_NUMERICAL_ROLE))
        chosen = bool(option.state & QStyle.StateFlag.State_Selected)
        colour = _colour(palette, numerical)
        inner = option.rect.adjusted(_MARGIN, _MARGIN, -_MARGIN, -_MARGIN)
        painter.save()
        if option.rect.width() >= _NARROW:
            pixmap = self._picker.picture(payload, colour)
            place = QRect(inner.right() - _PICTURE.width() + 1, inner.center().y() - _PICTURE.height() // 2 + 1,
                          _PICTURE.width(), _PICTURE.height())
            if pixmap is not None:
                if chosen:  # its own ground: the line's colour would drown in the selection's
                    painter.setPen(Qt.PenStyle.NoPen)
                    painter.setBrush(palette.color(QPalette.ColorRole.Base))
                    painter.drawRoundedRect(place.adjusted(-2, -2, 2, 2), 4, 4)
                painter.drawPixmap(place.topLeft(), pixmap)
            inner.setRight(place.left() - 8)

        text = palette.color(QPalette.ColorRole.HighlightedText if chosen else QPalette.ColorRole.Text)
        name = QRect(inner.left(), inner.top(), inner.width(), option.fontMetrics.height())
        painter.setFont(option.font)
        painter.setPen(text if chosen else colour)
        shown = str(index.data(Qt.ItemDataRole.DisplayRole) or "")
        painter.drawText(name, Qt.AlignmentFlag.AlignVCenter,
                         option.fontMetrics.elidedText(shown, Qt.TextElideMode.ElideRight, name.width()))
        muted = QColor(text)
        muted.setAlphaF(0.8 if chosen else 0.6)
        painter.setPen(muted)
        small = self._small_font(option)
        painter.setFont(small)
        words = QRect(inner.left(), name.bottom() + 1, inner.width(), self._small(option).height())
        description = _(str(payload.get("description", ""))) if payload.get("description") else ""
        painter.drawText(words, Qt.AlignmentFlag.AlignVCenter,
                         self._small(option).elidedText(description, Qt.TextElideMode.ElideRight, words.width()))
        painter.restore()


class FunctionPicker(QWidget):
    """The search, the tree - its items carry the catalogue's payload in UserRole - and the page to write one."""

    #: A function is about to be written in the project; it was, under this name.
    about_to_save = Signal()
    saved = Signal(str)
    #: The page turned: True, a function is being written; False, the list is back.
    writing = Signal(bool)

    def __init__(self, parent: QWidget | None = None, *, repo: Callable[[], Any], form: Any = None) -> None:
        """*form*: a FitFunctionForm shown beside the list, that New and Edit fill; none, the picker has its own,
        on a second page."""
        super().__init__(parent)
        self._repo = repo
        self.search = QLineEdit(self)
        self.search.setPlaceholderText(_("Search functions..."))
        self.search.setToolTip(_("Search by name, category, description or keyword."))
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self.filter)
        self.search.installEventFilter(self)
        self.tree = QTreeWidget(self)
        self.tree.setHeaderHidden(True)
        self.tree.setMinimumHeight(170)
        self.tree.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.tree.setVerticalScrollMode(QTreeWidget.ScrollMode.ScrollPerPixel)
        self.tree.setIndentation(12)
        self.tree.setItemDelegate(_FunctionDelegate(self))
        mark_editor_panel(self.tree)
        self.legend = QLabel(self)
        self.legend.setProperty("muted", True)
        self._write_legend()
        self.new_button = QPushButton(_("New..."), self)
        self.new_button.setToolTip(_("Write a function: a formula or Python code, saved in the project"))
        self.new_button.clicked.connect(lambda: self.write())
        self.edit_button = QPushButton(_("Edit..."), self)
        self.edit_button.setToolTip(_("Change the chosen function; one of the library's is copied into the project"))
        self.edit_button.clicked.connect(self._edit_current)
        self.tree.currentItemChanged.connect(self._sync_edit)
        self.tree.itemDoubleClicked.connect(lambda *_a: self._edit_current())
        for button in (self.new_button, self.edit_button):
            button.setAutoDefault(False)

        listed = QWidget(self)
        layout = QVBoxLayout(listed)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)
        layout.addWidget(self.search)
        layout.addWidget(self.tree, 1)
        below = QHBoxLayout()
        below.addWidget(self.legend, 1)
        below.addWidget(self.new_button)
        below.addWidget(self.edit_button)
        layout.addLayout(below)
        self._pages = QStackedLayout(self)
        self._pages.setContentsMargins(0, 0, 0, 0)
        self._pages.addWidget(listed)
        self._pages.currentChanged.connect(lambda index: self.writing.emit(index == 1))
        #: The form that writes a function (FitFunctionForm): the one given, or made when first asked for.
        self.form: Any = form
        self._beside = form is not None
        if form is not None:
            form.about_to_save.connect(self.about_to_save)
            form.saved.connect(self._written)
        self._sync_edit()
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        #: The pictures asked for by the rows seen, not drawn yet.
        self._waiting: dict[tuple, tuple[Mapping[str, Any], QColor, float]] = {}
        self._idle = QTimer(self)
        self._idle.setInterval(0)
        self._idle.timeout.connect(self._draw_next)

    # ---------- the list ----------
    def fill(self, catalog: Mapping[str, Sequence[Mapping[str, Any]]]) -> None:
        """Show *catalog* (payloads by category): the project's own first and open, the others closed.

        Names and categories are translated for display only: the payload keeps the English name, which is what
        a saved fit refers to.
        """
        self.tree.clear()
        accent = self.palette().highlight()
        for category in sorted(catalog, key=lambda name: name != OWN):  # stable: the others in their order
            mine = category == OWN
            parent = QTreeWidgetItem([_("Your functions") if mine else _(str(category))])
            parent.setFlags(parent.flags() & ~Qt.ItemFlag.ItemIsSelectable)
            self.tree.addTopLevelItem(parent)
            for payload in catalog[category]:
                name, about = str(payload.get("name", "")), str(payload.get("description", "") or "")
                numerical = previews.is_numerical(payload)
                item = QTreeWidgetItem([_(name)])
                item.setData(0, PAYLOAD_ROLE, payload)
                item.setData(0, _NUMERICAL_ROLE, numerical)
                item.setData(0, _WORDS_ROLE, " ".join((
                    _(name), name, about, _(about) if about else "", str(payload.get("keywords", "") or ""),
                    str(category), parent.text(0))).lower())
                kind = _("Numerical: computed by a routine or by Python code") if numerical else \
                    _("Analytic: a formula")
                item.setToolTip(0, "\n".join(filter(None, (_(name), _(about) if about else "", kind))))
                parent.addChild(item)
            if mine:
                font = parent.font(0)
                font.setBold(True)
                parent.setFont(0, font)
                parent.setForeground(0, accent)
            parent.setExpanded(mine)
        self.filter(self.search.text())

    def filter(self, text: str) -> None:
        """Only the functions that have every word of *text*, their categories open; all of them without."""
        words = text.lower().split()
        current = self.tree.currentItem()
        for index in range(self.tree.topLevelItemCount()):
            parent = self.tree.topLevelItem(index)
            found = 0
            for row in range(parent.childCount()):
                item = parent.child(row)
                has = all(word in item.data(0, _WORDS_ROLE) for word in words)
                item.setHidden(not has)
                found += has
            parent.setHidden(not found)
            if words:
                parent.setExpanded(bool(found))
            else:
                own = index == 0 and parent.font(0).bold()
                parent.setExpanded(own or (current is not None and current.parent() is parent))
        if current is not None and not words:
            self.tree.scrollToItem(current)

    def items(self) -> list[QTreeWidgetItem]:
        """Every function's item, in the order shown."""
        parents = [self.tree.topLevelItem(index) for index in range(self.tree.topLevelItemCount())]
        return [parent.child(row) for parent in parents for row in range(parent.childCount())]

    def select(self, item: QTreeWidgetItem) -> None:
        """Make *item* the chosen function, its category open."""
        item.parent().setExpanded(True)
        self.tree.setCurrentItem(item)

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        """Return chooses the first match; the down arrow goes to the list."""
        if watched is self.search and event.type() == QEvent.Type.KeyPress:
            if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Down):
                item = self.tree.currentItem()
                if item is None or item.isHidden() or item.parent() is None:
                    item = next((one for one in self.items() if not one.isHidden()), None)
                if item is not None:
                    self.select(item)
                if event.key() == Qt.Key.Key_Down:
                    self.tree.setFocus()
                return True  # not the window's default button
        return super().eventFilter(watched, event)

    def changeEvent(self, event: QEvent) -> None:
        super().changeEvent(event)
        if event.type() == QEvent.Type.PaletteChange and hasattr(self, "legend"):
            self._write_legend()

    def _write_legend(self) -> None:
        self.legend.setText("&nbsp;&nbsp;&nbsp;".join(
            f'<span style="color:{_colour(self.tree.palette(), numerical).name()}">●</span> {label}'
            for numerical, label in ((False, _("Analytic")), (True, _("Numerical")))))

    # ---------- writing one ----------
    def write(self, name: str = "", *, stored: bool = False) -> None:
        """Turn to the form: empty, or on the function *name* - the project's own (*stored*) or, as a copy, the
        library's."""
        from app.widgets.fit_function_form import CUSTOM, LIBRARY, PROJECT

        if self.form is None:
            self._build_form()
        self.form.refresh_models()
        self.form.select_model(*((CUSTOM, "") if not name else (PROJECT if stored else LIBRARY, name)))
        if not self._beside:
            self._pages.setCurrentIndex(1)

    def show_list(self) -> None:
        self._pages.setCurrentIndex(0)

    def is_writing(self) -> bool:
        return self._pages.currentIndex() == 1

    def _build_form(self) -> None:
        from app.widgets.fit_function_form import FitFunctionForm

        page = QWidget(self)
        column = QVBoxLayout(page)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(6)
        top = QHBoxLayout()
        back = QPushButton(_("Back to the list"), page)
        back.clicked.connect(self.show_list)
        note = QLabel(_("Saved in the project, it is chosen here."), page)
        note.setProperty("muted", True)
        note.setWordWrap(True)
        top.addWidget(back)
        top.addWidget(note, 1)
        column.addLayout(top)
        inside = QWidget(page)
        parts = QVBoxLayout(inside)
        parts.setContentsMargins(0, 0, 6, 0)
        self.form = FitFunctionForm(inside, repo=self._repo)
        parts.addWidget(self.form)
        parts.addWidget(self.form.preview_box)
        parts.addWidget(self.form.file_box)
        parts.addStretch(1)
        scroll = QScrollArea(page)
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setWidget(inside)
        column.addWidget(scroll, 1)
        for button in page.findChildren(QPushButton):  # Return is the window's OK, not Save or New
            button.setDefault(False)
            button.setAutoDefault(False)
        self.form.about_to_save.connect(self.about_to_save)
        self.form.saved.connect(self._written)
        self._pages.addWidget(page)

    def _written(self, name: str) -> None:
        self.show_list()
        self.saved.emit(name)

    def _editable(self) -> tuple[str, bool] | None:
        """The chosen function as write() takes it; None for one that is no formula of the library."""
        from app.functions import library

        item = self.tree.currentItem()
        payload = item.data(0, PAYLOAD_ROLE) if item is not None else None
        if not isinstance(payload, dict):
            return None
        name = str(payload.get("name", ""))
        if payload.get("_sympy_stored"):
            return name, True
        entry = library.get(name)
        return (str(entry["name"]), False) if entry is not None and entry.get("kind") == "expression" else None

    def _sync_edit(self, *_args: Any) -> None:
        self.edit_button.setEnabled(self._editable() is not None)

    def _edit_current(self) -> None:
        chosen = self._editable()
        if chosen is not None:
            self.write(chosen[0], stored=chosen[1])

    # ---------- the pictures ----------
    def picture(self, payload: Mapping[str, Any], colour: QColor) -> QPixmap | None:
        """The function's picture if it is drawn already; if not, it is asked for and its row painted again."""
        ratio = self.devicePixelRatioF()
        key = _key(payload, colour, ratio)
        if key not in _PIXMAPS:
            self._waiting[key] = (payload, colour, ratio)
            self._idle.start()
        return _PIXMAPS.get(key)

    def _draw_next(self) -> None:
        if self._waiting and self.isVisible():
            key = next(iter(self._waiting))
            _PIXMAPS[key] = create_preview(*self._waiting.pop(key))
            self.tree.viewport().update()
        else:
            self._waiting.clear()  # hidden meanwhile: the rows ask again when they are seen
        if not self._waiting:
            self._idle.stop()
