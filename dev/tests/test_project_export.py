"""Export: the project as a workbook or as a copy of itself; there is no Save."""
from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

pytest.importorskip("PySide6")

from app.data.sqlite_repo import SqliteRepo  # noqa: E402
from app.utils import excel_export  # noqa: E402


@pytest.fixture()
def repo(tmp_path):
    repo = SqliteRepo(tmp_path / "p.dhub")
    repo.import_dataframe(pd.DataFrame({"a": [1, 2, None], "b": ["=1+1", "è", "x\x07"]}), table_name="alpha")
    repo.import_dataframe(pd.DataFrame({"v": [1.5]}), table_name="_made")
    repo.save_query("chosen", "SELECT a FROM alpha WHERE a > 1")
    yield repo
    repo.close()


def test_a_sheet_for_each_table(repo, tmp_path):
    from openpyxl import load_workbook

    assert excel_export.exported_sources(repo, queries=False) == ["alpha"]
    names = excel_export.exported_sources(repo, generated=True)
    assert sorted(names) == ["_made", "alpha", "chosen"]
    path = excel_export.write_tables_workbook(repo, tmp_path / "out", names)
    assert path.name == "out.xlsx"
    book = load_workbook(path)
    assert sorted(book.sheetnames) == ["_made", "alpha", "chosen"]
    rows = list(book["alpha"].iter_rows(values_only=True))
    assert rows[0] == ("a", "b")  # without the application's own columns
    assert rows[1:] == [(1, "=1+1"), (2, "è"), (None, "x")]
    assert book["alpha"]["B2"].data_type == "s"  # a text, not a formula
    assert list(book["chosen"].iter_rows(values_only=True)) == [("a",), (2,)]


def test_a_long_table_goes_on_in_another_sheet(repo, tmp_path, monkeypatch):
    from openpyxl import load_workbook

    monkeypatch.setattr(excel_export, "SHEET_ROWS", 3)
    book = load_workbook(excel_export.write_tables_workbook(repo, tmp_path / "l.xlsx", ["alpha"]))
    assert book.sheetnames == ["alpha", "alpha (2)"]
    assert [len(list(sheet.iter_rows())) for sheet in book] == [3, 2]


def test_sheet_names_are_as_excel_takes_them():
    taken: set[str] = set()
    assert excel_export.sheet_name("a/b:c", taken) == "a_b_c"
    assert excel_export.sheet_name("A_B_C", taken) == "A_B_C (2)"
    long = [excel_export.sheet_name("x" * 40, taken) for _n in range(2)]
    assert long == ["x" * 31, "x" * 27 + " (2)"]
    assert excel_export.sheet_name("History", taken) == "History_"


def _dialog(repo, monkeypatch, path, kind, **more):
    from app.dialogs import project_report_dialog as module

    dialog = module.ProjectReportDialog(repo, **more)
    dialog._format_combo.setCurrentIndex(dialog._format_combo.findData(kind))
    monkeypatch.setattr(module.QFileDialog, "getSaveFileName", staticmethod(lambda *_a, **_k: (str(path), "")))
    monkeypatch.setattr(module, "save_dialog_state", lambda *_a, **_k: None)
    return dialog


def test_the_window_shows_what_each_format_lets_choose(qapp, repo, monkeypatch, tmp_path):
    dialog = _dialog(repo, monkeypatch, tmp_path / "o.xlsx", "xlsx")
    assert not dialog._queries_check.isHidden() and dialog._tables_check.isHidden()
    assert not dialog._form.isRowVisible(dialog._image_combo)
    dialog._export()
    assert dialog.written == tmp_path / "o.xlsx" and dialog.written.exists()


def test_the_project_is_never_copied_over_itself(qapp, repo, monkeypatch, tmp_path):
    dialog = _dialog(repo, monkeypatch, repo.db_path, "dhub", untitled=True)
    assert dialog._open_copy_check.isChecked()
    dialog._export()
    assert dialog.project_copy is None and Path(repo.db_path).exists()
    dialog = _dialog(repo, monkeypatch, tmp_path / "copy", "dhub")
    assert not dialog._open_copy_check.isChecked()
    dialog._export()
    assert dialog.project_copy == (tmp_path / "copy.dhub", False)


def test_the_format_of_the_project_is_not_kept_for_one_chart(qapp, repo, monkeypatch):
    from app.dialogs import project_report_dialog as module

    monkeypatch.setattr(module, "restore_dialog_state", lambda dialog, _key: dialog._format_combo.setCurrentIndex(3))
    monkeypatch.setattr(module, "stored_dialog_state", lambda _key: {})
    assert module.ProjectReportDialog(repo, figure_id=1)._format_combo.currentData() == "html"


def test_a_broken_query_is_named_and_a_long_code_stays_whole(repo, tmp_path):
    from openpyxl import load_workbook

    code = 9007199254740993
    repo.import_dataframe(pd.DataFrame({"code": [code, 5]}), table_name="codes")
    book = load_workbook(excel_export.write_tables_workbook(repo, tmp_path / "c.xlsx", ["codes"]))
    assert [row[0] for row in book["codes"].iter_rows(values_only=True)] == ["code", str(code), 5]
    repo.save_query("broken", "SELECT gone FROM alpha")
    with pytest.raises(ValueError, match="broken: .*gone"):
        excel_export.write_tables_workbook(repo, tmp_path / "b.xlsx", ["alpha", "broken"])
    assert not (tmp_path / "b.xlsx").exists()
