"""The report of Calculus' function study, as HTML: its formulas, symmetries, points, asymptotes and limits - of
f(x), of f(x, y), or of a complex f(z)."""
from __future__ import annotations

import html
import re
from collections.abc import Mapping
from typing import Any

from app.analysis import complex_study
from app.analysis import symbolic_calculus as symbolic
from app.utils import report_html
from app.utils.i18n import _


def readable(text: str) -> str:
    """A SymPy formula as one reads it: 1e-12 for 1.0e-12, x^2, a·x, n for the guard pos(n)."""
    text = re.sub(r"\d+\.\d+(?:e[+-]?\d+)?", lambda match: f"{float(match.group()):.6g}", text)
    text = re.sub(r"\b(?:pos|nz|safe|finite)\((\w+)\)", r"\1", text)
    text = text.replace("hyp2f1(", "₂F₁(").replace("lowergamma(", "γ(")
    text = re.sub(r"\boo\b", "∞", re.sub(r"\bpi\b", "π", text))
    return re.sub(r"\bAbs\(([^()]+)\)", r"|\1|", text).replace("**", "^").replace("*", "·")


def _readable_domain(text: str) -> str:
    """SymPy's Interval(...) and Union(...) as brackets, its infinities and the whole line as signs."""
    brackets = {"": "[]", ".open": "()", ".Lopen": "(]", ".Ropen": "[)"}
    within = text.endswith(symbolic.IN_INTERVAL)
    text = text.removesuffix(symbolic.IN_INTERVAL)

    def end(value: str) -> str:
        if value in ("oo", "-oo"):
            return value.replace("oo", "∞").replace("-", "−")
        try:
            return f"{float(value):.6g}"
        except ValueError:
            return readable(value)  # sqrt(2), pi

    def interval(match: re.Match) -> str:
        left, right = brackets[match.group(1) or ""]
        first, last = end(match.group(2)), end(match.group(3))
        # An infinity is never reached: SymPy's plain Interval(1, oo) is closed at 1 only.
        left = "(" if first == "−∞" else left
        right = ")" if last == "∞" else right
        return f"{left}{first}, {last}{right}"

    number = r"((?:[^,()]|\([^()]*\))+)"
    text = re.sub(rf"Interval(\.open|\.Lopen|\.Ropen)?\({number}, {number}\)", interval, text)
    if text.startswith("Union(") and text.endswith(")"):
        text = re.sub(r"(?<=[\])]), (?=[\[(])", " ∪ ", text[len("Union("):-1])
    text = {"Reals": "ℝ"}.get(text, text)
    return _("{domain} (in the interval studied)").format(domain=text) if within else text


def _symmetry_lines(symmetry: symbolic.Symmetry) -> list[tuple[str, str]]:
    """Parity, period, axes and centres, as label and value."""
    parity = {"even": _("Even: f(-x) = f(x)"), "odd": _("Odd: f(-x) = -f(x)"), "both": _("Even and odd: f(x) = 0")}
    lines = [(_("Parity"), parity.get(symmetry.parity, _("Neither even nor odd")))]
    if symmetry.period is None:
        lines.append((_("Period"), _("No period found")))
    else:
        text, length = readable(symmetry.period[0]), f"{symmetry.period[1]:.6g}"
        lines.append((_("Period"), text if text == length else f"{text} = {length}"))
        if symmetry.half_wave:
            lines.append((_("Half-wave"), "f(x + T/2) = -f(x)"))

    def listed(items: list[str]) -> str:
        return ", ".join(items[:8]) + (", ..." if len(items) > 8 else "") if items else _("None in this interval.")

    # + 0.0: no "-0".
    lines.append((_("Axes of symmetry"), listed([f"x = {round(c, 9) + 0.0:.6g}" for c in symmetry.axes])))
    lines.append((_("Centres of symmetry"), listed([f"({round(c, 9) + 0.0:.6g}; {round(d, 9) + 0.0:.6g})"
                                                    for c, d in symmetry.centres])))
    return lines


def kind_names() -> dict[str, str]:
    """What each kind of point is called."""
    return {"maximum": _("Maximum"), "minimum": _("Minimum"), "stationary": _("Stationary"),
            "inflection": _("Inflection"), "zero": _("Zero"), "saddle": _("Saddle"), "undecided": _("Undecided"),
            "pole": _("Pole"), "essential": _("Essential"), "removable": _("Removable"),
            "branch point": _("Branch point")}


def _parameters(study: Mapping[str, Any]) -> list[tuple[str, str]]:
    values = ", ".join(f"{key} = {value:.6g}" for key, value in study["parameters"].items())
    return [(_("Parameters"), values)] if values else []


def _formulas(study: Mapping[str, Any]) -> str:
    return report_html.section(_("Formulas"), report_html.table(
        ("", _("Formula")), [(html.escape(label), html.escape(readable(text) if text else _("not found")))
                             for label, text in study["formulas"]], align=("left", "left"), wrap=True))


def study_sections(result: Any) -> str:
    """One series' study, and the axes asked for that could not be drawn."""
    missing = (result.study or {}).get("not_drawn")
    return _found_sections(result) + (report_html.section(_("Not drawn"), report_html.summary_table(
        [(label, html.escape(reason)) for label, reason in missing])) if missing else "")


def _found_sections(result: Any) -> str:
    """The formulas, then zeros, extrema, inflections and limits, a table each."""
    study = result.study or {}
    if "missing" in study:
        return report_html.section(result.source_name, report_html.note(study["missing"]))
    if "critical" in study:
        return _surface_study_sections(result.source_name, study)
    number = report_html.format_number

    def table(title: str, headers: tuple[str, ...], rows: list[tuple[str, ...]]) -> str:
        return report_html.section(title, report_html.table(
            headers, rows, align=("left",) + ("right",) * (len(headers) - 1),
            empty_message=_("None in this interval.")))

    start, stop = study["interval"]
    about = [(_("Interval"), f"[{start:.6g}, {stop:.6g}]"), (_("Domain"), _readable_domain(study["domain"])),
             *_parameters(study)]
    points = study["points"]
    kinds = kind_names()
    asymptote_kinds = {"vertical": _("Vertical"), "horizontal": _("Horizontal"), "oblique": _("Oblique")}
    return "".join((
        report_html.section(result.source_name, report_html.summary_table(about),
                            report_html.note(study["note"]) if study["note"] else ""),
        _formulas(study),
        report_html.section(_("Symmetries"), report_html.summary_table(_symmetry_lines(study["symmetry"]))),
        table(_("Zeros"), ("x",), [(number(x),) for x, _y, kind in points if kind == "zero"]),
        table(_("Maxima and minima"), (_("Kind"), "x", "f(x)"),
              [(kinds[kind], number(x), number(y)) for x, y, kind in points
               if kind in ("maximum", "minimum", "stationary")]),
        table(_("Inflections"), ("x", "f(x)"), [(number(x), number(y)) for x, y, kind in points
                                                # The slope 0 with one sign on both sides: a flat inflection.
                                                if kind in ("inflection", "stationary")]),
        report_html.section(_("Asymptotes"), report_html.table(
            (_("Kind"), _("Equation"), _("Where")),
            [(asymptote_kinds[kind], html.escape(readable(equation)),
              html.escape(where.replace("->", "→").replace("oo", "∞")))
             for kind, equation, where in study["asymptotes"]],
            align=("left", "left", "left"), empty_message=_("None found.")),
            "" if study["asymptotes_complete"] else report_html.note(
                _("Not every limit could be computed: there may be others."))),
        table(_("Limits"), ("", _("Value")),
              [(html.escape(label.replace("->", "→").replace("oo", "∞")), html.escape(readable(value)))
               for label, value in study["limits"].items()]),
        _complex_sections(study["complex"]) if study.get("complex") is not None else "",
    ))


def _complex_number(value: complex) -> str:
    """1 + 2i, with what is only rounding left out."""
    tiny = 1e-9 * max(1.0, abs(value))
    real, imaginary = (0.0 if abs(part) < tiny else part for part in (value.real, value.imag))
    size = "" if f"{abs(imaginary):.6g}" == "1" else f"{abs(imaginary):.6g}"
    if not imaginary:
        return f"{real:.6g}"
    if not real:
        return f"{'-' if imaginary < 0 else ''}{size}i"
    return f"{real:.6g} {'-' if imaginary < 0 else '+'} {size}i"


def _complex_sections(found: complex_study.ComplexStudy) -> str:
    """The function on the complex plane: its zeros, and its singularities with order and residue."""
    title = _("Complex plane")
    if found.refused:
        return report_html.section(title, report_html.note(
            _("Not studied - {reason}.").format(reason=found.refused)))
    kinds = kind_names()
    if found.region is None:
        where = _("The whole plane")
    else:
        left, right, low, high = found.region
        where = f"Re z: {left:.4g} … {right:.4g}, Im z: {low:.4g} … {high:.4g}"
    notes = "" if found.complete else report_html.note(
        _("The count could not be confirmed: there may be other zeros or singularities."))
    return "".join((
        report_html.section(title, report_html.summary_table([(_("Region"), where)]), notes),
        report_html.section(_("Singularities"), report_html.table(
            (_("Kind"), "z", _("Order"), _("Residue")),
            [(kinds[point.kind], _complex_number(point.at), str(point.order or ""),
              "" if point.residue is None else _complex_number(point.residue)) for point in found.singularities],
            align=("left", "right", "right", "right"), empty_message=_("None found."))),
        report_html.section(_("Complex zeros"), report_html.table(
            ("z", _("Multiplicity")), [(_complex_number(at), str(times)) for at, times in found.zeros],
            align=("right", "right"), empty_message=_("None found."))),
    ))


def _surface_study_sections(name: str, study: Mapping[str, Any]) -> str:
    """The study of f(x, y): its formulas and its critical points - and the complex function it draws, if any."""
    number = report_html.format_number
    kinds = kind_names()
    (x_low, x_high), (y_low, y_high) = study["ranges"]
    about = [(_("Interval"), f"x: [{x_low:.6g}, {x_high:.6g}], y: [{y_low:.6g}, {y_high:.6g}]"), *_parameters(study)]
    sections = [report_html.section(name, report_html.summary_table(about))]
    if study["formulas"]:
        sections.append(_formulas(study))
    if study.get("complex") is not None:
        return "".join(sections) + _complex_sections(study["complex"])
    points, complete = study["critical"]
    sections.append(report_html.section(_("Critical points"), report_html.table(
        (_("Kind"), "x", "y", "f(x, y)"),
        [(kinds[point.kind], number(round(point.x, 9) + 0.0), number(round(point.y, 9) + 0.0), number(point.z))
         for point in points],
        align=("left", "right", "right", "right"), empty_message=_("None in this interval.")),
        "" if complete else report_html.note(
            _("The gradient is zero along a line, or at too many points: not all are listed."))))
    return "".join(sections)
