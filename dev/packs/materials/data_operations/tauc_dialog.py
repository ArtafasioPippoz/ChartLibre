"""Tauc plot: the optical band gap of an absorption, transmittance or reflectance spectrum (materials.tauc)."""
from __future__ import annotations

from collections.abc import Mapping
from typing import Any, ClassVar

import numpy as np
import pandas as pd
from materials import tauc

from app import SVG
from app.plugin_api.data_operations.column_roles import CONTINUOUS, ORDINAL, ColumnCasting, ColumnRole
from app.plugin_api.data_operations.parameter_spec import ChoiceParam, TextParam
from app.plugin_api.data_operations.roles_base import RolesOperationDialogBase
from app.utils import report_html
from app.utils.i18n import _


class TaucDialog(RolesOperationDialogBase):
    Name = "Tauc Plot"
    Description = "The optical band gap from an absorbance, transmittance, reflectance or absorption spectrum."
    Category = "Materials science"
    Order = 72
    Icon = SVG.SPECTRAL
    Keywords: str = "tauc band gap banda proibita assorbimento absorption kubelka munk uv vis"
    Goals: ClassVar[list[str]] = []

    ROLES = (
        ColumnRole("x", "Wavelength or energy", "Wavelength in nm, or photon energy in eV.",
                   kinds=(CONTINUOUS, ORDINAL), minimum=1, maximum=1),
        ColumnRole("y", "Spectrum", "Absorbance, T %, R % or the absorption coefficient.",
                   kinds=(CONTINUOUS, ORDINAL), minimum=1, maximum=1),
    )
    PARAMETERS_TAB = "Tauc Plot"
    PARAMS = (
        ChoiceParam("axis", "X is", choices=(("Wavelength (nm)", "nm"), ("Energy (eV)", "eV"))),
        ChoiceParam("kind", "Y is", choices=(("Absorbance", tauc.ABSORBANCE), ("Transmittance (%)", tauc.TRANSMITTANCE),
                                             ("Reflectance (%)", tauc.REFLECTANCE),
                                             ("Absorption coefficient", tauc.ALPHA))),
        ChoiceParam("transition", "Transition", choices=tuple(tauc.EXPONENTS)),
        TextParam("range", "Fitted range", placeholder="auto, or from, to",
                  tooltip="Two photon energies in eV around the straight part."),
    )

    def compute(self, frame: pd.DataFrame, casting: ColumnCasting, params: Mapping[str, Any], model: str) -> Any:
        del model
        data = pd.DataFrame({role: pd.to_numeric(frame[casting.columns(role)[0]], errors="coerce")
                             for role in ("x", "y")}).dropna()
        text = str(params.get("range") or "").strip()
        limits = None
        if text:
            try:
                low, high = (float(part) for part in text.split(","))
            except ValueError:
                raise ValueError(_("Write the fitted range as two numbers: from, to.")) from None
            limits = (low, high)
        return tauc.analyse(data["x"].to_numpy(float), data["y"].to_numpy(float),
                            x_is_wavelength=params["axis"] == "nm", kind=params["kind"],
                            transition=params["transition"], energy_range=limits)

    def report_body(self, result: tauc.Tauc) -> str:
        number = report_html.format_number
        low, high = result.energy_range
        gap = f"{number(result.gap)} eV"
        if np.isfinite(result.gap_error):
            gap = f"{number(result.gap)} ± {number(result.gap_error)} eV"
        return report_html.section(_("Results"), report_html.summary_table((
            (_("Band gap"), gap), (_("Fitted range"), f"{number(low)} – {number(high)} eV"),
            ("R²", number(result.r_squared)))))

    def apply_results(self, result: tauc.Tauc) -> list[dict[str, Any]]:
        spectrum = pd.DataFrame({"energy": result.energy, "value": result.value})
        high = result.energy_range[1]
        line = pd.DataFrame({"energy": [result.gap, high], "value": [0.0, result.slope * high + result.intercept]})
        names = self.write_result_tables({"tauc": spectrum, "tauc_line": line})
        series = []
        for key, label, style in (("tauc", _("Spectrum"), {"linestyle": "-", "marker": ""}),
                                  ("tauc_line", _("Fit"), {"linestyle": "--", "marker": ""})):
            sql, roles = self.series_select(names[key], {"x": "energy", "y": "value"})
            series.append((label, sql, roles, style))
        panel = ("Scatter Plot", _("Tauc plot"), _("Photon energy (eV)"), "(αhν)ⁿ", series)
        return self.draw_report(result, self.table or "Tauc", [panel],
                                written=[{"table": name} for name in names.values()])
