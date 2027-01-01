"""Spider plot: each subject's change from baseline over time, one line a subject.

A line is broken where a value is missing: a row without the change, or no row at a visit that at least half of
the subjects followed at that time had. Roles:
    subject  required
    time     required
    change   required, the change from baseline, in %
    group    optional, the colour (the arm)
"""
from __future__ import annotations

from typing import Any, ClassVar

import numpy as np
import pandas as pd

from app.plugin_api.charts.base import LEGEND_OPTIONS, BaseAxisRenderer, SeriesData, merge
from app.utils.i18n import _
from clinical_trials.patients import scheduled_visits, subject_rows, with_gaps


class SpiderAxisRenderer(BaseAxisRenderer):
    """A line a subject, coloured by arm, broken at the missing visits."""

    Name: str = "Spider Plot"
    WhenToUse: str = "Use it to follow each subject's tumour size, or another measure, from its baseline."
    Category: str = "Clinical trials"
    Description: str = "Each subject's change from baseline over time; missing visits break the line."
    Keywords: str = "spider plot spaghetti patient paziente tumour tumore change from baseline RECIST oncology"
    Goals: ClassVar[list[str]] = ["describe", "compare"]

    RequiredRoles: ClassVar[list[str]] = ["subject", "time", "change"]
    OptionalRoles: ClassVar[list[str]] = ["group"]
    MaxSeries: int | None = 1
    Kwargs: ClassVar[dict[str, Any]] = {
        "linewidth": {"default": 1.0, "type": float, "min": 0.1, "max": 10.0, "group": "Lines",
                      "description": "Width of the lines."},
    }
    Options: ClassVar[dict[str, Any]] = merge(LEGEND_OPTIONS, {
        "break_gaps": {"default": True, "type": bool, "group": "Lines",
                       "description": "Break a subject's line at a visit that they missed and most others had."},
        "marker_size": {"default": 3.5, "type": float, "min": 0.0, "max": 30.0, "group": "Lines",
                        "description": "Size of the points, in points."},
        "limits": {"default": True, "type": bool, "group": "Response",
                   "description": "Lines at +20% and -30%, the limits of RECIST 1.1."},
    })

    def render_axis(self, ax: Any, series: list[SeriesData], options: dict) -> None:
        options = options or {}
        sd = self.single_series(series, reason="give the arms in the role group")
        if sd is None or not self.ensure_required_roles(sd.df):
            return
        rows = subject_rows(sd.df, ("time", "change"), ("subject", "group")).dropna(subset=["time"])
        if rows["change"].notna().sum() == 0:
            return
        visits = scheduled_visits(rows) if bool(self.opt("break_gaps", options)) else np.array([])
        width = float(self.get_kwargs(options).get("linewidth") or 1.0)
        size = float(self.opt_typed("marker_size", options) or 0.0)
        groups = list(pd.unique(rows["group"])) if "group" in rows else [""]
        style = {key: item for key, item in (sd.style or {}).items() if key != "color" or len(groups) < 2}
        for index, group in enumerate(groups):
            own = rows[rows["group"] == group] if "group" in rows else rows
            label = group or "_nolegend_"
            for _subject, part in own.groupby("subject", sort=False):
                time, change = with_gaps(part, visits)
                ax.plot(time, change, color=self.series_color(style, index), linewidth=width, marker="o",
                        markersize=size, alpha=0.7, label=label)
                label = "_nolegend_"  # one entry an arm
        ax.axhline(0.0, color="0.3", linewidth=0.8, zorder=1)
        if bool(self.opt("limits", options)):
            for limit in (20.0, -30.0):
                ax.axhline(limit, color="0.4", linestyle="--", linewidth=1.0, zorder=1)
        if not str(ax.get_xlabel() or "").strip():
            ax.set_xlabel(_("Time"))
        if not str(ax.get_ylabel() or "").strip():
            ax.set_ylabel(_("Change from baseline (%)"))
        if bool(self.opt("show_legend", options)) and ax.get_legend_handles_labels()[0]:
            ax.legend()
        self.apply_annotations(ax, options)
