"""The other widgets of Apple's SF Symbols app - its bars, inspector, table -, tried in sf_gallery.py.

The application does not use them: its own bars and pages took their look instead (app/widgets/sf_widgets.py,
capsule.py), and the helpers that draw are shared from there.
"""
from __future__ import annotations

from collections.abc import Callable

from PySide6.QtCore import QEvent, QModelIndex, QPersistentModelIndex, QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QFont, QIcon, QPainter, QPalette
from PySide6.QtWidgets import (
    QAbstractButton,
    QAbstractItemView,
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QScrollArea,
    QSizePolicy,
    QStackedWidget,
    QStyledItemDelegate,
    QStyleOptionViewItem,
    QTableView,
    QVBoxLayout,
    QWidget,
)

from app.styles.icons import symbol_icon
from app.widgets.sf_widgets import (
    CAPSULE_HEIGHT,
    RADIUS_CONTROL,
    RADIUS_ROW,
    TOOLBAR_HEIGHT,
    SFSidebarRow,
    _draw_chevrons,
    _draw_icon,
    _focus_ring,
    _font,
    _ink,
    _is_dark,
    _paint_switch,
    _painter,
    _round,
    _text,
)

RADIUS_CARD = 12
CONTROL_HEIGHT = 24

_SCROLL_SHEET = """
QScrollBar:vertical { background: transparent; width: 10px; margin: 0; }
QScrollBar:horizontal { background: transparent; height: 10px; margin: 0; }
QScrollBar::handle { background: %s; border-radius: 3px; margin: 2px; }
QScrollBar::handle:vertical { min-height: 28px; }
QScrollBar::handle:horizontal { min-width: 28px; }
QScrollBar::add-line, QScrollBar::sub-line { width: 0; height: 0; }
QScrollBar::add-page, QScrollBar::sub-page { background: transparent; }
"""


def _side_ground(widget: QWidget) -> QColor:
    """The grey the sidebar and the inspector share."""
    return QColor("#28282a") if _is_dark(widget) else QColor("#f1f1f3")


def _css(colour: QColor) -> str:
    return f"rgba({colour.red()}, {colour.green()}, {colour.blue()}, {colour.alphaF():.3f})"


def _set_sheet(widget: QWidget, sheet: str) -> None:
    """Install *sheet* only when it is another one: setting a sheet is itself a palette change, without end."""
    if widget.property("sfSheet") != sheet:
        widget.setProperty("sfSheet", sheet)
        widget.setStyleSheet(sheet)


class _HoverButton(QAbstractButton):
    """A button that paints itself and repaints under the pointer."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover, True)
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)


class SFScrollArea(QScrollArea):
    """Vertical scrolling with a thin handle, no arrows, on whatever ground is behind."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWidgetResizable(True)
        self.setFrameShape(QScrollArea.Shape.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.viewport().setAutoFillBackground(False)
        self._restyle()

    def setWidget(self, widget: QWidget) -> None:  # noqa: N802 - Qt override
        super().setWidget(widget)
        widget.setAutoFillBackground(False)

    def _restyle(self) -> None:
        _set_sheet(self, "SFScrollArea { background: transparent; border: none; }"
                   + _SCROLL_SHEET % _css(_ink(self, 0.28)))

    def changeEvent(self, event: QEvent) -> None:  # noqa: N802 - Qt override
        if event.type() == QEvent.Type.PaletteChange:
            self._restyle()
        super().changeEvent(event)


class SFSidebar(QWidget):
    """Sections of rows on the side grey, with room above for the window's lights and a few round buttons."""

    current_changed = Signal(str)

    def __init__(self, parent: QWidget | None = None, *, width: int = 220) -> None:
        super().__init__(parent)
        self.setFixedWidth(width)
        self._group = QButtonGroup(self)
        self._group.setExclusive(True)
        self._group.buttonToggled.connect(self._toggled)
        self._rows: dict[str, SFSidebarRow] = {}
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 1, 8)
        layout.setSpacing(0)
        header = QWidget(self)
        header.setFixedHeight(TOOLBAR_HEIGHT)
        self._header = QHBoxLayout(header)
        self._header.setContentsMargins(84, 0, 8, 0)  # 84: past the window's three lights
        self._header.setSpacing(8)
        self._header.addStretch(1)
        layout.addWidget(header)
        scroller = SFScrollArea(self)
        body = QWidget(scroller)
        self._body = QVBoxLayout(body)
        self._body.setContentsMargins(10, 0, 10, 0)
        self._body.setSpacing(0)
        self._body.addStretch(1)
        scroller.setWidget(body)
        layout.addWidget(scroller, 1)

    def add_header_widget(self, widget: QWidget) -> None:
        self._header.addWidget(widget)

    def add_section(self, title: str) -> None:
        label = QLabel(title, self)
        label.setFont(_font(self, 11, QFont.Weight.DemiBold))
        label.setContentsMargins(6, 12 if self._rows else 2, 0, 4)
        label.setForegroundRole(QPalette.ColorRole.PlaceholderText)
        self._body.insertWidget(self._body.count() - 1, label)

    def add_item(self, key: str, text: str, icon: QIcon, *, tinted: bool = True) -> SFSidebarRow:
        """A row; *tinted* False keeps the icon's own colours (a coloured tile)."""
        row = SFSidebarRow(text, icon, self, tinted=tinted)
        self._rows[key] = row
        self._group.addButton(row)
        self._body.insertWidget(self._body.count() - 1, row)
        return row

    def current(self) -> str:
        return next((key for key, row in self._rows.items() if row.isChecked()), "")

    def select(self, key: str) -> None:
        self._rows[key].setChecked(True)

    def _toggled(self, _button: QAbstractButton, checked: bool) -> None:
        if checked:
            self.current_changed.emit(self.current())

    def paintEvent(self, _event) -> None:  # noqa: N802 - Qt override
        painter = _painter(self)
        painter.fillRect(self.rect(), _side_ground(self))
        painter.fillRect(self.width() - 1, 0, 1, self.height(), _ink(self, 0.10))


class SFToolButton(_HoverButton):
    """An icon alone: round with an edge on its own, bare inside an :class:`SFCapsule`."""

    def __init__(self, icon: QIcon, tooltip: str, parent: QWidget | None = None, *, framed: bool = True) -> None:
        super().__init__(parent)
        self.setIcon(icon)
        self.setToolTip(tooltip)
        self.setAccessibleName(tooltip)
        self._framed = framed
        self.setFixedSize(CAPSULE_HEIGHT if framed else 34, CAPSULE_HEIGHT if framed else 30)

    def paintEvent(self, _event) -> None:  # noqa: N802 - Qt override
        painter = _painter(self)
        rect = QRectF(self.rect())
        radius = rect.height() / 2
        level = 0.13 if self.isChecked() or self.isDown() else 0.06 if self.underMouse() and self.isEnabled() else 0.0
        if self._framed:
            _round(painter, rect, radius, _ink(self, max(level, 0.03)), _ink(self, 0.12))
        elif level:
            _round(painter, rect, radius, _ink(self, level))
        _draw_icon(painter, self.icon(), rect.center(), 18, _text(self))
        _focus_ring(self, painter, rect, radius)


class SFCapsule(QWidget):
    """Tool buttons sharing one capsule; *exclusive*, one of them is always the chosen one."""

    def __init__(self, parent: QWidget | None = None, *, exclusive: bool = False) -> None:
        super().__init__(parent)
        self.setFixedHeight(CAPSULE_HEIGHT)
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        self._group = QButtonGroup(self) if exclusive else None
        self._separators: list[QWidget] = []
        self._layout = QHBoxLayout(self)
        self._layout.setContentsMargins(3, 3, 3, 3)
        self._layout.setSpacing(2)

    def add_button(self, icon: QIcon, tooltip: str, clicked: Callable[[], object] | None = None) -> SFToolButton:
        button = SFToolButton(icon, tooltip, self, framed=False)
        if self._group is not None:
            button.setCheckable(True)
            button.setChecked(not self._group.buttons())
            self._group.addButton(button)
        if clicked is not None:
            button.clicked.connect(lambda _checked=False: clicked())
        self._layout.addWidget(button)
        return button

    def add_separator(self) -> None:
        gap = QWidget(self)
        gap.setFixedWidth(5)
        self._separators.append(gap)
        self._layout.addWidget(gap)

    def paintEvent(self, _event) -> None:  # noqa: N802 - Qt override
        painter = _painter(self)
        _round(painter, QRectF(self.rect()), self.height() / 2, _ink(self, 0.03), _ink(self, 0.12))
        for gap in self._separators:
            painter.fillRect(gap.geometry().center().x(), 9, 1, self.height() - 18, _ink(self, 0.15))


class SFSearchField(QLineEdit):
    """A capsule with a magnifying glass."""

    def __init__(self, placeholder: str = "", parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setPlaceholderText(placeholder)
        self.setAccessibleName(placeholder)
        self.setClearButtonEnabled(True)
        self.setFixedHeight(CAPSULE_HEIGHT)
        # The capsule is painted below; the sheet only clears the application's own field.
        self.setStyleSheet("SFSearchField { background: transparent; border: none; padding: 0 8px 0 34px; }")

    def paintEvent(self, event) -> None:  # noqa: N802 - Qt override
        painter = _painter(self)
        rect = QRectF(self.rect())
        _round(painter, rect, rect.height() / 2, _ink(self, 0.03), _ink(self, 0.12))
        _draw_icon(painter, symbol_icon("magnifyingglass", "edit-find"), QPointF(20, rect.center().y()), 16,
                   _text(self))
        _focus_ring(self, painter, rect, rect.height() / 2 - 1)
        painter.end()
        super().paintEvent(event)


class SFToolbar(QWidget):
    """The bar over the content: a title with a line under it at the left, controls at the right."""

    def __init__(self, title: str = "", subtitle: str = "", parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setFixedHeight(TOOLBAR_HEIGHT)
        self._layout = QHBoxLayout(self)
        self._layout.setContentsMargins(20, 0, 8, 1)
        self._layout.setSpacing(8)
        words = QVBoxLayout()
        words.setSpacing(0)
        self._title = QLabel(self)
        self._title.setFont(_font(self, 13, QFont.Weight.Bold))
        self._subtitle = QLabel(self)
        self._subtitle.setFont(_font(self, 11))
        self._subtitle.setForegroundRole(QPalette.ColorRole.PlaceholderText)
        words.addStretch(1)
        words.addWidget(self._title)
        words.addWidget(self._subtitle)
        words.addStretch(1)
        self._layout.addLayout(words)
        self._layout.addStretch(1)
        self.set_title(title, subtitle)

    def set_title(self, title: str, subtitle: str = "") -> None:
        self._title.setText(title)
        self._subtitle.setText(subtitle)
        self._subtitle.setVisible(bool(subtitle))

    def add_widget(self, widget: QWidget) -> None:
        self._layout.addWidget(widget)

    def paintEvent(self, _event) -> None:  # noqa: N802 - Qt override
        painter = _painter(self)
        painter.fillRect(self.rect(), self.palette().color(QPalette.ColorRole.Base))
        painter.fillRect(0, self.height() - 1, self.width(), 1, _ink(self, 0.10))


class SFSwitch(QCheckBox):
    """A check box shown as a switch, for a setting that takes effect at once."""

    def sizeHint(self) -> QSize:  # noqa: N802 - Qt override
        words = self.fontMetrics().horizontalAdvance(self.text()) + 8 if self.text() else 0
        return QSize(36 + words, CONTROL_HEIGHT)

    minimumSizeHint = sizeHint  # noqa: N815 - Qt override

    def hitButton(self, position) -> bool:  # noqa: N802 - Qt override
        return self.rect().contains(position)

    def paintEvent(self, _event) -> None:  # noqa: N802 - Qt override
        painter = _painter(self)
        _paint_switch(self, painter, QRectF(0, (self.height() - 18) / 2, 36, 18))
        if self.text():
            painter.setPen(_text(self))
            painter.drawText(self.rect().adjusted(44, 0, 0, 0), Qt.AlignmentFlag.AlignVCenter, self.text())


class SFPopup(QComboBox):
    """A combo box shown as a value and a round badge with two chevrons, no frame."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover, True)
        self.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed)
        self.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToContents)
        self.currentIndexChanged.connect(lambda _index: self.updateGeometry())

    def sizeHint(self) -> QSize:  # noqa: N802 - Qt override
        icon = 22 if not self.itemIcon(self.currentIndex()).isNull() else 0
        return QSize(8 + icon + self.fontMetrics().horizontalAdvance(self.currentText()) + 32, CONTROL_HEIGHT)

    def minimumSizeHint(self) -> QSize:  # noqa: N802 - Qt override
        return QSize(60, CONTROL_HEIGHT)

    def wheelEvent(self, event) -> None:  # noqa: N802 - Qt override
        event.ignore()  # the wheel scrolls the panel, not the value

    def paintEvent(self, _event) -> None:  # noqa: N802 - Qt override
        painter = _painter(self)
        rect = QRectF(self.rect())
        if self.underMouse() and self.isEnabled():
            _round(painter, rect, RADIUS_CONTROL, _ink(self, 0.05))
        badge = QRectF(rect.right() - 22, rect.center().y() - 10, 20, 20)
        _round(painter, badge, 10, _ink(self, 0.09))
        _draw_chevrons(painter, badge.center(), _text(self))
        space = self.rect().adjusted(4, 0, -30, 0)
        painter.setPen(_text(self))
        painter.setFont(self.font())
        icon = self.itemIcon(self.currentIndex())
        room = space.width() - (0 if icon.isNull() else 22)
        words = painter.fontMetrics().elidedText(self.currentText(), Qt.TextElideMode.ElideRight, room)
        painter.drawText(space, Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight, words)
        left = space.right() - painter.fontMetrics().horizontalAdvance(words)
        _draw_icon(painter, icon, QPointF(left - 12, rect.center().y()), 14, None)
        _focus_ring(self, painter, rect, RADIUS_CONTROL)


class SFValueField(QLineEdit):
    """A short value on a soft grey ground, no edge."""

    def __init__(self, text: str = "", parent: QWidget | None = None, *, width: int = 60) -> None:
        super().__init__(text, parent)
        self.setFixedSize(width, CONTROL_HEIGHT)
        self.setAlignment(Qt.AlignmentFlag.AlignCenter if width <= 80 else Qt.AlignmentFlag.AlignLeft)
        self.setStyleSheet("SFValueField { background: transparent; border: none; padding: 0 6px; min-height: 0; }")

    def paintEvent(self, event) -> None:  # noqa: N802 - Qt override
        painter = _painter(self)
        _round(painter, QRectF(self.rect()), RADIUS_CONTROL, _ink(self, 0.08))
        _focus_ring(self, painter, QRectF(self.rect()), RADIUS_CONTROL)
        painter.end()
        super().paintEvent(event)


class _SFSegment(_HoverButton):
    def paintEvent(self, _event) -> None:  # noqa: N802 - Qt override
        painter = _painter(self)
        rect = QRectF(self.rect())
        if self.isChecked():
            _round(painter, rect, RADIUS_CONTROL, _ink(self, 0.17))
        elif self.underMouse():
            _round(painter, rect, RADIUS_CONTROL, _ink(self, 0.04))
        if self.icon().isNull():
            painter.setPen(_text(self))
            painter.setFont(_font(self, 12, QFont.Weight.Medium if self.isChecked() else QFont.Weight.Normal))
            painter.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, painter.fontMetrics().elidedText(
                self.text(), Qt.TextElideMode.ElideRight, self.width() - 6))
        else:
            _draw_icon(painter, self.icon(), rect.center(), 16, _text(self))
        _focus_ring(self, painter, rect, RADIUS_CONTROL)


class SFSegmentedControl(QWidget):
    """Equal parts of one bar, words or icons; the names of inspector.SegmentedControl."""

    current_changed = Signal(int)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setFixedHeight(CONTROL_HEIGHT)
        self._group = QButtonGroup(self)
        self._group.setExclusive(True)
        self._group.idToggled.connect(lambda index, on: self.current_changed.emit(index) if on else None)
        self._layout = QHBoxLayout(self)
        self._layout.setContentsMargins(0, 0, 0, 0)
        self._layout.setSpacing(0)

    def add_segment(self, text: str, tooltip: str = "", icon: QIcon | None = None) -> int:
        """*text* names the part; with an *icon* it is only read out and shown as its tooltip."""
        index = len(self._group.buttons())
        segment = _SFSegment(self)
        segment.setCheckable(True)
        segment.setText(text)
        segment.setAccessibleName(text)
        segment.setToolTip(tooltip or text)
        segment.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        if icon is not None:
            segment.setIcon(icon)
        self._layout.addWidget(segment, 1)
        self._group.addButton(segment, index)
        if index == 0:
            segment.setChecked(True)
        return index

    def button(self, index: int) -> QAbstractButton | None:
        return self._group.button(index)

    def count(self) -> int:
        return len(self._group.buttons())

    def current_index(self) -> int:
        return self._group.checkedId()

    def set_current_index(self, index: int) -> None:
        button = self._group.button(index)
        if button is not None:
            button.setChecked(True)

    def paintEvent(self, _event) -> None:  # noqa: N802 - Qt override
        _round(_painter(self), QRectF(self.rect()), RADIUS_CONTROL, _ink(self, 0.065))


class SFGroup(QWidget):
    """A rounded box of rows: a name at the left, its control at the right, a hairline between rows."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._rows: list[QWidget] = []
        self._layout = QVBoxLayout(self)
        self._layout.setContentsMargins(10, 0, 10, 0)
        self._layout.setSpacing(0)

    def add_row(self, text: str, *controls: QWidget, icon: QIcon | None = None, tooltip: str = "") -> QWidget:
        """Returns the row, so that a caller may hide it."""
        row = QWidget(self)
        row.setMinimumHeight(38)
        row.setToolTip(tooltip)
        layout = QHBoxLayout(row)
        layout.setContentsMargins(0, 4, 0, 4)
        layout.setSpacing(8)
        if icon is not None:
            picture = QLabel(row)
            picture.setPixmap(icon.pixmap(QSize(18, 18)))
            picture.setFixedWidth(22)
            layout.addWidget(picture)
        label = QLabel(text, row)
        layout.addWidget(label)
        layout.addStretch(1)
        for control in controls:
            layout.addWidget(control)
            if not control.accessibleName():
                control.setAccessibleName(text)
        if controls:
            label.setBuddy(controls[0])
        self._rows.append(row)
        self._layout.addWidget(row)
        return row

    def paintEvent(self, _event) -> None:  # noqa: N802 - Qt override
        painter = _painter(self)
        _round(painter, QRectF(self.rect()), RADIUS_CARD, _ink(self, 0.06 if _is_dark(self) else 0.03))
        shown = [row for row in self._rows if not row.isHidden()]
        for row in shown[1:]:
            painter.fillRect(10, row.y(), self.width() - 20, 1, _ink(self, 0.08))


class SFInspector(QWidget):
    """The side panel: icon segments over pages of titled groups."""

    current_changed = Signal(int)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setMinimumWidth(260)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(1, 12, 0, 0)
        layout.setSpacing(8)
        self.segments = SFSegmentedControl(self)
        top = QHBoxLayout()
        top.setContentsMargins(12, 0, 12, 0)
        top.addWidget(self.segments)
        layout.addLayout(top)
        self._stack = QStackedWidget(self)
        layout.addWidget(self._stack, 1)
        self._pages: list[QVBoxLayout] = []
        self.segments.current_changed.connect(self._show)

    def add_page(self, title: str, icon: QIcon | None = None) -> int:
        scroller = SFScrollArea(self)
        body = QWidget(scroller)
        layout = QVBoxLayout(body)
        layout.setContentsMargins(12, 4, 12, 12)
        layout.setSpacing(10)
        layout.addStretch(1)
        scroller.setWidget(body)
        self._stack.addWidget(scroller)
        self._pages.append(layout)
        return self.segments.add_segment(title, icon=icon)

    def add_group(self, page: int, title: str = "") -> SFGroup:
        layout = self._pages[page]
        if title:
            label = QLabel(title, self)
            label.setFont(_font(self, 12, QFont.Weight.DemiBold))
            label.setContentsMargins(10, 8, 0, 0)
            layout.insertWidget(layout.count() - 1, label)
        group = SFGroup(self)
        layout.insertWidget(layout.count() - 1, group)
        return group

    def _show(self, index: int) -> None:
        self._stack.setCurrentIndex(index)
        self.current_changed.emit(index)

    def paintEvent(self, _event) -> None:  # noqa: N802 - Qt override
        painter = _painter(self)
        painter.fillRect(self.rect(), _side_ground(self))
        painter.fillRect(0, 0, 1, self.height(), _ink(self, 0.10))


class _SFRowDelegate(QStyledItemDelegate):
    """One rounded grey ground across the chosen row, faint stripes on the others."""

    def paint(self, painter: QPainter, option: QStyleOptionViewItem,
              index: QModelIndex | QPersistentModelIndex) -> None:
        table = self.parent()
        assert isinstance(table, QTableView)
        chosen = table.selectionModel().isSelected(index)
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        rect = QRectF(option.rect)
        if chosen or index.row() % 2:
            # The whole row's rounded box, of which this cell shows its own part.
            header = table.horizontalHeader()
            row = QRectF(6 - header.offset(), rect.top(), max(header.length(), table.viewport().width()) - 12,
                         rect.height())
            painter.setClipRect(rect)
            painter.setBrush(_ink(table, 0.10 if chosen else 0.025))
            painter.drawRoundedRect(row, RADIUS_ROW, RADIUS_ROW)
        painter.setPen(_text(table))
        painter.setFont(_font(table, 13, QFont.Weight.Medium if chosen else QFont.Weight.Normal))
        space = option.rect.adjusted(14, 0, -10, 0)
        alignment = index.data(Qt.ItemDataRole.TextAlignmentRole)
        flags = Qt.AlignmentFlag(alignment) if alignment is not None else (
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        painter.drawText(space, flags, painter.fontMetrics().elidedText(
            self.displayText(index.data(), option.locale), Qt.TextElideMode.ElideRight, space.width()))
        painter.restore()


class SFTable(QTableView):
    """A table without grid or frame: light header, rounded choice, thin scroll bars."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setItemDelegate(_SFRowDelegate(self))
        self.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.setShowGrid(False)
        self.setFrameShape(QTableView.Shape.NoFrame)
        self.setHorizontalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.verticalHeader().hide()
        self.verticalHeader().setDefaultSectionSize(28)
        header = self.horizontalHeader()
        header.setHighlightSections(False)
        header.setDefaultAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        header.setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        self._restyle()

    def _restyle(self) -> None:
        grey, line = _css(_text(self, secondary=True)), _css(_ink(self, 0.10))
        _set_sheet(
            self,
            "SFTable { background: palette(base); border: none; outline: 0;"
            " selection-background-color: transparent; }"  # Qt's own band, under the delegate's rounded one
            "QHeaderView { background: palette(base); border: none; }"
            f"QHeaderView::section {{ background: palette(base); color: {grey}; border: none;"
            f" border-bottom: 1px solid {line}; padding: 5px 8px 5px 14px; font-size: 11pt; font-weight: 500; }}"
            + _SCROLL_SHEET % _css(_ink(self, 0.28)))

    def changeEvent(self, event: QEvent) -> None:  # noqa: N802 - Qt override
        if event.type() == QEvent.Type.PaletteChange:
            self._restyle()
        super().changeEvent(event)
