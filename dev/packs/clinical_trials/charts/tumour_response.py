"""Tumour response: each subject's best change from baseline, one bar a subject, the largest growth first.

What oncology calls a waterfall plot; not the Waterfall Chart, which is a running total. Roles:
    subject  required
    change   required, the change from baseline, in %; of several rows of a subject the lowest is drawn
    time     optional: only the rows after time 0 count, so that the baseline's 0 is not a best change
    group    optional, the colour (the arm)
"""
from __future__ import annotations

from typing import Any, ClassVar

import numpy as np
import pandas as pd

from app.plugin_api.charts.base import LEGEND_OPTIONS, BaseAxisRenderer, SeriesData, merge
from app.utils.i18n import _
from app.utils.logger import applogger
from clinical_trials.patients import best_change, subject_rows


class TumourResponseAxisRenderer(BaseAxisRenderer):
    """A bar a subject at their best change, sorted."""

    Name: str = "Tumour Response"
    WhenToUse: str = "Use it to show how much each subject's tumour shrank or grew at its best."
    Category: str = "Clinical trials"
    Description: str = "Each subject's best change from baseline as a bar, from the largest growth to the largest fall."
    Keywords: str = "waterfall plot tumour response risposta tumore best change baseline RECIST oncology paziente"
    Goals: ClassVar[list[str]] = ["describe", "compare"]

    RequiredRoles: ClassVar[list[str]] = ["subject", "change"]
    OptionalRoles: ClassVar[list[str]] = ["time", "group"]
    MaxSeries: int | None = 1
    Kwargs: ClassVar[dict[str, Any]] = {
        "width": {"default": 0.8, "type": float, "min": 0.1, "max": 1.0, "group": "Subjects",
                  "description": "Width of each bar."},
    }
    Options: ClassVar[dict[str, Any]] = merge(LEGEND_OPTIONS, {
        "names": {"default": False, "type": bool, "group": "Subjects",
                  "description": "Write each subject's name under the axis."},
        "limits": {"default": True, "type": bool, "group": "Response",
                   "description": "Lines at +20% and -30%, the limits of RECIST 1.1."},
    })

    def render_axis(self, ax: Any, series: list[SeriesData], options: dict) -> None:
        options = options or {}
        sd = self.single_series(series, reason="give the arms in the role group")
        if sd is None or not self.ensure_required_roles(sd.df):
            return
        rows = subject_rows(sd.df, ("change", "time"), ("subject", "group"))
        best = best_change(rows)
        absent = rows["subject"].nunique() - len(best)
        if absent:
            applogger.info("Tumour response: %d subject(s) without a change after baseline are not drawn.", absent)
        if best.empty:
            return
        width = float(self.get_kwargs(options).get("width") or 0.8)
        # The arms in the data's order, not the bars': the same colours as in the other charts.
        groups = list(pd.unique(rows["group"])) if "group" in rows else [""]
        style = {key: item for key, item in (sd.style or {}).items() if key != "color" or len(groups) < 2}
        for index, group in enumerate(groups):
            own = best[best["group"] == group] if "group" in best else best
            if not own.empty:
                ax.bar(own.index.to_numpy(float), own["change"], width=width, color=self.series_color(style, index),
                       label=group or "_nolegend_", zorder=2)
        ax.axhline(0.0, color="0.3", linewidth=0.8, zorder=3)
        if bool(self.opt("limits", options)):
            for limit in (20.0, -30.0):
                ax.axhline(limit, color="0.4", linestyle="--", linewidth=1.0, zorder=1)
        ax.set_xlim(-1, len(best))
        ax.minorticks_off()
        if bool(self.opt("names", options)):
            ax.set_xticks(np.arange(len(best)), best["subject"], rotation=90, fontsize="x-small")
        else:
            ax.set_xticks([])
        if not str(ax.get_xlabel() or "").strip():
            ax.set_xlabel(_("Subjects (n = {n})").format(n=len(best)))
        if not str(ax.get_ylabel() or "").strip():
            ax.set_ylabel(_("Best change from baseline (%)"))
        if bool(self.opt("show_legend", options)) and ax.get_legend_handles_labels()[0]:
            ax.legend()
        self.apply_annotations(ax, options)
