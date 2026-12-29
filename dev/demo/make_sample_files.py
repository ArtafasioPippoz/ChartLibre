"""Write "user/Sample Files/formats/": one small invented file for each format ChartLibre imports.

    python -m dev.demo.make_sample_files

The CSV and Excel files of the demos sit in "user/Sample Files/" itself, the STDF and KLARF ones in "wafer test/"
(dev.demo.make_wafer_samples). No free writer exists for .xls, .xlsb and .sas7bdat: they have no sample.
Needs the data_formats, instruments, materials and statistics_files packs' packages.
"""
from __future__ import annotations

import datetime as dt
import sqlite3
from pathlib import Path

import numpy as np
import pandas as pd

FOLDER = Path(__file__).resolve().parents[2] / "user" / "Sample Files" / "formats"


def _table() -> pd.DataFrame:
    """Twelve parts: a length and a mass on two machines."""
    rng = np.random.default_rng(3)
    length = np.round(rng.normal(25.0, 0.05, 12), 3)
    return pd.DataFrame({"part": np.arange(1, 13), "machine": ["A", "B"] * 6, "length_mm": length,
                         "mass_g": np.round(length * 0.4 + rng.normal(0, 0.01, 12), 3)})


def _text(folder: Path, name: str, lines: list[str]) -> None:
    (folder / name).write_text("\n".join(lines) + "\n", encoding="utf-8")


def tables(folder: Path) -> None:
    import netCDF4
    import pyarrow.feather as feather
    import pyreadr
    import pyreadstat

    frame = _table()
    frame.to_csv(folder / "parts.tsv", sep="\t", index=False)
    frame.to_csv(folder / "parts.txt", sep=";", index=False)
    frame.to_excel(folder / "parts.xlsm", index=False)
    frame.to_excel(folder / "parts.ods", index=False, engine="odf")
    frame.to_json(folder / "parts.json", orient="records", indent=1)
    frame.to_xml(folder / "parts.xml", index=False, parser="etree")
    frame.to_parquet(folder / "parts.parquet", index=False)
    feather.write_feather(frame, str(folder / "parts.feather"))
    frame.to_stata(folder / "parts.dta", write_index=False)
    pyreadstat.write_sav(frame, str(folder / "parts.sav"))
    pyreadstat.write_xport(frame.rename(columns={"length_mm": "length", "mass_g": "mass"}), str(folder / "parts.xpt"), table_name="PARTS", file_format_version=5)
    pyreadr.write_rds(str(folder / "parts.rds"), frame)
    database = folder / "parts.sqlite"
    database.unlink(missing_ok=True)
    connection = sqlite3.connect(database)
    frame.to_sql("parts", connection, index=False)
    connection.close()
    with netCDF4.Dataset(folder / "temperature.nc", "w") as nc:
        nc.createDimension("time", 24)
        time = nc.createVariable("time", "f8", ("time",))
        time.units = "hours since 2026-01-01"
        time[:] = np.arange(24)
        temperature = nc.createVariable("temperature", "f4", ("time",))
        temperature.units = "degC"
        temperature[:] = np.round(12 + 6 * np.sin((np.arange(24) - 9) * np.pi / 12), 2)


def signals(folder: Path) -> None:
    from nptdms import ChannelObject, TdmsWriter
    from scipy.io import savemat, wavfile

    t = np.arange(400) / 8000.0
    wave = np.sin(2 * np.pi * 220 * t)
    savemat(folder / "signal.mat", {"time": t, "signal": wave})
    wavfile.write(folder / "tone.wav", 8000, (wave * 20000).astype(np.int16))
    with TdmsWriter(folder / "signal.tdms") as writer:
        writer.write_segment([ChannelObject("Bench", "Time", t), ChannelObject("Bench", "Voltage", wave)])

    frequency = np.linspace(1e8, 3e9, 30)
    _text(folder, "filter.s2p", ["! Invented low-pass filter", "# HZ S MA R 50"] + [
        " ".join(f"{v:.6g}" for v in (f, 0.1, -20, g, -90 * f / 1e9, g, -90 * f / 1e9, 0.1, -20))
        for f, g in zip(frequency, 1 / np.sqrt(1 + (frequency / 1e9) ** 6), strict=True)])
    ms = np.linspace(0, 5e-3, 50)
    _text(folder, "rc_step.raw", ["Title: RC step (invented)", "Plotname: Transient Analysis", "Flags: real",
                                  "No. Variables: 2", "No. Points: 50", "Variables:", "\t0\ttime\ttime",
                                  "\t1\tV(out)\tvoltage", "Values:"]
          + [f"{i}\t{x:.6e}\n\t{1 - np.exp(-x / 1e-3):.6e}" for i, x in enumerate(ms)])
    _text(folder, "counter.vcd", ["$timescale 1 ns $end", "$scope module top $end", "$var wire 1 ! clk $end",
                                  "$var wire 4 # count $end", "$upscope $end", "$enddefinitions $end"]
          + [f"#{5 * i}\n{i % 2}!\nb{i // 2 % 16:b} #" for i in range(32)])
    _text(folder, "measurement.lvm", ["LabVIEW Measurement", "Separator\tTab", "Decimal_Separator\t.",
                                      "***End_of_Header***", "", "Channels\t1", "***End_of_Header***",
                                      "X_Value\tVoltage\tComment"]
          + [f"{i * 0.1:.2f}\t{np.sin(i / 3):.5f}" for i in range(40)])


def instruments(folder: Path) -> None:
    wavenumber = np.linspace(400, 4000, 91)
    absorbance = np.exp(-(((wavenumber - 1700) / 60) ** 2)) + 0.5 * np.exp(-(((wavenumber - 2900) / 90) ** 2))
    _text(folder, "spectrum.jdx", ["##TITLE=Invented IR spectrum", "##JCAMP-DX=4.24", "##XUNITS=1/CM",
                                   "##YUNITS=ABSORBANCE", "##XYPOINTS=(XY..XY)"]
          + [f"{x:.1f}, {y:.5f}" for x, y in zip(wavenumber, absorbance, strict=True)] + ["##END="])
    angle = np.linspace(20, 80, 301)
    counts = np.round(40 + sum(h * np.exp(-(((angle - p) / 0.15) ** 2))
                               for p, h in ((28.44, 1000), (47.30, 550), (56.12, 300)))).astype(int)
    _text(folder, "silicon.xy", [f"{a:.2f} {c}" for a, c in zip(angle, counts, strict=True)])
    _text(folder, "silicon.xrdml", [
        '<?xml version="1.0" encoding="UTF-8"?>', "<xrdMeasurements><xrdMeasurement><scan><dataPoints>",
        '<positions axis="2Theta"><startPosition>20</startPosition><endPosition>80</endPosition></positions>',
        f'<intensities unit="counts">{" ".join(map(str, counts))}</intensities>',
        "</dataPoints></scan></xrdMeasurement></xrdMeasurements>"])
    start = dt.datetime(2026, 5, 1, 8, 0)
    _text(folder, "walk.gpx", ['<?xml version="1.0"?>', '<gpx version="1.1" creator="ChartLibre sample">',
                               "<trk><trkseg>"]
          + [f'<trkpt lat="{45.07 + i * 4e-4:.5f}" lon="{7.69 + 3e-4 * np.sin(i / 4) + i * 2e-4:.5f}">'
             f"<ele>{240 + i * 0.8:.1f}</ele><time>{(start + dt.timedelta(minutes=i)).isoformat()}Z</time></trkpt>"
             for i in range(30)] + ["</trkseg></trk></gpx>"])

    def column(tag: str, name: str, values: list[float]) -> str:
        data = "".join(f"<d>{v}</d>" for v in values)
        return f"<{tag}><Title>{name}</Title><Subcolumn>{data}</Subcolumn></{tag}>"

    _text(folder, "dose_response.pzfx", [
        '<?xml version="1.0" encoding="UTF-8"?>', "<GraphPadPrismFile>", '<Table ID="Table0">',
        "<Title>Dose response</Title>", column("XColumn", "Dose", [1, 3, 10, 30, 100]),
        column("YColumn", "Control", [2, 4, 9, 15, 18]), column("YColumn", "Treated", [3, 9, 22, 35, 41]),
        "</Table>", "</GraphPadPrismFile>"])


#: Folder by kind of analysis -> file -> (demo project, its table). The demos' own data, as CSV.
ROOT = FOLDER.parent
BY_ANALYSIS: dict[str, dict[str, tuple[str, str]]] = {
    "semiconductors": {
        "film_thickness": ("Wafer maps", "film_thickness"), "sheet_resistance": ("Wafer maps", "sheet_resistance"),
        "particle_scan": ("Wafer maps", "particle_scan"), "line_width": ("Wafer maps", "line_width"),
        "die_bins": ("Wafer test - bin maps", "lot_A17_W01"),
        "tester_lot": ("Wafer test - part average", "lot_A17"),
        "tester_lot_limits": ("Wafer test - part average", "lot_A17_tests"),
    },
    "materials": {name: ("Analyses", name) for name in (
        "bet_isotherm", "copper_heat_capacity", "silica_dispersion", "hall_measurement", "impedance_spectrum",
        "kissinger_dsc", "nanoindentation", "tauc_uv_vis", "tensile_test", "xrd_peaks")},
    "quality": {
        "control_chart_filling": ("Advanced SPC", "filling"), "filling_events": ("Advanced SPC", "filling events"),
        "gauge_study": ("Quality - a gauge", "gauge_study"), "roughness": ("Quality - a gauge", "roughness"),
        "attribute_counts": ("Quality and spectroscopy", "attribute_chart_counts"),
        "defect_causes": ("Quality and spectroscopy", "defect_causes"),
        "oven_thickness": ("SPC troubleshooting", "oven thickness"),
    },
    "design of experiments": {"box_behnken_reaction": ("Designed experiment", "Reaction_DOE")},
    "medicine": {
        "survival_leukaemia": ("Diagnostic plots", "leukaemia_6mp"),
        "forest_bcg_trials": ("Diagnostic plots", "bcg_trials"),
    },
    "signal": {
        "baseline_spectrum": ("Quality and spectroscopy", "baseline_spectrum"),
        "noisy_signal": ("Random data", "clean_signal"), "chirp": ("Time, trees", "chirp_signal"),
        "sunspots": ("Signal - the Keeling", "sunspots_monthly"),
    },
    "time series": {
        "nile_flow": ("Time series", "nile_flow"), "air_passengers": ("Time series", "air_passengers"),
        "co2_mauna_loa": ("Signal - the Keeling", "co2_mauna_loa"),
    },
    "multivariate": {"penguins": ("Groups", "penguins")},
    "vector fields": {"vortex": ("Quality - a gauge", "vortex")},
    "meteorology": {"wind": ("Time, trees", "wind_observations")},
    "calibration and fitting": {
        "sparse_calibration": ("Sparse calibration", "sparse_calibration"), "dlvo_force_curve": ("DLVO", "dlvo_curve"),
    },
}


def _demo(title: str) -> Path:
    """The one demo project, shipped or a pack's, whose name starts with *title* (a pack's: after its own)."""
    project = ROOT.parent
    found = [path for path in [*project.glob("app/demo/*.dhub"), *project.glob("dev/packs/*/demo/*.dhub")]
             if path.stem.removeprefix("Materials - ").startswith(title)]
    if len(found) != 1:
        raise FileNotFoundError(f"{len(found)} demo projects start with {title!r}")
    return found[0]


def by_analysis(root: Path) -> None:
    for folder, files in BY_ANALYSIS.items():
        (root / folder).mkdir(parents=True, exist_ok=True)
        for name, (title, table) in files.items():
            connection = sqlite3.connect(f"{_demo(title).as_uri()}?mode=ro", uri=True)
            frame = pd.read_sql(f'SELECT * FROM "{table}"', connection)
            connection.close()
            frame = frame.drop(columns=["_id", "Selected", "Hide"], errors="ignore")
            frame.to_csv(root / folder / f"{name}.csv", index=False)


def statistics_examples(root: Path) -> None:
    """Invented tables to try the statistics that have no demo: each with a known answer."""
    rng = np.random.default_rng(21)

    def write(folder: str, name: str, frame: pd.DataFrame) -> None:
        (root / folder).mkdir(parents=True, exist_ok=True)
        frame.to_csv(root / folder / f"{name}.csv", index=False)

    n = 60
    kind = np.repeat(["round", "oval", "long"], 20)
    write("multivariate", "classify_three_shapes", pd.DataFrame({
        "width": np.round(np.repeat([10, 13, 16], 20) + rng.normal(0, 1, n), 2),
        "weight": np.round(np.repeat([5, 8, 6], 20) + rng.normal(0, 0.8, n), 2), "shape": kind}))

    first = rng.choice(["good", "fair", "bad"], 80)
    second = np.where(rng.random(80) < 0.75, first, rng.choice(["good", "fair", "bad"], 80))
    write("medicine", "two_raters_kappa", pd.DataFrame({"rater_1": first, "rater_2": second}))
    old = np.round(rng.normal(50, 4, 60), 2)
    write("medicine", "two_methods_equivalence", pd.DataFrame({
        "old_method": old, "new_method": np.round(old + rng.normal(0.2, 1, 60), 2),
        "passed": rng.binomial(1, 0.85, 60)}))

    dose = np.round(rng.uniform(0, 4, 200), 2)
    count = rng.poisson(rng.gamma(2.0, np.exp(0.5 + 0.4 * dose) / 2.0))
    count[rng.random(200) < 0.2] = 0
    write("medicine", "counts_with_extra_zeros", pd.DataFrame({"dose": dose, "events": count}))
    x = np.round(np.linspace(0, 10, 60), 2)
    y = 2 * x + 1 + rng.normal(0, 0.5, 60)
    y[::8] += 15
    write("calibration and fitting", "line_with_outliers", pd.DataFrame({"x": x, "y": np.round(y, 3)}))

    subjects = np.repeat(np.arange(1, 21), 3)
    base = np.repeat(rng.normal(70, 8, 20), 3)
    score = base + np.tile([0, 3, 5], 20) + rng.normal(0, 2, 60)
    write("medicine", "repeated_visits", pd.DataFrame({
        "subject": subjects, "visit": np.tile(["first", "second", "third"], 20), "score": np.round(score, 1),
        "pulse": np.round(60 + 0.2 * score + rng.normal(0, 3, 60), 1)}))

    write("medicine", "meta_analysis_trials", pd.DataFrame({
        "study": [f"Trial {c}" for c in "ABCDEFGH"], "effect": [0.42, 0.18, 0.55, 0.30, 0.05, 0.61, 0.27, 0.38],
        "se": [0.15, 0.09, 0.22, 0.11, 0.14, 0.25, 0.08, 0.17]}))
    training = np.round(rng.uniform(0, 10, 120), 2)
    skill = 20 + 3 * training + rng.normal(0, 4, 120)
    write("medicine", "mediation_training", pd.DataFrame({
        "training": training, "mediator": np.round(skill, 2),
        "output": np.round(5 + 0.8 * skill + 0.5 * training + rng.normal(0, 3, 120), 2)}))

    height = rng.normal(170, 9, 100)
    frame = pd.DataFrame({"height": np.round(height, 1), "weight": np.round(height - 100 + rng.normal(0, 4, 100), 1),
                          "shoe": np.round(height / 4 + rng.normal(0, 0.8, 100), 1)})
    for column in ("weight", "shoe"):
        frame.loc[rng.random(100) < 0.12, column] = np.nan
    write("multivariate", "table_with_gaps", frame)

    t = np.arange(240)
    supply = np.cumsum(rng.normal(0.1, 1, 240)) + 50
    write("time series", "cointegrated_prices", pd.DataFrame({
        "step": t, "supply_price": np.round(supply, 3), "retail_price": np.round(2 * supply + rng.normal(0, 0.8, 240), 3)}))
    hours = np.arange(24 * 7 * 6)
    load = 100 + 20 * np.sin(2 * np.pi * hours / 24) + 10 * np.sin(2 * np.pi * hours / 168) + rng.normal(0, 3, len(hours))
    write("time series", "two_seasons_hourly_load", pd.DataFrame({"hour": hours, "load": np.round(load, 2)}))


def main(folder: Path = FOLDER) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    tables(folder)
    signals(folder)
    instruments(folder)
    by_analysis(folder.parent)
    statistics_examples(folder.parent)
    return folder


if __name__ == "__main__":
    print(main())
