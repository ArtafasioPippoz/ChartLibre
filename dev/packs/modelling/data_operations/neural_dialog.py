"""Neural (Analysis): a network predicting one or more responses from several factors, as JMP's.

Y and the X factors are cast from the table's columns; each Y gets a network of its own. OK writes each row's
prediction beside its data and a figure of the charts ticked with the report in its notes; Save as model keeps
the networks. The engine is app.analysis.neural.
"""
from __future__ import annotations

import html
from collections.abc import Mapping
from typing import Any, ClassVar

import pandas as pd

from app import SVG
from app.analysis import neural as nn
from app.plugin_api import reading_guide
from app.plugin_api.data_operations.column_roles import CATEGORICAL, ColumnCasting, ColumnRole
from app.plugin_api.data_operations.parameter_spec import BoolParam, ChoiceParam, FloatParam, IntParam, TextParam
from app.plugin_api.data_operations.roles_base import RolesOperationDialogBase
from app.utils import report_html
from app.utils.i18n import _

#: The charts OK can draw: key, label, ticked at first, and the Y it needs ("" for any).
CHARTS: tuple[tuple[str, str, bool, str], ...] = (
    ("actual", "Actual by predicted (continuous Y)", True, "continuous"),
    ("roc", "ROC curve (nominal Y)", True, "categorical"),
    ("profile", "Profile of each X", True, ""),
    ("importance", "Permutation importance", True, ""),
    ("history", "Training history (early stopping)", False, ""),
)


class NeuralDialog(RolesOperationDialogBase):
    """Neural: a network of hidden layers predicting each response from the factors."""

    Name = "Neural"
    FITS_MODEL = True
    Description = (
        "A neural network predicting a continuous or nominal response from many factors: hidden layers and "
        "activation of your choice, validation by holdout or k folds, early stopping, the profile of each factor."
    )
    Category = "Predictive and Specialized Modeling"
    Order = 31
    Icon = SVG.NEURAL
    Keywords: str = (
        "neural network rete neurale reti neurali perceptron multilayer mlp deep learning machine learning "
        "nonlinear prediction previsione classification classificazione"
    )
    Goals: ClassVar[list[str]] = ["predict", "classify", "explain"]

    ROLES = (
        ColumnRole("response", "Y", "The columns to predict, each with a network of its own.", minimum=1),
        ColumnRole("factor", "X", "The columns the network reads.", minimum=1),
        ColumnRole("validation", "Validation",
                   "Optional: 1 (or Validation) on the rows kept out of the fit, to judge it.", maximum=1),
    )
    DISTINCT_ROLES = (("response", "factor", "{columns} is both Y and X."),)
    PARAMETERS_TAB = "Network"

    PARAMS = (
        TextParam("layers", "Hidden layers", tooltip="The nodes of each hidden layer: 3 for one layer of three, "
                                                     "8, 4 for two layers.", default_value="3"),
        ChoiceParam("activation", "Activation", choices=tuple((label, key) for key, label in nn.ACTIVATIONS),
                    tooltip="How a node turns what it receives into what it passes on."),
        ChoiceParam("validation", "Validation method",
                    choices=(("Holdout share", nn.HOLDOUT), ("K-fold", nn.KFOLD), ("None", nn.NO_VALIDATION)),
                    tooltip="What judges the network, when no validation column is cast: a share of the rows kept "
                            "out, the mean over k folds, or nothing."),
        FloatParam("validation_fraction", "Validation share", tooltip="Holdout share: the rows kept out, at random.",
                   default_value=0.25, minimum=0.05, maximum=0.6, decimals=2, step=0.05),
        IntParam("folds", "Folds", tooltip="K-fold: in how many parts the rows are cut.",
                 default_value=5, minimum=2, maximum=20),
        BoolParam("early_stopping", "Early stopping",
                  tooltip="Stop training when the validation rows stop getting better, and keep the best pass."),
        FloatParam("penalty", "Penalty", tooltip="Keeps the weights small (L2): larger gives a smoother fit.",
                   default_value=0.001, minimum=0.0, maximum=10.0, decimals=4, step=0.001, advanced=True),
        IntParam("iterations", "Iteration limit", tooltip="The most passes of the training.",
                 default_value=1000, minimum=10, maximum=100_000, advanced=True),
        IntParam("seed", "Random seed", tooltip="The starting weights and the rows drawn for validation.",
                 default_value=1, minimum=0, maximum=1_000_000, advanced=True),
        *(BoolParam(f"chart_{key}", label, default_value=ticked, tab="charts",
                    visible_for={"y": (y, "any")} if y else {})
          for key, label, ticked, y in CHARTS),
    )

    def charts(self) -> list[str]:
        return [key for key, *_rest in CHARTS if self.chart_enabled(f"chart_{key}")]

    # ------------------------------------------------------------------
    # The calculation
    # ------------------------------------------------------------------
    def compute(self, frame: pd.DataFrame, casting: ColumnCasting, params: Mapping[str, Any], model: str) -> Any:
        del model
        validation = casting.columns("validation")
        kinds = {name: nn.NOMINAL if kind in CATEGORICAL else nn.CONTINUOUS for name, kind in casting.kinds.items()}
        return [nn.neural(frame, nn.NeuralSpec(
            response=response,
            factors=casting.columns("factor"),
            kinds=kinds,
            layers=nn.parse_layers(params.get("layers", "3")),
            activation=str(params.get("activation") or "tanh"),
            penalty=float(params.get("penalty", 0.001)),
            iterations=int(params.get("iterations", 1000)),
            validation=str(params.get("validation") or nn.HOLDOUT),
            validation_fraction=float(params.get("validation_fraction", 0.25)),
            folds=int(params.get("folds", 5)),
            validation_column=validation[0] if validation else None,
            early_stopping=bool(params.get("early_stopping")),
            seed=int(params.get("seed", 1)),
        )) for response in casting.columns("response")]

    def report_subtitle(self, result: list[nn.NeuralResult]) -> str:
        return f"{self.table} · {', '.join(item.response for item in result)}"

    def report_body(self, result: list[nn.NeuralResult]) -> str:
        return "".join(self._response_section(item) for item in result)

    def _response_section(self, result: nn.NeuralResult) -> str:
        blocks = []
        if result.note:
            blocks.append(report_html.note(result.note))
        layers = ", ".join(str(n) for n in result.layers)
        blocks.append(report_html.section(_("Summary"), report_html.summary_table(
            [(_("Hidden layers"), layers)]
            + [(_(key), report_html.format_number(value)) for key, value in result.summary.items()])))
        measure = "accuracy" if result.kind == nn.NOMINAL else "R²"
        blocks.append(report_html.section(
            _("Permutation importance"),
            report_html.note(_("How much the {measure} drops when a column is shuffled, on the {rows} rows.").format(
                measure=_(measure), rows=_(str(result.importance["Rows"].iloc[0]).lower()))),
            self.report_table(result.importance.drop(columns=["Rows"])),
        ))
        for title, table in ((_("Confusion matrix (training rows)"), result.confusion),
                             (_("Confusion matrix (validation rows)"), result.confusion_validation)):
            if table is not None:
                blocks.append(report_html.section(title, report_html.table(
                    [_("Actual")] + [html.escape(str(c)) for c in table.columns],
                    self.report_rows(table.reset_index()))))
        return report_html.section(_("Response {name}").format(name=result.response), *blocks)

    def how_to_read(self, result: list[nn.NeuralResult]) -> list[str]:
        first = result[0]
        summary = first.summary
        lines = []
        r2 = next((value for key, value in summary.items() if key.startswith("R² (") and "training" not in key),
                  summary.get("R² (training)"))
        if r2 is not None:
            lines.append(reading_guide.r_squared(r2, y=first.response))
        if first.auc:
            level, area = next(iter(first.auc.items()))
            lines.append(reading_guide.auc(area, level=str(level)))
        return lines

    # ------------------------------------------------------------------
    # OK: the results into the project
    # ------------------------------------------------------------------
    def apply_results(self, result: list[nn.NeuralResult]) -> list[dict[str, Any]]:
        self._remember_fitted(result)  # also when OK runs without Preview: the Python API's fitted
        repo = self._repo
        charts = self.charts()
        several = len(result) > 1
        frame = self._frame.copy()
        tables: dict[str, pd.DataFrame] = {}
        for number, item in enumerate(result, start=1):
            suffix = f"_{number}" if several else ""
            frame[f"Predicted {item.response}"] = item.predicted.reindex(frame.index)
            if item.probabilities is not None:
                for column in item.probabilities.columns:
                    name = f"{item.response} {column}" if several else column
                    frame[name] = item.probabilities[column].reindex(frame.index)
            frame[f"Neural role{f' {item.response}' if several else ''}"] = item.role.reindex(frame.index)
            tables[f"importance{suffix}"] = item.importance
            tables[f"profile{suffix}"] = item.profile
            if len(item.history) > 1:
                tables[f"history{suffix}"] = item.history
            if not item.roc.empty:
                chance = pd.DataFrame({"Level": "Chance", "FPR": [0.0, 1.0], "TPR": [0.0, 1.0]})
                tables[f"roc{suffix}"] = pd.concat([item.roc, chance], ignore_index=True)
        tables = {"rows": frame, **tables}
        names = self.write_result_tables({f"neural_{key}": table for key, table in tables.items()})
        names = {key.removeprefix("neural_"): name for key, name in names.items()}
        written: list[dict[str, Any]] = [{"table": name} for name in names.values()]
        panels = [panel for number, item in enumerate(result, start=1)
                  for panel in self._panels(item, names, f"_{number}" if several else "", charts)]
        title = ", ".join(item.response for item in result)
        return self.draw_report(result, title, panels, written=written) if panels else written

    def _panels(self, result: nn.NeuralResult, names: Mapping[str, str], suffix: str,
                charts: list[str]) -> list[tuple]:
        """(chart type, title, x label, y label, [(series name, sql, roles, style)]) per chart ticked."""
        panels: list[tuple] = []
        nominal = result.kind == nn.NOMINAL
        response = result.response
        if "actual" in charts and not nominal:
            predicted = f"Predicted {response}"
            sql, roles = self.series_select(names["rows"], {"x": predicted, "y": response})
            panels.append(("Scatter Plot", _("Actual by predicted: {name}").format(name=response), predicted,
                           response, [(response, sql, roles, {})]))
        if "roc" in charts and f"roc{suffix}" in names:
            series = []
            for level in [*dict.fromkeys(result.roc["Level"]), "Chance"]:
                sql, roles = self.series_select(names[f"roc{suffix}"], {"x": "FPR", "y": "TPR"},
                                                where=f"{self.quoted('Level')} = {self.literal(str(level))}")
                if level == "Chance":
                    series.append((_("Chance"), sql, roles, {"linestyle": "--", "marker": "", "color": "0.6"}))
                else:
                    series.append((f"{level} (AUC {result.auc.get(str(level), float('nan')):.3f})", sql, roles,
                                   {"linestyle": "-", "marker": ""}))
            panels.append(("Scatter Plot", _("ROC curve: {name}").format(name=response), _("False positive rate"),
                           _("True positive rate"), series))
        if "profile" in charts:
            y_label = f"Prob({result.levels[0]})" if nominal else response
            for factor in dict.fromkeys(result.profile["Factor"]):
                where = f"{self.quoted('Factor')} = {self.literal(str(factor))}"
                title = _("Profile of {factor}").format(factor=factor)
                if self.roles_widget.casting().kinds.get(factor) in CATEGORICAL:
                    sql, roles = self.series_select(names[f"profile{suffix}"], {"X": "Label", "Y": "Predicted"},
                                                    where=where)
                    panels.append(("Bar Chart", title, factor, y_label, [(str(factor), sql, roles, {})]))
                else:
                    sql, roles = self.series_select(names[f"profile{suffix}"], {"x": "Value", "y": "Predicted"},
                                                    where=where)
                    panels.append(("Scatter Plot", title, factor, y_label,
                                   [(str(factor), sql, roles, {"linestyle": "-", "marker": "o"})]))
        if "importance" in charts:
            sql, roles = self.series_select(names[f"importance{suffix}"], {"Y": "Importance", "X": "Column"})
            panels.append(("Pareto Chart", _("Permutation importance: {name}").format(name=response), "",
                           _("Importance"), [(response, sql, roles, {})]))
        if "history" in charts and f"history{suffix}" in names:
            series = []
            for column in result.history.columns[1:]:
                sql, roles = self.series_select(names[f"history{suffix}"], {"x": "Iteration", "y": column})
                series.append((_(column), sql, roles, {"linestyle": "-", "marker": ""}))
            panels.append(("Scatter Plot", _("Training history: {name}").format(name=response), _("Iteration"),
                           _("Misclassification" if nominal else "R²"), series))
        return panels
