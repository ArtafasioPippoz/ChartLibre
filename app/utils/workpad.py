"""The SymPy workpad's session: commands run one after another on one namespace, beside the project's tables.

Everything SymPy offers is there (``from sympy import *``), with a few words for the project:

    Analysis(name, table, columns or roles={...}, **parameters)   run an analysis; its result has report,
                         report_text, tables, table(name), figures, code(), rerun()
    Chart(type, table, y, x=, title=)   a chart; analysis_names(), describe_analysis(name)
    Model(name)          a saved prediction model: predict(table or DataFrame), describe(); models() lists them;
                         an analysis that fits one gives result.fitted, result.save_model(name)
    get(table, column)   a column - numbers as a numpy array, else a list; get(table) the whole table as a dict
    tables(), columns(table)
    put(table, {column: values})   a new table (Undo takes it back); also save, store, write
    plot(chart_type, x=..., y=..., group=..., title=...)   a chart; each role a column's values, or with
                         table="name" the names of its columns
    mean, std, median, minimum, maximum, count   on lists and arrays

With the filter on (the default) a command is read before it runs, and imports, names starting with "_", eval, exec,
open, NumPy's file and pickle functions and the like are refused; lambdify takes SymPy expressions, not text. It stops
a mistake or a line pasted from the web, not someone set on harm: it is no sandbox. What protects this computer from
another person's project is trust - its saved analysis functions run only once trusted here (TRUST_KEY).
"""

from __future__ import annotations

import ast
import builtins
import contextlib
import io
from collections.abc import Callable, Iterable, Mapping
from typing import Any

import numpy as np
import pandas as pd

from app.utils.assistant import AssistantTools
from app.utils.config import get_value, set_value

#: Builtins a workpad may call with the filter on.
SAFE_BUILTINS = (
    "abs", "all", "any", "bool", "complex", "dict", "divmod", "enumerate", "filter", "float", "format", "int",
    "isinstance", "len", "list", "map", "max", "min", "pow", "print", "range", "repr", "reversed", "round", "set",
    "slice", "sorted", "str", "sum", "tuple", "type", "zip", "True", "False", "None",
    "ArithmeticError", "Exception", "ValueError", "TypeError", "ZeroDivisionError",
)

#: Names refused with the filter on, wherever they appear.
UNSAFE_NAMES = frozenset({
    "eval", "exec", "compile", "open", "input", "globals", "locals", "vars", "getattr", "setattr", "delattr",
    "breakpoint", "help", "exit", "quit", "memoryview", "classmethod", "staticmethod", "super", "object",
    # SymPy's own doors to Python: they run text as code.
    "sympify", "S", "parse_expr", "lambdastr", "init_session", "preview", "var",
    # NumPy's doors to files and to pickles.
    "load", "fromfile", "tofile", "savez", "savez_compressed", "savetxt", "memmap", "ctypeslib",
})

#: Attributes refused as well: the modules behind the names above, reached as sympy.x or np.x.
UNSAFE_ATTRIBUTES = UNSAFE_NAMES | frozenset({
    "save",  # np.save; save() itself is the workpad's word for put()
    "lambdify", "utilities", "parsing", "external", "interactive", "testing", "autowrap", "ufuncify", "codegen",
    "lib", "f2py", "distutils",
})


#: user.json key: false lets the workpad run imports, eval, open... (Preferences > Advanced).
WORKPAD_FILTER_KEY = "workpad_filter"


def workpad_filter_enabled() -> bool:
    """Whether commands are read before they run (the default); Preferences > Advanced turns it off."""
    return bool(get_value(WORKPAD_FILTER_KEY, True))


#: user.json key: the fingerprints of the project analysis functions this computer runs - those saved here, and
#: those the user trusted when asked. The filter above is no barrier against another person's code: trust is.
TRUST_KEY = "trusted_analysis_functions"


def fingerprint(function: Mapping[str, Any]) -> str:
    """What a saved analysis function runs, as one hash: edited elsewhere, it is a new function."""
    import hashlib

    return hashlib.sha256(str(function.get("code", "")).strip().encode("utf-8")).hexdigest()


def _trusted() -> set[str]:
    value = get_value(TRUST_KEY, [])
    return {str(item) for item in value} if isinstance(value, list) else set()


def is_trusted(function: Mapping[str, Any]) -> bool:
    return fingerprint(function) in _trusted()


def trust(functions: Iterable[Mapping[str, Any]]) -> None:
    """Remember on this computer that these analysis functions may run."""
    known = _trusted()
    new = {fingerprint(function) for function in functions} - known
    if new:
        set_value(TRUST_KEY, sorted(known | new))


def _checked_lambdify(lambdify: Callable[..., Any]) -> Callable[..., Any]:
    """SymPy's lambdify, refusing what it would paste into its generated code as text: a string for the
    expression or the arguments, a module named by a string it does not know, a symbol whose name is not a name."""
    import sympy

    modules_known = {"numpy", "math", "mpmath", "scipy", "sympy", "cmath"}

    def texts(value: Any) -> Iterable[Any]:
        if isinstance(value, (list, tuple, set)):
            for item in value:
                yield from texts(item)
        else:
            yield value

    def checked(args: Any, expr: Any, modules: Any = None, *rest: Any, **options: Any) -> Any:
        if any(isinstance(value, str) for value in texts(expr)):
            raise UnsafeCommand("lambdify takes a SymPy expression here, not text.")
        if any(isinstance(value, str) and not value.isidentifier() for value in texts(args)):
            raise UnsafeCommand("lambdify: an argument given as text must be a plain name.")
        for value in (*texts(args), *texts(expr)):
            if isinstance(value, sympy.Basic):
                for atom in value.atoms(sympy.Symbol, sympy.core.function.AppliedUndef):
                    name = atom.func.__name__ if isinstance(atom, sympy.core.function.AppliedUndef) else atom.name
                    if not name.isidentifier() or "__" in name:
                        raise UnsafeCommand(f"lambdify: '{name}' is not a name.")
        for module in texts(modules):
            if isinstance(module, str) and module not in modules_known:
                raise UnsafeCommand(f"lambdify: the module '{module}' is not allowed in the workpad.")
        return lambdify(args, expr, modules, *rest, **options)

    return checked


class UnsafeCommand(ValueError):
    """A command the filter refuses: what, and where."""


def check(source: str) -> ast.Module:
    """*source* parsed, or UnsafeCommand naming the first construct the filter refuses."""
    tree = ast.parse(source, mode="exec")
    for node in ast.walk(tree):
        line = getattr(node, "lineno", 0)
        if isinstance(node, ast.Import | ast.ImportFrom):
            raise UnsafeCommand(f"Line {line}: import is not allowed in the workpad.")
        if isinstance(node, ast.Global | ast.Nonlocal | ast.AsyncFunctionDef | ast.Await | ast.ClassDef):
            raise UnsafeCommand(f"Line {line}: {type(node).__name__.lower()} is not allowed in the workpad.")
        if isinstance(node, ast.Name) and (node.id.startswith("_") or node.id in UNSAFE_NAMES):
            raise UnsafeCommand(f"Line {line}: '{node.id}' is not allowed in the workpad.")
        if isinstance(node, ast.Attribute) and node.attr in UNSAFE_ATTRIBUTES:
            raise UnsafeCommand(f"Line {line}: '.{node.attr}' is not allowed in the workpad.")
        if isinstance(node, ast.Attribute) and node.attr.startswith("_"):
            raise UnsafeCommand(f"Line {line}: '.{node.attr}' is not allowed in the workpad.")
        if isinstance(node, ast.arg) and node.arg.startswith("_"):
            raise UnsafeCommand(f"Line {line}: '{node.arg}' is not allowed in the workpad.")
        if isinstance(node, ast.Constant) and isinstance(node.value, str) and "__" in node.value:
            raise UnsafeCommand(f"Line {line}: text with '__' is not allowed in the workpad.")
    return tree


def _values(data: Any) -> list[Any]:
    """*data* - a list, an array, a SymPy matrix, a pandas column - as a flat list of plain values."""
    if hasattr(data, "tolist") and not isinstance(data, np.ndarray):
        data = data.tolist()
    array = np.asarray(data, dtype=object).ravel()
    plain = []
    for value in array:
        if hasattr(value, "is_number") and value.is_number:
            value = complex(value) if not value.is_real else float(value)
        plain.append(value)
    return plain


def _numbers(data: Any) -> np.ndarray:
    return np.asarray([float(value) for value in _values(data)], dtype=float)


class Workpad:
    """One session on *repo()*; *changed(figure_ids)* tells the window the project changed."""

    def __init__(self, repo: Callable[[], Any], *, changed: Callable[[list[int]], None] = lambda figures: None,
                 safe: bool | None = None) -> None:
        self._repo = repo
        self._changed = changed
        #: None: follow Preferences > Advanced; True or False: fixed (the tests).
        self._safe_fixed = safe
        self._namespace: dict[str, Any] | None = None
        self.untrusted_functions: list[dict[str, str]] = []
        self._default_names: dict[str, Any] = {}

    @property
    def safe(self) -> bool:
        """Whether commands are filtered: Preferences' setting unless the session was made with its own."""
        return workpad_filter_enabled() if self._safe_fixed is None else self._safe_fixed

    @safe.setter
    def safe(self, value: bool | None) -> None:
        self._safe_fixed = value

    def reset(self) -> None:
        """Forget every name: a new session."""
        self._namespace = None

    @property
    def namespace(self) -> dict[str, Any]:
        """The session's names, built when first read: SymPy takes half a second to import."""
        if self._namespace is None:
            self._namespace = self._new_namespace()
            self._builtins_namespace()
        return self._namespace

    def _new_namespace(self) -> dict[str, Any]:
        import sympy

        namespace: dict[str, Any] = {name: getattr(sympy, name) for name in sympy.__all__}
        from app import analysis_api

        analysis, chart, model = analysis_api.make_callables(self._repo, on_change=self._changed)
        namespace.update(
            sympy=sympy, np=np,
            # Analyses and charts as calls (app/analysis_api.py): Analysis("Fit Y by X", "table", ["column"], ...)
            Analysis=analysis, Chart=chart, Model=model, analysis_names=analysis_api.analysis_names,
            models=lambda: analysis_api.model_names(self._repo()),
            describe_analysis=analysis_api.describe_analysis,
            get=self.get, tables=self.tables, columns=self.columns, plot=self.plot,
            put=self.put, save=self.put, store=self.put, write=self.put,
            mean=lambda data: float(np.nanmean(_numbers(data))),
            std=lambda data: float(np.nanstd(_numbers(data), ddof=1)),
            median=lambda data: float(np.nanmedian(_numbers(data))),
            minimum=lambda data: float(np.nanmin(_numbers(data))),
            maximum=lambda data: float(np.nanmax(_numbers(data))),
            count=lambda data: len(_values(data)),
        )
        # What the session starts with, to tell the user's own names from: of this session, since
        # the words made here (mean, get...) are new objects at every reset.
        self._default_names = dict(namespace)
        return namespace

    def _builtins_namespace(self) -> None:
        import sympy

        if self.safe:
            self.namespace["__builtins__"] = {name: getattr(builtins, name) for name in SAFE_BUILTINS}
            if self.namespace.get("lambdify") is sympy.lambdify:
                self.namespace["lambdify"] = _checked_lambdify(sympy.lambdify)
        else:
            self.namespace["__builtins__"] = builtins.__dict__
            if self.namespace.get("lambdify") is not sympy.lambdify and "lambdify" in self._default_names:
                self.namespace["lambdify"] = sympy.lambdify

    def names(self) -> dict[str, str]:
        """The names the user defined, each with a short view of its value."""
        if self._namespace is None:
            return {}  # nothing run yet
        defaults = self._default_names
        shown = {}
        for name, value in self.namespace.items():
            if name.startswith("_") or (name in defaults and defaults[name] is value):
                continue
            text = " ".join(str(value).split())
            shown[name] = text if len(text) <= 60 else text[:57] + "..."
        return shown

    def run(self, source: str) -> tuple[str, Any]:
        """Run *source*; return what it printed and the value of its last line when that is an expression.

        Raises UnsafeCommand when the filter refuses it, or the command's own error.
        """
        self._builtins_namespace()
        self._load_saved_functions()
        tree = check(source) if self.safe else ast.parse(source, mode="exec")
        last = tree.body.pop() if tree.body and isinstance(tree.body[-1], ast.Expr) else None
        printed = io.StringIO()
        value = None
        with contextlib.redirect_stdout(printed):
            if tree.body:
                exec(compile(tree, "<workpad>", "exec"), self.namespace)  # noqa: S102 - the workpad's purpose
            if last is not None:
                expression = ast.Expression(last.value)
                value = eval(compile(expression, "<workpad>", "eval"), self.namespace)  # noqa: S307
        if value is not None:
            self.namespace["ans"] = value
        return printed.getvalue(), value

    # ------------------------------------------------------------------
    # The project's tables
    # ------------------------------------------------------------------

    def _load_saved_functions(self) -> None:
        """The project's saved analysis functions defined in the session (each one read by the filter first)."""
        try:
            saved = self._repo().analysis_functions()
        except Exception:  # no project open, or a project without the table
            return
        names = []
        #: The project's functions left out: not trusted on this computer (the panel offers to trust them).
        self.untrusted_functions = [row for row in saved if not is_trusted(row)]
        for row in saved:
            if not is_trusted(row):
                continue
            try:
                tree = check(row["code"]) if self.safe else ast.parse(row["code"], mode="exec")
                exec(compile(tree, f"<function {row['name']}>", "exec"), self.namespace)  # noqa: S102
                names.append(row["name"])
            except Exception:
                continue  # a function that no longer reads: left out, never the reason a command fails
        self.namespace["functions"] = lambda: {row["name"]: row["description"] for row in saved if row["name"] in names}

    def _tools(self) -> AssistantTools:
        return AssistantTools(self._repo(), confirm=lambda question: True, changed=self._changed,
                              current_figure=lambda: None)

    def tables(self) -> list[str]:
        """The project's tables."""
        return [str(name) for name in self._repo().list_user_tables()["Table"]]

    def columns(self, table: str) -> list[str]:
        """*table*'s columns."""
        table = self._tools()._table(table)
        return [str(name) for name in self._repo().get_columns(table) if name not in ("Hide", "Selected")]

    def get(self, table: str, column: str | None = None) -> Any:
        """*column* of *table*: numbers as a numpy array, else a list. Without *column*, every column, as a dict."""
        tools = self._tools()
        table = tools._table(table)
        names = [column] if column is not None else self.columns(table)
        names = tools._columns(table, names)
        frame = self._repo().query_df(f"SELECT {', '.join(_quote(name) for name in names)} FROM {_quote(table)}")
        result = {name: _column_values(frame[name]) for name in names}
        return result[names[0]] if column is not None else result

    def put(self, table: str, data: Mapping[str, Any]) -> str:
        """A new table *table* from *data* (column -> values); the name made unique. Its name back."""
        repo = self._repo()
        columns = {str(name): _values(values) for name, values in data.items()}
        lengths = {len(values) for values in columns.values()}
        if len(lengths) > 1:
            raise ValueError(f"The columns have different lengths: {sorted(lengths)}.")
        name = _unique(table, self.tables())
        repo.snapshot_for_undo([], label=f"Workpad: table '{name}'")
        repo.import_dataframe(pd.DataFrame(columns), table_name=name, normalize_columns=False)
        self._changed([])
        return name

    def plot(self, chart_type: str, *, table: str = "", title: str = "", **roles: Any) -> str:
        """A chart of *chart_type*: each role (x=, y=, group=, color=...) a column's values or, with *table*,
        a column's name. y may be several (a list of names, or a dict name -> values)."""
        if "y" not in roles and not roles:
            raise ValueError("plot needs at least one role, e.g. plot('Scatter', x=xs, y=ys).")
        if not table:
            data: dict[str, Any] = {}
            names: dict[str, Any] = {}
            for role, values in roles.items():
                if role == "y" and isinstance(values, Mapping):
                    names["y"] = [str(key) for key in values]
                    data.update({str(key): column for key, column in values.items()})
                else:
                    data[role] = values
                    names[role] = role
            table = self.put(f"Workpad {chart_type}", data)
            roles = names
        y = roles.pop("y", None)
        y_columns = [y] if isinstance(y, str) else list(y or [])
        if not y_columns:
            # A chart without y (a histogram): its first role is the one drawn.
            first = next(iter(roles))
            y_columns = [roles.pop(first)]
        x = roles.pop("x", "")
        roles_text = ", ".join(f"{role}={name}" for role, name in roles.items())
        tools = self._tools()
        return tools._tool_create_chart(table, chart_type, y_columns, x=str(x or ""), title=title,
                                        roles_text=roles_text)


def _quote(name: str) -> str:
    return '"' + str(name).replace('"', '""') + '"'


def _column_values(values: pd.Series) -> Any:
    numbers = pd.to_numeric(values, errors="coerce")
    if values.notna().sum() and numbers.notna().sum() == values.notna().sum():
        return numbers.to_numpy(dtype=float)
    return values.tolist()


def _unique(name: str, taken: Iterable[str]) -> str:
    taken_lower = {item.lower() for item in taken}
    candidate, number = name, 2
    while candidate.lower() in taken_lower:
        candidate, number = f"{name} {number}", number + 1
    return candidate


__all__ = ["UnsafeCommand", "Workpad", "check"]
