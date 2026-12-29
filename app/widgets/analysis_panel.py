"""The Analysis panel: every analysis and data operation, a section per category, as JMP's Analyze menu.

One panel for what were two: the data operations (on a chart's series or a
table's columns) and the table analyses (Distribution, Fit Y by X, Fit
Model...), with New chart and the design of experiments. Each plugin names
its own category and its place (Category, Order on the plugin class), so the
panel knows no operation: a plugin file added or removed changes the panel
and nothing else. The categories are ordered by their lowest Order: a chart,
the analyses, then what prepares the data and what generates it. The quick
answers on a table's columns are the Guided analysis panel's.

The charts' own entries (New chart, Function) are pills at the top, at hand whichever section is open.
The sections open one at a time, so every category stays in sight; inside, an
operation is a card as in Guided analysis and Lessons: its icon, its name and
the start of its description, the whole of it as the tooltip.
"""
from __future__ import annotations

import html
from html import unescape

from PySide6.QtCore import QTimer, Signal
from PySide6.QtGui import QIcon, QPalette
from PySide6.QtWidgets import QAbstractButton, QGridLayout, QScrollArea, QVBoxLayout, QWidget

from app import SVG
from app.dialogs.create_chart_dialog import NewPlotTabDialog
from app.scanners.data_operation_scanner import data_operations, reads_roles
from app.styles.style import TitledCard, icon_from_svg_source, load_icon
from app.utils.i18n import _, tr
from app.widgets.capsule import pill_button
from app.widgets.guided_panel import CARD_SPACING, PICTURE_SIZE, QuestionCard, short_description
from app.widgets.nav_bar import NavPanel

_ACCENT = "#2563EB"

#: The kinds of entry: what a row opens.
DATA, TABLE, TOOL = "data", "table", "tool"
#: The category of an entry that declares none. Translated where it is shown.
_FALLBACK_SECTION = "Other"

#: The panel's own entries, placed among the plugins by the same Category and Order.
_PLOT_CATEGORY, _PLOT_ORDER = "Graph", 0
#: The category always at hand: its entries are pills at the top, not cards in a section.
PINNED_CATEGORY = _PLOT_CATEGORY
_DOE_CATEGORY, _DOE_ORDER = "Generate Data", 100

#: Categories a pack or a user's plugin may still name, and the section that took their place.
_RENAMED = {
    "Fitting Linear Models": "Models",
    "Predictive and Specialized Modeling": "Models",
    "Screening": "Prepare Data",
    "Transform": "Prepare Data",
    "Design of Experiments": "Generate Data",
}


def entry_name(entry: dict) -> str:
    return str(entry.get("value") or entry.get("name") or "")


def _order(entry: dict) -> int:
    value = entry.get("order")
    return value if isinstance(value, int) else 0


def group_by_category(entries: list[dict]) -> list[tuple[str, list[dict]]]:
    """(category, entries) in the order of each category's lowest Order; uncategorised last."""
    sections: dict[str, list[dict]] = {}
    for entry in entries:
        category = str(entry.get("category") or "")
        sections.setdefault(_RENAMED.get(category, category), []).append(entry)
    known = sorted(
        ((title, sorted(items, key=lambda e: (_order(e), entry_name(e)))) for title, items in sections.items() if title),
        key=lambda section: (min(_order(e) for e in section[1]), section[0]),
    )
    if "" in sections:
        known.append((_FALLBACK_SECTION, sections[""]))
    return known


def plot_operation() -> dict:
    """New chart, as an entry like the operations'."""
    return {
        "value": "New Chart", "name": NewPlotTabDialog.__name__, "kind": DATA, "builtin": True,
        "category": _PLOT_CATEGORY, "order": _PLOT_ORDER, "icon": NewPlotTabDialog.Icon,
        "description": unescape(str(getattr(NewPlotTabDialog, "Description", "Pick a chart type and the columns to draw"))),
    }


def doe_tool() -> dict:
    return {
        "value": "Create a table from a DOE", "kind": TOOL, "tool": "doe",
        # Drawn like the plugins' icons, in the panel's accent: a grid of runs.
        "icon": SVG.DOE,
        "category": _DOE_CATEGORY, "order": _DOE_ORDER,
        "description": "Generate an experiment matrix with factors and responses; analyse it with Fit Model.",
    }


def predict_tool() -> dict:
    return {
        "value": "Predict with a saved model", "kind": TOOL, "tool": "predict_model",
        "icon": SVG.PREDICT,
        "category": "Models", "order": 900,
        "description": "Apply a model kept in the project to a table: its predictions in a new table.",
    }


def quality_charts() -> list[dict]:
    """The charts JMP lists under Quality and Process: Pareto Plot and the Ishikawa diagram (its Diagram).

    Chart types, in New chart; here too, where someone who looks for them as
    JMP's users do will find them. A tool "chart:<type>" opens New chart on it.
    """
    return [
        {"value": "Pareto Plot", "kind": TOOL, "tool": "chart:Pareto Chart", "category": "Quality and Process",
         "order": 61, "description": "The causes or defects by count, largest first, with the cumulative share.",
         "icon": SVG.PARETO},
        {"value": "Ishikawa Diagram", "kind": TOOL, "tool": "chart:Fishbone Diagram",
         "category": "Quality and Process", "order": 62,
         "description": "The causes of a problem, grouped by category, as a fishbone.",
         "icon": SVG.ISHIKAWA},
    ]


def plugin_icon(entry: dict) -> QIcon:
    """The entry's own SVG icon (in the panel's accent), or a catalogue action's."""
    if entry.get("action_icon"):
        return load_icon(str(entry["action_icon"]))
    source = unescape(str(entry.get("icon") or entry.get("Icon") or "")).strip()
    if not source:
        return QIcon()
    return icon_from_svg_source(source, color=_ACCENT)


def card_picture(entry: dict, accent: str) -> QIcon:
    """The entry's icon drawn at a card's picture size, in the accent of the style in use."""
    source = unescape(str(entry.get("icon") or entry.get("Icon") or "")).strip()
    if entry.get("action_icon") or not source:
        return plugin_icon(entry)
    return icon_from_svg_source(source, size=PICTURE_SIZE, color=accent)


def panel_entries() -> list[dict]:
    """Everything the panel lists: New chart, the data operations, the table analyses, the DOE."""
    entries = [plot_operation()]
    # One family: an operation on a table's columns cast into roles opens on the table, the others on a chart.
    entries += [{**operation, "kind": DATA} for operation in data_operations if not reads_roles(operation)]
    entries += [{**operation, "kind": TABLE} for operation in data_operations
                if reads_roles(operation) and operation.get("category") != "Quick answers"]
    entries += quality_charts()
    entries.append(doe_tool())
    entries.append(predict_tool())
    return entries


class AnalysisPanel(NavPanel):
    """The charts' entries as pills, then a section per category, one open at a time, a card per analysis."""

    #: A data operation's discovery entry (New chart included), to open.
    data_operation_requested = Signal(dict)
    #: A table analysis' discovery entry, to open on the selected table.
    table_operation_requested = Signal(dict)
    #: A tool's key ("doe").
    tool_requested = Signal(str)

    def __init__(self, parent: QWidget | None = None, entries: list[dict] | None = None) -> None:
        super().__init__(parent)
        #: The sections, in order, and every pill and card with the entry it opens.
        self.sections: list[TitledCard] = []
        self.cards: list[tuple[dict, QAbstractButton]] = []
        for category, items in group_by_category(panel_entries() if entries is None else entries):
            if category == PINNED_CATEGORY:
                self.add_widget(self._pills(items))
                continue
            object_name = "analysis" + "".join(word.capitalize() for word in category.split()) + "Frame"
            section = TitledCard(self, _(category), object_name, collapsible=True, collapsed=bool(self.sections))
            layout = section.card.layout()
            assert layout is not None and section.disclosure is not None
            layout.addWidget(self._section_cards(items))
            section.disclosure.toggled.connect(lambda shown, opened=section: self._on_toggled(opened, shown))
            self.add_widget(section)
            self.sections.append(section)

    def _pills(self, entries: list[dict]) -> QWidget:
        """What is wanted most often, two to a row."""
        box = QWidget(self)
        layout = QGridLayout(box)
        layout.setContentsMargins(0, 0, 0, 4)
        layout.setSpacing(8)
        accent = self.palette().color(QPalette.ColorRole.Highlight).name()
        for place, entry in enumerate(entries):
            pill = pill_button(box, tr(entry_name(entry)), tr(str(entry.get("description") or "")),
                               lambda chosen=entry: self._open_entry(chosen), card_picture(entry, accent))
            pill.setMinimumWidth(0)
            layout.addWidget(pill, place // 2, place % 2)
            self.cards.append((entry, pill))
        return box

    def _section_cards(self, entries: list[dict]) -> QWidget:
        box = QWidget(self)
        layout = QVBoxLayout(box)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(CARD_SPACING)
        accent = self.palette().color(QPalette.ColorRole.Highlight).name()
        for entry in entries:
            name = tr(entry_name(entry))
            description = tr(str(entry.get("description") or ""))
            card = QuestionCard(card_picture(entry, accent), html.escape(name),
                                short_description(description), box)
            card.setAccessibleName(name)
            card.setToolTip(description)
            card.clicked.connect(lambda _checked=False, chosen=entry: self._open_entry(chosen))
            layout.addWidget(card)
            self.cards.append((entry, card))
        return box

    # ------------------------------------------------------------------
    def categories(self) -> list[str]:
        """The sections' titles, in order."""
        return [section.title_label.text() for section in self.sections]

    def _on_toggled(self, section: TitledCard, shown: bool) -> None:
        """A section opened closes the one that was open."""
        if not shown:
            return
        for other in self.sections:
            if other is not section:
                other.set_collapsed(True)
        # Once laid out: a section closed above moves this one up, out of sight.
        QTimer.singleShot(0, self, lambda: self._reveal(section))

    def _reveal(self, section: TitledCard) -> None:
        """Scroll to the whole section, or from its title when it is taller than the panel."""
        scroll = self.findChild(QScrollArea)
        if scroll is None:
            return
        bar, top = scroll.verticalScrollBar(), section.y()
        lowest = top + section.height() - scroll.viewport().height()
        bar.setValue(min(top, max(bar.value(), lowest)))

    def _open_entry(self, entry: dict) -> None:
        if entry.get("kind") == TABLE:
            self.table_operation_requested.emit(entry)
        elif entry.get("kind") == TOOL:
            self.tool_requested.emit(str(entry.get("tool")))
        else:
            self.data_operation_requested.emit(entry)
