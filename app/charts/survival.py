"""Kaplan-Meier survival curves: how long until the event, censoring included.

Survival data - time to failure, to relapse, to a customer leaving - has
rows whose event has not happened yet when the study ends. Dropping them
biases every average down, and treating their time as an event time biases
it again; the Kaplan-Meier estimate uses each one for exactly as long as it
was watched. The curve steps down at every observed event, a tick marks
every censored row, and the shaded band is the pointwise confidence
interval. With two or more curves the log-rank test says whether they
differ by more than chance. The number still at risk of each curve can be
written under the axis, at every x tick.

The arithmetic is in app/analysis/diagnostics.py.

Roles:
    time     required, time to the event or to the end of observation (>= 0)
    event    required, 1 where the event was observed, 0 where censored
    group    optional, one curve per value, within each series
"""
from __future__ import annotations

from typing import Any, ClassVar

import numpy as np
import pandas as pd
from matplotlib.text import Text
from matplotlib.transforms import Bbox, IdentityTransform

from app.analysis import NUMERICAL_FAILURES
from app.analysis.diagnostics import SurvivalCurve, kaplan_meier, log_rank
from app.utils.logger import applogger
from app.plugin_api.charts.base import (
    LEGEND_OPTIONS,
    BaseAxisRenderer,
    SeriesArtistTags,
    SeriesData,
    merge,
)
from app.plugin_api.charts.dashes import line_ends, solid_unless_set
from app.utils.coercion import column_of, to_numbers


#: A longer curve name is cut short in the number-at-risk table, which would else squeeze the chart.
AT_RISK_NAME = 24


class CountsRow(Text):
    """One row of a table of counts under the x axis, as the numbers at risk: its name, and a count at each x tick.

    It places itself each time it is drawn or measured, so it follows the ticks of the limits, the zoom and the
    size the chart ends with, all set after the curves are drawn. It is one of the axes' texts, so the font
    scale and the fonts of the figure apply to it, and the layout makes room for it.
    """

    #: A row is known by this, not by its class: the application loads a chart type's file on its own, apart
    #: from any import of this module.
    is_at_risk_row = True
    #: Ticks before this have no count: a time to an event is never negative.
    first_tick = 0.0

    def __init__(self, ax: Any, name: str, times: np.ndarray | None, **text: Any) -> None:
        short = name if len(name) <= AT_RISK_NAME else name[: AT_RISK_NAME - 1] + "…"
        super().__init__(0, 0, short, ha="right", va="top", **text)
        self._owner = ax
        #: The sorted times of the curve's rows; None for the table's heading, which has no counts.
        self._times = None if times is None else np.sort(times)
        self.set_transform(IdentityTransform())

    def counts(self, ticks: np.ndarray) -> np.ndarray:
        """How many rows have a time of at least each tick: those still watched and without the event."""
        if self._times is None:
            return np.array([], dtype=int)
        return self._times.size - np.searchsorted(self._times, ticks, side="left")

    def _siblings(self) -> list[Any]:
        """The axes in the owner's place: itself and its twins."""
        place = self._owner.get_position().bounds
        return [ax for ax in self._owner.figure.axes
                if ax is self._owner or np.allclose(ax.get_position().bounds, place)]

    def _placed(self, renderer: Any) -> list[Text]:
        """Move the row to where it belongs now and give the texts of its counts."""
        ax = self._owner
        box = ax.bbox
        low, high = sorted(ax.get_xlim())
        slack = (high - low) * 1e-9
        ticks = np.array([t for t in ax.get_xticks() if low - slack <= t <= high + slack and t >= self.first_tick], dtype=float)
        siblings = self._siblings()
        rows = [row for other in siblings for row in other.texts if getattr(row, "is_at_risk_row", False) and row.get_visible()]
        under = [other.xaxis.get_tightbbox(renderer) for other in siblings if other.xaxis.get_visible()]
        bottom = min([box.y0, *(found.y0 for found in under if found is not None)])
        height = renderer.points_to_pixels(self.get_fontsize()) * 1.35
        y = bottom - height * (0.35 + (rows.index(self) if self in rows else 0))
        # Every name ends at the same place, clear of the widest count that can stand at the first tick.
        half = max((renderer.get_text_width_height_descent(str(count), row.get_fontproperties(), False)[0] / 2.0
                    for row in rows for count in row.counts(ticks[:1])), default=0.0)
        self.set_position((box.x0 - half - height * 0.5, y))

        numbers: list[Text] = []
        right = -np.inf
        if self._times is not None and ticks.size:
            places = ax.transData.transform(np.column_stack([ticks, np.zeros_like(ticks)]))[:, 0]
            for x, count in sorted(zip(places, self.counts(ticks))):
                number = Text()
                number.update_from(self)
                number.set_figure(self.get_figure())
                number.set_transform(IdentityTransform())
                number.set_clip_on(False)
                number.set_text(str(count))
                number.set_horizontalalignment("center")
                number.set_position((x, y))
                extent = number.get_window_extent(renderer)
                if extent.x0 <= right:  # no room: leave the count out rather than write one over another
                    continue
                right = extent.x1 + height * 0.2
                numbers.append(number)
        return numbers

    def get_window_extent(self, renderer: Any = None, dpi: float | None = None) -> Bbox:
        if renderer is None:
            renderer = self.get_figure()._get_renderer()  # pyright: ignore[reportAttributeAccessIssue,reportOptionalMemberAccess]
        numbers = self._placed(renderer)
        own = super().get_window_extent(renderer, dpi)
        return Bbox.union([own, *(number.get_window_extent(renderer) for number in numbers)])

    def draw(self, renderer: Any) -> None:
        if not self.get_visible():
            return
        numbers = self._placed(renderer)
        super().draw(renderer)
        for number in numbers:
            number.draw(renderer)


class KaplanMeierAxisRenderer(BaseAxisRenderer):
    """Step survival curves with censoring ticks, confidence bands and the log-rank test."""

    SeriesStyles: ClassVar[tuple[str, ...]] = ("line",)
    SeriesStylesUnsetDrawn: ClassVar[tuple[str, ...]] = ("line",)  # solid_unless_set, drawn_or
    SeriesStyleParts: ClassVar[dict[str, tuple[str, str, tuple[str, ...]]]] = {
        "line": ("Survival curve", "", ("linestyle", "linewidth", "line_cap", "line_join")),
    }
    Name: str = "Kaplan-Meier"
    WhenToUse: str = "Use it for time to an event when some subjects have not reached it yet."
    Category: str = "Diagnostic plots"
    Description: str = (
        "Survival curves from time-to-event data with censored rows, their confidence bands, "
        "and the log-rank test between groups."
    )
    Keywords: str = "sopravvivenza survival reliability affidabilita censored censurati log-rank time to event"
    Goals: ClassVar[list[str]] = ["compare", "predict"]
    Link: str = "https://en.wikipedia.org/wiki/Kaplan%E2%80%93Meier_estimator"

    RequiredRoles: ClassVar[list[str]] = ["time", "event"]
    OptionalRoles: ClassVar[list[str]] = ["group"]

    Kwargs: ClassVar[dict[str, Any]] = {
        "linewidth": {
            "default": 1.6,
            "type": float,
            "min": 0.1,
            "max": 10.0,
            "group": "Lines",
            "description": "Width of the survival curves.",
        },
    }

    Options: ClassVar[dict[str, Any]] = merge(
        LEGEND_OPTIONS,
        {
            "confidence": {
                "default": 0.95,
                "type": float,
                "min": 0.0,
                "max": 0.999,
                "group": "Survival",
                "description": (
                    "Shade the pointwise confidence interval (Greenwood, log-log scale). "
                    "0 draws no band."
                ),
            },
            "band_alpha": {
                "default": 0.15,
                "type": float,
                "min": 0.0,
                "max": 1.0,
                "group": "Survival",
                "description": "Opacity of the confidence band.",
            },
            "censor_marks": {
                "default": True,
                "type": bool,
                "group": "Survival",
                "description": "Mark every censored row with a tick on its curve.",
            },
            "median_line": {
                "default": False,
                "type": bool,
                "group": "Survival",
                "description": "Draw dotted guides to where each curve crosses 50%: the median survival time.",
            },
            "log_rank": {
                "default": True,
                "type": bool,
                "group": "Survival",
                "description": "With two or more curves, write the log-rank test's p-value on the chart.",
            },
            "at_risk": {
                "default": False,
                "type": bool,
                "group": "Survival",
                "description": "Under the axis, write how many rows of each curve are still at risk at every x tick.",
            },
            "as_percent": {
                "default": False,
                "type": bool,
                "group": "Survival",
                "description": "Label the survival axis 0-100 instead of 0-1.",
            },
        },
    )

    def _curves(self, series: list[SeriesData]) -> list[tuple[str, dict[str, Any], np.ndarray, np.ndarray, str]]:
        """(label, style, time, event, series name) per curve: one per series, or per group within it."""
        curves = []
        for sd in self.valid_series(series):
            time = to_numbers(column_of(sd.df, "time")).to_numpy(dtype=float)
            event = to_numbers(column_of(sd.df, "event")).to_numpy(dtype=float)
            if "group" not in sd.df.columns:
                curves.append((sd.name, dict(sd.style or {}), time, event, sd.name))
                continue
            # One pass for every group: a mask per group built by comparing each
            # row in Python was O(rows x groups). Codes come in order of first
            # appearance; a missing group value gets -1 and is left out.
            codes, values = pd.factorize(pd.Series(np.asarray(sd.df["group"], dtype=object)))
            for number, value in enumerate(values.tolist()):
                mask = codes == number
                label = f"{sd.name}: {value}" if len(series) > 1 else str(value)
                style = {key: item for key, item in (sd.style or {}).items() if key != "color"}
                curves.append((label, style, time[mask], event[mask], sd.name))
        return curves

    def render_axis(self, ax: Any, series: list[SeriesData], options: dict) -> None:
        options = options or {}
        kwargs = self.get_kwargs(options)
        confidence = float(self.opt_typed("confidence", options) or 0.0)
        band_alpha = float(self.opt_typed("band_alpha", options) or 0.0)
        scale = 100.0 if bool(self.opt("as_percent", options)) else 1.0

        drawn: list[tuple[str, np.ndarray, np.ndarray]] = []
        watched: list[tuple[str, np.ndarray, Any]] = []  # name, times and colour, for the numbers at risk
        tags = SeriesArtistTags(ax)  # the effect is the curve's and its censor marks', not the band's or the median's
        for index, (label, style, time, event, series_name) in enumerate(self._curves(series)):
            try:
                curve = kaplan_meier(time, event, confidence=confidence or 0.95)
            except NUMERICAL_FAILURES as exc:
                applogger.info("Kaplan-Meier: '%s' not drawn - %s", label, exc)
                continue
            colour = self.series_color(style, index)
            end = float(np.nanmax(time[np.isfinite(time)]))
            steps_x = np.append(curve.time, max(end, float(curve.time[-1])))
            steps_y = np.append(curve.survival, curve.survival[-1]) * scale
            if confidence > 0 and band_alpha > 0:
                ax.fill_between(steps_x, np.append(curve.lower, curve.lower[-1]) * scale,
                                np.append(curve.upper, curve.upper[-1]) * scale,
                                step="post", color=colour, alpha=band_alpha, linewidth=0, zorder=1)
            show = bool(style.get("show_in_legend", True))
            tags.next(series_name)
            ax.step(steps_x, steps_y, where="post", color=colour,
                    linestyle=solid_unless_set(style.get("linestyle")),
                    linewidth=float(style.get("linewidth") or kwargs.get("linewidth", 1.6)),
                    label=label if show else "_nolegend_", zorder=3, **line_ends(style))
            if bool(self.opt("censor_marks", options)) and curve.censored_time.size:
                ax.plot(curve.censored_time, curve.censored_survival * scale, linestyle="",
                        marker="|", markersize=8, markeredgewidth=1.2, color=colour,
                        label="_nolegend_", zorder=4)
            tags.done()
            if bool(self.opt("median_line", options)) and np.isfinite(curve.median):
                ax.plot([0, curve.median, curve.median], [0.5 * scale, 0.5 * scale, 0],
                        linestyle=":", linewidth=1.0, color=colour, label="_nolegend_", zorder=2)
            self._log_curve(label, curve)
            drawn.append((label, time, event))
            # The rows the estimate counts: those with both a time and an event.
            watched.append((label, time[np.isfinite(time) & np.isfinite(event)], colour))

        if not drawn:
            return
        ax.set_ylim(0, 1.05 * scale)
        ax.set_xlim(left=0)
        if len(drawn) > 1 and bool(self.opt("log_rank", options)):
            self._write_log_rank(ax, drawn)
        if not str(ax.get_xlabel() or "").strip():
            ax.set_xlabel("Time")
        if not str(ax.get_ylabel() or "").strip():
            ax.set_ylabel("Survival probability" + (" [%]" if scale == 100.0 else ""))
        if bool(self.opt("show_legend", options)) and ax.get_legend_handles_labels()[0]:
            ax.legend()
        if bool(self.opt("at_risk", options)):
            self._write_at_risk(ax, watched)
        self.apply_annotations(ax, options)

    @staticmethod
    def _write_at_risk(ax: Any, watched: list[tuple[str, np.ndarray, Any]]) -> None:
        rows = [CountsRow(ax, name, times, fontsize="small", color=colour) for name, times, colour in watched]
        # One heading a table: curves drawn over these axes, or on a twin of them, add their rows under it.
        place = ax.get_position().bounds
        if not any(getattr(text, "is_at_risk_row", False) for other in ax.figure.axes
                   if other is ax or np.allclose(other.get_position().bounds, place) for text in other.texts):
            rows.insert(0, CountsRow(ax, "At risk", None, fontsize="small", fontweight="bold"))
        for row in rows:
            row.set_clip_on(False)
            ax.add_artist(row)
            row.set_clip_on(False)  # add_artist clips to the axes
            row.set_clip_path(None)

    @staticmethod
    def _log_curve(label: str, curve: SurvivalCurve) -> None:
        median = f"{curve.median:g}" if np.isfinite(curve.median) else "not reached"
        applogger.info(
            "Kaplan-Meier '%s': %d rows, %d events, %d censored, median survival %s.",
            label, curve.n, int(curve.events.sum()), curve.censored_time.size, median,
        )

    @staticmethod
    def _write_log_rank(ax: Any, drawn: list[tuple[str, np.ndarray, np.ndarray]]) -> None:
        try:
            test = log_rank([(time, event) for _label, time, event in drawn])
        except NUMERICAL_FAILURES as exc:
            applogger.info("Log-rank test not computed - %s", exc)
            return
        p_text = "p < 0.0001" if test.pvalue < 1e-4 else f"p = {test.pvalue:.4f}"
        ax.text(0.02, 0.03, f"Log-rank: χ² = {test.statistic:.3g}, df = {test.dof}, {p_text}",
                transform=ax.transAxes, ha="left", va="bottom", fontsize="small")
        applogger.info("Log-rank test: chi-squared %.4g on %d df, p = %.4g.", test.statistic, test.dof, test.pvalue)
