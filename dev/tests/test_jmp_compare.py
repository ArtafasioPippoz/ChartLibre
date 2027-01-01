"""The cases for JMP (dev/tools/jmp_compare.py): the folder written, JMP's results read back, JMP's values kept.

JMP is not run here: its results are made up in the layout run_all.jsl writes (a "name, value" line a number),
with the Python reference's values in them.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pandas as pd
import pytest

from dev.tools import compare_clinical as cc
from dev.tools import compare_results as cr
from dev.tools import jmp_compare as jc


def _jmp_like(case: dict, version: str = "17.0.0") -> str:
    values = cr.reference_values(case)
    return "﻿JMP\t" + version + "\n" + "".join(f"{name}\t{float(values[name])!r}\n"
                                                    for name in cr.number_names(case))


def _results(folder: Path, change=lambda name, text: text) -> None:
    (folder / jc.RESULTS).mkdir(parents=True, exist_ok=True)
    for path in cr.case_paths():
        case = cr.load_case(path)
        (folder / jc.RESULTS / f"{case['name']}.txt").write_text(change(case["name"], _jmp_like(case)),
                                                                 encoding="utf-8")


@pytest.fixture
def kept(tmp_path, monkeypatch) -> Path:
    """Where JMP's values go, away from the ones kept in the repository."""
    monkeypatch.setattr(cr, "REFERENCE_DIR", tmp_path / "reference")
    monkeypatch.setattr(jc, "JMP_DIR", tmp_path / "reference" / "jmp")
    return tmp_path / "reference" / "jmp"


def test_the_script_asks_for_each_number_by_english_names(tmp_path) -> None:
    text = jc.write(tmp_path).read_text(encoding="utf-8")
    assert text.startswith("//!\n")
    for path in cr.case_paths():
        case = cr.load_case(path)
        assert (tmp_path / f"{case['name']}.csv").exists()
        assert f'jmp_results/{case["name"]}.txt' in text
        for number in case["numbers"]:
            assert f'text ||= "{number["name"]}"' in text
    assert '[Outline Box( "Parameter Estimates" )][Number Col Box( "Estimate" )] << Get)[2]' in text
    assert '[Outline Box( "Quantiles" )][Number Col Box( 1 )] << Get)[5]' in text
    assert "Customize Summary Statistics" in text and "Unequal Variances( 1 )" in text and "Run );" in text
    assert text.count("(") == text.count(")") and text.count("[") == text.count("]")
    assert f'here = "{tmp_path.resolve().as_posix()}/";' in text


def test_strings_are_escaped_as_jsl_escapes_them() -> None:
    assert jc._string('a "b" \\ c') == '"a \\!"b\\!" \\!\\ c"'
    assert jc._column('odd "name"') == ':Name( "odd \\!"name\\!"" )'


def test_jmps_numbers_are_read_back_and_compared(tmp_path, kept) -> None:
    _results(tmp_path / "run")
    assert jc.read(tmp_path / "run") == []
    stored = json.loads((kept / "oneway_body_mass_by_species.json").read_text())
    assert stored["version"] == "17.0.0" and len(stored["values"]) == 6
    for path in cr.case_paths():
        for row in cr.compare(cr.load_case(path), "jmp"):
            assert row["other"] is not None
            assert row["difference"] or row["digits"] >= cr.load_case(path).get("min_digits", 10), row


def test_a_cell_jmp_has_not_and_a_case_that_failed_are_listed(tmp_path, kept) -> None:
    def change(name: str, text: str) -> str:
        if name == "fit_model_body_mass":
            return "JMP\t18.1.0\nERROR\tColumn flipper_length_mm not found\n"
        return text.replace("Welch F Ratio\t", "Welch F Ratio\tFAIL\t# ") if name.startswith("oneway") else text

    _results(tmp_path, change)
    (tmp_path / jc.RESULTS / "distribution_body_mass.txt").unlink()
    missing = jc.read(tmp_path)
    assert "distribution_body_mass: not run" in missing
    assert "fit_model_body_mass: failed in JMP: Column flipper_length_mm not found" in missing
    assert any(line.startswith("oneway_body_mass_by_species: Welch F Ratio (") for line in missing)
    assert len(json.loads((kept / "oneway_body_mass_by_species.json").read_text())["values"]) == 5


def test_run_opens_the_script_waits_for_jmp_and_prints_the_comparison(tmp_path, kept, monkeypatch, capsys) -> None:
    folder = tmp_path / "run"
    (folder / jc.RESULTS).mkdir(parents=True)
    (folder / jc.RESULTS / jc.DONE).write_text("an old run")  # removed before JMP is asked

    def jmp(script: Path) -> str:  # what run_all.jsl does in JMP, all at once
        assert script.read_text(encoding="utf-8").startswith("//!\n")
        assert not (folder / jc.RESULTS / jc.DONE).exists()
        _results(folder)
        (folder / jc.RESULTS / jc.DONE).write_text("3 cases")
        return "Opened in JMP."

    monkeypatch.setattr(jc, "open_in_jmp", jmp)
    monkeypatch.setattr(cr, "HTML_REPORT", tmp_path / "comparison.html")
    monkeypatch.setattr(cr, "DOCS_REPORT", tmp_path / "docs" / "jmp_comparison.html")
    assert jc.run(folder) == 0
    out = capsys.readouterr().out
    assert "Opened in JMP." in out and "JMP has finished." in out and "Every number found" in out
    # The comparison table: ChartLibre, the Python reference and JMP side by side, and the same as a page.
    assert "Number" in out and "ChartLibre" in out and "Python" in out and "JMP" in out
    page = (tmp_path / "comparison.html").read_text(encoding="utf-8")
    assert "<th>ChartLibre</th>" in page and "<th>JMP</th>" in page and "Quartile 75% *" in page
    assert (tmp_path / "docs" / "jmp_comparison.html").read_text(encoding="utf-8") == page  # the README's copy


def test_waiting_gives_up_after_the_timeout(tmp_path) -> None:
    assert jc.wait_for_jmp(tmp_path, timeout=0.05, every=0.01) is False


def test_the_newest_jmp_is_chosen_wherever_it_is(tmp_path, monkeypatch) -> None:
    installs = [tmp_path / "Volumes" / "Disk" / "JMP Pro 17.app", tmp_path / "Apps" / "JMP 18.app",
                tmp_path / "Apps" / "JMP 16.app"]
    for path in installs:
        path.mkdir(parents=True)
    monkeypatch.setattr(sys, "platform", "darwin")
    monkeypatch.setattr(jc, "_mac_installs", lambda: installs)
    assert jc.find_jmp() == installs[1]
    monkeypatch.setattr(sys, "platform", "win32")
    windows = tmp_path / "Program Files" / "SAS" / "JMPPRO" / "17" / "jmp.exe"
    windows.parent.mkdir(parents=True)
    windows.write_text("")
    monkeypatch.setenv("ProgramFiles", str(tmp_path / "Program Files"))
    monkeypatch.delenv("ProgramW6432", raising=False)
    monkeypatch.delenv("ProgramFiles(x86)", raising=False)
    monkeypatch.delenv("LOCALAPPDATA", raising=False)
    assert jc.find_jmp() == windows
    monkeypatch.setattr(sys, "platform", "linux")
    assert jc.find_jmp() is None


@pytest.mark.filterwarnings("ignore")
def test_chartlibre_agrees_with_the_values_jmp_gave() -> None:
    """JMP's own numbers, kept from a run: ChartLibre agrees to 11 digits or more, but where the case says why."""
    for path in cr.case_paths():
        case = cr.load_case(path)
        for row in cr.compare(case, "jmp"):
            assert row["other"] is not None, f"{case['name']}: {row['name']} has no JMP value"
            assert row["difference"] or row["digits"] >= min(case.get("min_digits", 11), 11), row


def test_the_hazard_ratios_differ_from_jmps_by_the_ties_alone() -> None:
    """The reason the Cox cases give: with Breslow's ties the same model gives JMP's numbers."""
    cases = [cr.load_case(path) for path in cr.case_paths() if "_cox_" in path.stem]
    assert len(cases) == 6
    for case in cases:
        ours = cc.hazard_ratios(case, cr.case_table(case), "breslow")
        for name, jmp in cr.reference_values(case, "jmp").items():
            assert cr.lre(ours[name], jmp) >= 10, f"{case['name']}: {name}"


def test_the_clinical_cases_analyse_the_packs_demo_trial() -> None:
    from clinical_trials import demo

    tables = demo.trial()
    for name in ("subjects", "visits"):
        kept = pd.read_csv(cr.REFERENCE_DIR / "data" / f"clinical_{name}.csv")
        pd.testing.assert_frame_equal(kept, tables[name][list(kept.columns)].reset_index(drop=True), check_dtype=False)
    kept = pd.read_csv(cr.REFERENCE_DIR / "data" / "clinical_outcomes.csv")
    pd.testing.assert_frame_equal(kept[list(tables["outcomes"].columns)], tables["outcomes"].reset_index(drop=True),
                                  check_dtype=False)


def test_each_number_gets_a_verdict_and_the_page_one_overall() -> None:
    assert cr.verdict(13.8, 7, 4) == cr.OK and cr.verdict(5.0, 7, 4) == cr.FAIR and cr.verdict(2.6, 7, 4) == cr.KO
    assert cr.verdict(2.6, 7, 4, explained=True) == cr.EXPLAINED and cr.verdict(15, 7, 4, explained=True) == cr.OK
    assert cr.verdict(None, 7, 4) is None
    assert "All good" in cr.verdict_summary([cr.OK, cr.EXPLAINED, None])
    assert "1 of 2 numbers do not agree" in cr.verdict_summary([cr.OK, cr.KO])
