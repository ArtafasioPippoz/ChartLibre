"""Baseline characteristics: the first table of a trial's report, each variable summarised by arm.

The arithmetic is clinical_trials.baseline; OK writes the table and draws it.
"""
from __future__ import annotations

from collections.abc import Mapping
from typing import Any, ClassVar

import pandas as pd

from app import SVG
from app.plugin_api.data_operations.column_roles import CONTINUOUS, NOMINAL, ORDINAL, ColumnCasting, ColumnRole
from app.plugin_api.data_operations.parameter_spec import ChoiceParam
from app.plugin_api.data_operations.roles_base import RolesOperationDialogBase
from app.utils import report_html
from app.utils.i18n import _
from clinical_trials import baseline


class BaselineDialog(RolesOperationDialogBase):
    Name = "Baseline characteristics"
    Description = ("The subjects of each arm before treatment: means or medians, counts and percentages, "
                   "missing values and standardised differences.")
    Category = "Clinical trials"
    Order = 80
    Icon = SVG.STATISTICS
    Keywords: str = ("baseline table one caratteristiche basali demografia clinical trial studio clinico arm "
                     "braccio standardised difference")
    Goals: ClassVar[list[str]] = ["compare"]

    ROLES = (
        ColumnRole("arm", "Arm", "The treatment each subject was assigned to.", kinds=(NOMINAL, ORDINAL),
                   minimum=1, maximum=1),
        ColumnRole("variables", "Characteristics", "What to summarise: numbers and categories.",
                   kinds=(CONTINUOUS, NOMINAL, ORDINAL), minimum=1),
    )
    DISTINCT_ROLES = (("arm", "variables", "The arm cannot also be a characteristic."),)
    SUBTITLE_ROLES: ClassVar[tuple[str, ...]] = ("arm",)
    PARAMS = (
        ChoiceParam("summary", "Numbers as", tooltip="Median and quartiles for skewed measures.",
                    choices=(("Mean (SD)", baseline.MEAN), ("Median [Q1, Q3]", baseline.MEDIAN)),
                    default_value=baseline.MEAN),
    )

    def compute(self, frame: pd.DataFrame, casting: ColumnCasting, params: Mapping[str, Any], model: str) -> Any:
        del model
        variables = casting.columns("variables")
        continuous = [name for name in variables if casting.kinds.get(name) == CONTINUOUS]
        return baseline.baseline_table(frame, casting.columns("arm")[0], variables, continuous,
                                       str(params.get("summary", baseline.MEAN)))

    def report_body(self, result: pd.DataFrame) -> str:
        return report_html.section(_("Baseline characteristics"), self.report_table(result, digits=3))

    def how_to_read(self, result: pd.DataFrame) -> list[str]:
        del result
        return [_("A standardised difference above 0.1 is often read as an imbalance between the arms. In a "
                  "randomised trial it happens by chance, and no p-value is asked of the baseline.")]

    def apply_results(self, result: pd.DataFrame) -> list[dict[str, Any]]:
        shown = result.copy()
        shown["Std. difference"] = [f"{value:.3f}" if pd.notna(value) else "" for value in shown["Std. difference"]]
        name = self.write_result_tables({"baseline": shown})["baseline"]
        sql = f"SELECT {', '.join(self.quoted(column) for column in shown.columns)} FROM {self.quoted(name)}"
        panel = ("Table", "", "", "", [("Baseline", sql, {}, {})])
        return self.draw_report(result, str(self.table), [panel], written=[{"table": name}])
