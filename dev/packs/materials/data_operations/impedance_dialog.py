"""Impedance spectroscopy: fit an equivalent circuit and draw the Nyquist plot (materials.impedance)."""
from __future__ import annotations

from collections.abc import Mapping
from typing import Any, ClassVar

import numpy as np
import pandas as pd
from materials import impedance

from app import SVG
from app.plugin_api.data_operations.column_roles import CONTINUOUS, ORDINAL, ColumnCasting, ColumnRole
from app.plugin_api.data_operations.parameter_spec import BoolParam, ChoiceParam
from app.plugin_api.data_operations.roles_base import RolesOperationDialogBase
from app.utils import report_html
from app.utils.i18n import _


class ImpedanceDialog(RolesOperationDialogBase):
    Name = "Impedance Fit"
    Description = "Fit an equivalent circuit to an impedance spectrum and draw its Nyquist plot."
    Category = "Materials science"
    Order = 73
    Icon = SVG.FIT
    Keywords: str = "impedance impedenza eis nyquist randles cpe warburg circuit circuito"
    Goals: ClassVar[list[str]] = []

    ROLES = (
        ColumnRole("frequency", "Frequency", "In Hz.", kinds=(CONTINUOUS, ORDINAL), minimum=1, maximum=1),
        ColumnRole("real", "Z'", "The real part, in ohm.", kinds=(CONTINUOUS, ORDINAL), minimum=1, maximum=1),
        ColumnRole("imaginary", "Z''", "The imaginary part, in ohm.", kinds=(CONTINUOUS, ORDINAL),
                   minimum=1, maximum=1),
    )
    PARAMETERS_TAB = "Impedance Fit"
    PARAMS = (
        ChoiceParam("circuit", "Circuit", choices=tuple(impedance.CIRCUITS), default_value="R-(R||CPE)"),
        ChoiceParam("sign", "Z'' column holds", choices=(("Z'' (negative on the arc)", "z"),
                                                        ("-Z'' (positive on the arc)", "minus"))),
        BoolParam("inductive", "Leave out inductive points", default_value=True,
                  tooltip="The points with Z'' above zero, at high frequency: the cables' inductance, "
                          "which no circuit here has."),
    )

    def compute(self, frame: pd.DataFrame, casting: ColumnCasting, params: Mapping[str, Any], model: str) -> Any:
        del model
        data = pd.DataFrame({role: pd.to_numeric(frame[casting.columns(role)[0]], errors="coerce")
                             for role in ("frequency", "real", "imaginary")}).dropna().sort_values("frequency")
        imaginary = data["imaginary"].to_numpy(float) * (-1 if params["sign"] == "minus" else 1)
        z = data["real"].to_numpy(float) + 1j * imaginary
        frequency = data["frequency"].to_numpy(float)
        kept = z.imag <= 0 if params["inductive"] else np.ones(z.size, dtype=bool)
        found = impedance.fit(params["circuit"], frequency[kept], z[kept])
        z, frequency = z[kept], frequency[kept]
        table = pd.DataFrame({"frequency": frequency, "z_real": z.real,
                              "minus_z_imag": -z.imag, "fit_real": found.fitted.real,
                              "fit_minus_imag": -found.fitted.imag})
        return found, table, int(np.count_nonzero(~kept))

    def report_body(self, result: Any) -> str:
        found, _table, left_out = result
        number = report_html.format_number
        rows = [(name, f"{number(value)} ± {number(error)}")
                for name, value, error in zip(impedance.CIRCUITS[found.circuit], found.values, found.errors)]
        rows.append((_("Relative deviation"), f"{number(100 * found.deviation)} %"))
        if left_out:
            rows.append((_("Inductive points left out"), str(left_out)))
        blocks = [report_html.summary_table(rows)]
        if found.at_limit:
            blocks.append("<p>" + _("Not determined by these data (at the edge of the allowed values): {names}. "
                                    "Try another circuit.").format(names=", ".join(found.at_limit)) + "</p>")
        return report_html.section(found.circuit, *blocks)

    def apply_results(self, result: Any) -> list[dict[str, Any]]:
        found, table, _left_out = result
        values = pd.DataFrame({"parameter": impedance.CIRCUITS[found.circuit], "value": found.values,
                               "error": found.errors})
        names = self.write_result_tables({"impedance": table, "circuit": values})
        series = []
        for label, x, y, style in ((_("Measured"), "z_real", "minus_z_imag", {"linestyle": "none", "marker": "o", "markersize": 6}),
                                   (_("Fit"), "fit_real", "fit_minus_imag", {"linestyle": "-", "marker": ""})):
            sql, roles = self.series_select(names["impedance"], {"x": x, "y": y})
            series.append((label, sql, roles, style))
        panel = ("Scatter Plot", "Nyquist", "Z' (Ω)", "-Z'' (Ω)", series)
        return self.draw_report(result, self.table or "Nyquist", [panel],
                                written=[{"table": name} for name in names.values()])
