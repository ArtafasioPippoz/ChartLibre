"""The Guided analysis panel (navigation rail): the table, its quick answers, the common charts, the wizard.

For someone who knows what they want to find out but not the name of the
function that does it. Light on purpose: the table selected in the
Tables panel in one line, concrete questions of it - each opening its quick
answer with the columns already cast (:attr:`question_requested`) - the
general quick answers (:attr:`entry_requested`), and "Help me choose…",
which opens the wizard (app.dialogs.guided_wizard_dialog): columns first,
then the charts and the questions they allow, or the goals in everyday
words (:attr:`wizard_requested`). The main window opens whatever is chosen.
"""
from __future__ import annotations

import html
import re
from collections.abc import Callable

import pandas as pd
from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import QIcon, QKeyEvent, QPalette, QShowEvent
from PySide6.QtWidgets import QGridLayout, QHBoxLayout, QLabel, QPushButton, QSizePolicy, QVBoxLayout, QWidget

from app import SVG

from app.analysis import catalog
from app.analysis.catalog import CatalogEntry
from app.styles.icons import colored_icon, icon_from_svg_source, load_icon
from app.utils.logger import applogger
from app.plugin_api.data_operations import table_profile
from app.plugin_api.data_operations.table_profile import TableProfile
from app.utils.i18n import N_, _
from app.widgets.catalog_search import entry_icon
from app.widgets.nav_bar import NavPanel

#: The common charts, by the chart type and what each shows - the bars, the scatter, the distribution...
COMMON_CHARTS: tuple[tuple[str, str, str], ...] = (
    ("Bar Chart", N_("Bars"), N_("A value per category")),
    ("Scatter Plot", N_("Scatter"), N_("One measure against another")),
    ("Histogram", N_("Distribution"), N_("How the values spread")),
    ("Box Plot", N_("Box plot"), N_("Groups compared")),
    ("Time Series", N_("Line over time"), N_("How a measure moves through time")),
    ("Pie Chart", N_("Pie"), N_("Shares of a whole")),
)


#: What each question's answer is, in a line, by its catalogue key.
QUESTION_HINTS: dict[str, str] = {
    "analysis:What has the most impact?": N_("The columns ranked by how much they matter"),
    "analysis:Are there differences?": N_("Compares the groups and says whether the gap is real"),
    "series:Has it changed over time?": N_("Shows the trend and says whether it is real"),
}

#: Gap between the cards, and between a heading and its cards: one rhythm for the whole frame.
CARD_SPACING = 8
#: The picture on a question card.
PICTURE_SIZE = 32

#: A column name in a question, with the quotes round it.
_QUOTED = re.compile(r"[“«\"]\s?\{(\w+)\}\s?[”»\"]")


def question_html(template: str, values: dict[str, str], accent: str) -> str:
    """The translated question with each column name set in the accent colour, its quotes dropped."""
    parts: list[str] = []
    last = 0
    text = _(template)
    for match in _QUOTED.finditer(text):
        parts.append(html.escape(text[last:match.start()]))
        name = html.escape(values.get(match.group(1), ""))
        parts.append(f'<span style="color:{accent}; font-weight:600">{name}</span>')
        last = match.end()
    parts.append(html.escape(text[last:]))
    return "".join(parts).format(**{key: html.escape(value) for key, value in values.items()})


def entry_picture(entry: CatalogEntry) -> QIcon:
    """The entry's icon drawn at a card's picture size: its own SVG rasterised there, not a list's small one
    scaled up (blurred)."""
    if entry.kind in (catalog.ANALYSIS, catalog.SERIES) and isinstance(entry.payload, dict):
        source = str(entry.payload.get("icon") or "")
        if source:
            return icon_from_svg_source(source, size=PICTURE_SIZE)
    return entry_icon(entry)


class QuestionCard(QPushButton):
    """A question as a card: a small picture of its answer, the question, and a line on what it gives.

    A push button underneath, so it takes the keyboard focus and clicks like one; its text stays
    empty and the labels inside draw the words, wrapped to the panel's width.
    The title is HTML (escape it), the hint plain text (do not).
    """

    def __init__(self, icon: QIcon, title: str, hint: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("guidedQuestionCard")
        # macOS lays a push button out by a rect smaller than the widget (room for its focus ring):
        # stacked cards would overlap. The card's own rect is the one to lay out.
        self.setAttribute(Qt.WidgetAttribute.WA_LayoutUsesWidgetRect)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Minimum)
        row = QHBoxLayout(self)
        row.setContentsMargins(10, 8, 10, 8)
        row.setSpacing(10)
        picture = QLabel(self)
        # At the screen's pixel density: a pixmap of the bare size was blown up, and blurred, on Retina.
        picture.setPixmap(icon.pixmap(QSize(PICTURE_SIZE, PICTURE_SIZE), self.devicePixelRatioF()))
        picture.setFixedSize(PICTURE_SIZE, PICTURE_SIZE)
        row.addWidget(picture, 0, Qt.AlignmentFlag.AlignVCenter)
        words = QVBoxLayout()
        words.setSpacing(1)
        self.title_label = QLabel(title, self)
        self.title_label.setWordWrap(True)
        self.title_label.setTextFormat(Qt.TextFormat.RichText)
        words.addWidget(self.title_label)
        if hint:
            line = QLabel(hint, self)
            line.setTextFormat(Qt.TextFormat.PlainText)  # the title is rich text, the hint is not
            line.setWordWrap(True)
            line.setProperty("muted", True)
            words.addWidget(line)
        row.addLayout(words, 1)
        for label in self.findChildren(QLabel):
            label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)

    def keyPressEvent(self, event: QKeyEvent) -> None:
        # Outside a dialog a push button answers to Space alone.
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self.click()
            return
        super().keyPressEvent(event)

    def hasHeightForWidth(self) -> bool:
        return True

    def heightForWidth(self, width: int) -> int:
        layout = self.layout()
        return layout.heightForWidth(width) if layout is not None else super().heightForWidth(width)

    def sizeHint(self) -> QSize:
        layout = self.layout()
        return layout.sizeHint() if layout is not None else super().sizeHint()

    def minimumSizeHint(self) -> QSize:
        layout = self.layout()
        return layout.minimumSize() if layout is not None else super().minimumSizeHint()


class GuidedAnalysisPanel(NavPanel):
    """The table in one line, its quick answers, and Help me choose."""

    #: A catalogue entry to open (app.analysis.catalog.CatalogEntry).
    entry_requested = Signal(object)
    #: A concrete question: (catalogue entry, role -> columns, column -> type).
    question_requested = Signal(object, dict, dict)
    #: Help me choose: the wizard, on the selected table (None: no table).
    wizard_requested = Signal(object)

    def __init__(self, parent: QWidget | None = None, entries: list[CatalogEntry] | None = None) -> None:
        super().__init__(parent)
        self._entries = catalog.build_catalog() if entries is None else list(entries)
        self._profile: TableProfile | None = None
        self._table: str | None = None
        self._loader: Callable[[str], tuple[pd.DataFrame, dict[str, str]]] | None = None
        self._stale = False

        self._table_label = QLabel(_("No table selected."), self)
        self._table_label.setWordWrap(True)
        self._table_label.setProperty("muted", True)
        self.add_frame(_("Table"), self._table_label, object_name="guidedTableFrame")

        # The questions a non-statistician asks, each a button that opens its quick answer.
        quick = [entry for entry in self._entries if entry.kind == catalog.ANALYSIS
                 and isinstance(entry.payload, dict) and entry.payload.get("category") == "Quick answers"]
        box = QWidget(self)
        box_layout = QVBoxLayout(box)
        box_layout.setContentsMargins(0, 0, 0, 0)
        box_layout.setSpacing(CARD_SPACING)
        # The table's own questions first, under its name; then the general ones, two to a row.
        self._questions = QWidget(box)
        self._questions_layout = QVBoxLayout(self._questions)
        self._questions_layout.setContentsMargins(0, 0, 0, 0)
        self._questions_layout.setSpacing(CARD_SPACING)
        self._questions_heading = QLabel(self._questions)
        self._questions_heading.setObjectName("guidedQuestionsHeading")
        self._questions_layout.addWidget(self._questions_heading)
        self._questions.hide()
        box_layout.addWidget(self._questions)
        general = QLabel(_("Choose the columns yourself"), box)
        general.setObjectName("guidedQuestionsHeading")
        box_layout.addWidget(general)
        grid = QGridLayout()
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setSpacing(CARD_SPACING)
        for index, entry in enumerate(quick):
            card = QuestionCard(entry_picture(entry), html.escape(_(entry.name)), "", box)
            card.setToolTip(_(entry.description))
            card.clicked.connect(lambda _checked=False, e=entry: self.entry_requested.emit(e))
            grid.addWidget(card, index // 2, index % 2)
        box_layout.addLayout(grid)
        safe = QLabel(_("No answer changes your data: each opens a summary you can close."), box)
        safe.setWordWrap(True)
        safe.setProperty("muted", True)
        box_layout.addWidget(safe)
        self.add_frame(_("Quick answers"), box, object_name="guidedAnalysisCard")

        # The everyday charts, by what they show: each opens New chart on its type.
        by_key = {entry.key: entry for entry in self._entries}
        charts = QWidget(self)
        charts_layout = QVBoxLayout(charts)
        charts_layout.setContentsMargins(0, 0, 0, 0)
        charts_layout.setSpacing(CARD_SPACING)
        accent = self.palette().color(QPalette.ColorRole.Highlight).name()
        for chart, label, hint in COMMON_CHARTS:
            entry = by_key.get(f"chart:{chart}")
            if entry is None:  # a chart type removed (they are plugins)
                continue
            drawing = SVG.COMMON_CHARTS.get(chart)
            icon = icon_from_svg_source(drawing, size=PICTURE_SIZE, color=accent) if drawing else entry_picture(entry)
            card = QuestionCard(icon, html.escape(_(label)), _(hint), charts)
            card.setAccessibleName(_(label))
            card.setToolTip(_(entry.description))
            card.clicked.connect(lambda _checked=False, e=entry: self.entry_requested.emit(e))
            charts_layout.addWidget(card)
        self.add_frame(_("Common charts"), charts, object_name="guidedChartsCard")

        choose = QWidget(self)
        choose_layout = QVBoxLayout(choose)
        choose_layout.setContentsMargins(0, 0, 0, 0)
        self.help_button = QPushButton(_("Help me choose…"), choose)
        self.help_button.setObjectName("guidedHelpButton")
        self.help_button.setProperty("primary", True)
        text = self.palette().color(QPalette.ColorRole.HighlightedText)
        self.help_button.setIcon(colored_icon(load_icon("nav_guided"), text, 16))
        self.help_button.setIconSize(QSize(16, 16))
        self.help_button.setToolTip(_("Pick the columns: see the charts and the questions they allow. "
                                      "Or start from what you want to find out."))
        self.help_button.clicked.connect(lambda _checked=False: self.wizard_requested.emit(self._table))
        choose_layout.addWidget(self.help_button)
        sentence = QLabel(_("Columns first: the charts that show them and the analyses that answer "
                            "questions about them."), choose)
        sentence.setWordWrap(True)
        sentence.setProperty("muted", True)
        choose_layout.addWidget(sentence)
        self.add_frame(_("Not sure which analysis?"), choose, object_name="guidedChooseFrame")

    # ------------------------------------------------------------------
    # The selected table
    # ------------------------------------------------------------------

    def set_loader(self, loader: Callable[[str], tuple[pd.DataFrame, dict[str, str]]]) -> None:
        """How to read a table: its visible rows and its columns' declared SQL types."""
        self._loader = loader

    def set_table(self, table: str | None) -> None:
        """Follow the table selected in the Tables panel; read it when the panel is seen."""
        self._table = table or None
        self._stale = True
        if self.isVisible():
            self._read_table()

    def profile(self) -> TableProfile | None:
        if self._stale:
            self._read_table()
        return self._profile

    def showEvent(self, event: QShowEvent) -> None:
        super().showEvent(event)
        if self._stale:
            self._read_table()

    def _read_table(self) -> None:
        self._stale = False
        self._profile = None
        if self._table and self._loader is not None:
            try:
                read = self._loader(self._table)
                if read is not None:  # None: a stored function, which has no rows
                    frame, declared = read
                    self._profile = table_profile.profile(self._table, frame, declared)
            except Exception:
                applogger.exception("Guided analysis: could not read table %s", self._table)
        self._show_table()

    def _show_table(self) -> None:
        table = self._profile
        self._table_label.setProperty("muted", table is None)
        self._table_label.style().unpolish(self._table_label)
        self._table_label.style().polish(self._table_label)
        if table is None:
            self._table_label.setText(_("No table selected."))
        else:
            counts = table.counts()
            self._table_label.setText(
                f"<b>{table.table}</b> · " + _("{rows} rows").format(rows=table.rows) + " · "
                + _("{measures} numbers, {groups} categories, {times} dates").format(**counts)
            )
        while self._questions_layout.count() > 1:  # the heading stays
            child = self._questions_layout.takeAt(1).widget()
            if child is not None:
                child.hide()
                child.deleteLater()
        found = table_profile.questions(table) if table is not None else []
        if table is not None:
            self._questions_heading.setText(_("About “{table}”").format(table=table.table))
        by_key = {entry.key: entry for entry in self._entries}
        accent = self.palette().color(QPalette.ColorRole.Highlight).name()
        for question in found:
            entry = by_key.get(question.key)
            if entry is None:
                continue
            drawing = SVG.QUESTIONS.get(question.key)
            icon = icon_from_svg_source(drawing, size=PICTURE_SIZE, color=accent) if drawing else entry_picture(entry)
            hint = QUESTION_HINTS.get(question.key, "")
            card = QuestionCard(icon, question_html(question.template, question.values, accent),
                                _(hint) if hint else "", self._questions)
            card.setToolTip(_(entry.description))
            card.clicked.connect(
                lambda _checked=False, e=entry, q=question: self.question_requested.emit(e, q.roles, q.kinds))
            self._questions_layout.addWidget(card)
        self._questions.setVisible(bool(found))
