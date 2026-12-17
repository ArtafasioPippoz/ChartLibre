"""Another person's project runs no code unasked: formulas are read before SymPy sees them, and the project's
saved analysis functions run in the workpad only once trusted on this computer. Payloads are harmless: they
would only set a flag in this module."""
from __future__ import annotations

import subprocess
from pathlib import Path

import pandas as pd
import pytest

from app.data.sqlite_repo import SqliteRepo
from app.functions import library, safe_formula
from app.utils import workpad
from app.utils.workpad import Workpad

ROOT = Path(__file__).resolve().parents[2]


@pytest.mark.parametrize("text", [
    "__import__('os').system('true')",
    "x + __import__('os')",
    "lambdify(x, 'y')",
    "sympify(x)",
    "S(x)",
    "x.func",
    "srepr(x)",
    "(lambda: 1)()",
    "open(x)",
    "[a for a in x]",
    "eval(x)",
])
def test_a_formula_that_is_code_is_refused(text):
    with pytest.raises(safe_formula.FormulaRefused):
        safe_formula.sympify(text, locals=library.sympy_locals(["a"], code=text))


@pytest.mark.parametrize("text", [
    "a*exp(-b*x) + c", "sqrt(x**2 + 1.5e-3)", "Piecewise((x, x < 0), (x**2, True))", "Min(x, 2) + Abs(x)",
    "log(x)/pi + E*sin(2*x)", "gamma(x) + erf(x)", "Heaviside(x - 1)",
])
def test_a_formula_reads_as_before(text):
    assert safe_formula.sympify(text, locals=library.sympy_locals(["a", "b", "c"], code=text)) is not None


def test_every_library_formula_passes():
    expressions = [entry for entry in library.entries() if entry.get("kind") == "expression"]
    assert expressions
    for entry in expressions:
        library.expression(entry)


def test_no_new_door_from_text_to_sympy():
    """sympify/parse_expr of text go through safe_formula; a new direct call fails here."""
    found = subprocess.run(["git", "grep", "-nE", r"(sp|sympy)\.sympify\(|[^._]parse_expr\(", "--", "app/*.py"],
                           cwd=ROOT, capture_output=True, text=True).stdout.splitlines()
    allowed = ("app/functions/safe_formula.py", "app/data_operations/sympy_store.py:")  # the latter: a SymPy result
    assert [line for line in found if not line.startswith(allowed)] == []


@pytest.fixture
def repo(tmp_path: Path):
    repo = SqliteRepo(db_path=tmp_path / "p.dhub")
    repo.import_dataframe(pd.DataFrame({"mass": [1.0, 2.0]}), table_name="Birds", normalize_columns=False)
    yield repo
    repo.close()


def test_the_workpad_leaves_out_a_project_function_made_elsewhere(repo):
    code = "def planted():\n    return 42\n"
    repo.save_analysis_function("planted", code)
    pad = Workpad(lambda: repo, safe=False)
    pad.run("1")
    assert "planted" not in pad.namespace
    assert [row["name"] for row in pad.untrusted_functions] == ["planted"]
    workpad.trust([{"code": code}])
    _printed, value = pad.run("planted()")
    assert value == 42


@pytest.mark.parametrize("source", [
    "np.load('f.npy', allow_pickle=True)", "load('f')", "np.lib.format", "sympy.utilities.lambdify",
    "sympy.parsing", "np.ctypeslib", "a.tofile('f')",
])
def test_the_workpad_filter_closes_the_cheap_doors(source):
    with pytest.raises(workpad.UnsafeCommand):
        workpad.check(source)


def test_lambdify_in_the_filtered_workpad_takes_no_text(repo):
    pad = Workpad(lambda: repo, safe=True)
    _printed, value = pad.run("x = Symbol('x')\nlambdify(x, x**2, 'numpy')(3)")
    assert value == 9
    with pytest.raises(workpad.UnsafeCommand):
        pad.run("lambdify(x, 'y' + 'z')")
    with pytest.raises(workpad.UnsafeCommand):
        pad.run("lambdify(x, Symbol('a b') + x)")


def test_the_preference_turns_the_checks_off(repo, monkeypatch):
    import sympy

    from app.utils import config

    monkeypatch.setattr(config, "get_value", lambda key, default=None: False if key == "workpad_filter" else default)
    safe_formula.check("x.func")  # not read: the user switched the filter off
    pad = Workpad(lambda: repo, safe=False)
    pad.run("1")
    assert pad.namespace["lambdify"] is sympy.lambdify
