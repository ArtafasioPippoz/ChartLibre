"""Tensile test: the values of a stress-strain or force-displacement record (materials.tensile)."""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, ClassVar

import numpy as np
import pandas as pd
from materials import tensile

from app import SVG
from app.plugin_api.data_operations.column_roles import CONTINUOUS, NOMINAL, ORDINAL, ColumnCasting, ColumnRole
from app.plugin_api.data_operations.parameter_spec import ChoiceParam, FloatParam, TextParam
from app.plugin_api.data_operations.roles_base import RolesOperationDialogBase
from app.utils import report_html
from app.utils.i18n import _

STRESS, FORCE = "stress", "force"


@dataclass(frozen=True)
class Result:
    test: tensile.TensileTest
    offset: float   # the proof offset, a fraction
    percent: bool   # the strain column was in %: charts and tables are too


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
                   kinds=(CONTINUOUS, ORDINAL, NOMINAL), minimum=1, maximum=1),
        ColumnRole("y", "Stress or force", "Stress in MPa, or force in N.", kinds=(CONTINUOUS, ORDINAL, NOMINAL),
                   minimum=1, maximum=1),
    )
    PARAMETERS_TAB = "Tensile Test"
    PARAMS = (
        ChoiceParam("input", "The columns are", choices=(("Strain and stress (MPa)", STRESS),
                                                         ("Displacement (mm) and force (N)", FORCE))),
        ChoiceParam("unit", "Strain unit", choices=(("Automatic", "auto"), ("fraction", "fraction"),
                                                  ("%", "percent")),
                    visible_for={"input": (STRESS,)}),
        FloatParam("area", "Section", default_value=78.54, minimum=1e-6, maximum=1e9, decimals=4, suffix=" mm²",
                   visible_for={"input": (FORCE,)}),
        FloatParam("length", "Gauge length", default_value=50.0, minimum=1e-6, maximum=1e9, decimals=3,
                   suffix=" mm", visible_for={"input": (FORCE,)}),
        FloatParam("offset", "Proof offset", default_value=0.2, minimum=0.0, maximum=10.0, decimals=3, step=0.05,
                   suffix=" %"),
        TextParam("elastic", "Elastic range", placeholder="auto, or from, to",
                  tooltip="Two strains, in the unit of the column, between which the modulus is read."),
    )

    def compute(self, frame: pd.DataFrame, casting: ColumnCasting, params: Mapping[str, Any], model: str) -> Any:
        del model
        columns = {role: casting.columns(role)[0] for role in ("x", "y")}
        data = pd.DataFrame({role: tensile.numbers(frame[column]) for role, column in columns.items()}).dropna()
        x, y = data["x"].to_numpy(float), data["y"].to_numpy(float)
        percent = False
        if params["input"] == FORCE:
            x, y = tensile.engineering(x, y, float(params["area"]), float(params["length"]))
        else:
            percent = params["unit"] == "percent" or (
                params["unit"] == "auto" and tensile.is_percent(str(columns["x"]), frame[columns["x"]]))
            if percent:
                x = x / 100.0
        text = str(params.get("elastic") or "").strip()
        elastic = None
        if text:
            try:
                low, high = (float(part.strip().removesuffix("%")) for part in text.split(","))
            except ValueError:
                raise ValueError(_("Write the elastic range as two numbers: from, to.")) from None
            elastic = (low / 100.0, high / 100.0) if percent else (low, high)
        offset = float(params["offset"]) / 100.0
        return Result(tensile.analyse(x, y, offset=offset, elastic_range=elastic), offset, percent)

    @staticmethod
    def _rows(result: tensile.TensileTest) -> list[tuple[str, float, str]]:
        point = ([(_("Upper yield strength"), result.upper_yield, "MPa"),
                  (_("Lower yield strength"), result.lower_yield, "MPa")] if np.isfinite(result.upper_yield) else [])
        return [(_("Young's modulus"), result.modulus / 1000.0, "GPa"), *point,
                (_("Proof stress"), result.proof_stress, "MPa"),
                (_("Tensile strength"), result.strength, "MPa"),
                (_("Strain at tensile strength"), 100.0 * result.strain_at_strength, "%"),
                (_("Stress at break"), result.break_stress, "MPa"),
                (_("Elongation after break"), 100.0 * result.elongation, "%"),
                (_("Toughness"), result.toughness, "MJ/m³")]

    def report_body(self, result: Result) -> str:
        test = result.test
        rows = [(name, "—" if not np.isfinite(value) else f"{report_html.format_number(value)} {unit}")
                for name, value, unit in self._rows(test)]
        scale, unit = (100.0, " %") if result.percent else (1.0, "")
        low, high = (report_html.format_number(scale * value) for value in test.elastic_range)
        rows.append((_("Elastic range"), f"{low} – {high}{unit}"))
        return report_html.section(_("Results"), report_html.summary_table(rows))

    def apply_results(self, result: Result) -> list[dict[str, Any]]:
        test = result.test
        scale = 100.0 if result.percent else 1.0
        curve = pd.DataFrame({"strain": scale * test.strain, "stress": test.stress})
        true = pd.DataFrame({"strain": scale * test.true_strain, "stress": test.true_stress})
        # The offset line, from zero stress up to about where it leaves the curve.
        end = min(test.strength, test.modulus * max(test.strain_at_strength - result.offset, 0.0))
        zero = result.offset - test.intercept / test.modulus
        offset = pd.DataFrame({"strain": [scale * zero, scale * (zero + end / test.modulus)], "stress": [0.0, end]})
        values = pd.DataFrame(self._rows(test), columns=["quantity", "value", "unit"])
        names = self.write_result_tables({"curve": curve, "true": true, "offset": offset, "values": values})
        line = {"linestyle": "-", "marker": ""}
        series = []
        for key, label, style in (("curve", _("Engineering"), line), ("true", _("True"), {**line, "linestyle": "--"}),
                                  ("offset", _("Offset line"), {**line, "linestyle": ":", "color": "0.5"})):
            sql, roles = self.series_select(names[key], {"x": "strain", "y": "stress"})
            series.append((label, sql, roles, style))
        x_label = f"{_('Strain')} (%)" if result.percent else _("Strain")
        panel = ("Scatter Plot", _("Stress-strain"), x_label, _("Stress (MPa)"), series)
        return self.draw_report(result, self.table or "Tensile", [panel],
                                written=[{"table": name} for name in names.values()])
