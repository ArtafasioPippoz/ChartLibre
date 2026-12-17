"""An axis scale of the user's own: "forward; inverse", two formulas of x (e.g. "sqrt(x); x^2").

The text is saved in the project, so it is never run as Python: only numbers, x, the operators + - * / ** ^ and the
functions named here are read.
"""
from __future__ import annotations

import ast
import operator
from typing import Any, Callable

import numpy as np

FUNCTIONS: dict[str, Callable[..., Any]] = {
    "abs": np.abs, "sign": np.sign, "sqrt": np.sqrt, "cbrt": np.cbrt, "exp": np.exp,
    "log": np.log, "log10": np.log10, "log2": np.log2,
    "sin": np.sin, "cos": np.cos, "tan": np.tan, "asin": np.arcsin, "acos": np.arccos, "atan": np.arctan,
    "sinh": np.sinh, "cosh": np.cosh, "tanh": np.tanh, "asinh": np.arcsinh, "acosh": np.arccosh,
    "atanh": np.arctanh, "radians": np.radians, "degrees": np.degrees,
}
CONSTANTS: dict[str, float] = {"pi": float(np.pi), "e": float(np.e)}
_BINARY = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv,
           ast.Pow: np.power}
_UNARY = {ast.USub: operator.neg, ast.UAdd: operator.pos}
#: Longest formula read: an axis scale is a line, and a huge one is not a formula.
MAX_LENGTH: int = 200


def _compile(node: ast.AST) -> Callable[[Any], Any]:
    """*node* as a function of x; ValueError for anything outside the small language above."""
    if isinstance(node, ast.Constant) and type(node.value) in (int, float):
        number = float(node.value)
        return lambda x: number
    if isinstance(node, ast.Name) and node.id == "x":
        return lambda x: x
    if isinstance(node, ast.Name) and node.id in CONSTANTS:
        constant = CONSTANTS[node.id]
        return lambda x: constant
    if isinstance(node, ast.BinOp) and type(node.op) in _BINARY:
        combine, left, right = _BINARY[type(node.op)], _compile(node.left), _compile(node.right)
        return lambda x: combine(left(x), right(x))
    if isinstance(node, ast.UnaryOp) and type(node.op) in _UNARY:
        change, inner = _UNARY[type(node.op)], _compile(node.operand)
        return lambda x: change(inner(x))
    if (isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in FUNCTIONS
            and len(node.args) == 1 and not node.keywords):
        function, inner = FUNCTIONS[node.func.id], _compile(node.args[0])
        return lambda x: function(inner(x))
    raise ValueError("only numbers, x, + - * / ^ and the usual functions")


def parse(text: str) -> tuple[Callable[[Any], np.ndarray], Callable[[Any], np.ndarray]] | None:
    """(forward, inverse) for *text*; None when it is not two formulas this module reads."""
    parts = [part.strip() for part in str(text or "").split(";")]
    if len(parts) != 2 or not all(parts) or max(map(len, parts)) > MAX_LENGTH:
        return None
    made = []
    for part in parts:
        try:
            body = _compile(ast.parse(part.replace("^", "**"), mode="eval").body)
        except (SyntaxError, ValueError, RecursionError):
            return None

        def apply(values: Any, body: Callable[[Any], Any] = body) -> np.ndarray:
            x = np.asarray(values, dtype=float)
            with np.errstate(all="ignore"):
                return np.broadcast_to(np.asarray(body(x), dtype=float), x.shape)

        made.append(apply)
    return made[0], made[1]
