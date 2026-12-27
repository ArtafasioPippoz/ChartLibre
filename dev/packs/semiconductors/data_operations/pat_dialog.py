"""Part Average Testing (Quality and Process): the good dies an automotive screen would still reject.

Cast the parametric tests and, for the map and the neighbourhood rule, each die's column and row; the wafer
and the tester's pass column are optional. Limits per wafer (dynamic PAT) are written to a table of the
project, "PAT limits", which a later run can apply as they are (static PAT). The result is a copy of the table
with the verdict beside it: the tester's own columns are not touched. The engine is app.analysis.pat.
"""
from __future__ import annotations

from collections.abc import Mapping
from typing import Any, ClassVar

import numpy as np
import pandas as pd

from app import SVG
from app.analysis import pat
from app.analysis import wafer as wf
from app.plugin_api.data_operations.column_roles import (
    CONTINUOUS,
    NOMINAL,
    ORDINAL,
    ColumnCasting,
    ColumnRole,
)
from app.plugin_api.data_operations.parameter_spec import ChoiceParam, FloatParam, IntParam, TextParam
from app.plugin_api.data_operations.roles_base import RolesOperationDialogBase
from app.utils import report_html
from app.utils.i18n import _

#: The project's table of static limits.
LIMITS_TABLE = "PAT limits"
_ANY = (CONTINUOUS, ORDINAL, NOMINAL)


class PatDialog(RolesOperationDialogBase):
    Name = "Part Average Testing"
    Description = ("Screen good dies far from their population (AEC-Q001 robust limits, per wafer or saved) and "
                   "good dies in a bad neighbourhood; yield before and after, and the map.")
    Category = "Quality and Process"
    Order = 31
    Icon = SVG.WAFER_MAP
    Keywords: str = ("pat part average testing aec q001 outlier die screening gdbn good die bad neighbourhood "
                     "semiconductor semiconduttori automotive scarto die anomali collaudo")
    Goals: ClassVar[list[str]] = ["anomalies", "process"]

    ROLES = (
        ColumnRole("response", "Tests", "The parametric results to screen.", kinds=(CONTINUOUS, ORDINAL),
                   minimum=1),
        ColumnRole("x", "Die column", "The die's column index: for the map and the neighbourhood.", kinds=_ANY,
                   maximum=1),
        ColumnRole("y", "Die row", "The die's row index.", kinds=_ANY, maximum=1),
        ColumnRole("wafer", "Wafer", "Limits and neighbours are taken wafer by wafer.", kinds=_ANY, maximum=1),
        ColumnRole("passed", "Pass", "1 for a die the tester passed, 0 for a failed one.", kinds=_ANY, maximum=1),
    )
    PARAMETERS_TAB = "PAT"
    PARAMS = (
        ChoiceParam("limits", "Limits", choices=(("Each wafer's own (dynamic)", "dynamic"),
                                                 ("The project's saved ones (static)", "static")),
                    tooltip=f"Static limits are read from the table {LIMITS_TABLE}."),
        FloatParam("k", "k (robust sigmas)", default_value=6.0, minimum=1.0, maximum=20.0, decimals=1,
                   tooltip="The limits are the median +/- k robust sigma (IQR / 1.35)."),
        TextParam("specification", "Specification table", placeholder="none",
                  tooltip="A table with Number, Name, Low limit, High limit (an STDF file's Tests): PAT limits "
                          "are never wider."),
        IntParam("neighbours", "Bad neighbours (GDBN)", default_value=4, minimum=0, maximum=8,
                 tooltip="Reject a good die with at least this many tester fails among its 8 neighbours; 0: off."),
        ChoiceParam("diameter", "Wafer diameter", choices=tuple((f"{d} mm", str(d)) for d in wf.DIAMETERS),
                    default_value="300", tooltip="For the map."),
        FloatParam("die_width", "Die width", default_value=0.0, minimum=0.0, maximum=500.0, decimals=2,
                   tooltip="mm, for the map; 0: sized so that the tested dies fill the wafer."),
        FloatParam("die_height", "Die height", default_value=0.0, minimum=0.0, maximum=500.0, decimals=2,
                   tooltip="mm; 0: as the width, or sized to the wafer."),
    )

    def default_casting(self, table: str, frame: pd.DataFrame) -> tuple[dict[str, list[str]], dict[str, str]]:
        """A tester's table (the STDF import's columns) comes cast."""
        del table
        columns = [str(column) for column in frame.columns]
        if "Die X" not in columns or "Die Y" not in columns:
            return {}, {}
        roles = {"x": ["Die X"], "y": ["Die Y"]}
        if "Wafer" in columns:
            roles["wafer"] = ["Wafer"]
        if "Pass" in columns:
            roles["passed"] = ["Pass"]
        start = columns.index("Retest") + 1 if "Retest" in columns else len(columns)
        # A functional test (0 or 1) has nothing to screen.
        roles["response"] = [c for c in columns[start:]
                             if pd.to_numeric(frame[c], errors="coerce").nunique() > 2]
        return roles, {column: CONTINUOUS for column in roles["response"]}

    def _specification(self, table: str, tests: list[str]) -> dict[str, tuple[float, float]]:
        """Each cast test's specification, matched by "<number> <name>", the name or the number."""
        frame = self._repo.query_df(f"SELECT * FROM {self.quoted(table)}")
        found: dict[str, tuple[float, float]] = {}
        for row in frame.to_dict("records"):
            number, name = str(row.get("Number", "")).strip(), str(row.get("Name", "")).strip()
            for test in tests:
                if test in (f"{number} {name}".strip(), name, number):
                    low, high = pd.to_numeric(pd.Series([row.get("Low limit"), row.get("High limit")]),
                                              errors="coerce")
                    found[test] = (float(low), float(high))
        return found

    def compute_inputs(self, params: Mapping[str, Any], tests: list[str]) -> tuple[dict, dict | None]:
        """The specification and, for static PAT, the saved limits: read on the GUI thread."""
        table = str(params.get("specification") or "").strip()
        specification = self._specification(table, tests) if table else {}
        saved = None
        if params.get("limits") == "static":
            if LIMITS_TABLE not in [str(n) for n in self._repo.list_user_tables()["Table"]]:
                raise ValueError(f"There is no table {LIMITS_TABLE}: run once with each wafer's own limits and "
                                 "press OK.")
            frame = self._repo.query_df(f"SELECT * FROM {self.quoted(LIMITS_TABLE)}")
            saved = {str(r["Test"]): (float(r["Low"]), float(r["High"])) for r in frame.to_dict("records")}
        return specification, saved

    def _run_operation(self, *, commit: bool, then: Any = None) -> bool:
        try:
            self._read = self.compute_inputs(self.parameter_values(), self.columns("response"))
        except Exception as exc:
            self.show_failure(exc)
            if then is not None:
                then(False)
            return False
        return super()._run_operation(commit=commit, then=then)

    def compute(self, frame: pd.DataFrame, casting: ColumnCasting, params: Mapping[str, Any], model: str) -> Any:
        del model

        def one(role: str) -> str:
            columns = casting.columns(role)
            return columns[0] if columns else ""

        tests, x, y, wafer = casting.columns("response"), one("x"), one("y"), one("wafer")
        specification, saved = self._read
        screening = pat.screen(frame, tests, wafer=wafer, x=x, y=y, passed=one("passed"),
                               k=float(params.get("k", 6.0)), neighbours=int(params.get("neighbours", 0) or 0),
                               specification=specification, saved=saved)
        out = frame.copy()
        out["PAT"] = [pat.VERDICTS.get(int(v), "") if np.isfinite(v) else "Retested" for v in screening.verdict]
        out["PAT tests"] = screening.reasons
        out["PAT code"] = screening.verdict
        groups = frame[wafer].astype(str).to_numpy() if wafer else np.full(len(frame), str(self.table))
        return {"screening": screening, "table": out, "yields": pat.yields(screening.verdict, groups),
                "wafer": wafer, "x": x, "y": y, "params": dict(params)}

    def report_body(self, result: dict[str, Any]) -> str:
        screening = result["screening"]
        blocks = [report_html.section(_("Yield before and after"), self.report_table(result["yields"], digits=4))]
        if not screening.limits.empty:
            limits = screening.limits.dropna(axis=1, how="all")
            blocks.append(report_html.section(_("Limits"), self.report_table(limits, digits=5)))
        blocks.extend(f"<p>{_(note)}</p>" for note in screening.notes)
        return "".join(blocks)

    def apply_results(self, result: dict[str, Any]) -> list[dict[str, Any]]:
        frames = {"pat": result["table"]}
        static = result["params"].get("limits") == "static"
        saves = not static and not result["screening"].limits.empty
        if saves:
            self.snapshot_for_undo([LIMITS_TABLE])
        name = self.write_result_tables(frames)["pat"]
        written = [{"table": name}]
        if saves:
            # One limit a test for later data: the median over the wafers of their limits.
            limits = result["screening"].limits.groupby("Test", as_index=False, sort=False)[["Low", "High"]].median()
            self._repo.import_dataframe(limits, table_name=LIMITS_TABLE, normalize_columns=False)
            written.append({"table": LIMITS_TABLE})
        return self.draw_report(result, str(self.table), self._maps(result, name), written=written)

    @staticmethod
    def _die_size(column: np.ndarray, row: np.ndarray, params: Mapping[str, Any]) -> tuple[float, float]:
        """The die's size as given; without one, a square die with which every tested die is on the wafer."""
        width, height = float(params.get("die_width") or 0.0), float(params.get("die_height") or 0.0)
        if width > 0:
            return width, height or width
        reach = np.hypot(np.abs(column - (column.min() + column.max()) / 2) + 0.5,
                         np.abs(row - (row.min() + row.max()) / 2) + 0.5).max()
        size = round(0.475 * float(params.get("diameter") or 300) / float(reach), 3)
        return size, height or size

    def _maps(self, result: dict[str, Any], table: str) -> list[tuple]:
        """One map for each wafer, its dies coloured by their verdict."""
        x, y, wafer, params = result["x"], result["y"], result["wafer"], result["params"]
        if not (x and y):
            return []
        dies = result["table"].dropna(subset=[x, y, "PAT code"])
        width, height = self._die_size(dies[x].to_numpy(float), dies[y].to_numpy(float), params)
        names = "; ".join(f"{code}={_(text)}" for code, text in pat.VERDICTS.items())
        groups = dies[wafer].astype(str) if wafer else pd.Series("", index=dies.index)
        panels: list[tuple] = []
        for index, group in enumerate(pd.unique(groups)):
            part = dies[groups == group]
            column, row = part[x].to_numpy(float), part[y].to_numpy(float)
            px, py = wf.index_to_mm(column, row, width, height)
            placed = pd.DataFrame({"X": px, "Y": py, "Code": part["PAT code"].to_numpy(int)})
            name = self.analysis_table_name(f"map{index + 1}")
            self.snapshot_for_undo([name])
            self._repo.import_dataframe(placed, table_name=name, normalize_columns=False)
            sql = f'SELECT "X" AS x, "Y" AS y, "Code" AS value FROM {self.quoted(name)}'
            options = {"display": "dies", "diameter": float(params.get("diameter") or 300), "die_width": width,
                       "die_height": height, "die_offset_x": float(px[0] - round(px[0] / width) * width),
                       "die_offset_y": float(py[0] - round(py[0] / height) * height), "bins": True,
                       "tester_bins": True, "pass_bins": str(pat.GOOD), "bin_names": names}
            title = _("{name}: screening").format(name=group or self.table)
            panels.append(("Wafer Map", title, "x (mm)", "y (mm)",
                           [(title, sql, {"x": "x", "y": "y", "value": "value"}, {})], options))
        return panels
