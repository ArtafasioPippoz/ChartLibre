"""Fill missing values: the chosen columns' gaps filled, in a new table that marks what was filled."""
from __future__ import annotations

from collections.abc import Mapping
from typing import Any, ClassVar

import pandas as pd

from app import SVG
from app.analysis import impute as im
from app.plugin_api.data_operations.column_roles import CONTINUOUS, ColumnCasting, ColumnRole
from app.plugin_api.data_operations.parameter_spec import ChoiceParam, IntParam
from app.plugin_api.data_operations.roles_base import RolesOperationDialogBase
from app.utils import report_html
from app.utils.i18n import _


class ImputeDialog(RolesOperationDialogBase):
    """Fill missing values by the mean, the median, the nearest rows or chained equations."""

    Name = "Fill missing values"
    Description = (
        "Fill the gaps of numeric columns by the mean, the median, the nearest rows or chained equations (MICE), "
        "into a new table that marks each filled value."
    )
    Category = "Basic Analysis"
    Order = 16
    Icon = SVG.TRANSFORM
    Keywords: str = (
        "missing values valori mancanti imputation imputazione fill gaps lacune knn mice chained equations nan"
    )
    Goals: ClassVar[list[str]] = ["describe"]

    ROLES = (ColumnRole("columns", "Columns", "The numeric columns to fill, and to fill from.",
                        kinds=(CONTINUOUS,), minimum=1),)
    PARAMETERS_TAB = "Method"
    PARAMS = (
        ChoiceParam("method", "Method", choices=tuple((label, key) for key, label in im.METHODS),
                    default_value=im.MEDIAN,
                    tooltip="Mean and median put one number in every gap. Nearest rows and chained equations use "
                            "what the other columns of the row say."),
        IntParam("neighbors", "Neighbours", default_value=5, minimum=1, maximum=500,
                 tooltip="How many of the most similar rows are averaged.", visible_for={"method": (im.KNN,)}),
    )

    def compute(self, frame: pd.DataFrame, casting: ColumnCasting, params: Mapping[str, Any], model: str) -> Any:
        del model
        return im.impute(frame, casting.columns("columns"), str(params.get("method") or im.MEDIAN),
                         neighbors=int(params.get("neighbors") or 5))

    def report_body(self, result: im.ImputeResult) -> str:
        blocks = [report_html.note(_(note)) for note in result.notes]
        blocks.append(report_html.section(_("Filled values"), self.report_table(result.summary)))
        return report_html.section(_("Missing values"), *blocks)

    def how_to_read(self, result: im.ImputeResult) -> list[str]:
        del result
        return [_("The new table holds each column filled beside a mark, 1 where the value was missing: colour or "
                  "filter by it to see how much of a picture rests on guesses.")]

    def apply_results(self, result: im.ImputeResult) -> list[dict[str, Any]]:
        source = self._frame.drop(columns=[c for c in ("Hide", "Selected", "_id") if c in self._frame.columns])
        table = self._repo.free_table_name(f"{self.table}_filled")
        self.snapshot_for_undo([table])
        # A table filled once already holds these names; SQLite's are the same in either case.
        taken = {str(name).casefold() for name in source.columns}
        names: dict[str, str] = {}
        for name in result.values.columns:
            free, number = name, 2
            while free.casefold() in taken:
                free, number = f"{name} {number}", number + 1
            taken.add(free.casefold())
            names[name] = free
        self._repo.import_dataframe(pd.concat([source, result.values.rename(columns=names)], axis=1), table_name=table,
                                    normalize_columns=False)
        return [{"table": table}]
