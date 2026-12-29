"""Demo: every analysis of the materials science pack, in one project.

One figure for each analysis, made by the analysis itself: the pack's dialog is
driven as a person would drive it and pressed OK, so the chart, the result
tables and the report in the figure's notes are what the application produced.
Two of the tables are fitted with the pack's models in Fit Curve.

All the data were measured and published: ``dev.demo.fetch_materials_data`` holds
the sources and writes the files.

The tables are the files of "user/Sample Files/materials". The pack must be
installed. Run ``python -m dev.demo.demo_materials`` to rebuild
``dev/packs/materials/demo/Materials - Analyses.dhub``.
"""
from __future__ import annotations

import html
import json
import os
import re
import shutil
import tempfile
from collections.abc import Mapping
from pathlib import Path
from typing import Any

import pandas as pd

from app.data.demos import REPO_ROOT, DemoProject
from app.data.sqlite_repo import SqliteRepo
from dev.demo.fetch_materials_data import SOURCE_NOTES

FOLDER = REPO_ROOT / "dev" / "packs" / "materials" / "demo"
SAMPLES = REPO_ROOT / "user" / "Sample Files" / "materials"

DEMO = DemoProject(
    file_name="Materials - Analyses", figures=(), folder=FOLDER, category="Scientific Packs", preview="Tensile",
    summary=("Every analysis of the materials science pack, each with its chart and report: XRD, tensile test, "
             "Tauc plot, impedance, nanoindentation, Hall, Kissinger, BET, a Debye and a Sellmeier fit. "
             "The data are measurements from the literature, with their sources."),
)

#: Figure name, table (and its CSV file), dialog, roles, parameters.
ANALYSES: tuple[tuple[str, str, str, dict[str, str], dict[str, Any]], ...] = (
    ("01 · XRD - Williamson-Hall on ceria", "xrd_peaks", "xrd_dialog:XrdDialog",
     {"position": "two_theta", "width": "fwhm", "instrument": "fwhm_standard"}, {"task": "size"}),
    ("02 · Tensile test - S355 steel", "tensile_test", "tensile_test_dialog:TensileTestDialog",
     {"x": "strain_percent", "y": "stress"}, {}),
    ("03 · Tauc plot - band gap of anatase", "tauc_uv_vis", "tauc_dialog:TaucDialog",
     {"x": "wavelength", "y": "reflectance"}, {"kind": "reflectance", "transition": "indirect"}),
    ("04 · Impedance - battery cell", "impedance_spectrum", "impedance_dialog:ImpedanceDialog",
     {"frequency": "frequency", "real": "z_real", "imaginary": "z_imag"}, {"circuit": "R-(R||CPE)-(R||CPE)"}),
    ("05 · Nanoindentation - fused silica", "nanoindentation", "nanoindentation_dialog:NanoindentationDialog",
     {"depth": "depth", "load": "load"}, {"poisson": 0.18}),
    ("06 · Hall effect - two-dimensional electron gas", "hall_measurement", "hall_dialog:HallDialog",
     {"field": "field", "voltage": "voltage"}, {"current": 5e-4, "thickness": 0.0}),
    ("07 · Kissinger - a metallic glass", "kissinger_dsc", "kissinger_dialog:KissingerDialog",
     {"rate": "rate", "peak": "peak_K"}, {"unit": "K"}),
    ("08 · BET - silica", "bet_isotherm", "bet_surface_dialog:BetSurfaceDialog",
     {"pressure": "pressure", "volume": "volume"}, {"high": 0.20}),
)

#: What the published values and the figure's have to be read with.
REMARKS = {
    "xrd_peaks": "The instrument's width is the standard's, peak by peak, taken off as a Gaussian's.",
    "tauc_uv_vis": "Read as an indirect gap from the Kubelka-Munk transform of the reflectance.",
    "impedance_spectrum": "The points at high frequency with Z'' above zero are the cables' inductance: left out.",
    "nanoindentation": "Read here from the unloading with an ideal Berkovich area (24.5 h²): a few percent below the "
                       "published values, which use the tip's calibrated area.",
    "hall_measurement": "The article's data give no thickness: the sheet density alone. The gas is one of "
                        "electrons: a raw voltage's sign follows the wiring, so \"holes\" here says nothing.",
    "bet_isotherm": "Fitted up to p/p0 = 0.20, below where v (1 - p/p0) stops rising.",
    "copper_heat_capacity": "The Debye model gives Cv, so it is fitted to Cv and not to the measured Cp, which also "
                            "holds the work of expansion. n is held at 1 (one atom a formula).",
    "silica_dispersion": "Measured indices, not values of a published formula.",
}

#: Figure name, table, x, y, x label, y label, x fitted up to, the pack's model, parameters held, Fit Curve's Extend
#: (%), the x axis' limits.
FITS = (
    ("09 · Debye fit - heat capacity of copper", "copper_heat_capacity", "T", "Cv", "T (K)", "Cv (J/(mol K))",
     None, "Debye heat capacity", {"n": 1.0}, 0.0, None),
    ("10 · Sellmeier fit - fused quartz at 24 °C", "silica_dispersion", "wavelength_um", "n", "λ (µm)", "n",
     None, "Sellmeier (two terms)", {}, 0.0, None),
)


def _source(table: str) -> str:
    """Where *table* comes from, as the head of its figure's notes."""
    text = re.sub(r"(https?://[^\s,;)]+[^\s,;).])", r"<a href='\1'>\1</a>", html.escape(SOURCE_NOTES[table], quote=False))
    remark = html.escape(REMARKS.get(table, ""), quote=False)
    return f"<p><b>Data:</b> {text}</p>" + (f"<p>{remark}</p>" if remark else "")


def _press_ok(dialog: Any) -> None:
    from dev.demo.demo_operations import _wait_for_background

    dialog.ok()
    _wait_for_background(dialog)


def _analyse(repo: SqliteRepo, table: str, dialog_path: str, roles: Mapping[str, str],
             params: Mapping[str, Any]) -> int:
    """Run one analysis of the pack on *table*; the figure it drew."""
    from dev.demo.demo_operations import _dialog_class

    dialog = _dialog_class(dialog_path)(repo=repo, table=table)
    try:
        dialog.roles_widget.set_casting({role: [column] for role, column in roles.items()})
        if params:
            dialog._parameter_form_spec.set_values(dict(params))
        _press_ok(dialog)
        if not dialog.created_figure_ids:
            raise RuntimeError(f"{dialog_path} drew no figure: {dialog.problems()}")
        return int(dialog.created_figure_ids[-1])
    finally:
        dialog.close()


def _fit(repo: SqliteRepo, table: str, x: str, y: str, x_label: str, y_label: str, up_to: float | None,
         model: str, held: Mapping[str, float], extend: float, limits: tuple[float, float] | None) -> int:
    """A chart of *table* with the pack's *model* fitted to it in Fit Curve (up to *up_to*); the figure."""
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QTableWidgetItem

    from app.data_operations.fit_dialog import SeriesFitDialog

    figure_id = int(repo.create_figure_descriptor(name=table, nrows=1, ncols=1, options={}))
    axis_id = int(repo.create_axis_descriptor(
        figure_id=figure_id, axis_index=0, chart_type="Scatter Plot", title=model, x_label=x_label, y_label=y_label,
        options={} if limits is None else {"xlim": list(limits)}))
    parts = [("Data", "")] if up_to is None else [
        ("Data, fitted", f' AND "{x}" <= {up_to}'), ("Data, not fitted", f' AND "{x}" > {up_to}')]
    for index, (label, where) in enumerate(parts):
        repo.create_series_descriptor(
            axis_id=axis_id, series_index=index, name=label, roles={"x": "x", "y": "y"},
            sql_query=f'SELECT "{x}" AS x, "{y}" AS y, "_id" FROM "{table}" WHERE "Hide" = 0{where} ORDER BY "{x}"',
            style={"marker": "o", "markersize": 5, "linestyle": "none"})

    reports: list[str] = []
    dialog = SeriesFitDialog(repo=repo, figure_id=figure_id, parent=None)
    try:
        dialog.results_published.connect(reports.append)
        listed = dialog.series_selector.series_list
        for row in range(listed.count()):  # the first series alone: the points fitted
            listed.item(row).setCheckState(Qt.CheckState.Unchecked if row else Qt.CheckState.Checked)
        if not dialog.select_model(model):
            raise RuntimeError(f"{model} is not in Fit Curve's list")
        for name, value in held.items():
            row = dialog._param_names.index(name)
            dialog._params_table.setItem(row, 1, QTableWidgetItem(str(value)))
            dialog._get_fix_checkbox(row).setChecked(True)
        dialog.chart_form.set_values({"curve_extend": extend})
        dialog.evaluate(dialog._after_fit, background=False, optimise=True)
        _press_ok(dialog)
    finally:
        dialog.close()
    if not reports:
        raise RuntimeError(f"Fit Curve gave no report for {model}")
    options = repo.get_figure_options(figure_id)
    options["view"] = {**(options.get("view") or {}), "resize_mode": "FIT", "notes_html": "<hr>".join(reports),
                       "notes_split": [520, 300]}
    repo.set_figure_options(figure_id, options)
    return figure_id


def build_materials_demo(directory: Path = FOLDER) -> Path:
    """Write the materials demo into *directory* and return its path."""
    from PySide6.QtWidgets import QApplication, QMessageBox

    from app.utils import config, packs

    app = QApplication.instance() or QApplication([])
    real_exec = QMessageBox.exec
    QMessageBox.exec = lambda box, *a, **k: (  # type: ignore[method-assign]
        print("Message not shown:", html.unescape(box.text())) or QMessageBox.StandardButton.Yes)
    real_user_config = config.USER_CONFIG_PATH
    # A copy, not an empty file: the packs switched on are read from it, and an empty one takes them out of app/.
    config.USER_CONFIG_PATH = Path(tempfile.mkdtemp(prefix="chartlibre-demo-")) / "user.json"
    if real_user_config.is_file():
        shutil.copy2(real_user_config, config.USER_CONFIG_PATH)
    try:
        # Without what the dialogs remember of the last use: the demo shows their defaults.
        state = json.loads(config.USER_CONFIG_PATH.read_text(encoding="utf-8")) if config.USER_CONFIG_PATH.is_file() else {}
        for key in ["SeriesFitDialog", *(entry[2].split(":")[1] for entry in ANALYSES)]:
            state.pop(key, None)
            state.get("dialog_state", {}).pop(key, None)
        config.USER_CONFIG_PATH.write_text(json.dumps(state), encoding="utf-8")
        packs.set_switched_on("materials", True)
        packs.sync()  # installed, and its own modules on the path, as at the application's start
        path = Path(directory) / DEMO.path_name
        for suffix in ("", "-wal", "-shm", ".undo.db"):
            Path(f"{path}{suffix}").unlink(missing_ok=True)
        repo = SqliteRepo(db_path=path)
        for table in [entry[1] for entry in ANALYSES] + [entry[1] for entry in FITS]:
            repo.import_dataframe(pd.read_csv(SAMPLES / f"{table}.csv"), table_name=table, normalize_columns=False)
        figures = [(name, _analyse(repo, table, dialog, roles, params))
                   for name, table, dialog, roles, params in ANALYSES]
        figures += [(name, _fit(repo, *rest)) for name, *rest in FITS]
        name_table = {entry[0]: entry[1] for entry in (*ANALYSES, *FITS)}
        for name, figure_id in figures:
            figure = repo.load_figure_descriptor(figure_id)
            options = repo.get_figure_options(figure_id)
            view = options.setdefault("view", {})
            view["notes_html"] = _source(name_table[name]) + (view.get("notes_html") or "")
            repo.set_figure_properties(figure_id, figure.nrows, figure.ncols, name, options)
        repo.close()
        Path(f"{path}.undo.db").unlink(missing_ok=True)
        return path
    finally:
        config.USER_CONFIG_PATH = real_user_config
        QMessageBox.exec = real_exec  # type: ignore[method-assign]
        del app


if __name__ == "__main__":
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from dev.demo.build_demos import describe_demo

    built = build_materials_demo()
    describe_demo(DEMO, built)
    print(built)
