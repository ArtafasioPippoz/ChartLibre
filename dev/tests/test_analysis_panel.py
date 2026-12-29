"""The Analysis panel: data operations, table analyses, New chart and the DOE, a section per JMP-like category."""
from __future__ import annotations

from collections.abc import Iterator

import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QLabel

from app.scanners.data_operation_scanner import data_operations as operations
from app.scanners.data_operation_scanner import reads_roles
from app.widgets.analysis_panel import AnalysisPanel, group_by_category, short_description

#: One family (ID48, one engine): the operations on a chart's series, and those on a table's columns.
data_operations = [op for op in operations if not reads_roles(op)]
table_operations = [op for op in operations if reads_roles(op)]


@pytest.fixture
def panel(qapp) -> Iterator[AnalysisPanel]:
    widget = AnalysisPanel()
    widget.show()
    yield widget
    # Destroyed here, not left to Python's collector: a panel freed later, in
    # the middle of another test's background run, took the process down.
    widget.close()
    widget.deleteLater()
    qapp.processEvents()


def _names(panel: AnalysisPanel) -> list[str]:
    return [str(entry.get("value")) for entry, _card in panel.cards]


def test_every_operation_and_analysis_is_a_card(panel: AnalysisPanel) -> None:
    names = _names(panel)
    assert names[0] == "New Chart" and names[-1] == "Create a table from a DOE"
    assert {str(op["value"]) for op in data_operations} <= set(names)
    analyses = {str(op["value"]) for op in table_operations if op.get("category") != "Quick answers"}
    assert analyses <= set(names)
    assert "Are there differences?" not in names  # the quick answers are the Guided analysis'


def test_the_sections_follow_the_plugins_own_categories_in_order(panel: AnalysisPanel) -> None:
    titles = panel.categories()
    assert titles[:3] == ["Basic Analysis", "Quick answers", "Models"]
    assert "Graph" not in titles  # its entries are the pills at the top
    assert titles[-2:] == ["Prepare Data", "Generate Data"]
    assert "Analysis" not in titles  # Peaks, Roots and Calculus are under Curves now


def test_a_category_is_placed_by_its_lowest_order() -> None:
    entries = [{"value": "b", "category": "Late", "order": 9}, {"value": "a", "category": "Early", "order": 1},
               {"value": "c", "category": "Late", "order": 2}, {"value": "d"}]
    assert [(title, [e["value"] for e in items]) for title, items in group_by_category(entries)] == [
        ("Early", ["a"]), ("Late", ["c", "b"]), ("Other", ["d"])]


def test_no_section_holds_a_single_card_or_takes_a_cards_name(panel: AnalysisPanel) -> None:
    sections = group_by_category([entry for entry, _card in panel.cards])
    assert all(len(items) > 1 for _title, items in sections)
    assert not {title for title, _items in sections} & set(_names(panel))


def test_a_category_of_before_goes_to_the_section_that_replaced_it() -> None:
    entries = [{"value": "Old", "category": "Transform", "order": 90}, {"value": "New", "category": "Prepare Data", "order": 88}]
    assert [(title, [e["value"] for e in items]) for title, items in group_by_category(entries)] == [
        ("Prepare Data", ["New", "Old"])]


def test_a_click_opens_the_right_kind_of_entry(panel: AnalysisPanel) -> None:
    opened: list[tuple[str, str]] = []
    panel.data_operation_requested.connect(lambda e: opened.append(("data", e["value"])))
    panel.table_operation_requested.connect(lambda e: opened.append(("table", e["value"])))
    panel.tool_requested.connect(lambda key: opened.append(("tool", key)))
    cards = {entry["value"]: card for entry, card in panel.cards}
    for name in ("Fit Curve", "Fit Model", "Create a table from a DOE"):
        QTest.mouseClick(cards[name], Qt.MouseButton.LeftButton)
    QTest.mouseClick(cards["New Chart"], Qt.MouseButton.LeftButton)
    QTest.mouseClick(cards["Function"], Qt.MouseButton.LeftButton)
    assert opened == [("data", "Fit Curve"), ("table", "Fit Model"), ("tool", "doe"), ("data", "New Chart"),
                      ("data", "Function")]


def test_one_section_is_open_at_a_time(panel: AnalysisPanel) -> None:
    def opened() -> list[int]:
        return [index for index, section in enumerate(panel.sections) if not section.collapsed]

    assert opened() == [0]
    QTest.mouseClick(panel.sections[4].title_label, Qt.MouseButton.LeftButton)
    assert opened() == [4]
    QTest.mouseClick(panel.sections[2].disclosure, Qt.MouseButton.LeftButton)
    assert opened() == [2]
    QTest.mouseClick(panel.sections[2].title_label, Qt.MouseButton.LeftButton)
    assert opened() == []


def test_a_card_shows_the_first_clause_of_the_description() -> None:
    assert short_description("Group similar rows - k-means, hierarchical") == "Group similar rows"
    assert short_description("Is it stable, or not? A chart.") == "Is it stable, or not?"
    assert short_description("One series at a time: the histogram.") == "One series at a time"
    assert short_description("Monitor process stability (I-MR, X-bar, p)") == "Monitor process stability (I-MR, X-bar, p)"


def test_a_card_shows_apostrophes_and_signs_as_written(qapp) -> None:
    entry = {"value": "Probe", "category": "Models", "kind": "table", "description": "L'analisi con p < 0.05 & altro. Poi"}
    probe = AnalysisPanel(entries=[entry])
    _entry, card = probe.cards[0]
    hint = next(label for label in card.findChildren(QLabel) if label.property("muted"))
    assert hint.text() == "L'analisi con p < 0.05 & altro"
    assert hint.textFormat() == Qt.TextFormat.PlainText
    probe.deleteLater()


def test_the_lesson_cards_show_no_markup(qapp) -> None:
    from app.widgets.guided_panel import QuestionCard
    from app.widgets.lessons_panel import LessonsPanel

    lessons = LessonsPanel(repo=lambda: None, project=lambda: None)
    hints = [label.text() for card in lessons.findChildren(QuestionCard)
             for label in card.findChildren(QLabel) if label.property("muted")]
    assert hints and all("\n" in hint and "<br>" not in hint and "&#" not in hint for hint in hints)
    lessons.deleteLater()


def test_quality_and_process_lists_the_pareto_plot_and_the_ishikawa_diagram(qapp) -> None:
    """As JMP's Quality and Process: Pareto Plot and Diagram (Ishikawa), opening New chart on them."""
    from app.widgets.analysis_panel import panel_entries

    quality = {e["value"]: e for e in panel_entries() if e.get("category") == "Quality and Process"}
    assert {"Control Chart", "Pareto Plot", "Ishikawa Diagram"} <= set(quality)
    assert quality["Ishikawa Diagram"]["tool"] == "chart:Fishbone Diagram"
    assert quality["Pareto Plot"]["tool"] == "chart:Pareto Chart"


def test_every_analysis_has_its_icon_from_svg_py() -> None:
    from app.widgets.analysis_panel import entry_name, panel_entries

    # The icons moved into app/SVG.py as Icon = SVG.NAME; the scanner read only literals and listed them bare.
    bare = [entry_name(e) for e in panel_entries() if not (e.get("icon") or e.get("action_icon"))]
    assert bare == []
