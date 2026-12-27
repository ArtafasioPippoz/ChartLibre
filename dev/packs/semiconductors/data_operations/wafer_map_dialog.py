"""Wafer Map (Quality and Process): a semiconductor wafer's measurements or defects, on the wafer and per die.

A series of points in millimetres from the wafer's centre - x, y, and a value as its z when it has one (a
film's thickness at each site, a sheet resistance). With a value: the map as a contour over the wafer, each
die's mean, and the dies binned against the limits - the yield; the uniformity figures fabs quote, and the
means ring by ring from the centre. Without one, the points are defects (particles): drawn as they are, and
counted per die - the defect density and the yield it predicts.

The wafer: its diameter, its notch or flat and where it is, the edge exclusion. Rotation turns the data
about the centre first - a map read with the notch elsewhere brought to where the mark is drawn. The
engine is app.analysis.wafer, the chart app.charts.wafer_map.
"""
from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any, ClassVar

import numpy as np
import pandas as pd

from app import SVG
from app.analysis import wafer as wf
from app.data.data_source import quote_identifier
from app.plugin_api import reading_guide
from app.plugin_api.data_operations.dialog_base import DataOperationDialogBase
from app.plugin_api.data_operations.parameter_spec import (
    BoolParam,
    ChoiceParam,
    FloatParam,
    IntParam,
    TextParam,
)
from app.plugin_api.data_operations.results import OperationResult
from app.utils import report_html
from app.utils.i18n import _

#: The mark's place, as the Wafer tab names it: degrees counterclockwise from the right.
MARK_PLACES = (("Bottom", "270"), ("Left", "180"), ("Top", "90"), ("Right", "0"))


def _limit(text: Any) -> float | None:
    """The number typed, with a decimal point or comma; None when empty. Anything else is refused: a limit
    dropped in silence would change the yield."""
    typed = "" if text is None else str(text).strip()
    if not typed:
        return None
    try:
        return float(typed.replace(",", "."))
    except ValueError:
        raise ValueError(f"Not a number: {typed}") from None


def _turned_grid(width: float, height: float, offset_x: float, offset_y: float,
                 rotation: float) -> tuple[float, float, float, float]:
    """The die grid turned with the data; at an angle that is not a multiple of 90° it stays as given."""
    if rotation % 90:
        return width, height, offset_x, offset_y
    x, y = wf.rotate(np.array([offset_x]), np.array([offset_y]), rotation)
    if round(rotation / 90) % 2:
        width, height = height, width
    return width, height, float(x[0]), float(y[0])


@dataclass(slots=True)
class WaferResult(OperationResult):
    """One series' wafer: its points (rotated, on a die or not), the grid of its contour, its dies."""

    source_name: str
    wafer: wf.Wafer
    points: pd.DataFrame
    dies: pd.DataFrame
    grid: pd.DataFrame
    zones: pd.DataFrame
    summary: dict[str, Any]
    die_size: tuple[float, float, float, float]
    has_value: bool
    has_limits: bool
    #: The value is the tester's bin number; these are the passing ones.
    tester_bins: bool = False
    pass_bins: str = "1"
    #: Stacked wafers: the bin counted (None: every failing one) and the reticle's size in dies.
    stack_bin: int | None = None
    reticle: tuple[int, int] = (0, 0)
    #: The tables the figure reads, named once (OK's undo step names them first).
    tables: dict[str, str] = field(default_factory=dict)

    def to_df(self) -> pd.DataFrame:
        return self.dies

    def preview(self, dialog: WaferMapDialog, axis_id: int) -> None:
        del dialog, axis_id

    def apply(self, dialog: WaferMapDialog, axis_id: int) -> None:
        del dialog, axis_id

    def report_panels(self, dialog: WaferMapDialog) -> list[tuple]:
        """The tables written and the maps ticked in the Charts tab: one figure's panels for every wafer."""
        return dialog.panels_of(self)


class WaferMapDialog(DataOperationDialogBase):
    """A wafer's map: contour, die means and bins of a measurement - or a defect map and its density."""

    Name = "Wafer Map"
    Description = ("A wafer's measurements or defects on the wafer and per die: contour map, die bins and yield, "
                   "defect density - notch or flat, any diameter, rotation.")
    Category = "Quality and Process"
    Order = 30
    Icon = SVG.WAFER_MAP
    Keywords: str = (
        "wafer fetta semiconductor semiconduttori die binning resa yield notch flat defect difetti particle "
        "particelle defect density uniformity uniformità thickness spessore map mappa"
    )
    Goals: ClassVar[list[str]] = ["describe"]

    DESTINATIONS = (DataOperationDialogBase.DEST_NONE, DataOperationDialogBase.DEST_NEW_FIGURE)
    DEFAULT_DESTINATION = DataOperationDialogBase.DEST_NEW_FIGURE
    SELECTS_ALL_SERIES = True
    INPUT_MINIMUM_POINTS = 1

    PARAMETERS_TAB = "Wafer"
    PARAMS = (
        ChoiceParam("value_is", "Value is", choices=(("A measurement", "measurement"), ("A bin number", "bin")),
                    tooltip="The series' z: a measured value, or the bin the tester gave the die."),
        ChoiceParam("positions", "x and y are", choices=(("mm from the centre", "mm"), ("Die indices", "index")),
                    tooltip="Die indices are the tester's column and row of each die; they need the die's "
                            "size. Used with bin numbers."),
        TextParam("pass_bins", "Passing bins", default_value="1",
                  tooltip="With bin numbers: the good ones, such as 1 or 1, 2."),
        TextParam("centre_x", "Centre column", placeholder="middle of the dies", advanced=True,
                  tooltip="The die index at the wafer's centre, such as 12 or 12.5."),
        TextParam("centre_y", "Centre row", placeholder="middle of the dies", advanced=True,
                  tooltip="The die index at the wafer's centre."),
        ChoiceParam("x_direction", "Columns grow", choices=(("To the right", "right"), ("To the left", "left")),
                    advanced=True, tooltip="STDF's POS_X."),
        ChoiceParam("y_direction", "Rows grow", choices=(("Upwards", "up"), ("Downwards", "down")),
                    advanced=True, tooltip="STDF's POS_Y."),
        ChoiceParam("diameter", "Diameter", choices=tuple((f"{d} mm", str(d)) for d in wf.DIAMETERS),
                    default_value="300", tooltip="The wafer's diameter."),
        ChoiceParam("mark", "Orientation mark", choices=(("Notch", wf.NOTCH), ("Flat", wf.FLAT),
                                                         ("None", wf.NO_MARK)),
                    tooltip="A notch on 200 mm wafers and up, a flat on smaller ones."),
        ChoiceParam("mark_angle", "Mark at", choices=MARK_PLACES, default_value="270",
                    tooltip="Where the notch or flat is drawn: the data is in the wafer's own frame, the mark "
                            "where the map shows it."),
        FloatParam("rotation", "Rotation", default_value=0.0, minimum=-360.0, maximum=360.0, decimals=1,
                   step=90.0, tooltip="Turns the data counterclockwise about the centre, degrees: a map read "
                                      "with the notch elsewhere brought to the mark."),
        FloatParam("edge_exclusion", "Edge exclusion", default_value=3.0, minimum=0.0, maximum=50.0, decimals=1,
                   tooltip="The ring at the edge left out, mm: its points count nowhere."),
        FloatParam("die_width", "Die width", default_value=10.0, minimum=0.1, maximum=500.0, decimals=2,
                   tooltip="mm. The dies are the whole ones on the usable wafer."),
        FloatParam("die_height", "Die height", default_value=10.0, minimum=0.1, maximum=500.0, decimals=2,
                   tooltip="mm."),
        FloatParam("die_offset_x", "Die grid shift x", default_value=0.0, minimum=-500.0, maximum=500.0,
                   decimals=2, advanced=True, tooltip="The grid's shift from the centre, mm: half a die puts "
                                                      "a die corner on the centre."),
        FloatParam("die_offset_y", "Die grid shift y", default_value=0.0, minimum=-500.0, maximum=500.0,
                   decimals=2, advanced=True, tooltip="mm."),
        TextParam("lower", "Lower limit", placeholder="none",
                  tooltip="A measured die below it is binned Low; empty: no lower limit."),
        TextParam("upper", "Upper limit", placeholder="none",
                  tooltip="A measured die above it is binned High; empty: no upper limit."),
        IntParam("grid_points", "Contour grid", default_value=81, minimum=11, maximum=401, advanced=True,
                 tooltip="Points across the wafer the measurements are interpolated on."),
        TextParam("stack_bin", "Stack bin", placeholder="every failing bin",
                  tooltip="With several wafers and bin numbers: the bin counted die by die."),
        IntParam("reticle_x", "Reticle columns", default_value=0, minimum=0, maximum=50, advanced=True,
                 tooltip="The reticle field's width in dies, for the zones of the stacked wafers; 0: none."),
        IntParam("reticle_y", "Reticle rows", default_value=0, minimum=0, maximum=50, advanced=True,
                 tooltip="The reticle field's height in dies."),
        BoolParam("chart_map", "Map (contour, or the defects)", default_value=True, tab="charts"),
        BoolParam("chart_dies", "Dies (means, or defects per die)", default_value=True, tab="charts"),
        BoolParam("chart_bins", "Die bins (with limits, or bin numbers)", default_value=True, tab="charts"),
        BoolParam("chart_pareto", "Pareto of the failing bins (all wafers)", default_value=True, tab="charts"),
        BoolParam("chart_stacked", "Stacked wafers (two or more)", default_value=True, tab="charts"),
    )

    def read_series(self, row: Any, name: str) -> Any:
        """x, y and - when the series has a z - its value; else the points are defects."""
        try:
            return self.series_xyz(row, name)
        except ValueError:
            x, y = self.series_xy(row, name)
            return x, y, None

    def compute_series(self, name: str, data: Any, settings: Any) -> WaferResult:
        x, y, value = data
        params: Mapping[str, Any] = settings  # no MODELS: the parameters themselves
        wafer = wf.Wafer(diameter=float(params.get("diameter") or 300), mark=str(params.get("mark") or wf.NOTCH),
                         mark_angle=float(params.get("mark_angle") or 270),
                         edge_exclusion=float(params.get("edge_exclusion", 3.0)))
        if str(params.get("value_is") or "measurement") == "bin":
            return self._compute_bins(name, x, y, value, wafer, params)
        if str(params.get("positions") or "mm") == "index":
            raise ValueError("Die indices are read with bin numbers: set Value is to A bin number.")
        x, y = wf.rotate(x, y, float(params.get("rotation", 0.0) or 0.0))
        keep = np.isfinite(x) & np.isfinite(y) & (np.isfinite(value) if value is not None else True)
        x, y = x[keep], y[keep]
        value = np.asarray(value, float)[keep] if value is not None else None
        inside = wafer.inside(x, y)
        width, height = float(params.get("die_width", 10.0)), float(params.get("die_height", 10.0))
        offset_x, offset_y = float(params.get("die_offset_x", 0.0)), float(params.get("die_offset_y", 0.0))
        width, height, offset_x, offset_y = _turned_grid(width, height, offset_x, offset_y,
                                                         float(params.get("rotation", 0.0) or 0.0))
        dies = wf.die_grid(wafer, width, height, offset_x, offset_y)
        die = wf.assign_dies(x, y, dies, width, height, offset_x, offset_y)
        die[~inside] = -1
        lower, upper = _limit(params.get("lower")), _limit(params.get("upper"))
        per_die = wf.die_summary(dies, die, value, width, height, lower=lower, upper=upper)
        points = pd.DataFrame({"x": x, "y": y, **({"value": value} if value is not None else {}),
                               "Die": die, "On wafer": inside.astype(int)})
        summary: dict[str, Any] = {"Diameter (mm)": wafer.diameter, "Mark": f"{wafer.mark} at {wafer.mark_angle:g}°",
                                   "Rotation (°)": float(params.get("rotation", 0.0) or 0.0),
                                   "Edge exclusion (mm)": wafer.edge_exclusion,
                                   "Die (mm)": f"{width:g} × {height:g}", "Points": int(len(points)),
                                   "Points on the usable wafer": int(inside.sum())}
        grid = pd.DataFrame()
        if value is not None:
            summary.update(wf.uniformity(value[inside]))
            if inside.sum() >= 3:
                grid = wf.contour_grid(x[inside], y[inside], value[inside], wafer, int(params.get("grid_points", 81)))
        summary.update(per_die.summary)
        zones = wf.radial_zones(x[inside], y[inside], value[inside] if value is not None else None, wafer)
        return WaferResult(source_name=name, wafer=wafer, points=points, dies=per_die.dies, grid=grid, zones=zones,
                           summary=summary, die_size=(width, height, offset_x, offset_y),
                           has_value=value is not None, has_limits=lower is not None or upper is not None)

    def _compute_bins(self, name: str, x: np.ndarray, y: np.ndarray, value: np.ndarray | None, wafer: wf.Wafer,
                      params: Mapping[str, Any]) -> WaferResult:
        """The tester's bins on its dies: each die's last result, the yield, no interpolation."""
        if value is None:
            raise ValueError("Bin numbers need a value: give the series the bin column as its z.")
        passing = wf.pass_bins_of(params.get("pass_bins"))
        if not passing:
            raise ValueError("Give the passing bins, such as 1 or 1, 2.")
        width, height = float(params.get("die_width", 10.0)), float(params.get("die_height", 10.0))
        rotation = float(params.get("rotation", 0.0) or 0.0)
        keep = np.isfinite(x) & np.isfinite(y) & np.isfinite(value)
        x, y, value = x[keep], y[keep], np.asarray(value, float)[keep]
        if not x.size:
            raise ValueError("No die has a position and a bin number.")
        if str(params.get("positions") or "mm") == "index":
            if rotation % 90:
                raise ValueError("Dies given by index turn only by multiples of 90°.")
            places, die = np.unique(np.column_stack([x, y]), axis=0, return_inverse=True)
            px, py = wf.index_to_mm(places[:, 0], places[:, 1], width, height,
                                    centre=(_limit(params.get("centre_x")), _limit(params.get("centre_y"))),
                                    x_right=params.get("x_direction") != "left",
                                    y_up=params.get("y_direction") != "down")
            px, py = wf.rotate(px, py, rotation)
            if round(rotation / 90) % 2:
                width, height = height, width
            dies = pd.DataFrame({"Column": places[:, 0].astype(int), "Row": places[:, 1].astype(int),
                                 "X": px, "Y": py})
            die = die.reshape(-1)
            x, y = px[die], py[die]
            # The grid through the tested dies.
            offset_x = float(px[0] - round(px[0] / width) * width)
            offset_y = float(py[0] - round(py[0] / height) * height)
        else:
            x, y = wf.rotate(x, y, rotation)
            offset_x, offset_y = float(params.get("die_offset_x", 0.0)), float(params.get("die_offset_y", 0.0))
            width, height, offset_x, offset_y = _turned_grid(width, height, offset_x, offset_y, rotation)
            dies = wf.die_grid(wafer, width, height, offset_x, offset_y)
            die = wf.assign_dies(x, y, dies, width, height, offset_x, offset_y)
            die[~wafer.inside(x, y)] = -1
        per_die = wf.bin_dies(dies, die, value, passing)
        points = pd.DataFrame({"x": x, "y": y, "value": value, "Die": die})
        summary: dict[str, Any] = {"Diameter (mm)": wafer.diameter, "Die (mm)": f"{width:g} × {height:g}",
                                   "Passing bins": ", ".join(str(b) for b in sorted(passing)),
                                   "Results": int(len(points)), **per_die.summary}
        if left_out := int((np.asarray(die) < 0).sum()):
            summary["Results on no whole die (left out)"] = left_out
        outside = int((np.hypot(per_die.dies["X"], per_die.dies["Y"]) > wafer.radius).sum())
        if outside:
            summary["Dies off the wafer (check die size and centre)"] = outside
        return WaferResult(source_name=name, wafer=wafer, points=points, dies=per_die.dies, grid=pd.DataFrame(),
                           zones=pd.DataFrame(), summary=summary, die_size=(width, height, offset_x, offset_y),
                           has_value=True, has_limits=False, tester_bins=True,
                           pass_bins=",".join(str(b) for b in sorted(passing)),
                           stack_bin=int(chosen) if (chosen := _limit(params.get("stack_bin"))) is not None else None,
                           reticle=(int(params.get("reticle_x") or 0), int(params.get("reticle_y") or 0)))

    #: The results being drawn: the Pareto is of all their wafers.
    _drawn: Sequence[Any] = ()

    def draw_report_panels(self, results: Sequence[Any]) -> None:
        """The wafers' panels, then one Pareto for all of them."""
        self._drawn = list(results)
        super().draw_report_panels(results)

    def _pareto_panels(self) -> list[tuple]:
        lot = [result for result in self._drawn if result.tester_bins]
        counts = wf.bin_counts([result.dies for result in lot])
        failing = counts[counts["Pass"] == 0]
        if failing.empty or not self.chart_enabled("chart_pareto"):
            return []
        table = self._name_tables(lot[0])["pareto"]
        self._repo.import_dataframe(failing, table_name=table, normalize_columns=False)
        sql = f'SELECT "Bin name" AS "X", "Dies" AS "Y" FROM {quote_identifier(table)}'
        return [("Pareto Chart", _("Failing bins"), "", _("Dies"), [(_("Dies"), sql, {"X": "x", "Y": "y"}, {})], {})]

    def resolve_target_axis_id(self, selected_axis_id: int, results: Sequence[Any]) -> int:
        """The maps are a figure of their own: nothing is added to the series' axis."""
        del results
        return selected_axis_id

    # ------------------------------------------------------------------
    # The tables and the figure
    # ------------------------------------------------------------------

    def _name_tables(self, result: WaferResult) -> dict[str, str]:
        if not result.tables:
            source = "".join(c if c.isalnum() else "_" for c in result.source_name)[:40]
            stem = self.output_stem() or f"Wafer_{source}"  # the Charts tab's Result name, when one is typed
            keys = ["points", "dies"] + (["grid"] if not result.grid.empty else [])
            keys += ["stack"] + (["pareto"] if result.tester_bins else [])  # the first wafer's are the lot's
            result.tables = {key: self._repo.free_table_name(f"{stem}_{key}") for key in keys}
        return result.tables

    def undo_tables(self, results: Sequence[Any]) -> list[str]:
        return [name for result in results for name in self._name_tables(result).values()]

    def _wafer_options(self, result: WaferResult, display: str, **more: Any) -> dict[str, Any]:
        width, height, offset_x, offset_y = result.die_size
        wafer = result.wafer
        return {"display": display, "diameter": wafer.diameter, "mark": wafer.mark, "mark_angle": wafer.mark_angle,
                "edge_exclusion": wafer.edge_exclusion, "die_width": width, "die_height": height,
                "die_offset_x": offset_x, "die_offset_y": offset_y, **more}

    def panels_of(self, result: WaferResult) -> list[tuple]:
        """The wafer's panels; after the last wafer's, those of all of them together."""
        panels = self._wafer_panels(result)
        if result is self._drawn[-1]:
            panels += self._stack_panels() + self._pareto_panels()
        return panels

    def _stacked(self, results: Sequence[Any]) -> tuple[pd.DataFrame, pd.DataFrame]:
        """The die places of two wafers or more stacked, and - with bins - the zones; empty frames for one."""
        if len(results) < 2:
            return pd.DataFrame(), pd.DataFrame()
        tables = [result.dies for result in results]
        first = results[0]
        if not first.tester_bins:
            return (wf.stacked_values(tables) if first.has_value else pd.DataFrame()), pd.DataFrame()
        places = wf.stacked_fails(tables, first.stack_bin)
        return places, wf.zone_rates(places, first.wafer.usable_radius, first.reticle)

    def _stack_panels(self) -> list[tuple]:
        places, _zones = self._stacked(self._drawn)
        if places.empty or not self.chart_enabled("chart_stacked"):
            return []
        first = self._drawn[0]
        table = self._name_tables(first)["stack"]
        self._repo.import_dataframe(places, table_name=table, normalize_columns=False)
        q = quote_identifier(table)

        def panel(column: str, title: str, label: str, cmap: str, flag: str = "") -> tuple:
            roles = {"x": "x", "y": "y", "value": "value", **({"flag": "flag"} if flag else {})}
            extra = f', "{flag}" AS flag' if flag else ""
            sql = f'SELECT "X" AS x, "Y" AS y, "{column}" AS value{extra} FROM {q}'
            return ("Wafer Map", title, "x (mm)", "y (mm)", [(title, sql, roles, {})],
                    self._wafer_options(first, "dies", colorbar_label=label, cmap=cmap))

        if first.tester_bins:
            return [panel("Share (%)", _("Stacked: failing share (outlined: more than chance)"), _("Share (%)"),
                          "Reds", "Systematic")]
        return [panel("Mean", _("Stacked: mean"), _("Mean"), "viridis"),
                panel("Std Dev", _("Stacked: std dev"), _("Std Dev"), "magma")]

    def _wafer_panels(self, result: WaferResult) -> list[tuple]:
        """The tables written, then the panels of the maps ticked in the Charts tab."""
        tables = self._name_tables(result)
        frames = {"points": result.points, "dies": result.dies, "grid": result.grid}
        for key, name in tables.items():
            if key not in frames:
                continue
            self._repo.import_dataframe(frames[key], table_name=name, normalize_columns=False)
        q = quote_identifier
        panels: list[tuple] = []
        label = result.source_name
        if result.tester_bins:
            if self.chart_enabled("chart_bins"):
                sql = f'SELECT "X" AS x, "Y" AS y, "Bin" AS value FROM {q(tables["dies"])}'
                panels.append(("Wafer Map", _("{name}: die bins").format(name=label), "x (mm)", "y (mm)",
                               [(label, sql, {"x": "x", "y": "y", "value": "value"}, {})],
                               self._wafer_options(result, "dies", bins=True, tester_bins=True,
                                                   pass_bins=result.pass_bins)))
            return panels
        if self.chart_enabled("chart_map"):
            if result.has_value and "grid" in tables:
                sql = f"SELECT x, y, value FROM {q(tables['grid'])}"
                panels.append(("Wafer Map", _("{name}: map").format(name=label), "x (mm)", "y (mm)",
                               [(label, sql, {"x": "x", "y": "y", "value": "value"}, {})],
                               self._wafer_options(result, "contour", colorbar_label=label)))
            elif result.has_value:  # too few sites, or all on one line: the sites themselves
                sql = f'SELECT x, y, value FROM {q(tables["points"])} WHERE "On wafer" = 1'
                panels.append(("Wafer Map", _("{name}: map").format(name=label), "x (mm)", "y (mm)",
                               [(label, sql, {"x": "x", "y": "y", "value": "value"}, {})],
                               self._wafer_options(result, "points", colorbar_label=label)))
            else:
                sql = f'SELECT x, y FROM {q(tables["points"])} WHERE "On wafer" = 1'
                panels.append(("Wafer Map", _("{name}: defects").format(name=label), "x (mm)", "y (mm)",
                               [(label, sql, {"x": "x", "y": "y"}, {"color": "#dc2626"})],
                               self._wafer_options(result, "points", markersize=3.0)))
        if self.chart_enabled("chart_dies"):
            column, title = ("Mean", _("{name}: die means")) if result.has_value else ("Count", _("{name}: defects per die"))
            sql = f'SELECT "X" AS x, "Y" AS y, "{column}" AS value FROM {q(tables["dies"])}'
            panels.append(("Wafer Map", title.format(name=label), "x (mm)", "y (mm)",
                           [(label, sql, {"x": "x", "y": "y", "value": "value"}, {})],
                           self._wafer_options(result, "dies", colorbar_label=_(column),
                                               cmap="viridis" if result.has_value else "Reds")))
        if self.chart_enabled("chart_bins") and result.has_value and result.has_limits:
            sql = f'SELECT "X" AS x, "Y" AS y, "Bin" AS value FROM {q(tables["dies"])}'
            panels.append(("Wafer Map", _("{name}: die bins").format(name=label), "x (mm)", "y (mm)",
                           [(label, sql, {"x": "x", "y": "y", "value": "value"}, {})],
                           self._wafer_options(result, "dies", bins=True)))
        return panels

    # ------------------------------------------------------------------
    # The report
    # ------------------------------------------------------------------

    def report_for(self, result: WaferResult) -> str:
        summary = report_html.summary_table(
            (_(key), str(value) if isinstance(value, str) else report_html.format_number(value))
            for key, value in result.summary.items())
        parts = [report_html.section(_("Summary"), summary)]
        if result.tester_bins:
            counts = wf.bin_counts([result.dies]).drop(columns=["Bin", "Pass"])
            parts.append(report_html.section(_("Die bins"), report_html.frame_table(counts, _, digits=4)))
            return report_html.section(result.source_name, "".join(parts))
        parts.append(report_html.section(_("Centre to edge"), report_html.frame_table(result.zones, _, digits=5)))
        if result.has_value and result.has_limits:
            counts = result.dies[result.dies["Bin"] != wf.BIN_EMPTY]["Bin name"].value_counts()
            parts.append(report_html.section(_("Die bins"), report_html.summary_table(
                (_(name), report_html.format_number(int(count), digits=0)) for name, count in counts.items())))
        return report_html.section(result.source_name, "".join(parts))

    def format_results(self, results: Sequence[Any]) -> str:
        if not results:
            return ""
        subtitle = ", ".join(result.source_name for result in results)
        sections = [self.report_for(result) for result in results]
        lot = [result for result in results if result.tester_bins]
        if len(lot) > 1:
            rows = [(r.source_name, r.summary["Dies tested"], r.summary["Dies passing"], r.summary["Yield (%)"])
                    for r in lot]
            tested, good = sum(row[1] for row in rows), sum(row[2] for row in rows)
            rows.append((_("All wafers"), tested, good, 100 * good / tested if tested else float("nan")))
            yields = pd.DataFrame(rows, columns=["Wafer", "Dies tested", "Dies passing", "Yield (%)"])
            sections.insert(0, report_html.section(_("Yield by wafer"), report_html.frame_table(yields, _, digits=4)))
        places, zones = self._stacked(results)
        if lot and not places.empty:
            worst = places[places["Systematic"] == 1].sort_values("p (corrected)").head(20)
            body = report_html.frame_table(zones, _, digits=4)
            if worst.empty:
                body += f"<p>{_('No die place fails more often than chance explains.')}</p>"
            else:
                body += report_html.frame_table(worst[["Column", "Row", "Wafers", "Fails", "p (corrected)"]], _,
                                                digits=4)
            sections.insert(min(1, len(sections)), report_html.section(_("Stacked wafers"), body))
        return self.results_document(subtitle, *sections)

    def how_to_read(self, results: Sequence[Any]) -> list[str]:
        """The yield inside the limits, or the yield the defect density predicts."""
        if not results:
            return []
        summary = results[0].summary
        if results[0].tester_bins and len(results) > 1:
            return []  # the table by wafer says it; one wafer's yield would read as the lot's
        if "Yield (%)" in summary:
            line = reading_guide.wafer_yield(summary["Yield (%)"], kind="yield",
                                             dies=summary.get("Dies measured", summary.get("Dies tested")))
        else:
            line = reading_guide.wafer_yield(summary.get("Poisson yield exp(-D A) (%)"), dies=summary.get("Dies"),
                                             kind="poisson")
        return [line] if line else []
