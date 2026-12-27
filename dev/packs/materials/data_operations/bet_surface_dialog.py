"""BET surface area from a gas adsorption isotherm (materials.thermal)."""
from __future__ import annotations

from collections.abc import Mapping
from typing import Any, ClassVar

import pandas as pd
from materials import thermal

from app import SVG
from app.plugin_api.data_operations.column_roles import CONTINUOUS, ORDINAL, ColumnCasting, ColumnRole
from app.plugin_api.data_operations.parameter_spec import FloatParam
from app.plugin_api.data_operations.roles_base import RolesOperationDialogBase
from app.utils import report_html
from app.utils.i18n import _


class BetSurfaceDialog(RolesOperationDialogBase):
    Name = "BET Surface Area"
    Description = "The specific surface area, monolayer capacity and C constant of an adsorption isotherm."
    Category = "Materials science"
    Order = 77
    Icon = SVG.FIT
    Keywords: str = "bet surface area superficie specifica adsorption adsorbimento isotherm isoterma porosity"
    Goals: ClassVar[list[str]] = []

    ROLES = (
        ColumnRole("pressure", "Relative pressure", "p/p0 of the adsorption branch.",
                   kinds=(CONTINUOUS, ORDINAL), minimum=1, maximum=1),
        ColumnRole("volume", "Adsorbed volume", "In cm³/g at STP.", kinds=(CONTINUOUS, ORDINAL),
                   minimum=1, maximum=1),
    )
    PARAMETERS_TAB = "BET Surface Area"
    PARAMS = (
        FloatParam("low", "From p/p0", default_value=0.05, minimum=0.0, maximum=0.9, decimals=3, step=0.01),
        FloatParam("high", "To p/p0", default_value=0.30, minimum=0.01, maximum=0.99, decimals=3, step=0.01),
        FloatParam("section", "Molecular cross section", default_value=0.162, minimum=0.01, maximum=1.0,
                   decimals=3, step=0.001, suffix=" nm²", tooltip="0.162 for nitrogen at 77 K."),
    )

    def compute(self, frame: pd.DataFrame, casting: ColumnCasting, params: Mapping[str, Any], model: str) -> Any:
        del model
        data = pd.DataFrame({role: pd.to_numeric(frame[casting.columns(role)[0]], errors="coerce")
                             for role in ("pressure", "volume")}).dropna()
        return thermal.bet(data["pressure"].to_numpy(float), data["volume"].to_numpy(float),
                           low=float(params["low"]), high=float(params["high"]),
                           cross_section=float(params["section"]))

    def report_body(self, result: thermal.Bet) -> str:
        number = report_html.format_number
        html = report_html.section(_("Results"), report_html.summary_table((
            (_("Surface area"), f"{number(result.area)} m²/g"),
            (_("Monolayer capacity"), f"{number(result.monolayer)} cm³/g"), ("C", number(result.c)),
            ("R²", number(result.r_squared)), (_("v (1 - p/p0) rises up to"), number(result.rising_to)))))
        if result.pressure.max() > result.rising_to:
            html += "<p>" + _("The range goes past where v (1 - p/p0) stops rising: the BET model does not hold "
                              "there (Rouquerol). Lower its upper end.") + "</p>"
        return html

    def apply_results(self, result: thermal.Bet) -> list[dict[str, Any]]:
        name = self.write_result_tables({"bet": pd.DataFrame(
            {"pressure": result.pressure, "transform": result.transform, "line": result.line})})["bet"]
        series = []
        for column, label, style in (("transform", _("Measured"), {"linestyle": "none", "marker": "o", "markersize": 6}),
                                     ("line", _("Fit"), {"linestyle": "-", "marker": ""})):
            sql, roles = self.series_select(name, {"x": "pressure", "y": column})
            series.append((label, sql, roles, style))
        panel = ("Scatter Plot", "BET", "p/p0", "p / (v (p0 - p))", series)
        return self.draw_report(result, self.table or "BET", [panel], written=[{"table": name}])
