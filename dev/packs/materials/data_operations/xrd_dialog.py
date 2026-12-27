"""XRD: what is done to a diffraction pattern's peaks, and to the pattern itself.

Crystallite size and microstrain (Scherrer, Williamson-Hall) from peak positions and widths, the
conversion between 2theta, d and q, cell parameters from indexed peaks, and K-alpha2 stripping.
The numbers are materials.xrd's.
"""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any, ClassVar

import numpy as np
import pandas as pd
from materials import xrd

from app import SVG
from app.plugin_api.data_operations.column_roles import CONTINUOUS, ORDINAL, ColumnCasting, ColumnRole
from app.plugin_api.data_operations.parameter_spec import ChoiceParam, FloatParam
from app.plugin_api.data_operations.roles_base import RolesOperationDialogBase
from app.utils import report_html
from app.utils.i18n import _

SIZE, CONVERT, CELL, STRIP = "size", "convert", "cell", "strip"
_NUMBER = (CONTINUOUS, ORDINAL)


@dataclass
class XrdResult:
    task: str
    table: pd.DataFrame
    summary: list[tuple[str, str]] = field(default_factory=list)
    sentences: list[str] = field(default_factory=list)
    hall: xrd.WilliamsonHall | None = None


def _with_error(value: float, error: float, unit: str = "") -> str:
    text = report_html.format_number(value)
    if np.isfinite(error):
        text += f" ± {report_html.format_number(error)}"
    return f"{text} {unit}".strip()


class XrdDialog(RolesOperationDialogBase):
    Name = "XRD"
    Description = ("X-ray diffraction: crystallite size and microstrain (Scherrer, Williamson-Hall), "
                   "2theta, d and q, cell parameters from indexed peaks, K-alpha2 stripping.")
    Category = "Materials science"
    Order = 70
    Icon = SVG.PEAKS
    Keywords: str = ("xrd diffraction diffrazione scherrer williamson hall crystallite cristalliti strain bragg "
                     "d-spacing lattice reticolo kalpha rachinger")
    Goals: ClassVar[list[str]] = []

    ROLES = (
        ColumnRole("position", "Position", "2theta in degrees (or d, or q, when converting).", kinds=_NUMBER,
                   minimum=1, maximum=1),
        ColumnRole("width", "FWHM", "Peak widths in degrees of 2theta: size and strain.", kinds=_NUMBER, maximum=1),
        ColumnRole("instrument", "Instrumental FWHM", "The same peaks' widths on a standard, in degrees: size and "
                   "strain. It takes the place of the single instrumental width.", kinds=_NUMBER, maximum=1),
        ColumnRole("intensity", "Intensity", "The pattern's counts: K-alpha2 stripping.", kinds=_NUMBER, maximum=1),
        ColumnRole("h", "h", "Miller index: cell parameters.", kinds=_NUMBER, maximum=1),
        ColumnRole("k", "k", "Miller index: cell parameters.", kinds=_NUMBER, maximum=1),
        ColumnRole("l", "l", "Miller index: cell parameters.", kinds=_NUMBER, maximum=1),
    )
    PARAMETERS_TAB = "XRD"
    PARAMS = (
        ChoiceParam("task", "Calculate", choices=(("Size and strain", SIZE), ("2theta, d, q", CONVERT),
                                                  ("Cell parameters", CELL), ("Strip K-alpha2", STRIP))),
        ChoiceParam("anode", "Anode", choices=(*xrd.ANODES, "Other"), default_value="Cu"),
        FloatParam("wavelength", "Wavelength", default_value=1.540598, minimum=0.01, maximum=100.0, decimals=6,
                   suffix=" Å", visible_for={"anode": ("Other",)}),
        FloatParam("shape", "Shape factor K", default_value=0.9, minimum=0.5, maximum=2.0, decimals=2,
                   visible_for={"task": (SIZE,)}),
        FloatParam("instrument", "Instrumental width", default_value=0.0, minimum=0.0, maximum=10.0, decimals=4,
                   step=0.01, suffix=" °", visible_for={"task": (SIZE,)},
                   tooltip="FWHM of a standard, taken off each width in quadrature."),
        ChoiceParam("kind", "Positions are", choices=(("2theta", "2theta"), ("d (Å)", "d"), ("q (1/Å)", "q")),
                    visible_for={"task": (CONVERT,)}),
        ChoiceParam("system", "Crystal system", choices=xrd.SYSTEMS, visible_for={"task": (CELL,)}),
        FloatParam("ratio", "K-alpha2 / K-alpha1", default_value=0.5, minimum=0.0, maximum=1.0, decimals=2,
                   visible_for={"task": (STRIP,), "anode": tuple(xrd.ANODES)}),
    )

    def compute(self, frame: pd.DataFrame, casting: ColumnCasting, params: Mapping[str, Any], model: str) -> Any:
        del model
        task, anode = params["task"], params["anode"]
        wavelength = xrd.ANODES[anode][0] if anode in xrd.ANODES else float(params["wavelength"])
        needed = {SIZE: ("position", "width"), CONVERT: ("position",), CELL: ("position", "h", "k", "l"),
                  STRIP: ("position", "intensity")}[task]
        if task == SIZE and casting.columns("instrument"):
            needed += ("instrument",)
        names = {}
        for role in needed:
            chosen = casting.columns(role)
            if not chosen:
                raise ValueError(_("Cast a column into the role {role}.").format(role=_(role) if len(role) > 1 else role))
            names[role] = chosen[0]
        data = pd.DataFrame({role: pd.to_numeric(frame[name], errors="coerce") for role, name in names.items()}).dropna()
        if data.empty:
            raise ValueError(_("There are no numeric rows to use."))
        position = data["position"].to_numpy(float)

        if task == CONVERT:
            found = xrd.convert(position, params["kind"], wavelength)
            table = pd.DataFrame({"two_theta": found["2theta"], "d": found["d"], "q": found["q"]})
            return XrdResult(task, table, [(_("Wavelength"), f"{wavelength} Å")])
        if task == CELL:
            cell = xrd.cell_parameters(position, data["h"], data["k"], data["l"], wavelength, params["system"])
            table = data.rename(columns={"position": "two_theta"}).assign(calculated=cell.calculated)
            table["difference"] = table["two_theta"] - table["calculated"]
            summary = [("a", _with_error(cell.a, cell.a_error, "Å"))]
            if cell.system != "cubic":
                summary.append(("c", _with_error(cell.c, cell.c_error, "Å")))
            return XrdResult(task, table, summary)
        if task == STRIP:
            if anode not in xrd.ANODES:
                raise ValueError(_("Stripping needs a listed anode: its two wavelengths are used."))
            data = data.sort_values("position")
            stripped = xrd.strip_kalpha2(data["position"], data["intensity"], anode, float(params["ratio"]))
            table = pd.DataFrame({"two_theta": data["position"].to_numpy(float),
                                  "intensity": data["intensity"].to_numpy(float), "kalpha1": stripped})
            return XrdResult(task, table, [(_("Anode"), anode)])

        width = data["width"].to_numpy(float)
        options = {"shape": float(params["shape"]), "instrument": data["instrument"].to_numpy(float) if "instrument" in data
                   else float(params["instrument"])}
        sizes = xrd.scherrer(position, width, wavelength, **options)
        table = pd.DataFrame({"two_theta": position, "fwhm": width,
                              "d": xrd.convert(position, "2theta", wavelength)["d"], "scherrer_size_nm": sizes / 10.0})
        result = XrdResult(task, table, [(_("Mean Scherrer size"), _with_error(float(sizes.mean()) / 10.0,
                                                                             float("nan"), "nm"))])
        if len(data) >= 3:
            hall = xrd.williamson_hall(position, width, wavelength, **options)
            result.hall = hall
            table["x_4sin_theta"], table["beta_cos_theta"] = hall.x, hall.y
            table["williamson_hall_line"] = hall.slope * hall.x + hall.intercept
            result.summary += [
                (_("Williamson-Hall size"), _with_error(hall.size / 10.0, hall.size_error / 10.0, "nm")),
                (_("Microstrain"), _with_error(hall.strain, hall.strain_error)),
                ("R²", report_html.format_number(hall.r_squared))]
            if not np.isfinite(hall.size):
                result.sentences.append(_("The line meets the axis below zero: no size can be read from it."))
        return result

    def report_body(self, result: XrdResult) -> str:
        blocks = [f"<p>{sentence}</p>" for sentence in result.sentences]
        if result.summary:
            blocks.append(report_html.section(_("Results"), report_html.summary_table(result.summary)))
        blocks.append(report_html.section(_("Values"), self.report_table(result.table.head(50), digits=5)))
        return "".join(blocks)

    def apply_results(self, result: XrdResult) -> list[dict[str, Any]]:
        name = self.write_result_tables({"xrd": result.table})["xrd"]
        panels: list[tuple] = []
        if result.task == STRIP:
            series = []
            for column, label in (("intensity", _("Measured")), ("kalpha1", "K-alpha1")):
                sql, roles = self.series_select(name, {"x": "two_theta", "y": column})
                series.append((label, sql, roles, {"linestyle": "-", "marker": ""}))
            panels.append(("Scatter Plot", _("K-alpha2 stripped"), "2θ (°)", _("Intensity"), series))
        elif result.task == SIZE and result.hall is not None:
            series = []
            sql, roles = self.series_select(name, {"x": "x_4sin_theta", "y": "beta_cos_theta"})
            series.append((_("Peaks"), sql, roles, {"linestyle": "none", "marker": "o", "markersize": 6}))
            sql, roles = self.series_select(name, {"x": "x_4sin_theta", "y": "williamson_hall_line"})
            series.append((_("Fit"), sql, roles, {"linestyle": "-", "marker": ""}))
            panels.append(("Scatter Plot", "Williamson-Hall", "4 sin θ", "β cos θ", series))
        return self.draw_report(result, self.table or "XRD", panels, written=[{"table": name}])
