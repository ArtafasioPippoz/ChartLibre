"""Subgroup analysis: the treatment's effect in each subgroup, with the test of interaction.

OK writes the table and draws it as a forest plot. The arithmetic is clinical_trials.subgroups.
"""
from __future__ import annotations

from collections.abc import Mapping
from typing import Any, ClassVar

import pandas as pd

from app import SVG
from app.plugin_api.data_operations.column_roles import CONTINUOUS, NOMINAL, ORDINAL, ColumnCasting, ColumnRole
from app.plugin_api.data_operations.parameter_spec import ChoiceParam, TextParam
from app.plugin_api.data_operations.roles_base import RolesOperationDialogBase
from app.utils import report_html
from app.utils.i18n import _
from clinical_trials import subgroups as sg

MEASURES = (("Hazard ratio (time to event)", sg.HAZARD_RATIO), ("Odds ratio (yes or no)", sg.ODDS_RATIO),
            ("Difference of means", sg.MEAN_DIFFERENCE))
_SHORT = {sg.HAZARD_RATIO: "Hazard ratio", sg.ODDS_RATIO: "Odds ratio", sg.MEAN_DIFFERENCE: "Difference of means"}


class SubgroupDialog(RolesOperationDialogBase):
    Name = "Subgroup analysis"
    Description = ("The treatment's effect in each subgroup - hazard ratio, odds ratio or difference of means - "
                   "with the test of interaction, drawn as a forest plot.")
    Category = "Clinical trials"
    Order = 84
    Icon = SVG.STATISTICS
    Keywords: str = ("subgroup sottogruppi interaction interazione forest plot hazard ratio odds ratio "
                     "heterogeneity eterogeneità clinical trial studio clinico")
    Goals: ClassVar[list[str]] = ["compare"]

    ROLES = (
        ColumnRole("arm", "Arm", "Two arms.", kinds=(NOMINAL, ORDINAL), minimum=1, maximum=1),
        ColumnRole("response", "Outcome", "The time to the event, the yes-or-no outcome or the measure.",
                   kinds=(CONTINUOUS, NOMINAL, ORDINAL), minimum=1, maximum=1),
        ColumnRole("status", "Status", "For a hazard ratio: 1 the event, anything else censored.",
                   kinds=(CONTINUOUS, NOMINAL, ORDINAL), maximum=1),
        ColumnRole("subgroups", "Subgroups", "Categories to look within: sex, stage, centre.",
                   kinds=(NOMINAL, ORDINAL), minimum=1),
    )
    DISTINCT_ROLES = tuple((role, other, "Each role takes columns of its own.")
                           for role, other in (("arm", "response"), ("arm", "subgroups"), ("response", "status"),
                                               ("response", "subgroups")))
    SUBTITLE_ROLES: ClassVar[tuple[str, ...]] = ("response",)
    PARAMS = (
        ChoiceParam("measure", "Effect", tooltip="The measure of the treatment against the control.",
                    choices=MEASURES, default_value=sg.HAZARD_RATIO),
        TextParam("control", "Control arm", tooltip="Empty: the first arm in alphabetical order.",
                  placeholder="optional"),
        TextParam("event", "Outcome counted", tooltip="The value the odds are of. Empty: the higher one.",
                  placeholder="optional", visible_for={"measure": (sg.ODDS_RATIO,)}),
    )

    def compute(self, frame: pd.DataFrame, casting: ColumnCasting, params: Mapping[str, Any], model: str) -> Any:
        del model
        status = casting.columns("status")
        return sg.subgroup_analysis(frame, casting.columns("arm")[0], casting.columns("response")[0],
                                    casting.columns("subgroups"), str(params["measure"]),
                                    status=status[0] if status else "", control=str(params.get("control", "")),
                                    event=str(params.get("event", "")))

    def _comparison(self, result: sg.Subgroups) -> str:
        return _("{measure}, {treatment} against {control}").format(
            measure=_(_SHORT[result.measure]), treatment=result.treatment, control=result.control)

    def report_body(self, result: sg.Subgroups) -> str:
        shown = result.table.drop(columns=["weight", "summary"])
        shown = shown.rename(columns={"label": "Subgroup", "estimate": "Estimate", "lower": "Low", "upper": "High",
                                      "events": "Events", "p_interaction": "p interaction"})
        return report_html.section(self._comparison(result), self.report_table(shown, p_columns=("p interaction",),
                                                                               digits=3))

    def how_to_read(self, result: sg.Subgroups) -> list[str]:
        del result
        return [_("Read the interaction's p-value, not each subgroup's interval: one interval that crosses the "
                  "line of no effect and one that does not is no evidence that the effect differs."),
                _("Subgroups are exploratory unless planned: with many of them, some differ by chance.")]

    def apply_results(self, result: sg.Subgroups) -> list[dict[str, Any]]:
        name = self.write_result_tables({"subgroups": result.table})["subgroups"]
        roles = {role: role for role in ("label", "estimate", "lower", "upper", "weight", "summary")}
        sql, series_roles = self.series_select(name, roles)
        ratio = result.measure != sg.MEAN_DIFFERENCE
        panel = ("Forest Plot", "", self._comparison(result), "", [(_("Effect"), sql, series_roles, {})],
                 {"null_value": 1.0 if ratio else 0.0, "log_scale": ratio})
        return self.draw_report(result, self._comparison(result), [panel], written=[{"table": name}])
