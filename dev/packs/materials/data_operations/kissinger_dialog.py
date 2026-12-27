"""Kissinger: the activation energy from DSC or DTA peaks at several heating rates (materials.thermal)."""
from __future__ import annotations

from collections.abc import Mapping
from typing import Any, ClassVar

import pandas as pd
from materials import thermal

from app import SVG
from app.plugin_api.data_operations.column_roles import CONTINUOUS, ORDINAL, ColumnCasting, ColumnRole
from app.plugin_api.data_operations.parameter_spec import ChoiceParam
from app.plugin_api.data_operations.roles_base import RolesOperationDialogBase
from app.utils import report_html
from app.utils.i18n import _


class KissingerDialog(RolesOperationDialogBase):
    Name = "Kissinger Analysis"
    Description = "The activation energy from the peak temperatures of DSC or DTA scans at several heating rates."
    Category = "Materials science"
    Order = 76
    Icon = SVG.FIT
    Keywords: str = "kissinger dsc dta activation energy energia di attivazione heating rate"
    Goals: ClassVar[list[str]] = []

    ROLES = (
        ColumnRole("rate", "Heating rate", "In K/min.", kinds=(CONTINUOUS, ORDINAL), minimum=1, maximum=1),
        ColumnRole("peak", "Peak temperature", "One for each rate.", kinds=(CONTINUOUS, ORDINAL),
                   minimum=1, maximum=1),
    )
    PARAMETERS_TAB = "Kissinger Analysis"
    PARAMS = (ChoiceParam("unit", "Temperatures are in", choices=(("°C", "C"), ("K", "K"))),)

    def compute(self, frame: pd.DataFrame, casting: ColumnCasting, params: Mapping[str, Any], model: str) -> Any:
        del model
        data = pd.DataFrame({role: pd.to_numeric(frame[casting.columns(role)[0]], errors="coerce")
                             for role in ("rate", "peak")}).dropna()
        offset = 273.15 if params["unit"] == "C" else 0.0
        return thermal.kissinger(data["rate"].to_numpy(float), data["peak"].to_numpy(float) + offset)

    def report_body(self, result: thermal.Kissinger) -> str:
        number = report_html.format_number
        return report_html.section(_("Results"), report_html.summary_table((
            (_("Activation energy"), f"{number(result.energy)} ± {number(result.energy_error)} kJ/mol"),
            (_("Pre-exponential factor"), f"{result.prefactor:.3g} 1/s"), ("R²", number(result.r_squared)))))

    def apply_results(self, result: thermal.Kissinger) -> list[dict[str, Any]]:
        name = self.write_result_tables({"kissinger": pd.DataFrame(
            {"x": result.x, "y": result.y, "line": result.line})})["kissinger"]
        series = []
        for column, label, style in (("y", _("Peaks"), {"linestyle": "none", "marker": "o", "markersize": 6}),
                                     ("line", _("Fit"), {"linestyle": "-", "marker": ""})):
            sql, roles = self.series_select(name, {"x": "x", "y": column})
            series.append((label, sql, roles, style))
        panel = ("Scatter Plot", "Kissinger", "1000 / Tp (1/K)", "ln(β / Tp²)", series)
        return self.draw_report(result, self.table or "Kissinger", [panel], written=[{"table": name}])
