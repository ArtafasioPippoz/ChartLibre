"""Adverse events: subjects and percentages by arm, risk differences, a dot plot and a forest plot.

The arithmetic is clinical_trials.safety.
"""
from __future__ import annotations

from collections.abc import Mapping
from typing import Any, ClassVar

import pandas as pd

from app import SVG
from app.plugin_api.data_operations.column_roles import CONTINUOUS, NOMINAL, ORDINAL, ColumnCasting, ColumnRole
from app.plugin_api.data_operations.parameter_spec import ChoiceParam, FloatParam, TextParam
from app.plugin_api.data_operations.roles_base import RolesOperationDialogBase
from app.utils import report_html
from app.utils.i18n import _
from clinical_trials import safety

INTERVALS = (("Newcombe", safety.NEWCOMBE), ("Agresti-Caffo (JMP's)", safety.AGRESTI_CAFFO))
ADJUSTMENTS = (("Holm", safety.HOLM), ("Benjamini-Hochberg", safety.BENJAMINI_HOCHBERG), ("None", safety.NONE))
_ANY_KIND = (NOMINAL, ORDINAL, CONTINUOUS)


class AdverseEventsDialog(RolesOperationDialogBase):
    Name = "Adverse events"
    Description = ("Subjects with each adverse event by arm, by system organ class and preferred term, with risk "
                   "differences, drawn as a dot plot and a forest plot.")
    Category = "Clinical trials"
    Order = 85
    Icon = SVG.STATISTICS
    Keywords: str = ("adverse events eventi avversi safety sicurezza system organ class preferred term risk "
                     "difference differenza di rischio Holm Benjamini-Hochberg clinical trial studio clinico")
    Goals: ClassVar[list[str]] = ["compare"]

    ROLES = (
        ColumnRole("arm", "Arm", "Two arms.", kinds=(NOMINAL, ORDINAL), minimum=1, maximum=1),
        ColumnRole("subject", "Subject", "Who had the event.", kinds=_ANY_KIND, minimum=1, maximum=1),
        ColumnRole("term", "Preferred term", "Empty for a subject without events.", kinds=(NOMINAL, ORDINAL),
                   minimum=1, maximum=1),
        ColumnRole("soc", "System organ class", "Optional: the terms are grouped by it.", kinds=(NOMINAL, ORDINAL),
                   maximum=1),
    )
    DISTINCT_ROLES = tuple((role, other, "Each role takes columns of its own.")
                           for role, other in (("arm", "subject"), ("arm", "term"), ("subject", "term"),
                                               ("term", "soc")))
    SUBTITLE_ROLES: ClassVar[tuple[str, ...]] = ("term",)
    PARAMS = (
        TextParam("control", "Control arm", tooltip="Empty: the first arm in alphabetical order.",
                  placeholder="optional"),
        TextParam("per_arm", "Subjects per arm", tooltip="Needed when the table lists only subjects with events, "
                  "e.g. Control: 150, Treatment: 148.", placeholder="optional"),
        ChoiceParam("interval", "Interval", tooltip="Of the risk difference.", choices=INTERVALS,
                    default_value=safety.NEWCOMBE),
        ChoiceParam("adjust", "p-values adjusted", tooltip="For the number of terms compared.",
                    choices=ADJUSTMENTS, default_value=safety.HOLM),
        FloatParam("at_least", "Draw terms with at least (%)", tooltip="In one arm or the other. The table has "
                   "them all.", default_value=0.0, minimum=0.0, maximum=100.0, decimals=1, step=1.0),
    )

    def compute(self, frame: pd.DataFrame, casting: ColumnCasting, params: Mapping[str, Any], model: str) -> Any:
        del model
        soc = casting.columns("soc")
        self._at_least = float(params.get("at_least", 0.0) or 0.0)
        return safety.adverse_events(
            frame, casting.columns("arm")[0], casting.columns("subject")[0], casting.columns("term")[0],
            soc[0] if soc else "", control=str(params.get("control", "")), per_arm=str(params.get("per_arm", "")),
            interval=str(params.get("interval", safety.NEWCOMBE)), adjust=str(params.get("adjust", safety.HOLM)))

    def _subtitle(self, result: safety.Safety) -> str:
        return _("{treatment} (n = {n_treatment}) against {control} (n = {n_control})").format(
            treatment=result.treatment, control=result.control, n_control=result.subjects[0],
            n_treatment=result.subjects[1])

    def report_body(self, result: safety.Safety) -> str:
        shown = result.table.drop(columns=["Level", "Term"])
        return report_html.section(self._subtitle(result), self.report_table(shown, p_columns=("p", "p adjusted"),
                                                                             digits=3))

    def how_to_read(self, result: safety.Safety) -> list[str]:
        del result
        return [_("The risk difference is treatment minus control, in percentage points. Check the numbers of "
                  "subjects of each arm: they are the denominators of every percentage."),
                _("With many terms some differ by chance, and a trial sized for efficacy misses rare harms: no "
                  "difference found is not safety shown.")]

    def apply_results(self, result: safety.Safety) -> list[dict[str, Any]]:
        names = self.write_result_tables({"adverse_events": result.table, "adverse_event_incidence": result.incidence})
        where = f'"Level" = {self.literal(safety.PT)} AND {{column}} >= {float(self._at_least)}'
        dots, dot_roles = self.series_select(names["adverse_event_incidence"],
                                             {"label": "Term", "value": "Percent", "group": "Arm"},
                                             where=where.format(column='"Highest"'))
        highest = f'max({self.quoted(result.control + " %")}, {self.quoted(result.treatment + " %")})'
        rows, row_roles = self.series_select(
            names["adverse_events"],
            {"label": "Term", "estimate": "Risk difference", "lower": "Low", "upper": "High"},
            where=where.format(column=highest))
        panels = [("Adverse Event Dot Plot", _("Subjects with the event"), _("Subjects (%)"), "",
                   [(_("Incidence"), dots, dot_roles, {})]),
                  ("Forest Plot", _("Risk difference"), _("Percentage points, treatment minus control"), "",
                   [(_("Risk difference"), rows, row_roles, {})], {"null_value": 0.0, "value_format": ".1f"})]
        written = [{"table": name} for name in names.values()]
        return self.draw_report(result, self._subtitle(result), panels, written=written)
