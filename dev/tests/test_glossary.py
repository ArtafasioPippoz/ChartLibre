"""The glossary's links in the "How to read this" box, and the names a screen reader finds."""
from __future__ import annotations

import re

from PySide6.QtWidgets import QFormLayout, QHBoxLayout, QLabel, QLineEdit, QToolButton, QWhatsThis, QWidget

from app.plugin_api import reading_guide
from app.styles.style import name_controls
from app.utils import glossary, report_html
from app.widgets import html_results


def _links(markup: str) -> list[str | None]:
    return [glossary.term_of(link) for link in re.findall(r'href="([^"]+)"', markup)]


def test_the_box_links_each_term_once_and_keeps_its_text() -> None:
    lines = [reading_guide.p_value(0.003, null="nothing", shown="something"),
             reading_guide.p_value(0.2, null="nothing", shown="something"),
             reading_guide.r_squared(0.9, y="mass <g>"), reading_guide.effect_size(0.7, name="Cohen's d"),
             reading_guide.gage(12, categories=5)]
    box = report_html.reading_guide("How to read this", lines)
    assert _links(box) == ["p", "R²", "Cohen's d", "Gage R&R"]
    assert "mass &lt;g&gt;" in box and "<g>" not in box


def test_a_letter_is_a_term_only_before_a_number() -> None:
    assert _links(glossary.linked("the column p rises with r", set())) == []
    assert _links(glossary.linked("r = 0.5: q rises with p", set())) == ["r"]
    assert glossary.term_of("https://chartlibre.invalid/next?name=p") is None
    assert glossary.term_of("https://example.org/term?name=p") is None


def test_a_click_on_a_term_shows_its_text_and_opens_no_browser(qapp, monkeypatch) -> None:
    shown: list[str] = []
    monkeypatch.setattr(QWhatsThis, "showText", lambda _where, text, *_args: shown.append(text))
    monkeypatch.setattr(html_results.QDesktopServices, "openUrl", lambda url: shown.append(f"browser {url}"))
    html_results.open_report_link(None, glossary.url("R²"))
    qapp.processEvents()
    assert shown == [glossary.explanation("R²")]


def test_controls_take_the_name_that_is_on_screen(qapp) -> None:
    root = QWidget()
    form, row = QFormLayout(), QHBoxLayout(root)
    icon, field, beside, named, silent = QToolButton(), QLineEdit(), QLineEdit(), QToolButton(), QLineEdit()
    icon.setToolTip("Copy figure. As a picture.")
    named.setText("Go")
    named.setToolTip("Something else")
    form.addRow(QLabel("Width:"), field)
    for widget in (QLabel("From:"), beside, icon, named, silent):
        row.addWidget(widget)
    row.addLayout(form)
    name_controls(root)
    assert [w.accessibleName() for w in (icon, field, beside, named, silent)] == ["Copy figure", "Width", "From", "", ""]
