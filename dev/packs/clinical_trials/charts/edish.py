"""eDISH (evaluation of drug-induced serious hepatotoxicity): each subject's highest ALT against their highest
total bilirubin, both as multiples of the upper limit of normal, on logarithmic axes.

From 3 x ULN of ALT on and above 2 x ULN of bilirubin lie the possible cases of Hy's law (FDA, Drug-Induced
Liver Injury: Premarketing Clinical Evaluation, 2009), unless alkaline phosphatase shows cholestasis: the guidance
says "elevated" with no number, and 2 x ULN is the usual convention. A point there is a case to review, not a finding. Roles:
    alt        required, ALT (or AST) / ULN
    bilirubin  required, total bilirubin / ULN
    group      optional, the arm
    subject    optional: rows of a subject are reduced to their highest values
    alp        optional, alkaline phosphatase / ULN
"""
from __future__ import annotations

from typing import Any, ClassVar

import numpy as np
import pandas as pd
from matplotlib.ticker import FuncFormatter, LogLocator, NullFormatter

from app.plugin_api.charts.base import LEGEND_OPTIONS, BaseAxisRenderer, SeriesArtistTags, SeriesData, merge
from app.plugin_api.charts.markers import drawn_or
from app.utils.coercion import column_of, to_numbers
from app.utils.i18n import _

_MARKERS = ("o", "D", "s", "^")


def peaks(frame: pd.DataFrame) -> pd.DataFrame:
    """One row a subject (and group): the highest alt, bilirubin and alp; values not above 0 are left out."""
    values = [name for name in ("alt", "bilirubin", "alp") if name in frame.columns]
    frame = frame.assign(**{name: frame[name].where(frame[name] > 0) for name in values})
    keys = [name for name in ("group", "subject") if name in frame.columns]
    if "subject" in keys:
        frame = frame.groupby(keys, sort=False, dropna=False)[values].max().reset_index()
    return frame.dropna(subset=["alt", "bilirubin"])


def hy_cases(frame: pd.DataFrame, alt_limit: float = 3.0, bilirubin_limit: float = 2.0,
             alp_limit: float = 2.0) -> pd.Series:
    """Which rows of *frame* (one a subject) are possible Hy's law cases; without alp, cholestasis is not seen."""
    above = (frame["alt"] >= alt_limit) & (frame["bilirubin"] > bilirubin_limit)
    return above & ~(frame["alp"] >= alp_limit) if "alp" in frame.columns else above


class EdishAxisRenderer(BaseAxisRenderer):
    """Peak ALT against peak bilirubin, with Hy's law's quadrant."""

    SeriesStyles: ClassVar[tuple[str, ...]] = ("marker",)
    SeriesStylesUnsetDrawn: ClassVar[tuple[str, ...]] = ("marker",)  # drawn_or
    Name: str = "eDISH"
    WhenToUse: str = "Use it to look for drug-induced liver injury among the subjects of a trial."
    Category: str = "Clinical trials"
    Description: str = "Each subject's highest ALT against their highest bilirubin, with Hy's law's quadrant."
    Keywords: str = "edish Hy's law legge liver hepatotoxicity epatotossicità DILI ALT bilirubin safety"
    Goals: ClassVar[list[str]] = ["compare"]

    RequiredRoles: ClassVar[list[str]] = ["alt", "bilirubin"]
    OptionalRoles: ClassVar[list[str]] = ["group", "subject", "alp"]
    Kwargs: ClassVar[dict[str, Any]] = {}
    Options: ClassVar[dict[str, Any]] = merge(LEGEND_OPTIONS, {
        "alt_limit": {"default": 3.0, "type": float, "min": 1.0, "max": 20.0, "group": "Hy's law",
                      "description": "ALT from this multiple of the upper limit of normal on."},
        "bilirubin_limit": {"default": 2.0, "type": float, "min": 1.0, "max": 20.0, "group": "Hy's law",
                            "description": "Bilirubin above this multiple of the upper limit of normal."},
        "alp_limit": {"default": 2.0, "type": float, "min": 1.0, "max": 20.0, "group": "Hy's law",
                      "description": "Alkaline phosphatase from this multiple on is cholestasis, not Hy's law."},
    })

    def render_axis(self, ax: Any, series: list[SeriesData], options: dict) -> None:
        options = options or {}
        limits = [float(self.opt_typed(name, options) or default) for name, default in
                  (("alt_limit", 3.0), ("bilirubin_limit", 2.0), ("alp_limit", 2.0))]
        alt_limit, bilirubin_limit, alp_limit = limits
        lines = []  # (name, series name, style, one row a subject)
        for sd in self.valid_series(series):
            frame = pd.DataFrame({name: to_numbers(column_of(sd.df, name)).to_numpy(float)
                                  for name in ("alt", "bilirubin", "alp") if name in sd.df.columns})
            for name in ("group", "subject"):
                if name in sd.df.columns:
                    frame[name] = np.asarray(column_of(sd.df, name), dtype=object)
            found = peaks(frame)
            if "group" in found.columns:
                style = {key: item for key, item in (sd.style or {}).items() if key != "color"}
                lines += [(str(level), sd.name, style, part) for level, part in found.groupby("group", sort=True)]
            else:
                lines.append((sd.name, sd.name, dict(sd.style or {}), found))
        if not lines or all(part.empty for *_rest, part in lines):
            return
        tags = SeriesArtistTags(ax)
        counts = []
        for index, (name, series_name, style, part) in enumerate(lines):
            colour = self.series_color(style, index)
            marker = drawn_or(style.get("marker"), _MARKERS[index % len(_MARKERS)])
            tags.next(series_name)
            ax.plot(part["alt"], part["bilirubin"], linestyle="", marker=marker, markersize=5, color=colour,
                    alpha=0.75, label=name if style.get("show_in_legend", True) else "_nolegend_")
            tags.done()
            counts.append(f"{name}: {int(hy_cases(part, *limits).sum())}")
        ax.set_xscale("log")
        ax.set_yscale("log")
        every = pd.concat([part for *_rest, part in lines])
        for axis, column, limit, setter in ((ax.xaxis, "alt", alt_limit, ax.set_xlim),
                                            (ax.yaxis, "bilirubin", bilirubin_limit, ax.set_ylim)):
            setter(min(float(every[column].min()), 0.5) / 1.2, max(float(every[column].max()), limit * 2) * 1.3)
            axis.set_major_locator(LogLocator(base=10, subs=(1.0, 2.0, 5.0)))
            axis.set_major_formatter(FuncFormatter(lambda value, _position: f"{value:g}"))
            axis.set_minor_formatter(NullFormatter())
        ax.axvline(alt_limit, color="0.4", linestyle="--", linewidth=1.0, zorder=1)
        ax.axhline(bilirubin_limit, color="0.4", linestyle="--", linewidth=1.0, zorder=1)
        corner = {"transform": ax.transAxes, "fontsize": "small", "color": "0.35"}
        ax.text(0.98, 0.98, _("Possible Hy's law") + "\n" + "\n".join(counts), ha="right", va="top", **corner)
        ax.text(0.02, 0.98, _("Hyperbilirubinaemia"), ha="left", va="top", **corner)
        ax.text(0.98, 0.02, _("Temple's corollary"), ha="right", va="bottom", **corner)
        if not str(ax.get_xlabel() or "").strip():
            ax.set_xlabel(_("Peak ALT (× ULN)"))
        if not str(ax.get_ylabel() or "").strip():
            ax.set_ylabel(_("Peak total bilirubin (× ULN)"))
        if bool(self.opt("show_legend", options)) and ax.get_legend_handles_labels()[0]:
            ax.legend(loc="center left")
        self.apply_annotations(ax, options)
