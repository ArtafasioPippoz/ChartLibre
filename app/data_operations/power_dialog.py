"""Sample size and power: how many observations a test needs, what it can detect, how likely it is to see it.

Reads no series and no table: the test, what to find and the two known quantities are typed. The report says the
answer, and OK draws the curve of power against the number of observations. The arithmetic is
app/analysis/power.py.
"""
from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any, ClassVar

import pandas as pd

from app import SVG
from app.analysis import power as pw
from app.plugin_api.data_operations.dialog_base import DataOperationDialogBase
from app.plugin_api.data_operations.parameter_spec import ChoiceParam, FloatParam, IntParam
from app.plugin_api.data_operations.results import TableResult
from app.utils import report_html
from app.utils.i18n import _

TEST_LABELS: dict[str, str] = {
    pw.TWO_SAMPLE: "Two-sample t test",
    pw.PAIRED: "Paired t test",
    pw.ONE_SAMPLE: "One-sample t test",
    pw.ANOVA: "One-way ANOVA",
    pw.TWO_PROPORTIONS: "Two proportions",
    pw.ONE_PROPORTION: "One proportion",
    pw.CORRELATION: "Correlation",
}
_MEASURES: dict[str, str] = {pw.ANOVA: "Cohen's f", pw.TWO_PROPORTIONS: "Cohen's h",
                             pw.ONE_PROPORTION: "Cohen's h", pw.CORRELATION: "r"}
_MEANS = tuple(test for test in pw.TESTS if test not in pw.PROPORTION_TESTS)


@dataclass(slots=True)
class PowerResult(TableResult):
    """One answer, and the curve of power against n."""

    result_name: str
    answer: pw.PowerAnswer
    solve: str
    #: The two proportions, for the proportion tests.
    proportions: tuple[float, float] | None = None
    metadata: dict[str, Any] = field(default_factory=dict)
    source_name: str = "Power"

    @property
    def model_name(self) -> str:
        return TEST_LABELS[self.answer.test]

    def to_df(self) -> pd.DataFrame:
        return pd.DataFrame({"n": self.answer.curve_n, "Power": self.answer.curve_power})

    def preview(self, dialog: PowerDialog, axis_id: int) -> None:
        table_name = dialog.preview_table_name(axis_id, self)
        dialog.write_result_table(table_name, self)
        dialog.remember_preview_table(table_name)
        dialog.draw_curve(table_name, self)

    def apply(self, dialog: PowerDialog, axis_id: int) -> None:
        table_name = dialog.result_table_name(axis_id, self)
        dialog.write_result_table(table_name, self)
        dialog.draw_curve(table_name, self)


class PowerDialog(DataOperationDialogBase):
    DESTINATIONS = (
        DataOperationDialogBase.DEST_NEW_AXIS,
        DataOperationDialogBase.DEST_NEW_FIGURE,
        DataOperationDialogBase.DEST_SAME_AXIS,
    )
    DEFAULT_DESTINATION = DataOperationDialogBase.DEST_NEW_FIGURE
    Name = "Sample size and power"
    Description = "How many observations a test needs, or what it can detect"
    Icon = SVG.STATISTICS
    Keywords: str = (
        "power analysis sample size numerosita campionaria potenza statistica effect size dimensione effetto "
        "design of experiments planning pianificazione"
    )
    Goals: ClassVar[list[str]] = ["experiment", "compare"]
    Category = "Basic Analysis"
    Order = 14
    WINDOW_SIZE = (760, 620)
    INPUT_MINIMUM_POINTS = 0
    SHOWS_SERIES_SELECTOR = False
    SHOW_DATA = False
    RESULT_TABLE_PREFIX = "Power"
    RESULT_TABLE_VARIANT = None
    #: Reads no series or table: analysis_api opens it on a scratch figure and sets only its parameters.
    GENERATES = True

    PARAMS = (
        ChoiceParam("test", "Test", tooltip="The test the study will use.",
                    choices=tuple((label, key) for key, label in TEST_LABELS.items())),
        ChoiceParam("solve", "Find", tooltip="The quantity to compute from the other two.",
                    choices=(("Sample size", pw.SOLVE_N), ("Power", pw.SOLVE_POWER),
                             ("Smallest detectable effect", pw.SOLVE_EFFECT)),
                    default_value=pw.SOLVE_N),
        FloatParam("effect", "Effect size", tooltip="Cohen's d for the t tests (difference / standard deviation; "
                   "0.2 small, 0.5 medium, 0.8 large), f for ANOVA (0.1, 0.25, 0.4), r for a correlation.",
                   default_value=0.5, minimum=0.001, maximum=100.0, decimals=3, step=0.05,
                   visible_for={"test": _MEANS, "solve": (pw.SOLVE_N, pw.SOLVE_POWER)}),
        FloatParam("p_reference", "Reference proportion", tooltip="The proportion of the control group, or the "
                   "value one proportion is tested against.", default_value=0.5, minimum=0.001, maximum=0.999,
                   decimals=3, step=0.05, visible_for={"test": pw.PROPORTION_TESTS}),
        FloatParam("p", "Expected proportion", tooltip="The proportion expected in the group studied.",
                   default_value=0.65, minimum=0.001, maximum=0.999, decimals=3, step=0.05,
                   visible_for={"test": pw.PROPORTION_TESTS, "solve": (pw.SOLVE_N, pw.SOLVE_POWER)}),
        IntParam("groups", "Groups", tooltip="How many groups the ANOVA compares.", default_value=3, minimum=2,
                 maximum=100, visible_for={"test": (pw.ANOVA,)}),
        IntParam("n", "Observations", tooltip="Per group for two samples and two proportions, in total for ANOVA, "
                 "pairs for a paired test.", default_value=30, minimum=2, maximum=pw.MAX_N,
                 visible_for={"solve": (pw.SOLVE_POWER, pw.SOLVE_EFFECT)}),
        FloatParam("power", "Power", tooltip="The probability of detecting the effect when it is there.",
                   default_value=0.8, minimum=0.05, maximum=0.999, decimals=3, step=0.05,
                   visible_for={"solve": (pw.SOLVE_N, pw.SOLVE_EFFECT)}),
        FloatParam("alpha", "Significance level (α)", tooltip="The probability of detecting an effect that is not "
                   "there.", default_value=0.05, minimum=0.0001, maximum=0.5, decimals=4, step=0.01),
        ChoiceParam("sides", "Alternative", tooltip="One-sided only when the effect can go one way alone.",
                    choices=(("Two-sided", "two"), ("One-sided", "one")), default_value="two",
                    visible_for={"test": tuple(test for test in pw.TESTS if test != pw.ANOVA)}),
    )

    def __init__(self, **kwargs: Any) -> None:
        super().__init__(**kwargs)
        self.axis_series_panel.setVisible(False)
        self.mark_results_stale()

    def selected_series(self) -> list[Any]:
        return []

    def compute_results(self) -> Sequence[PowerResult]:
        values = self.parameter_values()
        test, unknown = str(values["test"]), str(values["solve"])
        proportions = None
        effect = float(values["effect"])
        if test in pw.PROPORTION_TESTS:
            proportions = (float(values["p"]), float(values["p_reference"]))
            effect = abs(pw.proportion_effect(*proportions))
        answer = pw.solve(test, unknown, effect=effect, n=int(values["n"]), power=float(values["power"]),
                          alpha=float(values["alpha"]), two_sided=values["sides"] == "two",
                          groups=int(values["groups"]))
        if proportions is not None and unknown == pw.SOLVE_EFFECT:
            proportions = (pw.proportion_from_effect(answer.effect, proportions[1]), proportions[1])
        return [PowerResult(result_name=f"{_('Power')} {_(TEST_LABELS[test])}", answer=answer, solve=unknown,
                            proportions=proportions)]

    def resolve_target_axis_id(self, selected_axis_id: int, results: Sequence[Any]) -> int:
        """The curve is drawn as a figure of its own: nothing is added to the selected axis."""
        del results
        return selected_axis_id

    def draw_curve(self, table_name: str, result: PowerResult) -> None:
        series = [(result.result_name, f'SELECT "n" AS x, "Power" AS y FROM "{table_name}"', {"x": "x", "y": "y"},
                   {**self.generated_style_filter, "linestyle": "-", "marker": ""})]
        self.create_report_figure(result.result_name, self.format_results([result]),
                                  [("Scatter Plot", _("Power against sample size"), _("Observations"), _("Power"),
                                    series, {"grid": True})])

    def results_subtitle(self, results: Sequence[PowerResult]) -> str:
        return ""

    def result_section(self, result: PowerResult) -> str:
        answer = result.answer
        rows: list[tuple[str, Any]] = [(_("Test"), _(TEST_LABELS[answer.test]))]
        per_group = answer.test in (pw.TWO_SAMPLE, pw.TWO_PROPORTIONS)
        rows.append((_("Observations per group") if per_group else _("Observations"), f"{answer.n:,}"))
        if per_group:
            rows.append((_("Observations in total"), f"{2 * answer.n:,}"))
        if answer.test == pw.ANOVA:
            rows.append((_("Groups"), answer.groups))
            rows.append((_("Observations per group"), f"{math.ceil(answer.n / answer.groups):,}"))
        if result.proportions is not None:
            rows.append((_("Proportions"), "{:.3g} / {:.3g}".format(*result.proportions)))
        rows += [(_("Effect size ({measure})").format(measure=_MEASURES.get(answer.test, "Cohen's d")),
                  report_html.format_number(answer.effect)),
                 (_("Power"), f"{answer.power:.3f}"), (_("Significance level (α)"), f"{answer.alpha:g}"),
                 (_("Alternative"), _("Two-sided") if answer.two_sided else _("One-sided"))]
        return report_html.section(_(TEST_LABELS[answer.test]), report_html.summary_table(rows))

    def how_to_read(self, results: Sequence[Any]) -> list[str]:
        answer = results[0].answer
        return [_("If the effect is as large as stated, {percent:.0f}% of studies of this size find it at "
                  "α = {alpha:g}; the others miss it.").format(percent=100 * answer.power, alpha=answer.alpha)]
