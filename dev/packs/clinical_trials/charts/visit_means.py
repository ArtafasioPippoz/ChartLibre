"""Means over visits: the mean of a measure at each visit, one line per arm, with its interval and the number
of subjects under the axis.

A visit where an arm has no value breaks its line. Roles:
    x      required, the visit: a number (week, day) or a name, in the order met
    y      required, the measure, one row a subject and visit
    group  optional, one line per value (the arm)
"""
from __future__ import annotations

from typing import Any, ClassVar

import numpy as np
import pandas as pd
from scipy import stats

from app.charts.survival import CountsRow
from app.plugin_api.charts.base import LEGEND_OPTIONS, BaseAxisRenderer, SeriesArtistTags, SeriesData, merge
from app.plugin_api.charts.dashes import solid_unless_set
from app.plugin_api.charts.markers import drawn_or
from app.utils.coercion import column_of, to_numbers
from app.utils.i18n import _

CI, SE, SD, NONE = "ci", "se", "sd", "none"


class _VisitCounts(CountsRow):
    """The subjects with a value at each visit."""

    first_tick = -np.inf

    def __init__(self, ax: Any, name: str, counted: dict[float, int], **text: Any) -> None:
        super().__init__(ax, name, np.zeros(1), **text)
        self._counted = counted

    def counts(self, ticks: np.ndarray) -> np.ndarray:
        return np.array([self._counted.get(float(t), 0) for t in ticks], dtype=int)


def visit_summary(visit: np.ndarray, value: np.ndarray, visits: np.ndarray, interval: str = CI,
                  confidence: float = 0.95) -> pd.DataFrame:
    """One row a visit: visit, n, mean and the half width of the interval (NaN with fewer than two values)."""
    rows = []
    for at in visits:
        found = value[(visit == at) & np.isfinite(value)]
        n = found.size
        sd = found.std(ddof=1) if n > 1 else np.nan
        half = {SD: sd, SE: sd / np.sqrt(n) if n > 1 else np.nan,
                CI: stats.t.ppf(0.5 + confidence / 2.0, n - 1) * sd / np.sqrt(n) if n > 1 else np.nan,
                NONE: np.nan}[interval]
        rows.append({"visit": float(at), "n": n, "mean": found.mean() if n else np.nan, "half": half})
    return pd.DataFrame(rows)


class VisitMeansAxisRenderer(BaseAxisRenderer):
    """Mean and interval of a measure at each visit, by group, with the number of subjects."""

    SeriesStyles: ClassVar[tuple[str, ...]] = ("line", "marker")
    SeriesStylesUnsetDrawn: ClassVar[tuple[str, ...]] = ("line", "marker")  # solid_unless_set, drawn_or
    Name: str = "Means over Visits"
    WhenToUse: str = "Use it to follow a measure of a trial's arms from visit to visit."
    Category: str = "Clinical trials"
    Description: str = "The mean at each visit, one line per arm, with its interval and the number of subjects."
    Keywords: str = "visits visite longitudinal follow-up mean over time media nel tempo clinical trial"
    Goals: ClassVar[list[str]] = ["compare"]

    RequiredRoles: ClassVar[list[str]] = ["x", "y"]
    OptionalRoles: ClassVar[list[str]] = ["group"]
    Kwargs: ClassVar[dict[str, Any]] = {
        "linewidth": {"default": 1.6, "type": float, "min": 0.1, "max": 10.0, "group": "Lines",
                      "description": "Width of the lines."},
        "capsize": {"default": 3.0, "type": float, "min": 0.0, "max": 20.0, "group": "Lines",
                    "description": "Length of the interval's caps, in points."},
    }
    Options: ClassVar[dict[str, Any]] = merge(LEGEND_OPTIONS, {
        "interval": {"default": CI, "type": [CI, SE, SD, NONE], "group": "Visits",
                     "description": "The bar around each mean: confidence interval, standard error, standard "
                                    "deviation, or none."},
        "confidence": {"default": 0.95, "type": float, "min": 0.5, "max": 0.999, "group": "Visits",
                       "description": "Level of the confidence interval."},
        "show_n": {"default": True, "type": bool, "group": "Visits",
                   "description": "Under the axis, the number of values of each line at each visit."},
        "dodge": {"default": True, "type": bool, "group": "Visits",
                  "description": "Set the lines slightly apart, so that their bars do not cover each other."},
    })

    def render_axis(self, ax: Any, series: list[SeriesData], options: dict) -> None:
        options = options or {}
        kwargs = self.get_kwargs(options)
        lines = []  # (name, series name, style, visit labels, values)
        for sd in self.valid_series(series):
            frame = pd.DataFrame({"x": np.asarray(column_of(sd.df, "x"), dtype=object),
                                  "y": to_numbers(column_of(sd.df, "y")).to_numpy(dtype=float)})
            if "group" in sd.df.columns:
                frame["group"] = np.asarray(column_of(sd.df, "group"), dtype=object)
                for level, part in frame.groupby("group", sort=False):
                    name = f"{sd.name}: {level}" if len(series) > 1 else str(level)
                    style = {key: item for key, item in (sd.style or {}).items() if key != "color"}
                    lines.append((name, sd.name, style, part["x"], part["y"].to_numpy(float)))
            else:
                lines.append((sd.name, sd.name, dict(sd.style or {}), frame["x"], frame["y"].to_numpy(float)))
        if not lines:
            return
        every = pd.concat([line[3] for line in lines], ignore_index=True).dropna()
        numbers = pd.to_numeric(every, errors="coerce")
        named = bool(numbers.isna().any())
        labels = list(pd.unique(every)) if named else []
        visits = np.arange(len(labels), dtype=float) if named else np.unique(numbers.to_numpy(float))
        if not visits.size:
            return
        gap = float(np.diff(visits).min()) if visits.size > 1 else 1.0
        interval = str(self.opt("interval", options))
        confidence = float(self.opt_typed("confidence", options) or 0.95)
        tags = SeriesArtistTags(ax)
        rows = []
        for index, (name, series_name, style, visit, value) in enumerate(lines):
            place = (visit.map({label: float(i) for i, label in enumerate(labels)}) if named
                     else pd.to_numeric(visit, errors="coerce")).to_numpy(float)
            found = visit_summary(place, value, visits, interval, confidence)
            shift = (index - (len(lines) - 1) / 2.0) * gap * 0.05 if self.opt("dodge", options) else 0.0
            colour = self.series_color(style, index)
            tags.next(series_name)
            ax.errorbar(found["visit"] + shift, found["mean"], yerr=None if interval == NONE else found["half"],
                        color=colour, marker=drawn_or(style.get("marker"), "o"),
                        linestyle=solid_unless_set(style.get("linestyle")), linewidth=float(style.get("linewidth") or kwargs.get("linewidth", 1.6)),
                        capsize=float(kwargs.get("capsize", 3.0)),
                        label=name if style.get("show_in_legend", True) else "_nolegend_")
            tags.done()
            rows.append((name, dict(zip(found["visit"], found["n"].astype(int))), colour))
        ax.set_xticks(visits)
        if named:
            ax.set_xticklabels([str(label) for label in labels])
        if not str(ax.get_xlabel() or "").strip():
            ax.set_xlabel(_("Visit"))
        if bool(self.opt("show_legend", options)) and ax.get_legend_handles_labels()[0]:
            ax.legend()
        if bool(self.opt("show_n", options)):
            made = [_VisitCounts(ax, name, counted, fontsize="small", color=colour) for name, counted, colour in rows]
            place = ax.get_position().bounds
            if not any(getattr(text, "is_at_risk_row", False) for other in ax.figure.axes
                       if other is ax or np.allclose(other.get_position().bounds, place) for text in other.texts):
                made.insert(0, CountsRow(ax, "n", None, fontsize="small", fontweight="bold"))
            for row in made:
                ax.add_artist(row)
                row.set_clip_on(False)
                row.set_clip_path(None)
        self.apply_annotations(ax, options)
