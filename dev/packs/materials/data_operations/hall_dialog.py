"""Van der Pauw and Hall: sheet resistance, carrier density and mobility (materials.transport)."""
from __future__ import annotations

from collections.abc import Mapping
from typing import Any, ClassVar

import numpy as np
import pandas as pd
from materials import transport

from app import SVG
from app.plugin_api.data_operations.column_roles import CONTINUOUS, ORDINAL, ColumnCasting, ColumnRole
from app.plugin_api.data_operations.parameter_spec import FloatParam
from app.plugin_api.data_operations.roles_base import RolesOperationDialogBase
from app.utils import report_html
from app.utils.i18n import _


class HallDialog(RolesOperationDialogBase):
    Name = "Van der Pauw and Hall"
    Description = "Carrier type, density, mobility and resistivity from Hall voltages against the magnetic field."
    Category = "Materials science"
    Order = 75
    Icon = SVG.FIT
    Keywords: str = "hall van der pauw mobility mobilità carrier portatori resistivity resistività"
    Goals: ClassVar[list[str]] = []

    ROLES = (
        ColumnRole("field", "Magnetic field", "In tesla.", kinds=(CONTINUOUS, ORDINAL), minimum=1, maximum=1),
        ColumnRole("voltage", "Hall voltage", "In volt.", kinds=(CONTINUOUS, ORDINAL), minimum=1, maximum=1),
    )
    PARAMETERS_TAB = "Van der Pauw and Hall"
    PARAMS = (
        FloatParam("current", "Current", default_value=1.0, minimum=-1e6, maximum=1e6, decimals=6, suffix=" mA"),
        FloatParam("thickness", "Thickness", default_value=100.0, minimum=0.0, maximum=1e9, decimals=3,
                   suffix=" nm", tooltip="0 when it is not known: the sheet density alone."),
        FloatParam("r_a", "Resistance A", default_value=0.0, minimum=0.0, maximum=1e12, decimals=6, suffix=" Ω",
                   tooltip="Van der Pauw's two resistances; 0 to leave resistivity and mobility out."),
        FloatParam("r_b", "Resistance B", default_value=0.0, minimum=0.0, maximum=1e12, decimals=6, suffix=" Ω"),
    )

    def compute(self, frame: pd.DataFrame, casting: ColumnCasting, params: Mapping[str, Any], model: str) -> Any:
        del model
        data = pd.DataFrame({role: pd.to_numeric(frame[casting.columns(role)[0]], errors="coerce")
                             for role in ("field", "voltage")}).dropna()
        r_a, r_b = float(params["r_a"]), float(params["r_b"])
        sheet = transport.sheet_resistance(r_a, r_b) if r_a or r_b else float("nan")
        found = transport.hall(data["field"].to_numpy(float), data["voltage"].to_numpy(float),
                               float(params["current"]) / 1000, float(params["thickness"]) * 1e-9, sheet)
        return found, sheet, data

    @staticmethod
    def _rows(found: transport.Hall, sheet: float) -> list[tuple[str, float, str]]:
        rows = [(_("Sheet carrier density"), found.sheet_density, "1/cm²")]
        if np.isfinite(found.coefficient):
            rows += [(_("Hall coefficient"), found.coefficient, "m³/C"),
                     (_("Carrier density"), found.carrier_density, "1/cm³")]
        if np.isfinite(sheet):
            rows.append((_("Sheet resistance"), sheet, "Ω/sq"))
            if np.isfinite(found.resistivity):
                rows.append((_("Resistivity"), found.resistivity, "Ω cm"))
            rows.append((_("Mobility"), found.mobility, "cm²/(V s)"))
        return rows

    def report_body(self, result: Any) -> str:
        found, sheet, _data = result
        rows = [(name, f"{value:.5g} {unit}") for name, value, unit in self._rows(found, sheet)]
        rows.insert(0, (_("Carriers"), _(found.carrier)))
        return report_html.section(_("Results"), report_html.summary_table(rows))

    def apply_results(self, result: Any) -> list[dict[str, Any]]:
        found, sheet, data = result
        names = self.write_result_tables({
            "hall": data, "values": pd.DataFrame(self._rows(found, sheet), columns=["quantity", "value", "unit"])})
        sql, roles = self.series_select(names["hall"], {"x": "field", "y": "voltage"})
        panel = ("Scatter Plot", _("Hall voltage"), "B (T)", "V (V)",
                 [(_("Measured"), sql, roles, {"linestyle": "-", "marker": "o", "markersize": 6})])
        return self.draw_report(result, self.table or "Hall", [panel],
                                written=[{"table": name} for name in names.values()])
