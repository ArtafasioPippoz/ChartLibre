"""CONSORT flow diagram: how many subjects reached each stage of a trial, and why the others did not.

One row a box, or a reason of those lost after a box. Roles:
    stage   required, the stage's name; the stages are drawn in the order first met
    count   required, the number of subjects
    arm     optional, empty for the boxes before the allocation, the arm's name after it
    reason  optional, empty on a box's own row; else why *count* subjects left after that stage
The numbers are checked from box to box; what does not add up is written on the chart.
"""
from __future__ import annotations

import textwrap
from typing import Any, ClassVar

import pandas as pd

from app.plugin_api.charts.base import BaseAxisRenderer, SeriesData
from app.utils.coercion import column_of, to_numbers
from app.utils.logger import applogger
from app.utils.i18n import _


def _words(value: Any) -> str:
    return "" if value is None or (isinstance(value, float) and pd.isna(value)) else str(value).strip()


def flow_problems(rows: pd.DataFrame) -> list[str]:
    """Where a stage does not hold those of the stage before less those lost; *rows* has stage, count, arm, reason.

    A stage with no box of an arm (or none common) is not checked for it.
    """
    stages = list(pd.unique(rows["stage"]))
    boxes = rows[rows["reason"] == ""].groupby(["stage", "arm"], sort=False)["count"].sum().to_dict()
    lost = rows[rows["reason"] != ""].groupby(["stage", "arm"], sort=False)["count"].sum().to_dict()
    arms = [arm for arm in pd.unique(rows["arm"]) if arm]
    found = []
    for before, after in zip(stages, stages[1:]):
        common_before = (before, "") in boxes
        left = boxes.get((before, ""), 0) - lost.get((before, ""), 0)
        if common_before and (after, "") in boxes:
            pairs = [(after, "", boxes[after, ""], left)]
        elif common_before:
            total = sum(boxes.get((after, arm), 0) for arm in arms)
            pairs = [(after, "", total, left)]
        else:
            pairs = [(after, arm, boxes[after, arm], boxes[before, arm] - lost.get((before, arm), 0))
                     for arm in arms if (before, arm) in boxes and (after, arm) in boxes]
        for stage, arm, have, expected in pairs:
            if have != expected:
                where = f"{stage} ({arm})" if arm else stage
                found.append(_("{where}: {have}, but {expected} expected from {before}.").format(
                    where=where, have=f"{have:g}", expected=f"{expected:g}", before=before))
    return found


class ConsortAxisRenderer(BaseAxisRenderer):
    """Boxes of a trial's flow, from the assessed to the analysed."""

    Name: str = "CONSORT Diagram"
    WhenToUse: str = "Use it to report how the subjects of a randomised trial went from screening to analysis."
    Category: str = "Clinical trials"
    Description: str = "The CONSORT flow diagram of a randomised trial, its numbers checked."
    Keywords: str = "consort flow diagram flusso diagramma randomised trial screening allocation studio clinico"
    Goals: ClassVar[list[str]] = ["compare"]

    RequiredRoles: ClassVar[list[str]] = ["stage", "count"]
    OptionalRoles: ClassVar[list[str]] = ["arm", "reason"]
    Kwargs: ClassVar[dict[str, Any]] = {}
    Options: ClassVar[dict[str, Any]] = {
        "font_size": {"default": 9.0, "type": float, "min": 4.0, "max": 30.0, "group": "CONSORT",
                      "description": "Size of the boxes' text, in points."},
        "check": {"default": True, "type": bool, "group": "CONSORT",
                  "description": "Write on the chart where the numbers do not add up."},
    }

    def render_axis(self, ax: Any, series: list[SeriesData], options: dict) -> None:
        options = options or {}
        valid = self.valid_series(series)
        if not valid:
            return
        df = valid[0].df
        rows = pd.DataFrame({
            "stage": [_words(value) for value in column_of(df, "stage")],
            "count": to_numbers(column_of(df, "count")).to_numpy(float),
            "arm": [_words(v) for v in column_of(df, "arm")] if "arm" in df.columns else "",
            "reason": [_words(v) for v in column_of(df, "reason")] if "reason" in df.columns else "",
        }).dropna(subset=["count"])
        rows = rows[rows["stage"] != ""]
        if rows.empty:
            return
        size = float(self.opt_typed("font_size", options) or 9.0)
        stages = list(pd.unique(rows["stage"]))
        arms = [arm for arm in pd.unique(rows["arm"]) if arm]
        ax.set_axis_off()
        ax._chartlibre_axis_off = True  # or the axis options turn it back on after the render
        ax.set_xlim(0, 1)
        ax.set_ylim(0, 1)
        box = {"boxstyle": "square,pad=0.5", "facecolor": ax.get_facecolor(), "edgecolor": "0.35"}
        line = {"arrowstyle": "-|>", "color": "0.35", "shrinkA": 0, "shrinkB": 0}
        heights = {stage: 0.95 - 0.9 * index / max(len(stages) - 1, 1) for index, stage in enumerate(stages)}
        columns = {arm: (index + 0.5) / len(arms) for index, arm in enumerate(arms)}
        placed: dict[tuple[str, str], tuple[float, float]] = {}
        tall: dict[tuple[str, str], float] = {}  # half of each box's height, in points: where its arrow stops
        for stage in stages:
            for arm in ["", *arms]:
                own = rows[(rows["stage"] == stage) & (rows["arm"] == arm)]
                plain, lost = own[own["reason"] == ""], own[own["reason"] != ""]
                if plain.empty and lost.empty:
                    continue
                # The common boxes sit left of centre, leaving their losses the right.
                x = columns[arm] if arm else 0.5
                y = heights[stage]
                width = 1.0 / max(len(arms), 1)
                if not plain.empty:
                    title = f"{arm}\n" if arm else ""
                    words = f"{title}{textwrap.fill(stage, 28)}\n(n = {plain['count'].sum():g})"
                    ax.text(x - (width * 0.12 if arm else 0.0), y, words,
                            ha="center", va="center", fontsize=size, bbox=box, zorder=3)
                    tall[stage, arm] = size * (0.6 * len(words.splitlines()) + 0.5)
                    placed[stage, arm] = (x - (width * 0.12 if arm else 0.0), y)
                if not lost.empty:
                    text = _("Excluded (n = {n})").format(n=f"{lost['count'].sum():g}") + "\n" + "\n".join(
                        textwrap.fill(f"{reason}: {count:g}", 24) for reason, count in
                        zip(lost["reason"], lost["count"]))
                    side = x + (width * 0.14 if arm else 0.2)  # the box's left edge
                    index = stages.index(stage)
                    below = heights[stages[index + 1]] if index + 1 < len(stages) else y - 0.1
                    middle = (y + below) / 2.0
                    ax.text(side, middle, text, ha="left", va="center", fontsize=size * 0.85, bbox=box, zorder=3)
                    start = placed.get((stage, arm), (x, y))[0]
                    ax.annotate("", xy=(side, middle), xytext=(start, middle), xycoords="axes fraction",
                                textcoords="axes fraction", arrowprops=line | {"shrinkB": size * 0.45}, zorder=1)
        for before, after in zip(stages, stages[1:]):
            for arm in ["", *arms]:
                end = placed.get((after, arm))
                start = placed.get((before, arm)) or placed.get((before, ""))
                if end is None or start is None:
                    continue
                head = line | {"shrinkB": tall[after, arm]}
                if start[0] == end[0]:
                    ax.annotate("", xy=end, xytext=start, arrowprops=head, zorder=1)
                else:  # from the common box down, across, and down to the arm's
                    turn = start[1] - (start[1] - end[1]) * 0.65
                    ax.plot([start[0], start[0], end[0]], [start[1], turn, turn], color="0.35", linewidth=1,
                            zorder=1, label="_nolegend_")
                    ax.annotate("", xy=end, xytext=(end[0], turn), arrowprops=head, zorder=1)
        problems = flow_problems(rows)
        for problem in problems:
            applogger.warning("CONSORT: %s", problem)
        if problems and self.opt("check", options):
            ax.text(0.0, -0.02, _("The numbers do not add up") + ":\n" + "\n".join(problems), ha="left", va="top",
                    fontsize=size, color="#a40000", transform=ax.transAxes)
