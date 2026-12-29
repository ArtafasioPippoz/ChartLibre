"""The SF Symbols look's widgets (sf_showcase.py) in one window.

    .venv/bin/python3 dev/sf_gallery.py [--dark] [--tiles] [--shot picture.png]

--tiles keeps the rail's coloured icons; --shot draws the window to a file without showing it.
"""
from __future__ import annotations

import argparse
import math
import sys
import warnings
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.utils.qt_plugins import ensure_visible_plugins

ensure_visible_plugins()

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPainterPath, QPalette, QPen, QPixmap, QStandardItem, QStandardItemModel
from PySide6.QtWidgets import QApplication, QHBoxLayout, QVBoxLayout, QWidget

from app.styles.icons import symbol_icon, tile_icon
from app.styles.metrics import EXPANDED_CLIENT_AREA_HINT
from app.styles.themes import apply_platform_style
from app.widgets.sf_widgets import SFSidebarRow
from dev.sf_showcase import (
    SFCapsule,
    SFInspector,
    SFPopup,
    SFSearchField,
    SFSidebar,
    SFSwitch,
    SFTable,
    SFToolbar,
    SFToolButton,
    SFValueField,
)

SECTIONS = {
    "Progetto": [("File", "folder", "#C26A12"), ("Tabelle", "tablecells", "#2F6FE4"),
                 ("Progetto", "cylinder.split.1x2", "#3E5A8A")],
    "Grafici e analisi": [("Proprietà del grafico", "slider.horizontal.3", "#6A4BD6"),
                          ("Analisi", "chart.xyaxis.line", "#178A58"), ("Analisi guidata", "lightbulb", "#B7791F"),
                          ("Lezioni", "graduationcap", "#0F7C8C")],
    "Strumenti": [("Assistente", "bubble.left.and.bubble.right", "#C2417A"), ("Funzioni e script", "function", "#178A58")],
    "Recenti": [("Dati casuali", "dice", "#5B6474"), ("Distribuzione", "chart.bar", "#5B6474")],
}
FLOWS = [round(95 + 22 * math.sin(i / 2.3) + 9 * math.cos(i * 1.7), 1) for i in range(40)]


class DemoChart(QWidget):
    """A plain line, to show the widgets beside something like a chart."""

    def paintEvent(self, _event) -> None:  # noqa: N802 - Qt override
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.fillRect(self.rect(), self.palette().color(QPalette.ColorRole.Base))
        area = QRectF(self.rect()).adjusted(28, 24, -28, -24)
        painter.setPen(QPen(QColor(127, 127, 127, 60), 1))
        for step in range(5):
            y = area.top() + area.height() * step / 4
            painter.drawLine(QPointF(area.left(), y), QPointF(area.right(), y))
        path = QPainterPath()
        for i, flow in enumerate(FLOWS):
            point = QPointF(area.left() + area.width() * i / (len(FLOWS) - 1),
                            area.bottom() - area.height() * (flow - 60) / 70)
            path.lineTo(point) if i else path.moveTo(point)
        painter.setPen(QPen(self.palette().color(QPalette.ColorRole.Highlight), 2))
        painter.drawPath(path)


class Gallery(QWidget):
    def __init__(self, *, tiles: bool = False) -> None:
        super().__init__()
        self.setWindowTitle("ChartLibre in stile SF Symbols")
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", DeprecationWarning)
            self.setWindowFlag(EXPANDED_CLIENT_AREA_HINT, True)
        self.setWindowFlag(Qt.WindowType.NoTitleBarBackgroundHint, True)
        self.setAttribute(Qt.WidgetAttribute.WA_ContentsMarginsRespectsSafeArea, False)
        self.resize(1200, 720)
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(0)

        self.sidebar = SFSidebar(self)
        self.sidebar.add_header_widget(SFToolButton(symbol_icon("plus"), "Nuovo grafico"))
        self.sidebar.add_header_widget(SFToolButton(symbol_icon("sidebar.left"), "Barra laterale"))
        for title, items in SECTIONS.items():
            self.sidebar.add_section(title)
            for name, symbol, colour in items:
                icon = symbol_icon(symbol)
                self.sidebar.add_item(name, name, tile_icon(icon, colour, 20) if tiles else icon, tinted=not tiles)
        row.addWidget(self.sidebar)

        right = QVBoxLayout()
        right.setSpacing(0)
        self.toolbar = SFToolbar("Portata del Nilo", "nile · 1 serie", self)
        tools = SFCapsule(self)
        for symbol, tip in (("arrow.counterclockwise", "Ripristina"), ("arrow.up.and.down.and.arrow.left.and.right", "Sposta"),
                            ("plus.magnifyingglass", "Ingrandisci")):
            tools.add_button(symbol_icon(symbol), tip)
        tools.add_separator()
        tools.add_button(symbol_icon("square.and.arrow.up"), "Esporta")
        self.toolbar.add_widget(tools)
        views = SFCapsule(self, exclusive=True)
        self._both = views.add_button(symbol_icon("rectangle.split.1x2"), "Grafico e dati")
        self._only_chart = views.add_button(symbol_icon("chart.xyaxis.line"), "Solo grafico")
        self._only_table = views.add_button(symbol_icon("tablecells"), "Solo dati")
        self.toolbar.add_widget(views)
        panel = SFToolButton(symbol_icon("sidebar.right"), "Mostra o nascondi le proprietà")
        self.toolbar.add_widget(panel)
        search = SFSearchField("Cerca", self)
        search.setFixedWidth(210)
        self.toolbar.add_widget(search)
        right.addWidget(self.toolbar)

        below = QHBoxLayout()
        below.setSpacing(0)
        content = QVBoxLayout()
        content.setSpacing(0)
        chart, table = DemoChart(self), SFTable(self)
        model = QStandardItemModel(len(FLOWS), 4, self)
        model.setHorizontalHeaderLabels(["Anno", "Portata", "Selezionato", "Nota"])
        for i, flow in enumerate(FLOWS):
            for column, value in enumerate((1871 + i, flow, "no", "minimo" if flow < 70 else "")):
                model.setItem(i, column, QStandardItem(str(value)))
        table.setModel(model)
        table.horizontalHeader().setStretchLastSection(True)
        table.selectRow(2)
        content.addWidget(chart, 3)
        content.addWidget(table, 2)
        below.addLayout(content, 1)
        self.inspector = self._make_inspector()
        below.addWidget(self.inspector)
        right.addLayout(below, 1)
        row.addLayout(right, 1)

        self._both.toggled.connect(lambda on: on and (chart.show(), table.show()))
        self._only_chart.toggled.connect(lambda on: on and (chart.show(), table.hide()))
        self._only_table.toggled.connect(lambda on: on and (chart.hide(), table.show()))
        panel.clicked.connect(lambda: self.inspector.setVisible(self.inspector.isHidden()))
        self.sidebar.select("Proprietà del grafico")

    def _make_inspector(self) -> SFInspector:
        inspector = SFInspector(self)
        inspector.setFixedWidth(320)
        figure = inspector.add_page("Grafico", symbol_icon("chart.xyaxis.line"))
        axes = inspector.add_page("Assi", symbol_icon("ruler"))
        series = inspector.add_page("Serie", symbol_icon("paintbrush"))

        look = inspector.add_group(figure, "Aspetto")
        look.add_row("Stile", self._popup("Predefinito", "Minimo", "Scuro"), icon=symbol_icon("paintpalette"))
        look.add_row("Griglia", self._switch(True), icon=symbol_icon("grid"))
        look.add_row("Legenda", self._switch(False), icon=symbol_icon("list.bullet"))
        colour = inspector.add_group(figure)
        colour.add_row("Colore", self._colours(), SFValueField("100%"))
        inspector.add_group(figure).add_row("Sfondo", self._popup("Automatico", "Bianco", "Trasparente"))
        words = inspector.add_group(figure, "Testi e dimensioni")
        words.add_row("Titolo", SFValueField("Portata del Nilo", width=170))
        words.add_row("Larghezza", SFValueField("8,0"), self._popup("cm", "pollici"))
        words.add_row("Altezza", SFValueField("5,0"), self._popup("cm", "pollici"))

        for name in ("Asse X", "Asse Y"):
            group = inspector.add_group(axes, name)
            group.add_row("Scala", self._popup("Lineare", "Logaritmica"))
            group.add_row("Automatico", self._switch(True))
            group.add_row("Intervallo", SFValueField("0"), SFValueField("140"))
        line = inspector.add_group(series, "Linea")
        line.add_row("Colore", self._colours())
        line.add_row("Spessore", SFValueField("2,0"))
        line.add_row("Marcatori", self._switch(False))
        return inspector

    @staticmethod
    def _switch(on: bool) -> SFSwitch:
        switch = SFSwitch()
        switch.setChecked(on)
        return switch

    @staticmethod
    def _popup(*names: str) -> SFPopup:
        popup = SFPopup()
        popup.addItems(names)
        return popup

    @staticmethod
    def _colours() -> SFPopup:
        popup = SFPopup()
        for name, colour in (("Blu", "#2f6fe4"), ("Verde", "#178a58"), ("Arancione", "#c26a12")):
            dot = QPixmap(42, 42)
            dot.fill(Qt.GlobalColor.transparent)
            painter = QPainter(dot)
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(colour))
            painter.drawEllipse(2, 2, 38, 38)
            painter.end()
            popup.addItem(QIcon(dot), name)
        return popup

    def grab_with_lights(self) -> QPixmap:
        """The window as a picture; the three lights, which macOS draws, are added by hand."""
        picture = self.grab()
        painter = QPainter(picture)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        for i, colour in enumerate(("#ff5f57", "#febc2e", "#28c840")):
            painter.setBrush(QColor(colour))
            painter.drawEllipse(QPointF(26 + 23 * i, 26), 7, 7)
        painter.end()
        return picture


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dark", action="store_true")
    parser.add_argument("--tiles", action="store_true")
    parser.add_argument("--shot", type=Path)
    options = parser.parse_args()
    app = QApplication(sys.argv[:1])
    apply_platform_style(app, appearance="dark" if options.dark else "light")
    window = Gallery(tiles=options.tiles)
    if options.shot is None:
        window.show()
        return app.exec()
    SFSidebarRow.isActiveWindow = lambda _row: True  # a picture has no active window: the icons would be grey
    window.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen, True)
    window.show()
    app.sendPostedEvents()  # not processEvents: AppKit may stop there to ask about reopening windows
    return 0 if window.grab_with_lights().save(str(options.shot)) else 1


if __name__ == "__main__":
    raise SystemExit(main())
