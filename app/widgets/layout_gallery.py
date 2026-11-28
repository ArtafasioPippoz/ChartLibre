"""Layouts to pick by their drawing (dev/plans/axis_layout_map_plan.txt): the presets as thumbnails of what each
would make of the figure, and the saved templates (Templates/) as a drawing and a name.

A thumbnail is drawn from the layout itself, so a new preset or a new template needs no picture: blocks where
the renderer would put the axes, touching where they share a scale, a small mark for a twin axis.
"""
from __future__ import annotations

from collections.abc import Sequence

from PySide6.QtCore import QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPaintEvent, QPalette, QPen
from PySide6.QtWidgets import QAbstractButton, QGridLayout, QPushButton, QSizePolicy, QVBoxLayout, QWidget

from app.data import figure_templates
from app.plugin_api.charts import layout_presets
from app.plugin_api.charts.layout_edit import FigureLayout, Grid, read_grid, same_shape, sharing_groups
from app.utils.i18n import _

#: Presets side by side in one row of the gallery.
_COLUMNS: int = 4
#: The axes a preset is drawn with when the figure has too few of its own to tell the presets apart.
_SAMPLE_AXES: int = 4
_PICTURE = QSize(52, 40)


def _touching_all_share(grid: Grid, figure: FigureLayout, key: str, along_rows: bool) -> bool:
    """Whether every two blocks on top of one another (*along_rows*), or side by side, share *key* - what
    makes the renderer close that gap."""
    groups = sharing_groups(figure.options(), key)
    pairs = []
    for first in grid.blocks:
        for second in grid.blocks:
            a, b = first.cells(), second.cells()
            step = (1, 0) if along_rows else (0, 1)
            if first != second and any((row + step[0], col + step[1]) in b for row, col in a):
                pairs.append((first.axis_id, second.axis_id))
    return bool(pairs) and all(any({a, b} <= group for group in groups) for a, b in pairs)


class LayoutThumbnail(QAbstractButton):
    """One layout as a small drawing; with a text, the name beside it."""

    def __init__(self, parent: QWidget | None = None, text: str = "") -> None:
        super().__init__(parent)
        self.setText(text)
        self._layout: FigureLayout | None = None
        self._aspect = 4 / 3
        self._current = False
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover, True)

    def show_layout(self, figure: FigureLayout | None, aspect: float, current: bool = False) -> None:
        self._layout, self._current = figure, current
        self._aspect = min(max(aspect, 0.4), 2.5) if aspect > 0 else 4 / 3
        self.update()

    def layout_shown(self) -> FigureLayout | None:
        return self._layout

    def is_current(self) -> bool:
        """Whether the figure is laid out this way already (the thumbnail is outlined)."""
        return self._current

    def sizeHint(self) -> QSize:  # noqa: N802 - Qt override
        words = self.fontMetrics().horizontalAdvance(self.text()) + 8 if self.text() else 0
        return QSize(_PICTURE.width() + 8 + words, _PICTURE.height() + 8)

    def minimumSizeHint(self) -> QSize:  # noqa: N802 - Qt override
        return QSize(_PICTURE.width() + 8, _PICTURE.height() + 8)  # a long name is elided, never wider

    def paintEvent(self, _event: QPaintEvent) -> None:  # noqa: N802 - Qt override
        palette = self.palette()
        ink = palette.color(QPalette.ColorRole.WindowText)
        accent = palette.color(QPalette.ColorRole.Highlight)

        def faded(colour: QColor, alpha: int) -> QColor:
            found = QColor(colour)
            found.setAlpha(alpha if self.isEnabled() else alpha // 2)
            return found

        painter = QPainter(self)
        try:
            painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
            frame = QRectF(self.rect()).adjusted(1.0, 1.0, -1.0, -1.0)
            hovered = self.isEnabled() and (self.underMouse() or self.hasFocus())
            if self._current or hovered:
                painter.setPen(QPen(accent, 1.5) if self._current or self.hasFocus() else Qt.PenStyle.NoPen)
                painter.setBrush(faded(ink, 18) if hovered else Qt.BrushStyle.NoBrush)
                painter.drawRoundedRect(frame, 5.0, 5.0)
            left = 4.0 if self.text() else (self.width() - _PICTURE.width()) / 2
            room = QRectF(left, (self.height() - _PICTURE.height()) / 2, _PICTURE.width(), _PICTURE.height())
            self._draw(painter, room, faded, ink, accent)
            if self.text():
                words = QRectF(room.right() + 8, 0, self.width() - room.right() - 12, self.height())
                painter.setPen(faded(ink, 230))
                painter.drawText(words, Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
                                 painter.fontMetrics().elidedText(self.text(), Qt.TextElideMode.ElideRight,
                                                                  int(words.width())))
        finally:
            painter.end()

    def _draw(self, painter: QPainter, room: QRectF, faded, ink: QColor, accent: QColor) -> None:
        width = min(room.width(), room.height() * self._aspect)
        height = width / self._aspect
        figure = QRectF(room.center().x() - width / 2, room.center().y() - height / 2, width, height)
        painter.setPen(QPen(faded(ink, 80), 1.0))
        painter.setBrush(self.palette().color(QPalette.ColorRole.Base))
        painter.drawRoundedRect(figure, 2.0, 2.0)
        if self._layout is None:
            return
        grid = read_grid(self._layout)
        inner = figure.adjusted(3.0, 3.0, -3.0, -3.0)
        # Shared neighbours are drawn touching, as the chart draws them.
        gap_x = 0.0 if _touching_all_share(grid, self._layout, "sharey", False) else min(2.5, inner.width() / grid.ncols / 4)
        gap_y = 0.0 if _touching_all_share(grid, self._layout, "sharex", True) else min(2.5, inner.height() / grid.nrows / 4)
        cell_w = (inner.width() - gap_x * (grid.ncols - 1)) / grid.ncols
        cell_h = (inner.height() - gap_y * (grid.nrows - 1)) / grid.nrows
        for block in grid.blocks:
            rect = QRectF(inner.left() + block.col * (cell_w + gap_x), inner.top() + block.row * (cell_h + gap_y),
                          block.col_span * cell_w + (block.col_span - 1) * gap_x,
                          block.row_span * cell_h + (block.row_span - 1) * gap_y)
            painter.setPen(QPen(faded(ink, 130), 0.8))
            painter.setBrush(faded(ink, 55))
            painter.drawRect(rect)
            if block.axis_id in grid.twins.values():
                side = min(6.0, rect.width() / 2, rect.height() / 2)
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(faded(accent, 255))
                painter.drawRect(QRectF(rect.right() - side - 1, rect.top() + 1, side, side))


class PresetGallery(QWidget):
    """The layout presets, each drawn as it would arrange the figure's axes."""

    preset_chosen = Signal(str)

    def __init__(self, presets: Sequence[tuple[str, str]], parent: QWidget | None = None) -> None:
        """*presets*: (label, layout_presets constant), in the order shown."""
        super().__init__(parent)
        grid = QGridLayout(self)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setSpacing(4)
        self._labels = {preset: _(label) for label, preset in presets}
        self._thumbnails: dict[str, LayoutThumbnail] = {}
        for number, preset in enumerate(self._labels):
            thumbnail = LayoutThumbnail(self)
            thumbnail.setAccessibleName(self._labels[preset])
            thumbnail.clicked.connect(lambda _checked=False, chosen=preset: self.preset_chosen.emit(chosen))
            self._thumbnails[preset] = thumbnail
            grid.addWidget(thumbnail, number // _COLUMNS, number % _COLUMNS)
        self.show_figure(None, 0.0)

    def thumbnail(self, preset: str) -> LayoutThumbnail:
        return self._thumbnails[preset]

    def show_figure(self, figure: FigureLayout | None, aspect: float) -> None:
        """Draw every preset on *figure*'s axes, outlining the one it already matches. With fewer than two axes
        there is nothing to arrange: the presets are off, drawn on a sample."""
        usable = figure is not None and len(figure.axes) > 1
        base = figure if figure is not None and usable else FigureLayout(
            1, _SAMPLE_AXES, tuple((number + 1, number, {}) for number in range(_SAMPLE_AXES)))
        ids = [axis_id for axis_id, _index, _options in base.axes]
        for preset, thumbnail in self._thumbnails.items():
            shown = base.after(layout_presets.plan_layout(preset, ids))
            thumbnail.show_layout(shown, aspect, current=usable and same_shape(base, shown))
            thumbnail.setEnabled(usable)
            tip = self._labels[preset]
            thumbnail.setToolTip(tip if usable else f"{tip}\n{_('A preset arranges two axes or more.')}")


class TemplateList(QWidget):
    """The saved figure templates, and the button that saves this figure as one."""

    template_chosen = Signal(str)  # its file's path
    save_requested = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(2)
        self._rows = QVBoxLayout()
        self._rows.setSpacing(2)
        layout.addLayout(self._rows)
        self._buttons: list[LayoutThumbnail] = []
        self.save_button = QPushButton(_("Save this layout as a template…"), self)
        self.save_button.clicked.connect(lambda _checked=False: self.save_requested.emit())
        layout.addWidget(self.save_button)
        self.refresh()

    def buttons(self) -> list[LayoutThumbnail]:
        return list(self._buttons)

    def refresh(self) -> None:
        """List the templates there are now."""
        for button in self._buttons:
            self._rows.removeWidget(button)
            button.hide()
            button.deleteLater()
        self._buttons = []
        for name, path in figure_templates.available():
            template = figure_templates.load(path)
            figure = template.get("figure") or {}
            try:
                aspect = float(figure["figure_width_cm"]) / float(figure["figure_height_cm"])
            except (KeyError, TypeError, ValueError, ZeroDivisionError):
                aspect = 0.0  # it says no size: the usual proportions
            button = LayoutThumbnail(self, name)
            button.show_layout(figure_templates.layout_of(template), aspect)
            button.setToolTip(f"{name}\n" + _(
                "A saved template also sets chart types, titles, labels and the figure's size."))
            button.setAccessibleName(name)
            button.clicked.connect(lambda _checked=False, chosen=str(path): self.template_chosen.emit(chosen))
            self._rows.addWidget(button)
            self._buttons.append(button)
