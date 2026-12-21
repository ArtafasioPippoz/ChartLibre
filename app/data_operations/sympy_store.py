"""Stored SymPy/Python functions shared by Function and Fit dialogs."""
from __future__ import annotations

from app.functions import safe_formula
import ast
import hashlib
import json
import re
from collections.abc import Callable, Iterable, Mapping, Sequence
from typing import Any

import numpy as np
import sympy as sp

from app.data.repo.function_sql import GridRange, function_sql
from app.utils.config import get_value, set_value


def _scientific_import(name: str, globals: Any = None, locals: Any = None, fromlist: tuple[str, ...] = (), level: int = 0) -> Any:
    """Allow imports only from NumPy, SciPy and SymPy inside stored Code models (math, cmath: the standard
    library's numbers)."""
    root = str(name).split(".", 1)[0]
    if root not in {"numpy", "scipy", "sympy", "math", "cmath"}:
        raise ImportError("Stored function code may import only numpy, scipy, sympy, math and cmath.")
    return __import__(name, globals, locals, fromlist, level)


#: The built-ins stored code may use: numbers, sequences and what a class needs - no files, no eval.
_SAFE_BUILTINS: dict[str, Any] = {
    name: __builtins__[name] if isinstance(__builtins__, dict) else getattr(__builtins__, name)
    for name in ("abs", "all", "any", "bool", "dict", "enumerate", "float", "int", "isinstance", "len", "list",
                 "map", "max", "min", "pow", "range", "reversed", "round", "sorted", "sum", "tuple", "zip",
                 "staticmethod", "classmethod", "property", "object", "super", "__build_class__",
                 "ValueError", "ZeroDivisionError", "ArithmeticError", "Exception", "None", "True", "False")
    if (name in __builtins__ if isinstance(__builtins__, dict) else hasattr(__builtins__, name))
}
_SAFE_BUILTINS["__import__"] = _scientific_import


def _code_env() -> dict[str, Any]:
    """Where stored code runs: NumPy and SymPy, the safe built-ins."""
    return {"np": np, "numpy": np, "sp": sp, "sympy": sp, "__builtins__": dict(_SAFE_BUILTINS),
            "__name__": "stored_function"}

TABLE = "__sympy__"
IMPLICIT = ("x", "y", "z")
#: The stored functions this computer runs, by fingerprint (user.json): those saved here, and those the user
#: trusted when asked. A project's function runs code - sympify and exec - when drawn or fitted.
TRUST_KEY = "trusted_functions"


class UntrustedFunction(PermissionError):
    """A stored function this computer was not told to run: made elsewhere, never trusted here."""


def fingerprint(data: Mapping[str, Any]) -> str:
    """What a function runs - its kind and its code - as one hash: edited elsewhere, it is a new function."""
    text = "\0".join((str(data.get("source_type", "")).lower(), str(data.get("code_string", "")).strip()))
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _trusted() -> set[str]:
    value = get_value(TRUST_KEY, [])
    return {str(item) for item in value} if isinstance(value, list) else set()


def is_trusted(data: Mapping[str, Any]) -> bool:
    return fingerprint(data) in _trusted()


def trust(functions: Iterable[Mapping[str, Any]]) -> None:
    """Remember on this computer that these functions may run."""
    known = _trusted()
    new = {fingerprint(data) for data in functions} - known
    if new:
        set_value(TRUST_KEY, sorted(known | new))


def untrusted(repo: Any) -> list[dict[str, str]]:
    """The project's stored functions this computer would not run."""
    return [row for row in rows(repo) if not is_trusted(row)]


def rows(repo: Any) -> list[dict[str, str]]:
    return [function.to_dict() for function in repo.list_sympy_functions()]


def get(repo: Any, name: str) -> dict[str, str] | None:
    function = repo.get_sympy_function(name)
    return function.to_dict() if function is not None else None


def save(repo: Any, data: Mapping[str, str]) -> None:
    check_calls(repo, data)
    repo.save_sympy_function(
        str(data["function_name"]),
        str(data["source_type"]),
        str(data.get("symbols", "")),
        str(data["code_string"]),
        float(data.get("from", "0")), float(data.get("to", "10")),
        int(float(data.get("points", "200"))), str(data.get("description", "")),
        float(data.get("y_from", "0")), float(data.get("y_to", "10")), int(float(data.get("y_points", "200"))),
        json.dumps(values, sort_keys=True) if (values := stored_values(data)) else "",
        str(data.get("reference", "")),
    )
    trust([data])  # made on this computer


def keep_integrals(repo: Any, data: Mapping[str, Any]) -> None:
    """Write the antiderivatives found of a stored formula in its row: the next time they are read, not looked for."""
    from app.analysis import symbolic_calculus
    from app.functions import complex_field

    code, name = str(data["code_string"]), str(data["function_name"])
    stored = get(repo, name)
    if stored is None or stored["code_string"] != code:
        return
    field = complex_field.unwrap(code)  # a complex field is integrated as its f(z)
    found = symbolic_calculus.integrals_of(field[0] if field else code)
    if found and found != stored["integrals"]:
        repo.save_function_integrals(name, found)


def callers(repo: Any, name: str) -> list[str]:
    """The stored functions whose expression calls *name*."""
    return sorted(str(row["function_name"]) for row in rows(repo)
                  if str(row["function_name"]) != name and str(row.get("source_type", "")).lower() == "expression"
                  and name in _expression_names(str(row.get("code_string", ""))))


def rename(repo: Any, old: str, new: str) -> int:
    """Rename the stored function *old* to *new*, and the series that draw it; returns how many series.

    Refused while another function calls it (its formula would name a function that is gone). A function
    written as code is a def of its name: the def is renamed with it, and a trusted function stays trusted.
    """
    data = get(repo, old)
    if data is None:
        raise ValueError(f"There is no stored function '{old}'.")
    calling = callers(repo, old)
    if calling:
        raise ValueError(f"'{old}' is called by {', '.join(calling)}: rename it there first.")
    code = None
    if str(data.get("source_type", "")).lower() == "code":
        code = re.sub(rf"(^\s*def\s+){re.escape(old)}(\s*\()", rf"\g<1>{new}\g<2>", str(data["code_string"]),
                      count=1, flags=re.M)
        if is_trusted(data):
            trust([{**data, "code_string": code}])
    return repo.rename_sympy_function(old, new, code)


def check_calls(repo: Any, data: Mapping[str, Any]) -> None:
    """Refuse a function that would call itself, through the others (library.CallError, saying who calls whom)."""
    if str(data.get("source_type", "")).lower() != "expression":
        return
    from app.functions import library

    name = str(data["function_name"])
    functions = {**functions_by_name(repo), name: dict(data)}
    params = parameter_names(str(data.get("symbols", "")))
    library.sympy_locals(params, code=str(data["code_string"]), functions=functions, chain=(name,))


def stored_values(data: Mapping[str, Any]) -> dict[str, float]:
    """The parameters' stored values ({"a": 2.0}): a mapping, or the "Values" column's JSON; {} for none."""
    raw = data.get("values")
    if not isinstance(raw, Mapping):
        try:
            raw = json.loads(str(raw or "") or "{}")
        except ValueError:
            return {}
    if not isinstance(raw, Mapping):
        return {}
    values: dict[str, float] = {}
    for key, value in raw.items():
        try:
            values[str(key)] = float(value)
        except (TypeError, ValueError):
            continue
    return values


def parameter_names(text: str) -> list[str]:
    names = [part.strip() for part in text.split(",") if part.strip()]
    # Accept old rows that explicitly stored x/y/z, but never expose them as fit parameters.
    return [name for name in names if name not in IMPLICIT]


def class_info(code: str, wanted: str) -> tuple[list[str], int] | None:
    """The class *wanted* of *code*, as a fit function class: its ``params`` (a list of names, read as a literal,
    nothing run) and its dimension (execute(x, p): 1; execute(x, y, p): 2). None when *code* has no such class;
    ValueError when it has one without params or execute."""
    tree = ast.parse(code, mode="exec")
    node = next((item for item in tree.body if isinstance(item, ast.ClassDef) and item.name == wanted), None)
    if node is None:
        return None
    params: list[str] | None = None
    ndim = 0
    for item in node.body:
        if isinstance(item, ast.Assign) and any(isinstance(t, ast.Name) and t.id == "params" for t in item.targets):
            try:
                params = [str(name) for name in ast.literal_eval(item.value)]
            except ValueError:
                raise ValueError(f"class {wanted}: params must be a list of names, as ['a', 'b'].") from None
        if isinstance(item, ast.FunctionDef) and item.name == "execute":
            arguments = [arg.arg for arg in item.args.args if arg.arg not in ("self", "cls")]
            ndim = 2 if len(arguments) >= 3 else 1
    if params is None:
        raise ValueError(f"class {wanted} needs params = ['a', 'b', ...]: the names of its parameters.")
    if not ndim:
        raise ValueError(f"class {wanted} needs execute(x, p): the model, p the parameters' values.")
    return params, ndim


def _code_info(code: str, wanted: str) -> tuple[ast.AST, list[str], int]:
    tree = ast.parse(code, mode="exec")
    if (info := class_info(code, wanted)) is not None:
        return tree, info[0], info[1]
    node = next((item for item in tree.body if isinstance(item, ast.FunctionDef) and item.name == wanted), None)
    if node is None:
        raise ValueError(f"Code must define def {wanted}(...) or class {wanted}.")
    params = [arg.arg for arg in node.args.args if arg.arg not in IMPLICIT]
    names = {item.id for item in ast.walk(node) if isinstance(item, ast.Name)}
    ndim = 2 if "y" in names else 1
    return node, params, ndim


def _expression_names(code: str) -> set[str]:
    """The names an expression uses, read without running it (sympify evaluates its text)."""
    try:
        tree = ast.parse(code.replace("^", "**"), mode="eval")
    except SyntaxError:
        return set()
    return {node.id for node in ast.walk(tree) if isinstance(node, ast.Name)}


def payload(data: Mapping[str, str]) -> dict[str, Any]:
    name = str(data["function_name"])
    kind = str(data["source_type"]).lower()
    code = str(data["code_string"])
    params = parameter_names(str(data.get("symbols", "")))
    ndim = 1
    if kind == "expression":
        ndim = 2 if "y" in _expression_names(code) else 1
    elif kind == "code":
        _node, signature_params, ndim = _code_info(code, name)
        if not params:
            params = signature_params
    else:
        raise ValueError(f"Unsupported stored source type: {kind}")
    return {
        "name": name, "description": str(data.get("description", "")) or "Stored SymPy function", "expression": code,
        "params": params, "p0": [stored_values(data).get(param, 1.0) for param in params], "ndim": ndim,
        "_sympy_stored": True, "source_type": kind, "symbols": ",".join(params), "code_string": code,
        "keywords": f"stored sympy {name}", "reference": str(data.get("reference", "")),
    }


def source_sql(data: Mapping[str, Any], parameters: Mapping[str, float] | None = None,
               x: GridRange | None = None, y: GridRange | None = None) -> str:
    """A function's query as a data source: the stored parameter values and range, unless others are given.

    Each chart keeps its own in its series' query (function_sql); the stored ones are where it starts.
    """
    info = payload(data)
    values = dict(zip(info["params"], (float(value) for value in info["p0"])))
    values.update({str(key): float(value) for key, value in (parameters or {}).items() if key in values})
    if x is None:
        x = GridRange(float(data.get("from", 0.0)), float(data.get("to", 10.0)), int(float(data.get("points", 200))))
    if int(info["ndim"]) != 2:
        return function_sql(info["name"], values, x)
    if y is None:
        y = GridRange(float(data.get("y_from", 0.0)), float(data.get("y_to", 10.0)),
                      int(float(data.get("y_points", 200))))
    return function_sql(info["name"], values, x, y)


def library_row(repo: Any, name: str, values: Sequence[float], x: GridRange, y: GridRange) -> dict[str, Any] | None:
    """The library function *name* as the project row its live series draws - copied on use (Q1 of
    dev/plans/sympy_library_plan.txt), so the project holds everything it draws. None for a code function
    (Voigt), drawn as a table. Under its name as an identifier (Gaussian_peak); a project's own different
    function of that name is kept, and the copy takes the next free one (Gaussian_peak_2).
    """
    from app.functions import library

    entry = library.get(name)
    if entry is None or entry.get("kind") != "expression":
        return None
    stem = library.identifier(str(entry["name"]))
    function_name, number = stem, 2
    while (existing := get(repo, function_name)) is not None and str(existing.get("code_string")) != entry["code"]:
        function_name, number = f"{stem}_{number}", number + 1
    return {
        "function_name": function_name, "source_type": "expression", "symbols": ",".join(entry["params"]),
        "code_string": str(entry["code"]), "description": f"{entry['name']} (from the library): {entry['description']}",
        "from": str(x.start), "to": str(x.stop), "points": str(x.points),
        "y_from": str(y.start), "y_to": str(y.stop), "y_points": str(y.points),
        "values": {param: float(value) for param, value in zip(entry["params"], values, strict=True)},
    }


def catalog(repo: Any) -> list[dict[str, Any]]:
    return [payload(row) for row in rows(repo)]


def functions_by_name(repo: Any) -> dict[str, dict[str, str]]:
    """The project's functions by name: what an expression's calls to them are read from."""
    return {str(row["function_name"]): row for row in rows(repo)}


def make_model(data: Mapping[str, Any], functions: Mapping[str, Mapping] | None = None,
               ) -> Callable[[np.ndarray, np.ndarray], np.ndarray]:
    """The function as a model; UntrustedFunction, nothing run, when this computer was not told to run it.

    *functions*: the project's, by name (functions_by_name) - what the expression may call besides the library.
    """
    name = str(data["name"])
    if not is_trusted(data):
        raise UntrustedFunction(f"The stored function '{name}' is not trusted on this computer.")
    kind = str(data["source_type"])
    params = parameter_names(str(data.get("symbols", "")))
    code = str(data["code_string"])
    ndim = int(data.get("ndim", 1))

    if kind == "expression":
        from app.functions import library

        x, y = sp.symbols("x y")
        p_symbols = [sp.Symbol(param) for param in params]
        local = library.sympy_locals(params, ndim, code=code, functions=functions, chain=(name,))
        expr = safe_formula.sympify(code, locals=local)
        args = (x, y, *p_symbols) if ndim == 2 else (x, *p_symbols)
        numeric = sp.lambdify(args, expr, modules=library.NUMPY_MODULES, cse=True)

        def model(independent: np.ndarray, theta: np.ndarray) -> np.ndarray:
            p = np.asarray(theta, dtype=float)
            arr = np.asarray(independent, dtype=float)
            value = numeric(arr[:, 0], arr[:, 1], *p) if ndim == 2 else numeric(arr, *p)
            return np.asarray(value, dtype=float)
        derivatives = library.analytic_jacobian(expr, (x, y) if ndim == 2 else (x,), p_symbols)

        def jacobian(independent: np.ndarray, theta: np.ndarray) -> np.ndarray | None:
            arr = np.asarray(independent, dtype=float)
            return derivatives(arr[:, 0], arr[:, 1], theta) if ndim == 2 else derivatives(arr, theta)
        model.jacobian = jacobian  # type: ignore[attr-defined]
        return model

    _node, signature_params, _ndim = _code_info(code, name)
    if not params:
        params = signature_params
    env = _code_env()
    exec(compile(code, "<stored-sympy>", "exec"), env, env)
    if isinstance(env.get(name), type):
        model = _class_model(env[name], ndim, len(params))
        if not hasattr(model, "jacobian"):
            # No jacobian written: SymPy's, from execute, when it can follow it.
            model.jacobian = _symbolic_jacobian(code, name)  # type: ignore[attr-defined]
        return model
    func = env[name]

    def model(independent: np.ndarray, theta: np.ndarray) -> np.ndarray:
        arr = np.asarray(independent, dtype=float)
        if ndim == 2:
            env["x"], env["y"] = arr[:, 0], arr[:, 1]
        else:
            env["x"] = arr
        p = np.asarray(theta, dtype=float)
        return np.asarray(func(*p), dtype=float)
    return model


class _SymbolicNumpy:
    """np for execute read by SymPy: its functions as SymPy's, so the model comes out as a formula. A name it
    does not know is an AttributeError: that model cannot be differentiated symbolically."""

    def __getattr__(self, name: str) -> Any:
        known = {
            "exp": sp.exp, "log": sp.log, "log10": lambda v: sp.log(v, 10), "log2": lambda v: sp.log(v, 2),
            "sqrt": sp.sqrt, "sin": sp.sin, "cos": sp.cos, "tan": sp.tan, "arcsin": sp.asin,
            "arccos": sp.acos, "arctan": sp.atan, "arctan2": sp.atan2, "sinh": sp.sinh,
            "cosh": sp.cosh, "tanh": sp.tanh, "abs": sp.Abs, "absolute": sp.Abs,
            "power": sp.Pow, "square": lambda v: v ** 2, "pi": sp.pi, "e": sp.E, "inf": sp.oo,
            "maximum": sp.Max, "minimum": sp.Min, "sign": sp.sign, "heaviside": lambda v, *_: sp.Heaviside(v),
            "where": lambda c, a, b: sp.Piecewise((a, c), (b, True)), "asarray": lambda v, *a, **k: v,
            "array": lambda v, *a, **k: v, "float64": lambda v: v, "ones_like": lambda v, *a, **k: sp.Integer(1),
            "zeros_like": lambda v, *a, **k: sp.Integer(0), "erf": sp.erf,
        }
        if name not in known:
            raise AttributeError(name)
        return known[name]


def symbolic_execute(code: str, name: str) -> tuple[sp.Expr, int, list[str]]:
    """The class *name* of *code* with its execute run on SymPy symbols - x (and y), its params - instead of
    arrays: the model as a formula, its dimension, its parameters. Raises whatever stops it: a loop over the
    data, scipy, a NumPy function SymPy has not (_SymbolicNumpy)."""
    info = class_info(code, name)
    if info is None:
        raise ValueError(f"No class {name} in the code.")
    params, ndim = info
    env = _code_env()
    env["np"] = env["numpy"] = _SymbolicNumpy()
    exec(compile(code, "<symbolic>", "exec"), env, env)
    variables = sp.symbols("x y")[:ndim]
    return sp.sympify(env[name]().execute(*variables, [sp.Symbol(param) for param in params])), ndim, params


def _symbolic_jacobian(code: str, name: str) -> Callable[[np.ndarray, np.ndarray], np.ndarray | None]:
    """A class's jacobian written by SymPy from its execute, on the first call: J(independent, theta), or
    None when SymPy cannot follow execute (the fit then takes finite differences)."""
    from app.functions import library

    found: list[Any] = []

    def jacobian(independent: np.ndarray, theta: np.ndarray) -> np.ndarray | None:
        if not found:
            try:
                expression, ndim, params = symbolic_execute(code, name)
                variables = sp.symbols("x y")[:ndim]
                found.append((library.analytic_jacobian(expression, variables, [sp.Symbol(p) for p in params]),
                              ndim))
            except Exception:
                found.append(None)
        if found[0] is None:
            return None
        derivatives, ndim = found[0]
        arr = np.asarray(independent, dtype=float)
        return derivatives(arr[:, 0], arr[:, 1], theta) if ndim == 2 else derivatives(arr, theta)
    return jacobian


def _class_model(cls: type, ndim: int, count: int) -> Callable[[np.ndarray, np.ndarray], np.ndarray]:
    """A fit function class as a model: execute(x, p) - execute(x, y, p) for a surface - and, when the class has
    them, its initial_guess (model.initial_guess(x, y), or (x, y, z)) and its jacobian (model.jacobian, one
    column per parameter; finite differences where it is missing or gives the wrong shape)."""
    instance = cls()

    def split(independent: np.ndarray) -> tuple[np.ndarray, ...]:
        arr = np.asarray(independent, dtype=float)
        return (arr[:, 0], arr[:, 1]) if ndim == 2 else (arr,)

    def model(independent: np.ndarray, theta: np.ndarray) -> np.ndarray:
        coordinates = split(independent)
        value = np.asarray(instance.execute(*coordinates, np.asarray(theta, dtype=float)), dtype=float)
        return np.broadcast_to(value, coordinates[0].shape).copy()

    if callable(getattr(instance, "jacobian", None)):
        def jacobian(independent: np.ndarray, theta: np.ndarray) -> np.ndarray | None:
            coordinates = split(independent)
            try:
                value = np.asarray(instance.jacobian(*coordinates, np.asarray(theta, dtype=float)), dtype=float)
            except Exception:
                return None
            n = coordinates[0].shape[0]
            if value.shape == (count, n) and count != n:
                value = value.T  # a row per parameter: turned
            return value if value.shape == (n, count) and np.all(np.isfinite(value)) else None
        model.jacobian = jacobian  # type: ignore[attr-defined]
    if callable(getattr(instance, "initial_guess", None)):
        def initial_guess(*data: np.ndarray) -> list[float] | None:
            try:
                guess = instance.initial_guess(*(np.asarray(value, dtype=float) for value in data))
            except Exception:
                return None
            if guess is None:
                return None
            values = [float(value) for value in np.asarray(guess, dtype=float).ravel()]
            return values if len(values) == count and all(np.isfinite(values)) else None
        model.initial_guess = initial_guess  # type: ignore[attr-defined]
    return model
