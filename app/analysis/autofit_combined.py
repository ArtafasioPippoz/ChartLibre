"""Autofit's combinations of a library model with a straight line, as formulas of their own.

A model is read as offset + A g(x), and combined in two ways:

- ``g(x) × line``: offset + (A + C x) g(x), a model whose size changes along x;
- ``g(x) + line``: offset + A g(x) + C x, a model on a sloping background.

The offset or the amplitude is left out where it says nothing the other parameters do not: log(a x) already holds
a constant, and 1/x multiplied by x is one. Which ones is read off the derivatives with respect to the parameters,
at the data's own x: a term that is a combination of the others adds nothing to their rank.
"""
from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from functools import lru_cache
from typing import Any

import numpy as np
import sympy as sp

from app.analysis import fit as fit_engine
from app.functions import library

TIMES, PLUS = "× line", "+ line"
FORMS: tuple[str, ...] = (PLUS, TIMES)

#: Under this size, relative to the largest, a direction of the normalised derivatives is rounding.
RANK_TOLERANCE = 1e-8
#: Points the derivatives are compared on.
_RANK_POINTS = 200
#: How far from the values given the terms are compared too: at a value of its own (a power of 1, two equal rates) a
#: model can look like another.
_NUDGES = (0.0, 0.01, 0.1)


def name_of(base: str, form: str) -> str:
    return f"{base} {form}"


def split(name: str) -> tuple[str, str]:
    """(the library's model, the form) of a combination's name; (name, "") for any other model."""
    return next(((name[:-len(form) - 1], form) for form in FORMS if name.endswith(f" {form}")), (name, ""))


def _free_name(wanted: Sequence[str], taken: Sequence[str]) -> str:
    return next(name for name in wanted if name not in taken)


@lru_cache(maxsize=512)
def _parts(name: str) -> tuple[str, str, str]:
    """A library model as (offset, amplitude, shape): its two linear parameters, "" for one it has not, and the
    formula without them."""
    entry = library.get(name)
    if entry is None:
        raise ValueError(f"No library function called {name!r}.")
    formula = library.expression(entry)
    symbols = [sp.Symbol(param) for param in entry["params"]]
    offset = next((symbol for symbol in symbols if sp.diff(formula, symbol) == 1), None)
    core = formula if offset is None else formula.subs(offset, 0)
    amplitude = next((symbol for symbol in symbols if symbol != offset and core.subs(symbol, 0) == 0
                      and not sp.diff(core, symbol).has(symbol)), None)
    shape = core if amplitude is None else core.subs(amplitude, 1)
    return str(offset or ""), str(amplitude or ""), str(shape)


def _entry(base: Mapping[str, Any], form: str, *, offset: bool = True, amplitude: bool = True) -> dict[str, Any]:
    """The combination as a library entry; *offset* and *amplitude* False leave that term out (0 and 1).

    "linear" names its parameters that only multiply, the slope last.
    """
    own_offset, own_amplitude, shape = _parts(str(base["name"]))
    labels = dict(zip(base["params"], base["labels"]))
    a = own_offset or _free_name(("offset", "c0"), base["params"])
    b = own_amplitude or _free_name(("B", "scale", "b0"), base["params"])
    c = _free_name(("C", "slope", "c1"), (*base["params"], a, b))
    labels.setdefault(a, "offset")
    labels.setdefault(b, f"amplitude {b}")
    labels[c] = f"slope {c}"
    size = b if amplitude else "1"
    code = f"({size} + {c}*x)*({shape})" if form == TIMES else f"{size}*({shape}) + {c}*x"
    if offset:
        code += f" + {a}"
    left_out = {name for name, kept in ((a, offset), (b, amplitude)) if not kept}
    params = [name for name in (*base["params"], *(name for name in (a, b) if name not in base["params"]), c)
              if name not in left_out]
    values = dict(zip(base["params"], base["values"]))
    return {**base, "name": name_of(str(base["name"]), form), "base": str(base["name"]), "code": code,
            "params": params, "labels": [labels[name] for name in params],
            "values": [float(values.get(name, 1.0 if name == b else 0.0)) for name in params],
            "linear": [name for name in (a, b, c) if name in params],
            "description": f"{base['name']} combined with a straight line"}


def _rank(matrix: np.ndarray) -> int:
    with np.errstate(all="ignore"):
        norms = np.linalg.norm(matrix, axis=0)
    if not np.all(np.isfinite(norms)):
        raise ValueError("its derivatives are not finite on these data")
    matrix = matrix[:, norms > 0.0] / norms[norms > 0.0]
    sizes = np.linalg.svd(matrix, compute_uv=False) if matrix.size else np.empty(0)
    return int(np.sum(sizes > RANK_TOLERANCE * sizes[0])) if sizes.size else 0


def combine(base: Mapping[str, Any], form: str, x: np.ndarray, near: Mapping[str, float]) -> dict[str, Any]:
    """The library model *base* combined with a line in *form*, with no term the others already hold.

    *near*: values of the model's parameters, those of a fit or of a start: where the terms are compared.
    ValueError when the line gives the model nothing it had not.
    """
    entry = _entry(base, form)
    params, (a, b, c) = entry["params"], entry["linear"]
    if x.size > _RANK_POINTS:
        x = x[np.linspace(0, x.size - 1, _RANK_POINTS).astype(int)]
    span = float(np.max(np.abs(x))) or 1.0
    model = library.numeric(entry)

    def derivatives(nudge: float, slope: float) -> np.ndarray:
        point = np.array([near.get(name, 1.0) for name in params], dtype=float)
        point += nudge * np.where(point == 0.0, 1.0 / span, point) * np.cos(1.0 + np.arange(point.size))
        point[params.index(a)], point[params.index(b)], point[params.index(c)] = 0.0, 1.0, slope
        with np.errstate(all="ignore"):
            return np.asarray(fit_engine.model_jacobian(model, x, point), dtype=float)

    # With a slope of its own size, so that no term vanishes by chance; then with none and its column away: the
    # model alone, and a constant.
    full, wanted, alone = np.empty((0, 0)), 0, 0
    for nudge in _NUDGES:
        try:
            found = derivatives(nudge, 0.7 / span)
            rank, without = _rank(found), _rank(np.delete(derivatives(nudge, 0.0), params.index(c), axis=1))
        except ValueError:
            continue
        alone = max(alone, without)
        if rank > wanted:
            full, wanted = found, rank
    if not wanted:
        raise ValueError("its derivatives are not finite on these data")
    if wanted <= alone:
        raise ValueError("the line adds nothing to it")
    for keep_a, keep_b in ((False, True), (True, False), (False, False)):
        gone = [params.index(name) for name, kept in ((a, keep_a), (b, keep_b)) if not kept]
        if len(params) - len(gone) >= wanted and _rank(np.delete(full, gone, axis=1)) == wanted:
            smaller = _entry(base, form, offset=keep_a, amplitude=keep_b)
            if len(smaller["params"]) == wanted:
                return smaller
    return entry  # a parameter inside the model is the one too many: the fit says so


def solved_start(entry: Mapping[str, Any], model: Callable[..., np.ndarray], x: np.ndarray, y: np.ndarray,
              sigma: np.ndarray | None, near: Mapping[str, float]) -> np.ndarray | None:
    """A start for *entry*: the parameters inside the model from *near*, those that multiply solved on the data."""
    params = entry["params"]
    start = np.array([near.get(name, value) for name, value in zip(params, entry["values"])], dtype=float)
    linear = [params.index(name) for name in entry["linear"]]
    start[linear] = 0.0
    unit = np.ones_like(y) if sigma is None else 1.0 / sigma
    with np.errstate(all="ignore"):
        zero = model(x, start)
        columns = []
        for index in linear:
            one = start.copy()
            one[index] = 1.0
            columns.append((model(x, one) - zero) * unit)
    basis, target = np.column_stack(columns), (y - zero) * unit
    if not np.all(np.isfinite(basis)) or not np.all(np.isfinite(target)):
        return None
    with np.errstate(all="ignore"):
        norms = np.linalg.norm(basis, axis=0)
    if not np.all(np.isfinite(norms)):
        return None
    norms[norms == 0.0] = 1.0
    start[linear] = np.linalg.lstsq(basis / norms, target, rcond=None)[0] / norms
    return start
