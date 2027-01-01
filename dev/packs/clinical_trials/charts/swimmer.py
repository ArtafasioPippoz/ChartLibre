"""Swimmer plot: one bar a subject along the time they were followed, with what happened to them on it.

One row a bar, a stretch of a bar, or an event. Roles:
    subject  required
    end      required, when the bar or the stretch ends; on an event's row, when it happened
    start    optional, when it starts (0 when absent or empty)
    group    optional, the colour: the arm, or the treatment of each stretch
    event    optional, empty on a bar's row, else the event's name: a marker
    ongoing  optional, not 0 on a bar's row: still followed, an arrow at its end
"""
from __future__ import annotations

from typing import Any, ClassVar

import pandas as pd

from app.plugin_api.charts.base import LEGEND_OPTIONS, BaseAxisRenderer, SeriesData, merge
from app.utils.i18n import _
from clinical_trials.patients import subject_rows

_MARKERS = ("D", "o", "^", "X", "s", "v", "P", "*")


class SwimmerAxisRenderer(BaseAxisRenderer):
    """A bar a subject, with markers for the events."""

    Name: str = "Swimmer Plot"
    WhenToUse: str = "Use it to show how long each subject was treated or followed, and when things happened."
    Category: str = "Clinical trials"
    Description: str = "One bar a subject along time, with markers for the events and an arrow for who goes on."
    Keywords: str = "swimmer plot patient paziente follow-up duration durata trattamento response events oncology"
    Goals: ClassVar[list[str]] = ["describe"]

    RequiredRoles: ClassVar[list[str]] = ["subject", "end"]
    OptionalRoles: ClassVar[list[str]] = ["start", "group", "event", "ongoing"]
    MaxSeries: int | None = 1
    Kwargs: ClassVar[dict[str, Any]] = {}
    Options: ClassVar[dict[str, Any]] = merge(LEGEND_OPTIONS, {
        "bar_height": {"default": 0.7, "type": float, "min": 0.1, "max": 1.0, "group": "Subjects",
                       "description": "Height of the bars: 1 leaves no space between them."},
        "sort": {"default": True, "type": bool, "group": "Subjects",
                 "description": "The longest bar at the top; otherwise in the order of the data."},
        "marker_size": {"default": 6.0, "type": float, "min": 2.0, "max": 30.0, "group": "Subjects",
                        "description": "Size of the events' markers, in points."},
    })

    def render_axis(self, ax: Any, series: list[SeriesData], options: dict) -> None:
        options = options or {}
        sd = self.single_series(series, reason="the bars of two series would cover each other")
        if sd is None or not self.ensure_required_roles(sd.df):
            return
        rows = subject_rows(sd.df, ("start", "end", "ongoing"), ("subject", "group", "event")).dropna(subset=["end"])
        if rows.empty:
            return
        happened = rows["event"] != "" if "event" in rows else pd.Series(False, index=rows.index)
        bars, events = rows[~happened], rows[happened]
        start = bars["start"].fillna(0.0) if "start" in bars else pd.Series(0.0, index=bars.index)

        last = (bars if not bars.empty else events).groupby("subject", sort=False)["end"].max()
        subjects = list(pd.unique(rows["subject"]))
        if bool(self.opt("sort", options)):
            subjects.sort(key=lambda name: -float(last.get(name, 0.0)))  # stable: ties as in the data
        place = {name: float(len(subjects) - 1 - index) for index, name in enumerate(subjects)}
        height = float(self.opt_typed("bar_height", options) or 0.7)
        size = float(self.opt_typed("marker_size", options) or 6.0)

        groups = list(pd.unique(bars["group"])) if "group" in bars else [""]
        style = {key: item for key, item in (sd.style or {}).items() if key != "color" or len(groups) < 2}
        for index, group in enumerate(groups):
            own = bars[bars["group"] == group] if "group" in bars else bars
            colour = self.series_color(style, index)
            at = own["subject"].map(place)
            ax.barh(at, own["end"] - start[own.index], left=start[own.index], height=height, color=colour, alpha=0.75,
                    label=group or "_nolegend_", zorder=2)
            if "ongoing" in own:
                on = own["ongoing"].fillna(0.0) != 0
                ax.plot(own.loc[on, "end"], at[on], linestyle="", marker=">", markersize=size * 1.3, color=colour,
                        clip_on=False, zorder=3, label="_nolegend_")
        names = list(pd.unique(events["event"])) if "event" in events else []
        for index, name in enumerate(names):
            own = events[events["event"] == name]
            ax.plot(own["end"], own["subject"].map(place), linestyle="", marker=_MARKERS[index % len(_MARKERS)],
                    markersize=size, color=self.series_color({}, len(groups) + index), markeredgecolor="black",
                    markeredgewidth=0.6, label=name, zorder=4)
        ax.set_yticks(list(place.values()), list(place), fontsize="small" if len(place) <= 40 else "xx-small")
        ax.minorticks_off()
        ax.tick_params(axis="y", length=0)
        ax.set_ylim(-0.7, len(place) - 0.3)
        ax.set_xlim(left=min(0.0, float(start.min()) if len(start) else 0.0))
        if not str(ax.get_xlabel() or "").strip():
            ax.set_xlabel(_("Time"))
        if bool(self.opt("show_legend", options)) and ax.get_legend_handles_labels()[0]:
            ax.legend(loc="lower right")
        self.apply_annotations(ax, options)
