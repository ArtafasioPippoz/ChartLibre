"""Try a change: the same analysis without its most extreme value, or with half the rows, next to the
result on all of them. Reads only: the table is never written.

The links sit under "How to read this" in a dialog's results - never in a chart's notes or an exported
report: they need the open dialog. An analysis opts in with TRY_A_CHANGE; its dialog reads the rows and
computes, this module chooses what to leave out and shows the two reports.
"""
from __future__ import annotations

import html
import re
from collections.abc import Sequence
from urllib.parse import parse_qs, urlsplit

import numpy as np
import pandas as pd
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QDialog, QDialogButtonBox, QLabel, QSplitter, QVBoxLayout, QWidget

from app.plugin_api.data_operations.next_steps import HOST
from app.utils import report_html
from app.utils.i18n import _
from app.utils.screen_fit import fit_on_show
from app.widgets.html_results import HtmlResultsView

EXTREME = "extreme"
HALF = "half"
CHANGES = (EXTREME, HALF)
#: The fewest rows a change leaves something to compare with.
MIN_ROWS = {EXTREME: 5, HALF: 10}
#: The half is random, but the same half each time: the same click, the same answer.
SEED = 0
PATH = "/try"
_LINKS = re.compile(r"<!--try-->.*?<!--/try-->", re.DOTALL)
#: What one side of the comparison leaves out of a report: the links, the guide and "What next?".
_ASIDES = re.compile(r"<!--(try|guide|next)-->.*?<!--/\1-->", re.DOTALL)


def change_url(change: str) -> str:
    return f"https://{HOST}{PATH}?change={change}"


def parse_change(url: str) -> str | None:
    """The change a link asks for, or None for any other link."""
    parts = urlsplit(str(url))
    if parts.netloc != HOST or parts.path != PATH:
        return None
    change = parse_qs(parts.query).get("change", [""])[0]
    return change if change in CHANGES else None


def label(change: str) -> str:
    return _("Without the most extreme value") if change == EXTREME else _("With half the rows")


def with_links(report: str, changes: Sequence[str]) -> str:
    """*report* with the "Try a change" line at the foot of its first "How to read this" box, one link for
    each of *changes*; as it is without a box or without a change to offer."""
    end = report_html.READING_GUIDE_END
    if not changes or end not in report:
        return report
    links = " · ".join(f'<a href="{change_url(change)}">{html.escape(label(change))}</a>' for change in changes)
    title = html.escape(_("Try a change"))
    line = f"<!--try--><p style='margin:8px 0 0 0;'><b>{title}:</b> {links}</p><!--/try-->"
    return report.replace(end, line + end, 1)


def without_links(report: str) -> str:
    """*report* for a file or the clipboard, where the links would lead nowhere."""
    return _LINKS.sub("", report)


def most_extreme(frame: pd.DataFrame, columns: Sequence[str]) -> tuple[int, str] | None:
    """The row (its position) and column of the value farthest from its column's median, counted in the
    column's own spread (the median absolute deviation, else the standard deviation); None when no column
    has two different numbers."""
    best: tuple[float, int, str] | None = None
    for column in columns:
        values = pd.to_numeric(frame[column], errors="coerce").to_numpy(dtype=float, na_value=np.nan)
        finite = values[np.isfinite(values)]
        if finite.size < 3:
            continue
        centre = float(np.median(finite))
        spread = float(np.median(np.abs(finite - centre))) * 1.4826 or float(np.std(finite))
        if not spread > 0:
            continue
        distance = np.where(np.isfinite(values), np.abs(values - centre) / spread, -1.0)
        row = int(np.argmax(distance))
        if best is None or distance[row] > best[0]:
            best = (float(distance[row]), row, column)
    return None if best is None else (best[1], best[2])


def changed(frame: pd.DataFrame, change: str, columns: Sequence[str],
            name: str = "") -> tuple[pd.DataFrame, str] | None:
    """*frame* with *change* made and a sentence saying what was left out; None when it cannot be made.

    *columns* are the measured ones, where an extreme value means something; *name* is what the sentence
    calls the value left out, in place of its column.
    """
    rows = len(frame)
    if rows < MIN_ROWS[change]:
        return None
    if change == HALF:
        keep = np.sort(np.random.default_rng(SEED).choice(rows, size=rows // 2, replace=False))
        return frame.iloc[keep], _("{kept} of the {rows} rows, picked at random.").format(kept=keep.size, rows=rows)
    found = most_extreme(frame, columns)
    if found is None:
        return None
    row, column = found
    sentence = _("Left out: {column} = {value} (row {row}).").format(
        column=name or column, value=report_html.format_number(frame[column].iloc[row]), row=row + 1)
    return frame.iloc[np.arange(rows) != row], sentence


def _headed(report: str, heading: str) -> str:
    """*report* without its asides, *heading* over it."""
    text = _ASIDES.sub("", report)
    head = f"<div style='font-weight:700;margin:0 0 8px 0;'>{html.escape(heading)}</div>"
    body = re.search(r"<body[^>]*>", text)
    return text[:body.end()] + head + text[body.end():] if body else head + text


class CompareDialog(QDialog):
    """The report on all the rows and the report with the change, side by side."""

    def __init__(self, parent: QWidget, change: str, before: str, after: str, sentences: Sequence[str]) -> None:
        super().__init__(parent)
        self.setWindowTitle(_("Try a change"))
        self.setWindowModality(Qt.WindowModality.WindowModal)
        column = QVBoxLayout(self)
        split = QSplitter(Qt.Orientation.Horizontal, self)
        split.setChildrenCollapsible(False)
        #: The two reports as shown, for the tests.
        self.reports = [_headed(before, _("All the rows")), _headed(after, label(change))]
        for report in self.reports:
            view = HtmlResultsView(split)
            view.setHtml(report)
            split.addWidget(view)
        split.setSizes([500, 500])
        column.addWidget(split, 1)
        why = (_("An extreme value is not a wrong value: leave one out only when you know why it is there.")
               if change == EXTREME else
               _("With fewer rows an estimate is less certain, so a result can change by chance."))
        self.note = QLabel("\n".join([*sentences, _("The table is unchanged."), why]), self)
        self.note.setWordWrap(True)
        column.addWidget(self.note)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close, self)
        buttons.rejected.connect(self.reject)
        column.addWidget(buttons)
        self.resize(1100, 640)
        fit_on_show(self)
