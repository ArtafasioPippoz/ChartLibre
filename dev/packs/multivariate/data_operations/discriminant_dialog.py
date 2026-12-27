"""Discriminant (Analysis): which group a row belongs to, from continuous measures.

As JMP's Discriminant platform: Y is the group, the X covariates the
measures. The report gives the misclassification, Wilks' lambda, the
canonical analysis and the confusion matrix; OK writes each row's predicted
group, its probabilities and canonical scores beside its data, and draws the
canonical plot. The engine is app.analysis.discriminant.
"""
from __future__ import annotations

import html
from collections.abc import Mapping
from typing import Any, ClassVar

import pandas as pd

from app import SVG
from app.analysis import discriminant as da
from app.plugin_api import reading_guide
from app.plugin_api.data_operations.column_roles import (
    CONTINUOUS,
    NOMINAL,
    ORDINAL,
    ColumnCasting,
    ColumnRole,
)
from app.plugin_api.data_operations.parameter_spec import (
    BoolParam,
    ChoiceParam,
    FloatParam,
    IntParam,
)
from app.plugin_api.data_operations.roles_base import RolesOperationDialogBase
from app.utils import report_html
from app.utils.i18n import _


class DiscriminantDialog(RolesOperationDialogBase):
    """Discriminant analysis: classify the rows into the groups of Y from the X measures."""

    FITS_MODEL = True
    Name = "Discriminant"
    Description = (
        "Which group a row belongs to, from continuous measures: linear or quadratic discriminant "
        "analysis, support vector machine, nearest neighbours or naive Bayes; ROC and canonical plot."
    )
    Category = "Multivariate Methods"
    CHART_PANELS = ('Scatter Plot', 'Box Plot')
    Order = 42
    Icon = SVG.DISCRIMINANT
    Keywords: str = (
        "discriminant discriminante lda qda linear discriminant analysis analisi discriminante "
        "classification classificazione svm support vector knn nearest neighbours naive bayes roc canonical canonica wilks groups gruppi"
    )
    Goals: ClassVar[list[str]] = ["classify", "groups"]

    ROLES = (
        ColumnRole("response", "Y, group", "The column whose groups the rows are classified into.",
                   kinds=(NOMINAL, ORDINAL), minimum=1, maximum=1),
        ColumnRole("covariate", "X, covariates", "The continuous measures that tell the groups apart.",
                   kinds=(CONTINUOUS,), minimum=1),
    )
    DISTINCT_ROLES = (("response", "covariate", "{columns} is both Y and X."),)
    PARAMETERS_TAB = "Discriminant"
    PARAMS = (
        ChoiceParam("method", "Method", choices=tuple((label, key) for key, label in da.METHODS),
                    tooltip="Linear: the groups share one covariance, the boundaries are planes. "
                            "Quadratic: each group has its own, the boundaries curve; it needs more rows. "
                            "Support vector machine, nearest neighbours and naive Bayes work on standardised "
                            "measures and are checked by cross-validation."),
        ChoiceParam("priors", "Prior probabilities", choices=tuple((label, key) for key, label in da.PRIORS),
                    tooltip="How likely each group is before the measures are seen: its share of the rows, "
                            "or the same for every group.",
                    visible_for={"method": (da.LINEAR, da.QUADRATIC, da.SVM, da.BAYES)}),
        BoolParam("tune", "Choose by cross-validation", default_value=False,
                  tooltip="Tries several values of C and gamma, or of the number of neighbours, and keeps those that "
                          "best classify rows left out of the fit.",
                  visible_for={"method": (da.SVM, da.KNN)}),
        FloatParam("c", "Penalty C", default_value=1.0, minimum=0.001, maximum=1000.0, decimals=3,
                   tooltip="Larger follows the training rows more closely, smaller draws a smoother boundary.",
                   visible_for={"method": (da.SVM,), "tune": (False,)}),
        FloatParam("gamma", "Gamma", default_value=0.0, minimum=0.0, maximum=1000.0, decimals=3, step=0.1,
                   special_text="Auto",
                   tooltip="How local the radial basis kernel is. More follows each row more closely; Auto is one "
                           "over the number of covariates.",
                   visible_for={"method": (da.SVM,), "tune": (False,)}),
        IntParam("neighbors", "Neighbours", default_value=5, minimum=1, maximum=500,
                 tooltip="How many of the nearest rows vote.",
                 visible_for={"method": (da.KNN,), "tune": (False,)}),
        ChoiceParam("weights", "Weights", choices=(("Equal", "uniform"), ("By distance", "distance")),
                    tooltip="Whether every neighbour counts the same, or the nearer ones more.",
                    visible_for={"method": (da.KNN,)}),
    )

    def compute(self, frame: pd.DataFrame, casting: ColumnCasting, params: Mapping[str, Any], model: str) -> Any:
        del model
        return da.discriminant(
            frame,
            casting.columns("response")[0],
            casting.columns("covariate"),
            method=str(params.get("method") or da.LINEAR),
            priors=str(params.get("priors") or da.PROPORTIONAL),
            c=float(params.get("c") or 1.0),
            gamma=float(params.get("gamma") or 0.0),
            tune=bool(params.get("tune", False)),
            neighbors=int(params.get("neighbors") or 5),
            weights=str(params.get("weights") or "uniform"),
        )

    def report_body(self, result: da.DiscriminantResult) -> str:
        blocks = [report_html.note(_(note)) for note in result.notes]
        method = _(dict(da.METHODS)[result.method])
        blocks.append(report_html.section(_("Summary"), report_html.summary_table(
            [(_("Method"), method)]
            + [(_(key), report_html.format_number(value)) for key, value in result.summary.items()]
        )))
        confusion = result.confusion.reset_index()
        blocks.append(report_html.section(
            _("Confusion matrix"),
            report_html.table([_("Actual")] + [html.escape(str(column)) for column in result.confusion.columns],
                              self.report_rows(confusion)),
        ))
        blocks.append(report_html.section(_("Area under the ROC curve"), report_html.summary_table(
            [(html.escape(level), report_html.format_number(area)) for level, area in result.auc.items()]
        )))
        blocks.append(report_html.section(_("Canonical analysis"), self.report_table(result.canonical)))
        blocks.append(report_html.section(_("Standardized canonical coefficients"),
                                          self.report_table(result.coefficients)))
        blocks.append(report_html.section(_("Group means"), self.report_table(result.means)))
        return report_html.section(_("Response {name}").format(name=result.response), *blocks)

    def how_to_read(self, result: da.DiscriminantResult) -> list[str]:
        summary = result.summary
        level, area = next(iter(result.auc.items()))
        return [
            reading_guide.auc(area, level=str(level)),
            reading_guide.misclassification(summary.get("Misclassification rate"), count=summary.get("Misclassified"),
                                            rows=summary.get("Rows")),
            reading_guide.p_value(summary.get("Prob > F"),
                                  null=_("the groups of {response} had the same means of {covariates}").format(
                                      response=result.response, covariates=", ".join(result.covariates)),
                                  shown=_("the groups differ on them")),
        ]

    def apply_results(self, result: da.DiscriminantResult) -> list[dict[str, Any]]:
        # Each row's group, probabilities and canonical scores beside its data, as Partition does.
        frame = self._frame.copy()
        predicted = f"Predicted {result.response}"
        frame[predicted] = result.predicted.reindex(frame.index)
        for part in (result.probabilities, result.scores):
            for column in part.columns:
                frame[column] = part[column].reindex(frame.index)
        tables = self.write_result_tables({
            "discriminant": frame, "discriminant_canonical": result.canonical,
            "discriminant_coefficients": result.coefficients, "discriminant_means": result.means,
        })
        names = {"rows": tables["discriminant"]}
        written: list[dict[str, Any]] = [{"table": name} for name in tables.values()]

        roc = self.write_result_tables({"discriminant_roc": result.roc})["discriminant_roc"]
        written.append({"table": roc})
        return self.draw_report(result, result.response,
                                [self._canonical_plot(result, names["rows"]), self._roc_plot(result, roc)],
                                written=written)

    def _roc_plot(self, result: da.DiscriminantResult, table: str) -> tuple:
        series = []
        for level, area in result.auc.items():
            sql, roles = self.series_select(table, {"x": "FPR", "y": "TPR"}, where=f'"Level" = {self.literal(level)}')
            series.append((f"{level} (AUC {area:.3f})", sql, roles, {"linestyle": "-", "marker": ""}))
        return ("Scatter Plot", _("ROC curve"), _("False positive rate"), _("True positive rate"), series)

    def _canonical_plot(self, result: da.DiscriminantResult, rows: str) -> tuple:
        """JMP's canonical plot: the rows on the first two canonical axes, a series per group.
        With two groups there is one axis: the scores by group, as box plots."""
        canonical = list(result.scores.columns)
        response = self.quoted(result.response)
        if len(canonical) < 2:
            sql, roles = self.series_select(rows, {"value": canonical[0], "group": result.response},
                                            where=f"{response} IS NOT NULL")
            return ("Box Plot", _("Canonical scores by {response}").format(response=result.response),
                    result.response, canonical[0], [(result.response, sql + f" ORDER BY {response}", roles, {})])
        series = []
        for level in result.levels:
            sql, roles = self.series_select(rows, {"x": canonical[0], "y": canonical[1]},
                                            where=f"{response} = {self.literal(str(level))}")
            series.append((str(level), sql, roles, {}))
        return ("Scatter Plot", _("Canonical plot"), canonical[0], canonical[1], series)
