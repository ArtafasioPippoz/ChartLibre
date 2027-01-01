"""Interim looks: the group-sequential boundaries a trial may stop at for efficacy, what they cost, and whether the
z statistics seen so far have crossed them.

Reads no series and no table. OK writes the boundary as a table and draws it against the information fraction. The
arithmetic is clinical_trials.interim.
"""
from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any, ClassVar

import numpy as np
import pandas as pd

from app import SVG
from app.plugin_api.data_operations.dialog_base import DataOperationDialogBase
from app.plugin_api.data_operations.parameter_spec import ChoiceParam, FloatParam, IntParam, TextParam
from app.plugin_api.data_operations.results import TableResult
from app.utils import report_html
from app.utils.i18n import _
from clinical_trials import interim

KINDS = (("O'Brien-Fleming", interim.OBRIEN_FLEMING), ("Pocock", interim.POCOCK),
         ("Lan-DeMets, O'Brien-Fleming type", interim.SPEND_OBRIEN_FLEMING),
         ("Lan-DeMets, Pocock type", interim.SPEND_POCOCK))


@dataclass(slots=True)
class InterimResult(TableResult):
    result_name: str
    boundary: interim.Boundary
    two_sided: bool
    sizes: np.ndarray | None
    observed: list[float]
    settings: list[tuple[str, Any]]
    metadata: dict[str, Any] = field(default_factory=dict)
    source_name: str = "Trial"

    @property
    def model_name(self) -> str:
        return "Interim looks"

    def to_df(self) -> pd.DataFrame:
        found = self.boundary
        columns: dict[str, Any] = {"Analysis": np.arange(1, len(found.z) + 1), "Information": found.times}
        if self.sizes is not None:
            columns["Size"] = self.sizes
        columns |= {"Z boundary": found.z, "Nominal p": found.nominal_p, "Alpha spent": found.alpha_spent,
                    "Power reached": found.power}
        if self.observed:
            columns["Observed z"] = [*self.observed, *[np.nan] * (len(found.z) - len(self.observed))]
        return pd.DataFrame(columns)

    def preview(self, dialog: InterimDialog, axis_id: int) -> None:
        table_name = dialog.preview_table_name(axis_id, self)
        dialog.write_result_table(table_name, self)
        dialog.remember_preview_table(table_name)
        dialog.draw_boundary(table_name, self)

    def apply(self, dialog: InterimDialog, axis_id: int) -> None:
        table_name = dialog.result_table_name(axis_id, self)
        dialog.write_result_table(table_name, self)
        dialog.draw_boundary(table_name, self)


class InterimDialog(DataOperationDialogBase):
    DESTINATIONS = (DataOperationDialogBase.DEST_NEW_AXIS, DataOperationDialogBase.DEST_NEW_FIGURE,
                    DataOperationDialogBase.DEST_SAME_AXIS)
    DEFAULT_DESTINATION = DataOperationDialogBase.DEST_NEW_FIGURE
    Name = "Interim looks"
    Description = "When a trial looked at before its end may stop: group-sequential boundaries"
    Icon = SVG.STATISTICS
    Keywords: str = ("interim analysis analisi ad interim group sequential sequenziale boundary confini stopping rule "
                     "O'Brien-Fleming Pocock Lan-DeMets alpha spending clinical trial studio clinico")
    Goals: ClassVar[list[str]] = ["experiment"]
    Category = "Clinical trials"
    Order = 86
    WINDOW_SIZE = (900, 620)
    INPUT_MINIMUM_POINTS = 0
    SHOWS_SERIES_SELECTOR = False
    SHOW_DATA = False
    RESULT_TABLE_PREFIX = "Interim"
    RESULT_TABLE_VARIANT = None
    GENERATES = True

    PARAMS = (
        ChoiceParam("kind", "Boundary", tooltip="O'Brien-Fleming is hard to cross early and costs little; Pocock is "
                    "the same at every look. With Lan-DeMets, the looks may move during the trial.",
                    choices=KINDS, default_value=interim.OBRIEN_FLEMING),
        IntParam("looks", "Looks", tooltip="The analyses, the last one included, equally spaced. "
                 "Not used when the information fractions are given.", default_value=3, minimum=1, maximum=interim.MAX_LOOKS),
        TextParam("times", "Information fractions", tooltip="When the looks are not equally spaced: the share of the "
                  "subjects, or of the events, at each one. The last is 1.",
                  placeholder="optional, e.g. 0.5, 0.75, 1"),
        ChoiceParam("sides", "Alternative", tooltip="One-sided: the trial stops only for a positive z.",
                    choices=(("Two-sided", "two"), ("One-sided", "one")), default_value="two"),
        FloatParam("alpha_two", "Significance level (α), two-sided", tooltip="Of the whole trial, all looks together.",
                   default_value=0.05, minimum=0.0001, maximum=0.499, decimals=4, step=0.01,
                   visible_for={"sides": ("two",)}),
        FloatParam("alpha_one", "Significance level (α), one-sided", tooltip="Of the whole trial, all looks together.",
                   default_value=0.025, minimum=0.0001, maximum=0.499, decimals=4, step=0.005,
                   visible_for={"sides": ("one",)}),
        FloatParam("power", "Power", tooltip="Of the whole trial, all looks together.", default_value=0.9,
                   minimum=0.5, maximum=0.999, decimals=3, step=0.05),
        IntParam("fixed_size", "Size without looks", tooltip="Subjects, or events, of the trial with one analysis, at "
                 "the same α and power. 0: leave the sizes out.", default_value=0, minimum=0, maximum=10_000_000),
        TextParam("observed", "Observed z", tooltip="The z statistics of the looks done so far, to see whether they "
                  "crossed the boundary.", placeholder="optional, e.g. 1.2, 2.6"),
    )

    def __init__(self, **kwargs: Any) -> None:
        super().__init__(**kwargs)
        self.axis_series_panel.setVisible(False)
        self.mark_results_stale()

    def selected_series(self) -> list[Any]:
        return []

    def compute_results(self) -> Sequence[InterimResult]:
        v = self.parameter_values()
        kind, two_sided = str(v["kind"]), v["sides"] == "two"
        alpha_name = "alpha_two" if two_sided else "alpha_one"
        alpha, power = float(v[alpha_name]), float(v["power"])
        times = interim.parse_numbers(str(v["times"])) or interim.equal_looks(int(v["looks"]))
        found = interim.boundary(kind, times, alpha=alpha, two_sided=two_sided, power=power)
        observed = interim.parse_numbers(str(v["observed"]))
        if len(observed) > len(found.z):
            raise ValueError("There are more observed z than looks.")
        fixed = int(v["fixed_size"])
        labels = {spec.name: spec.label for spec in self.PARAMS}
        settings: list[tuple[str, Any]] = [
            (_("Boundary"), _(next(label for label, key in KINDS if key == kind))), (_("Looks"), len(found.z)),
            (_(labels[alpha_name]), f"{alpha:g}"), (_("Power"), f"{power:g}")]
        if fixed:
            settings.append((_("Size without looks"), f"{fixed:,}"))
        return [InterimResult(result_name=_("Interim looks"), boundary=found, two_sided=two_sided,
                              sizes=interim.sizes(found, fixed) if fixed else None, observed=observed,
                              settings=settings)]

    def resolve_target_axis_id(self, selected_axis_id: int, results: Sequence[Any]) -> int:
        """The boundary is drawn as a figure of its own: nothing is added to the selected axis."""
        del results
        return selected_axis_id

    def draw_boundary(self, table_name: str, result: InterimResult) -> None:
        bounds = [(_("Boundary"), "")] + ([(_("Lower boundary"), "-")] if result.two_sided else [])
        def style(line: str, marker: str, color: str) -> dict[str, Any]:
            return {**self.generated_style_filter, "linestyle": line, "marker": marker, "markersize": 6.0,
                    "color": color}

        series = [(label, f'SELECT "Information" AS x, {sign}"Z boundary" AS y FROM "{table_name}"',
                   {"x": "x", "y": "y"}, style("-", "o", "#c0392b")) for label, sign in bounds]
        if result.observed:
            series.append((_("Observed z"), f'SELECT "Information" AS x, "Observed z" AS y FROM "{table_name}" '
                           'WHERE "Observed z" IS NOT NULL', {"x": "x", "y": "y"}, style("--", "s", "#1f5f99")))
        self.create_report_figure(result.result_name, self.format_results([result]),
                                  [("Scatter Plot", _("Interim looks"), _("Information fraction"), "z", series,
                                    {"grid": True})])

    def results_subtitle(self, results: Sequence[Any]) -> str:
        return ""

    def result_section(self, result: InterimResult) -> str:
        found = result.boundary
        blocks = []
        if result.observed:
            look = interim.crossed_at(found, result.observed, two_sided=result.two_sided)
            outcome = (_("Crossed at look {look}").format(look=look) if look else
                       _("Not crossed at the last look: no effect shown") if len(result.observed) == len(found.z) else
                       _("Not crossed up to look {look}: the trial goes on").format(look=len(result.observed)))
            blocks.append(report_html.section(_("Observed"), report_html.summary_table([(_("Boundary"), outcome)])))
        blocks.append(report_html.section(_("Boundary"), report_html.frame_table(
            result.to_df(), _, p_columns=("Nominal p",), digits=4)))
        cost = [(_("Largest size"), found.inflation), (_("Size expected with no effect"), found.expected_null),
                (_("Size expected with the effect sought"), found.expected_effect)]
        blocks.append(report_html.section(_("Against the trial without looks"), report_html.summary_table(
            [(label, f"{100 * value:.1f}%") for label, value in cost])))
        blocks.append(report_html.section(_("Settings"), report_html.summary_table(result.settings)))
        return "".join(blocks)

    def how_to_read(self, results: Sequence[Any]) -> list[str]:
        lines = [_("At each look compare the test's z with the boundary, or its p with the nominal p: beyond it, the "
                   "trial may stop for efficacy."),
                 _("After an early stop the estimated effect tends to be too large, and its usual confidence interval "
                   "and p-value do not hold."),
                 _("There is no boundary for futility.")]
        if results[0].boundary.z[0] >= 8:
            lines.append(_("The first look is so early that nothing could cross it."))
        return lines
