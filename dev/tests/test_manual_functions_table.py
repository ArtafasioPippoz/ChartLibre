"""The manual's appendix of functions lists the library as it is (python -m dev.manual.make_functions_table)."""
from __future__ import annotations

import re

from app.functions import library
from dev.manual import make_functions_table


def test_every_library_function_is_in_the_appendix() -> None:
    text = make_functions_table.OUTPUT.read_text(encoding="utf-8")
    listed = re.findall(r'^  "((?:[^"\\]|\\.)*)", "(?:symbolic|numerical)"', text, flags=re.M)
    assert sorted(listed) == sorted(str(entry["name"]) for entry in library.entries())


def test_a_row_says_what_calculus_answers() -> None:
    entries = {entry["name"]: entry for entry in library.entries()}
    assert make_functions_table.row(entries["Gamma CDF"]) == ("Gamma CDF", "symbolic", "yes", "application")
    assert make_functions_table.row(entries["Linear"]) == ("Linear", "symbolic", "yes", "SymPy")
    assert make_functions_table.row(entries["Voigt peak"]) == ("Voigt peak", "numerical", "yes", "application")
