"""Tensile test: the values of a stress-strain or force-displacement record (materials.tensile)."""
from __future__ import annotations

from collections.abc import Mapping
from typing import Any, ClassVar

import numpy as np
import pandas as pd
from materials import tensile

from app import SVG
from app.plugin_api.data_operations.column_roles import CONTINUOUS, ORDINAL, ColumnCasting, ColumnRole
from app.plugin_api.data_operations.parameter_spec import ChoiceParam, FloatParam, TextParam
from app.plugin_api.data_operations.roles_base import RolesOperationDialogBase
from app.utils import report_html
from app.utils.i18n import _

STRESS, FORCE = "stress", "force"


class TensileTestDialog(RolesOperationDialogBase):
    Name = "Tensile Test"
    Description = ("Young's modulus, proof stress, tensile strength, elongation, toughness and the true "
                   "stress-strain curve from a tensile record.")
    Category = "Materials science"
    Order = 71
    Icon = SVG.FIT
    Keywords: str = ("tensile test prova di trazione young modulus yield snervamento uts stress strain sforzo "
                     "deformazione toughness tenacità")
    Goals: ClassVar[list[str]] = []

    ROLES = (
        ColumnRole("x", "Strain or displacement", "Strain, or the crosshead's displacement in mm.",
                   kinds=(CONTINUOUS, ORDINAL), minimum=1, maximum=1),
        ColumnRole("y", "Stress or force", "Stress in MPa, or force in N.", kinds=(CONTINUOUS, ORDINAL),
                   minimum=1, maximum=1),
    )
    PARAMETERS_TAB = "Tensile Test"
    PARAMS = (
        ChoiceParam("input", "The columns are", choices=(("Strain and stress (MPa)", STRESS),
                                                         ("Displacement (mm) and force (N)", FORCE))),
        ChoiceParam("unit", "Strain unit", choices=(("fraction", "fraction"), ("%", "percent")),
                    visible_for={"input": (STRESS,)}),
        FloatParam("area", "Section", default_value=78.54, minimum=1e-6, maximum=1e9, decimals=4, suffix=" mm²",
                   visible_for={"input": (FORCE,)}),
        FloatParam("length", "Gauge length", default_value=50.0, minimum=1e-6, maximum=1e9, decimals=3,
                   suffix=" mm", visible_for={"input": (FORCE,)}),
        FloatParam("offset", "Proof offset", default_value=0.2, minimum=0.0, maximum=10.0, decimals=3, step=0.05,
                   suffix=" %"),
        TextParam("elastic", "Elastic range", placeholder="auto, or from, to",
                  tooltip="Two strains, as fractions, between which the modulus is read."),
    )

    def compute(self, frame: pd.DataFrame, casting: ColumnCasting, params: Mapping[str, Any], model: str) -> Any:
        del model
        data = pd.DataFrame({role: pd.to_numeric(frame[casting.columns(role)[0]], errors="coerce")
                             for role in ("x", "y")}).dropna()
        x, y = data["x"].to_numpy(float), data["y"].to_numpy(float)
        if params["input"] == FORCE:
            x, y = tensile.engineering(x, y, float(params["area"]), float(params["length"]))
        elif params["unit"] == "percent":
            x = x / 100.0
        text = str(params.get("elastic") or "").strip()
        elastic = None
        if text:
            try:
                low, high = (float(part) for part in text.split(","))
            except ValueError:
                raise ValueError(_("Write the elastic range as two numbers: from, to.")) from None
            elastic = (low, high)
        return tensile.analyse(x, y, offset=float(params["offset"]) / 100.0, elastic_range=elastic)

    @staticmethod
    def _rows(result: tensile.TensileTest) -> list[tuple[str, float, str]]:
        return [(_("Young's modulus"), result.modulus / 1000.0, "GPa"),
                (_("Proof stress"), result.proof_stress, "MPa"),
                (_("Tensile strength"), result.strength, "MPa"),
                (_("Strain at tensile strength"), 100.0 * result.strain_at_strength, "%"),
                (_("Stress at break"), result.break_stress, "MPa"),
                (_("Elongation after break"), 100.0 * result.elongation, "%"),
                (_("Toughness"), result.toughness, "MJ/m³")]

    def report_body(self, result: tensile.TensileTest) -> str:
        rows = [(name, "—" if not np.isfinite(value) else f"{report_html.format_number(value)} {unit}")
                for name, value, unit in self._rows(result)]
        low, high = result.elastic_range
        rows.append((_("Elastic range"), f"{report_html.format_number(low)} – {report_html.format_number(high)}"))
        return report_html.section(_("Results"), report_html.summary_table(rows))

    def apply_results(self, result: tensile.TensileTest) -> list[dict[str, Any]]:
        curve = pd.DataFrame({"strain": result.strain, "stress": result.stress})
        true = pd.DataFrame({"strain": result.true_strain, "stress": result.true_stress})
        end = min(result.strength, result.modulus * max(result.strain_at_strength - 0.002, 0.0))
        start = (result.proof_strain - result.proof_stress / result.modulus
                 if np.isfinite(result.proof_stress) else 0.0)
        offset = pd.DataFrame({"strain": [start, start + (end - result.intercept) / result.modulus],
                               "stress": [result.intercept, end]})
        values = pd.DataFrame(self._rows(result), columns=["quantity", "value", "unit"])
        names = self.write_result_tables({"curve": curve, "true": true, "offset": offset, "values": values})
        line = {"linestyle": "-", "marker": ""}
        series = []
        for key, label, style in (("curve", _("Engineering"), line), ("true", _("True"), {**line, "linestyle": "--"}),
                                  ("offset", _("Offset line"), {**line, "linestyle": ":", "color": "0.5"})):
            sql, roles = self.series_select(names[key], {"x": "strain", "y": "stress"})
            series.append((label, sql, roles, style))
        panel = ("Scatter Plot", _("Stress-strain"), _("Strain"), _("Stress (MPa)"), series)
        return self.draw_report(result, self.table or "Tensile", [panel],
                                written=[{"table": name} for name in names.values()])
