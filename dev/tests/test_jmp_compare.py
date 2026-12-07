"""The cases for JMP (dev/tools/jmp_compare.py): the folder written, and JMP's report tables read back.

JMP is not run here: its results are made up in the layout run_all.jsl writes, with the tables as JMP 17 shows
them and the Python reference's values in them.
"""
from __future__ import annotations

import json

import pytest

from dev.tools import compare_results as cr
from dev.tools import jmp_compare as jc


def _dump(tables: list[tuple[str, list[tuple[str, list[str]]]]]) -> str:
    lines = ["JMP\t17.2.0"]
    for b, (title, columns) in enumerate(tables, start=1):
        for k, (heading, values) in enumerate(columns, start=1):
            lines += [f"{b}\t{title}\t{k}\t{heading}\t{i}\t{value}" for i, value in enumerate(values, start=1)]
    return "\n".join(lines) + "\n"


def _jmp_like(case: dict) -> str:
    v = {name: repr(float(value)) for name, value in cr.reference_values(case).items()}
    if case["analysis"] == "Distribution":
        return _dump([
            ("Quantiles", [("", ["100.0%", "75.0%", "50.0%", "25.0%", "0.0%"]),
                           ("", ["maximum", "quartile", "median", "quartile", "minimum"]),
                           ("", [v["Maximum"], v["Quartile 75%"], v["Median"], v["Quartile 25%"], v["Minimum"]])]),
            ("Summary Statistics", [("", ["Mean", "Std Dev", "Std Err Mean", "Upper 95% Mean", "Lower 95% Mean", "N",
                                          "Skewness", "Kurtosis"]),
                                    ("", [v["Mean"], v["Std Dev"], v["Std Err Mean"], v["Upper 95% Mean"],
                                          v["Lower 95% Mean"], v["N"], v["Skewness"], v["Kurtosis"]])]),
        ])
    if case["analysis"] == "Oneway":
        return _dump([
            ("Analysis of Variance", [("Source", ["species", "Error", "C. Total"]), ("DF", ["2", "330", "332"]),
                                      ("F Ratio", [v["F Ratio"], ".", "."]), ("Prob > F", [v["Prob > F"], ".", "."])]),
            ("Tests that the Variances are Equal", [
                ("Test", ["O’Brien[.5]", "Brown-Forsythe", "Levene", "Bartlett"]),
                ("F Ratio", ["1", v["Brown-Forsythe F Ratio"], "2", "3"]),
                ("Prob > F", ["0.1", v["Brown-Forsythe Prob > F"], "0.2", "0.3"])]),
            ("Welch’s Test", [("F Ratio", [v["Welch F Ratio"]]), ("DFNum", ["2"]), ("DFDen", ["187.7"]),
                                   ("Prob > F", [v["Welch Prob > F"]])]),
        ])
    terms = ["Intercept", "species[Adelie]", "species[Chinstrap]", "flipper_length_mm"]
    return _dump([
        ("Summary of Fit", [("", ["RSquare", "RSquare Adj", "Root Mean Square Error", "Mean of Response",
                                  "Observations (or Sum Wgts)"]),
                            ("", [v["RSquare"], v["RSquare Adj"], v["Root Mean Square Error"], "4207",
                                  v["Observations"]])]),
        ("Parameter Estimates", [("Term", terms), ("Estimate", [v[f"Estimate {t}"] for t in terms]),
                                 ("Std Error", [v[f"Std Error {t}"] for t in terms])]),
        ("Effect Tests", [("Source", ["species", "flipper_length_mm"]), ("Nparm", ["2", "1"]),
                          ("F Ratio", [v["F Ratio species"], v["F Ratio flipper_length_mm"]]),
                          ("Prob > F", [v["Prob > F species"], v["Prob > F flipper_length_mm"]])]),
    ])


def test_the_folder_has_each_case_table_and_one_script(tmp_path) -> None:
    script = jc.write(tmp_path)
    text = script.read_text(encoding="utf-8")
    for path in cr.case_paths():
        case = cr.load_case(path)
        assert (tmp_path / f"{case['name']}.csv").exists()
        assert f'"{case["name"]}.csv"' in text and f'jmp_results/{case["name"]}.txt' in text
    assert text.count("dumpReport( Report( obj )") == len(cr.case_paths())
    assert "Customize Summary Statistics" in text and "Unequal Variances( 1 )" in text and "Run );" in text
    assert text.count("(") == text.count(")")


@pytest.mark.filterwarnings("ignore")
def test_jmps_tables_are_read_back_and_compared(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(cr, "REFERENCE_DIR", tmp_path / "reference")
    monkeypatch.setattr(jc, "JMP_DIR", tmp_path / "reference" / "jmp")
    (tmp_path / "run" / jc.RESULTS).mkdir(parents=True)
    for path in cr.case_paths():
        case = cr.load_case(path)
        (tmp_path / "run" / jc.RESULTS / f"{case['name']}.txt").write_text(_jmp_like(case), encoding="utf-8")
    assert jc.read(tmp_path / "run") == []
    kept = json.loads((tmp_path / "reference" / "jmp" / "oneway_body_mass_by_species.json").read_text())
    assert kept["version"] == "17.2.0" and len(kept["values"]) == 6
    for path in cr.case_paths():
        for row in cr.compare(cr.load_case(path), "jmp"):
            assert row["other"] is not None
            assert row["difference"] or row["digits"] >= 10, row


def test_a_number_not_in_the_results_is_listed(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(jc, "JMP_DIR", tmp_path / "jmp")
    (tmp_path / jc.RESULTS).mkdir()
    (tmp_path / jc.RESULTS / "oneway_body_mass_by_species.txt").write_text(
        _dump([("Analysis of Variance", [("Source", ["species"]), ("F Ratio", ["3.5"])])]), encoding="utf-8")
    missing = jc.read(tmp_path)
    assert "distribution_body_mass: not run" in missing
    assert any(line.startswith("oneway_body_mass_by_species: Welch F Ratio") for line in missing)
    assert not any("oneway_body_mass_by_species: F Ratio " in line for line in missing)


@pytest.mark.filterwarnings("ignore")
def test_run_opens_the_script_waits_for_jmp_and_prints_the_comparison(tmp_path, monkeypatch, capsys) -> None:
    monkeypatch.setattr(cr, "REFERENCE_DIR", tmp_path / "reference")
    monkeypatch.setattr(jc, "JMP_DIR", tmp_path / "reference" / "jmp")
    folder = tmp_path / "run"
    (folder / jc.RESULTS).mkdir(parents=True)
    (folder / jc.RESULTS / jc.DONE).write_text("an old run")  # removed before JMP is asked

    def jmp(script):  # what run_all.jsl does in JMP, all at once
        assert script.read_text(encoding="utf-8").startswith("//!\n")
        assert not (folder / jc.RESULTS / jc.DONE).exists()
        for path in cr.case_paths():
            case = cr.load_case(path)
            (folder / jc.RESULTS / f"{case['name']}.txt").write_text(_jmp_like(case), encoding="utf-8")
        (folder / jc.RESULTS / "fit_model_body_mass.txt").write_text("ERROR\tColumn not found")
        (folder / jc.RESULTS / jc.DONE).write_text("3 cases")
        return "Opened in JMP."

    monkeypatch.setattr(jc, "open_in_jmp", jmp)
    assert jc.run(folder) == 0
    out = capsys.readouterr().out
    assert "Opened in JMP." in out and "JMP has finished." in out
    assert "fit_model_body_mass failed in JMP: Column not found" in out
    assert "ChartLibre against jmp" in out and "oneway_body_mass_by_species" in out


def test_waiting_gives_up_after_the_timeout(tmp_path) -> None:
    assert jc.wait_for_jmp(tmp_path, timeout=0.05, every=0.01) is False


@pytest.mark.filterwarnings("ignore")
def test_chartlibre_agrees_with_the_values_jmp_gave() -> None:
    """JMP 17's own numbers, kept from the owner's run: ChartLibre agrees to 11 digits or more, but where the
    case says why it differs."""
    for path in cr.case_paths():
        case = cr.load_case(path)
        for row in cr.compare(case, "jmp"):
            assert row["other"] is not None, f"{case['name']}: {row['name']} has no JMP value"
            assert row["difference"] or row["digits"] >= 11, row


def test_an_italian_jmp_is_read_in_english() -> None:
    version, tables = jc.parse_results("﻿JMP\t17.0.0\n" + _dump([
        ("Statistiche di riepilogo", [("", ["Media", "Asimmetria"]), ("", ["4207.05", "0.47"])]),
        ("Stime dei parametri", [("Termine", ["Intercetta"]), ("Stima", ["-3986.7"])]),
    ]).split("\n", 1)[1])
    assert version == "17.0.0"
    assert jc.find(tables, "Summary Statistics/Skewness") == 0.47
    assert jc.find(tables, "Parameter Estimates/Intercept/Estimate") == -3986.7
