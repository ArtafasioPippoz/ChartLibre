"""Adverse event dot plot: one row a term, one dot per arm at the percentage of its subjects who had it.

Roles:
    label  required, the term; the rows are drawn from the top in the order met
    value  required, the percentage
    group  optional, one dot per value (the arm)
"""
from __future__ import annotations

from typing import Any, ClassVar

import numpy as np
import pandas as pd
from matplotlib.ticker import NullLocator

from app.plugin_api.charts.base import LEGEND_OPTIONS, BaseAxisRenderer, SeriesArtistTags, SeriesData, merge
from app.plugin_api.charts.markers import drawn_or
from app.utils.coercion import column_of, to_numbers
from app.utils.i18n import _

_MARKERS = ("o", "D", "s", "^")


class AdverseDotsAxisRenderer(BaseAxisRenderer):
    """A dot per arm at each term's percentage of subjects."""

    SeriesStyles: ClassVar[tuple[str, ...]] = ("marker",)
    SeriesStylesUnsetDrawn: ClassVar[tuple[str, ...]] = ("marker",)  # drawn_or
    Name: str = "Adverse Event Dot Plot"
    WhenToUse: str = "Use it to compare how often each adverse event happens in the arms of a trial."
    Category: str = "Clinical trials"
    Description: str = "One row an adverse event, one dot per arm at the percentage of its subjects."
    Keywords: str = "adverse events eventi avversi dot plot safety sicurezza incidence clinical trial"
    Goals: ClassVar[list[str]] = ["compare"]

    RequiredRoles: ClassVar[list[str]] = ["label", "value"]
    OptionalRoles: ClassVar[list[str]] = ["group"]
    Kwargs: ClassVar[dict[str, Any]] = {}
    Options: ClassVar[dict[str, Any]] = merge(LEGEND_OPTIONS, {
        "marker_size": {"default": 7.0, "type": float, "min": 2.0, "max": 30.0, "group": "Dots",
                        "description": "Size of the dots, in points."},
    })

    def render_axis(self, ax: Any, series: list[SeriesData], options: dict) -> None:
        options = options or {}
        size = float(self.opt_typed("marker_size", options) or 7.0)
        lines = []  # (name, series name, style, labels, values)
        for sd in self.valid_series(series):
            frame = pd.DataFrame({"label": np.asarray(column_of(sd.df, "label"), dtype=object),
                                  "value": to_numbers(column_of(sd.df, "value")).to_numpy(dtype=float)})
            if "group" in sd.df.columns:
                frame["group"] = np.asarray(column_of(sd.df, "group"), dtype=object)
                style = {key: item for key, item in (sd.style or {}).items() if key != "color"}
                lines += [(str(level), sd.name, style, part["label"], part["value"])
                          for level, part in frame.groupby("group", sort=False)]
            else:
                lines.append((sd.name, sd.name, dict(sd.style or {}), frame["label"], frame["value"]))
        if not lines:
            return
        labels = [str(label) for label in pd.unique(pd.concat([line[3] for line in lines]).dropna())]
        if not labels:
            return
        place = {label: float(len(labels) - 1 - index) for index, label in enumerate(labels)}
        tags = SeriesArtistTags(ax)
        for index, (name, series_name, style, label, value) in enumerate(lines):
            tags.next(series_name)
            ax.plot(value.to_numpy(float), [place.get(str(item), np.nan) for item in label], linestyle="",
                    marker=drawn_or(style.get("marker"), _MARKERS[index % len(_MARKERS)]), markersize=size,
                    color=self.series_color(style, index),
                    label=name if style.get("show_in_legend", True) else "_nolegend_")
            tags.done()
        ax.set_yticks(list(place.values()))
        ax.set_yticklabels(labels)
        ax.set_ylim(-0.7, len(labels) - 0.3)
        ax.yaxis.set_minor_locator(NullLocator())
        ax.tick_params(axis="y", length=0)
        ax.grid(axis="y", linewidth=0.5, alpha=0.4)
        ax.set_xlim(left=0.0)
        if not str(ax.get_xlabel() or "").strip():
            ax.set_xlabel(_("Subjects (%)"))
        if bool(self.opt("show_legend", options)) and ax.get_legend_handles_labels()[0]:
            ax.legend()
        self.apply_annotations(ax, options)
