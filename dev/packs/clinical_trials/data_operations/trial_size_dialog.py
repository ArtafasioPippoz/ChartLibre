"""Sample size of a trial: non-inferiority, equivalence or survival, with dropouts and unequal allocation.

Superiority of means and proportions is the application's Sample size and power. Reads no series and no table;
OK keeps the answer as a table. The arithmetic is clinical_trials.samplesize.
"""
from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any, ClassVar

import pandas as pd

from app import SVG
from app.plugin_api.data_operations.dialog_base import DataOperationDialogBase
from app.plugin_api.data_operations.parameter_spec import ChoiceParam, FloatParam
from app.plugin_api.data_operations.results import TableResult
from app.utils import report_html
from app.utils.i18n import _
from clinical_trials import samplesize as ss

DESIGNS = (("Non-inferiority", ss.NON_INFERIORITY), ("Equivalence", ss.EQUIVALENCE), ("Survival", ss.SURVIVAL))
_MARGIN = (ss.NON_INFERIORITY, ss.EQUIVALENCE)


@dataclass(slots=True)
class TrialSizeResult(TableResult):
    result_name: str
    size: ss.SampleSize
    settings: list[tuple[str, Any]]
    metadata: dict[str, Any] = field(default_factory=dict)
    source_name: str = "Trial"

    @property
    def model_name(self) -> str:
        return "Sample size"

    def rows(self) -> list[tuple[str, int]]:
        found = self.size
        rows = [(_("Control"), found.control), (_("Treatment"), found.treatment), (_("Total"), found.total),
                (_("Control to enrol"), found.control_enrolled), (_("Treatment to enrol"), found.treatment_enrolled),
                (_("Total to enrol"), found.total_enrolled)]
        return rows if found.events is None else [(_("Events needed"), found.events), *rows]

    def to_df(self) -> pd.DataFrame:
        return pd.DataFrame(self.rows(), columns=["Quantity", "n"])

    def preview(self, dialog: DataOperationDialogBase, axis_id: int) -> None:
        del dialog, axis_id

    def apply(self, dialog: DataOperationDialogBase, axis_id: int) -> None:
        dialog.write_result_table(dialog.result_table_name(axis_id, self), self)


def _number(name: str, label: str, default: float, tooltip: str, visible: dict[str, Any] | None = None,
            **limits: Any) -> FloatParam:
    options: dict[str, Any] = {"minimum": 0.0, "maximum": 1e9, "decimals": 4, "step": 0.05, **limits}
    return FloatParam(name, label, tooltip=tooltip, default_value=default, visible_for=visible or {}, **options)


class TrialSizeDialog(DataOperationDialogBase):
    DESTINATIONS = (DataOperationDialogBase.DEST_NEW_FIGURE,)
    DEFAULT_DESTINATION = DataOperationDialogBase.DEST_NEW_FIGURE
    Name = "Trial sample size"
    Description = "Subjects for a non-inferiority, equivalence or survival trial"
    Icon = SVG.STATISTICS
    Keywords: str = ("sample size numerosità campionaria non inferiority non inferiorità equivalence equivalenza "
                     "survival Schoenfeld dropout clinical trial studio clinico")
    Goals: ClassVar[list[str]] = ["experiment"]
    Category = "Clinical trials"
    Order = 83
    WINDOW_SIZE = (760, 620)
    INPUT_MINIMUM_POINTS = 0
    SHOWS_SERIES_SELECTOR = False
    SHOW_DATA = False
    RESULT_TABLE_PREFIX = "SampleSize"
    RESULT_TABLE_VARIANT = None
    GENERATES = True

    PARAMS = (
        ChoiceParam("design", "Design", tooltip="Superiority is in Sample size and power.", choices=DESIGNS,
                    default_value=ss.NON_INFERIORITY),
        ChoiceParam("outcome", "Outcome", tooltip="What is measured.",
                    choices=(("Means", ss.MEANS), ("Proportions", ss.PROPORTIONS)), default_value=ss.MEANS,
                    visible_for={"design": _MARGIN}),
        _number("difference", "Expected difference", 0.0, "Treatment minus control, higher being better.",
                {"design": _MARGIN, "outcome": (ss.MEANS,)}, minimum=-1e9),
        _number("sd", "Standard deviation", 1.0, "Of the measure, the same in both arms.",
                {"design": _MARGIN, "outcome": (ss.MEANS,)}),
        _number("p_control", "Proportion, control", 0.7, "Of successes.",
                {"design": _MARGIN, "outcome": (ss.PROPORTIONS,)}, maximum=1.0),
        _number("p_treatment", "Proportion, treatment", 0.7, "Of successes.",
                {"design": _MARGIN, "outcome": (ss.PROPORTIONS,)}, maximum=1.0),
        _number("margin", "Margin", 0.5, "The largest difference still accepted, above 0.", {"design": _MARGIN}),
        _number("hazard_ratio", "Hazard ratio", 0.7, "Treatment against control.", {"design": (ss.SURVIVAL,)}),
        _number("median", "Median time, control", 12.0, "Time by which half the control arm has the event.",
                {"design": (ss.SURVIVAL,)}),
        _number("accrual", "Accrual time", 12.0, "Over which subjects enter, evenly. Same unit as the median.",
                {"design": (ss.SURVIVAL,)}),
        _number("follow_up", "Further follow-up", 12.0, "After the last subject has entered.",
                {"design": (ss.SURVIVAL,)}),
        _number("alpha_one", "Significance level (α), one-sided", 0.025, "Of the test against the margin.",
                {"design": _MARGIN}, maximum=0.499, step=0.005),
        _number("alpha_two", "Significance level (α), two-sided", 0.05, "Of the log-rank test.",
                {"design": (ss.SURVIVAL,)}, maximum=0.499, step=0.005),
        _number("power", "Power", 0.8, "The probability of showing it when it is so.", maximum=0.999),
        _number("allocation", "Treatment per control", 1.0, "1 for equal arms, 2 for two to one.", step=0.5),
        _number("dropout", "Dropout", 0.0, "The share expected to be lost: more are enrolled.", maximum=0.95),
    )

    def __init__(self, **kwargs: Any) -> None:
        super().__init__(**kwargs)
        self.axis_series_panel.setVisible(False)
        self.mark_results_stale()

    def selected_series(self) -> list[Any]:
        return []

    def compute_results(self) -> Sequence[TrialSizeResult]:
        v = self.parameter_values()
        design, outcome = str(v["design"]), str(v["outcome"])
        shared = {"power": float(v["power"]), "allocation": float(v["allocation"]), "dropout": float(v["dropout"])}
        if design == ss.SURVIVAL:
            used = ["hazard_ratio", "median", "accrual", "follow_up", "alpha_two"]
            size = ss.survival(hazard_ratio=float(v["hazard_ratio"]), control_median=float(v["median"]),
                               accrual=float(v["accrual"]), follow_up=float(v["follow_up"]),
                               alpha=float(v["alpha_two"]), **shared)
        elif outcome == ss.MEANS:
            used = ["difference", "sd", "margin", "alpha_one"]
            size = ss.means(design, difference=float(v["difference"]), sd=float(v["sd"]), margin=float(v["margin"]),
                            alpha=float(v["alpha_one"]), **shared)
        else:
            used = ["p_control", "p_treatment", "margin", "alpha_one"]
            size = ss.proportions(design, treatment=float(v["p_treatment"]), control=float(v["p_control"]),
                                  margin=float(v["margin"]), alpha=float(v["alpha_one"]), **shared)
        labels = {spec.name: spec.label for spec in self.PARAMS}
        settings: list[tuple[str, Any]] = [(_("Design"), _(next(a for a, key in DESIGNS if key == design)))]
        settings += [(_(labels[name]), f"{float(v[name]):g}") for name in (*used, *shared)]
        if size.event_probability is not None:
            settings.append((_("Probability of an event"), f"{size.event_probability:.3f}"))
        return [TrialSizeResult(result_name=_("Trial sample size"), size=size, settings=settings)]

    def results_subtitle(self, results: Sequence[Any]) -> str:
        return ""

    def result_section(self, result: TrialSizeResult) -> str:
        rows = [(label, f"{count:,}") for label, count in result.rows()]
        return (report_html.section(_("Sample size"), report_html.summary_table(rows))
                + report_html.section(_("Assumptions"), report_html.summary_table(result.settings)))

    def how_to_read(self, results: Sequence[Any]) -> list[str]:
        return [_("The numbers follow from the assumptions: see how they change with a smaller effect or more "
                  "dropouts before fixing them.")]
