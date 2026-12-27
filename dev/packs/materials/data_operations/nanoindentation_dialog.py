"""Nanoindentation: hardness and modulus by Oliver and Pharr (materials.indentation)."""
from __future__ import annotations

from collections.abc import Mapping
from typing import Any, ClassVar

import pandas as pd
from materials import indentation

from app import SVG
from app.plugin_api.data_operations.column_roles import CONTINUOUS, ORDINAL, ColumnCasting, ColumnRole
from app.plugin_api.data_operations.parameter_spec import FloatParam
from app.plugin_api.data_operations.roles_base import RolesOperationDialogBase
from app.utils import report_html
from app.utils.i18n import _


class NanoindentationDialog(RolesOperationDialogBase):
    Name = "Nanoindentation"
    Description = "Hardness and elastic modulus from a load-depth curve, by the Oliver-Pharr method."
    Category = "Materials science"
    Order = 74
    Icon = SVG.FIT
    Keywords: str = "nanoindentation nanoindentazione oliver pharr hardness durezza indentation berkovich"
    Goals: ClassVar[list[str]] = []

    ROLES = (
        ColumnRole("depth", "Depth", "In nm, in the order recorded.", kinds=(CONTINUOUS, ORDINAL),
                   minimum=1, maximum=1),
        ColumnRole("load", "Load", "In mN.", kinds=(CONTINUOUS, ORDINAL), minimum=1, maximum=1),
    )
    PARAMETERS_TAB = "Nanoindentation"
    PARAMS = (
        FloatParam("poisson", "Poisson's ratio", default_value=0.3, minimum=0.0, maximum=0.5, decimals=3,
                   step=0.01),
        FloatParam("area", "Area coefficient", default_value=24.5, minimum=0.1, maximum=200.0, decimals=3,
                   tooltip="A = C hc²; 24.5 for a perfect Berkovich tip."),
        FloatParam("epsilon", "Epsilon", default_value=0.75, minimum=0.5, maximum=1.0, decimals=3, advanced=True),
        FloatParam("beta", "Beta", default_value=1.034, minimum=1.0, maximum=1.2, decimals=3, advanced=True),
    )

    def compute(self, frame: pd.DataFrame, casting: ColumnCasting, params: Mapping[str, Any], model: str) -> Any:
        del model
        data = pd.DataFrame({role: pd.to_numeric(frame[casting.columns(role)[0]], errors="coerce")
                             for role in ("depth", "load")}).dropna()
        found = indentation.analyse(data["depth"].to_numpy(float), data["load"].to_numpy(float),
                                    poisson=float(params["poisson"]), area_coefficient=float(params["area"]),
                                    epsilon=float(params["epsilon"]), beta=float(params["beta"]))
        return found, data

    @staticmethod
    def _rows(found: indentation.Indentation) -> list[tuple[str, float, str]]:
        return [(_("Hardness"), found.hardness, "GPa"), (_("Elastic modulus"), found.modulus, "GPa"),
                (_("Reduced modulus"), found.reduced_modulus, "GPa"),
                (_("Stiffness"), found.stiffness, "mN/nm"), (_("Maximum load"), found.max_load, "mN"),
                (_("Maximum depth"), found.max_depth, "nm"), (_("Contact depth"), found.contact_depth, "nm")]

    def report_body(self, result: Any) -> str:
        rows = [(name, f"{report_html.format_number(value)} {unit}") for name, value, unit in self._rows(result[0])]
        return report_html.section(_("Results"), report_html.summary_table(rows))

    def apply_results(self, result: Any) -> list[dict[str, Any]]:
        found, data = result
        names = self.write_result_tables({
            "indentation": data,
            "unloading": pd.DataFrame({"depth": found.unload_depth, "load": found.unload_fit}),
            "values": pd.DataFrame(self._rows(found), columns=["quantity", "value", "unit"])})
        series = []
        for key, label, style in (("indentation", _("Measured"), {"linestyle": "-", "marker": ""}),
                                  ("unloading", _("Unloading fit"), {"linestyle": "--", "marker": ""})):
            sql, roles = self.series_select(names[key], {"x": "depth", "y": "load"})
            series.append((label, sql, roles, style))
        panel = ("Scatter Plot", _("Load-depth"), _("Depth (nm)"), _("Load (mN)"), series)
        return self.draw_report(result, self.table or "Indentation", [panel],
                                written=[{"table": name} for name in names.values()])
