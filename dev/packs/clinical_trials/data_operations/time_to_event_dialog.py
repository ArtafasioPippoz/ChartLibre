"""Time to event: median survival, survival at chosen times, restricted mean survival time and, when there are
competing events, the cumulative incidence of each cause - by group.

OK writes the tables and draws the Kaplan-Meier curves with the numbers at risk, or the cumulative incidence.
The arithmetic is clinical_trials.survival.
"""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, ClassVar

import numpy as np
import pandas as pd
from scipy import stats

from app import SVG
from app.analysis.diagnostics import kaplan_meier, log_rank
from app.plugin_api.data_operations.column_roles import CONTINUOUS, NOMINAL, ORDINAL, ColumnCasting, ColumnRole
from app.plugin_api.data_operations.parameter_spec import TextParam
from app.plugin_api.data_operations.roles_base import RolesOperationDialogBase
from app.utils import report_html
from app.utils.coercion import to_numbers
from app.utils.i18n import _
from clinical_trials import survival

ALL = "All"


@dataclass(slots=True)
class TimeToEvent:
    summary: pd.DataFrame
    at_times: pd.DataFrame
    differences: pd.DataFrame
    incidence: pd.DataFrame
    curves: pd.DataFrame
    time: str
    group: str
    tau: float
    log_rank_p: float


def analyse(frame: pd.DataFrame, time: str, status: str, group: str = "", times: str = "",
            horizon: str = "") -> TimeToEvent:
    data = pd.DataFrame({"time": to_numbers(frame[time]), "status": to_numbers(frame[status]),
                         "group": frame[group].astype(object) if group else ALL}).dropna()
    if data.empty:
        raise ValueError("No rows with a time and a status.")
    codes = data["status"].to_numpy(float)
    if np.any((codes < 0) | (codes != np.round(codes))):
        raise ValueError("The status is 0 for censored, 1 for the event, 2 or more for competing events.")
    causes = sorted(int(code) for code in np.unique(codes) if code > 0)
    groups = list(pd.unique(data["group"]))
    parts = [data[data["group"] == level] for level in groups]
    tau = float(horizon) if horizon.strip() else float(min(part["time"].max() for part in parts))
    wanted = [float(piece) for piece in times.replace(";", ",").split(",") if piece.strip()]
    competing = len(causes) > 1

    summary, at_times, incidence, curves, means = [], [], [], [], []
    for level, part in zip(groups, parts):
        t = part["time"].to_numpy(float)
        # Survival is free of any event; competing causes are told apart in the incidence.
        event = (part["status"].to_numpy(float) > 0).astype(float)
        curve = kaplan_meier(t, event)
        middle = survival.median(curve)
        mean = survival.rmst(t, event, tau)
        means.append(mean)
        summary.append({"Group": str(level), "n": len(part), "Events": int(event.sum()), "Median": middle.value,
                        "Median low": middle.low, "Median high": middle.high, "RMST": mean.value,
                        "RMST SE": mean.se, "RMST low": mean.low, "RMST high": mean.high})
        for moment in wanted:
            found = survival.survival_at(curve, moment)
            at_times.append({"Group": str(level), "Time": moment, "At risk": int((t >= moment).sum()),
                             "Survival": found.value, "Low": found.low, "High": found.high})
        if competing:
            for cause in causes:
                found = survival.cumulative_incidence(t, part["status"].to_numpy(float), cause)
                curves.append(pd.DataFrame({"Group": str(level), "Cause": cause, "Time": found.time,
                                            "Incidence": found.value, "SE": found.se}))
                for moment in wanted or [tau]:
                    value, se = found.at(moment)
                    incidence.append({"Group": str(level), "Cause": cause, "Time": moment, "Incidence": value,
                                      "SE": se})
    z = stats.norm.ppf(0.975)
    differences = []
    for level, mean in zip(groups[1:], means[1:]):
        delta, se = mean.value - means[0].value, float(np.hypot(mean.se, means[0].se))
        differences.append({"Comparison": f"{level} - {groups[0]}", "RMST difference": delta, "Low": delta - z * se,
                            "High": delta + z * se, "p": float(2 * stats.norm.sf(abs(delta) / se)) if se else 1.0})
    p = float("nan")
    if len(groups) > 1:
        p = log_rank([(part["time"].to_numpy(float), (part["status"] > 0).to_numpy(float)) for part in parts]).pvalue
    return TimeToEvent(pd.DataFrame(summary), pd.DataFrame(at_times), pd.DataFrame(differences),
                       pd.DataFrame(incidence), pd.concat(curves, ignore_index=True) if curves else pd.DataFrame(),
                       time, group, tau, float(p))


class TimeToEventDialog(RolesOperationDialogBase):
    Name = "Time to event"
    Description = ("Median survival, survival at chosen times, restricted mean survival time and, with competing "
                   "events, the cumulative incidence.")
    Category = "Clinical trials"
    Order = 82
    Icon = SVG.STATISTICS
    Keywords: str = ("survival sopravvivenza median RMST restricted mean competing risks rischi competitivi "
                     "cumulative incidence incidenza cumulativa Aalen-Johansen Kaplan-Meier")
    Goals: ClassVar[list[str]] = ["compare", "predict"]

    ROLES = (
        ColumnRole("response", "Time", "Time to the event or to the end of observation.", kinds=(CONTINUOUS,),
                   minimum=1, maximum=1),
        ColumnRole("status", "Status", "0 censored, 1 the event, 2 or more competing events.",
                   kinds=(CONTINUOUS, NOMINAL, ORDINAL), minimum=1, maximum=1),
        ColumnRole("group", "Group", "Optional: one curve a group.", kinds=(NOMINAL, ORDINAL), maximum=1),
    )
    DISTINCT_ROLES = tuple((role, other, "The time, the status and the group must be different columns.")
                           for role, other in (("response", "status"), ("response", "group"), ("status", "group")))
    PARAMS = (
        TextParam("times", "Times of interest", tooltip="Survival (and incidence) at these times, separated by "
                  "commas.", placeholder="optional, e.g. 12, 24"),
        TextParam("horizon", "RMST horizon", tooltip="The restricted mean is up to this time. Empty: the "
                  "longest time that every group reaches.", placeholder="optional"),
    )

    def compute(self, frame: pd.DataFrame, casting: ColumnCasting, params: Mapping[str, Any], model: str) -> Any:
        del model
        group = casting.columns("group")
        return analyse(frame, casting.columns("response")[0], casting.columns("status")[0],
                       group[0] if group else "", str(params.get("times", "")), str(params.get("horizon", "")))

    def report_body(self, result: TimeToEvent) -> str:
        blocks = [report_html.section(_("Summary (restricted mean up to {tau})").format(tau=f"{result.tau:g}"),
                                      self.report_table(result.summary, digits=4))]
        if not result.at_times.empty:
            blocks.append(report_html.section(_("Survival at the times of interest"),
                                              self.report_table(result.at_times, digits=3)))
        if not result.differences.empty:
            blocks.append(report_html.section(_("Difference of restricted means"), self.report_table(
                result.differences, p_columns=("p",), digits=4)))
            blocks.append(report_html.section(_("Log-rank test"), report_html.summary_table(
                [("p", f"{result.log_rank_p:.4g}")])))
        if not result.incidence.empty:
            blocks.append(report_html.section(_("Cumulative incidence"),
                                              self.report_table(result.incidence, digits=3)))
        return "".join(blocks)

    def apply_results(self, result: TimeToEvent) -> list[dict[str, Any]]:
        frames = {"survival": result.summary}
        for key, frame in (("at_times", result.at_times), ("incidence", result.incidence),
                           ("incidence_curve", result.curves)):
            if not frame.empty:
                frames[key] = frame
        names = self.write_result_tables(frames)
        if result.curves.empty:
            roles = {"time": result.time, "event": self.column("status")}
            if result.group:
                roles["group"] = result.group
            sql, series_roles = self.series_select(str(self.table), roles)
            panel = ("Kaplan-Meier", _("Survival"), result.time, "", [(str(self.table), sql, series_roles, {})],
                     {"at_risk": True})
        else:
            series = []
            for (level, cause), _part in result.curves.groupby(["Group", "Cause"], sort=False):
                where = f'"Group" = {self.literal(level)} AND "Cause" = {int(cause)}'
                sql, series_roles = self.series_select(names["incidence_curve"], {"x": "Time", "y": "Incidence"},
                                                       where=where)
                label = _("cause {cause}").format(cause=cause)
                series.append((label if level == ALL else f"{level}, {label}", sql, series_roles,
                               {"linestyle": "-" if cause == 1 else "--", "marker": "", "drawstyle": "steps-post"}))
            panel = ("Scatter Plot", _("Cumulative incidence"), result.time, _("Incidence"), series)
        written = [{"table": name} for name in names.values()]
        return self.draw_report(result, str(self.table), [panel], written=written)
