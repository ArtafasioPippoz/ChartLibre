"""The one door through which formula text becomes SymPy: read first, then given to sympify or parse_expr.

``sympy.sympify`` and ``parse_expr`` run their text as Python: ``__import__('os')...`` written as a formula
would run. A formula comes from a project file too - another person's - so every formula is read here before
SymPy sees it, token by token:

* no strings, no attribute access (``.name``), no ``__``, no Python keywords but and/or/not/if/else;
* every name is a symbol the formula makes (a name SymPy and Python do not know), one of the names the caller
  gives (*locals*: parameters, the library's functions), or a SymPy name that is maths - a SymPy class
  (exp, Min, Piecewise...), a SymPy constant, or one of a few listed functions (sqrt, diff...).

Without strings nothing can reach the functions that turn text into code (sympify, lambdify, S, var...), and
those are not maths names, so they are refused anyway. FormulaRefused (a ValueError) says what was refused.
Preferences' "Filter unsafe commands" (user.json "workpad_filter") off turns this reading off, as it does the
workpad's filter.
"""
from __future__ import annotations

import ast
import builtins
import io
import keyword
import re
import tokenize
from collections.abc import Mapping
from typing import Any

#: SymPy functions (plain Python functions, not classes) a formula may call: maths on expressions, no text.
_FUNCTIONS = frozenset({
    "sqrt", "root", "cbrt", "real_root", "diff", "integrate", "limit", "series", "simplify", "expand", "factor",
    "summation", "product",
})
#: Python keywords a formula may hold (a Piecewise condition, a conditional expression).
_KEYWORDS = frozenset({"and", "or", "not", "if", "else", "True", "False", "None"})


class FormulaRefused(ValueError):
    """Text that is not only a formula: it would run as Python."""


def _is_maths(name: str) -> bool:
    import sympy

    value = getattr(sympy, name, None)
    if value is None:
        return False
    if name in _FUNCTIONS:
        return True
    return isinstance(value, sympy.Basic) or (isinstance(value, type) and issubclass(value, sympy.Basic))


def expression_names(text: str) -> set[str]:
    """The names a formula uses, read without running it (sympify evaluates its text); none if it cannot be read."""
    try:
        tree = ast.parse(text.replace("^", "**"), mode="eval")
    except SyntaxError:
        return set()
    return {node.id for node in ast.walk(tree) if isinstance(node, ast.Name)}


def check(text: str, allowed: Mapping[str, Any] | None = None) -> None:
    """FormulaRefused when *text* holds anything but a formula; *allowed*: the names the caller defines."""
    import sympy

    from app.utils.config import get_value

    if not get_value("workpad_filter", True):  # Preferences > Functions and scripts: Filter unsafe commands off
        return
    allowed = allowed or {}
    if "__" in text:
        raise FormulaRefused("'__' is not allowed in a formula.")
    try:
        tokens = list(tokenize.generate_tokens(io.StringIO(text).readline))
    except (tokenize.TokenError, SyntaxError, IndentationError):
        return  # not Python at all: SymPy will fail to read it, and runs nothing
    for token in tokens:
        kind, value = token.type, token.string
        if kind == tokenize.STRING or tokenize.tok_name.get(kind, "").startswith("FSTRING"):
            raise FormulaRefused("Text in quotes is not allowed in a formula.")
        if kind == tokenize.OP and value in {".", "...", ":=", "@", "=", ";", "{", "}", "lambda"}:
            raise FormulaRefused(f"'{value}' is not allowed in a formula.")
        if kind != tokenize.NAME or value in allowed:
            continue
        if keyword.iskeyword(value) or keyword.issoftkeyword(value):
            if value not in _KEYWORDS:
                raise FormulaRefused(f"'{value}' is not allowed in a formula.")
            continue
        known = hasattr(sympy, value) or hasattr(builtins, value)
        if known and not _is_maths(value):
            raise FormulaRefused(f"'{value}' is not a function a formula may use.")


def _functions_apart(text: str, names: Mapping[str, Any] | None) -> tuple[str, dict[str, Any] | None]:
    """*text* and *names* for a formula that calls a SymPy function a parameter has the name of, as beta(a, b)*beta
    has: the function goes by another name, or its call would be the parameter's."""
    import sympy

    if names is None:
        return text, None
    known = dict(names)
    for name in set(re.findall(r"(?<![\w.])([^\W\d]\w*)\s*\(", text)):
        if isinstance(known.get(name), sympy.Symbol) and _is_maths(name):
            known[f"{name}_function_"] = getattr(sympy, name)
            text = re.sub(rf"(?<![\w.]){name}(?=\s*\()", f"{name}_function_", text)
    return text, known


def sympify(text: Any, locals: Mapping[str, Any] | None = None, **options: Any) -> Any:
    """``sympy.sympify`` of *text*, read by check() first (a SymPy object, not text, goes straight through)."""
    import sympy

    if isinstance(text, str):
        check(text, locals)
        text, locals = _functions_apart(text, locals)
    return sympy.sympify(text, locals=dict(locals) if locals is not None else None, **options)


def parse_expr(text: str, local_dict: Mapping[str, Any] | None = None, **options: Any) -> Any:
    """``parse_expr`` of *text*, read by check() first."""
    from sympy.parsing.sympy_parser import parse_expr as _parse

    check(text, local_dict)
    text, names = _functions_apart(text, local_dict)
    return _parse(text, local_dict=names, **options)
