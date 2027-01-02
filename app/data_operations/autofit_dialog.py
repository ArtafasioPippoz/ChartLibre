"""Autofit (Analysis): the library's models tried on one curve, ranked by fit and number of parameters.

See app.analysis.autofit. The ranking is a table: the model picked there is drawn beside the data, drawn into the
project by OK, and opened in Fit Curve by Fine fit, its parameters already at the values found. The window can be
minimised while it computes (app.main_window.background_analysis): a Preview stays in the window, and only OK
writes into the project.
"""
from __future__ import annotations

from collections.abc import Mapping
from typing import Any, ClassVar

import pandas as pd
from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg
from matplotlib.figure import Figure
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QHeaderView,
    QPushButton,
    QSplitter,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QWidget,
)

from app import SVG
from app.analysis import autofit as engine
from app.plugin_api.data_operations.column_roles import CONTINUOUS, ColumnCasting, ColumnRole
from app.plugin_api.data_operations.next_steps import NextStep
from app.plugin_api.data_operations.parameter_spec import BoolParam, ChoiceParam, IntParam
from app.plugin_api.data_operations.roles_base import RolesOperationDialogBase
from app.styles.style import create_action_button
from app.utils import report_html
from app.utils.coercion import to_numbers
from app.utils.i18n import _

#: Points drawn in the window's own chart.
_DRAWN = 3_000
_MOST_POINTS = 10_000_000
#: The parameter of each group of the library, in the engine's order.
_GROUPS = dict(zip(("basic", "periodic", "growth", "sigmoids", "peaks", "distributions", "reliability", "adsorption",
                    "semiconductor", "special", "laws"), engine.GROUPS, strict=True))
_SLOWER = "Every model of this group is started by Monte Carlo: seconds each instead of a moment."


class AutofitDialog(RolesOperationDialogBase):
    """Which model fits the curve best, for the parameters it spends."""

    Name = "Autofit"
    Description = ("Tries the common models on a curve - polynomials, sine, exponentials, peaks, sigmoids - and ranks "
                   "them by how well they fit and how many parameters they use.")
    Category = "Models"
    Order = 33
    Icon = SVG.AUTOFIT
    Keywords: str = ("autofit auto fit best model miglior modello migliore ranking classifica compare models confronta "
                     "modelli curve curva aic aicc bic chi-squared chi quadro automatic automatico find function trova "
                     "funzione polynomial polinomio sine seno")
    Goals: ClassVar[list[str]] = ["relate", "predict"]
    FAILURE_HEADLINE = "No model was fitted."
    PENDING_RESULTS_MESSAGE = ("Cast Y and X, then press Preview. A long search can be left to run with this window "
                               "minimised.")
    #: See app.main_window.background_analysis: nothing is written before OK.
    RUNS_IN_BACKGROUND: ClassVar[bool] = True
    WINDOW_SIZE = (1120, 620)

    ROLES = (
        ColumnRole("response", "Y", "The values to fit.", minimum=1, maximum=1),
        ColumnRole("factor", "X", "What the curve runs along.", minimum=1, maximum=1),
        ColumnRole("error", "Error", "Each Y's own error (one standard deviation): the score is then chi-squared's.",
                   maximum=1),
    )
    DISTINCT_ROLES = (("response", "factor", "Y cannot also be the X."),
                      ("response", "error", "Y cannot also be its error."))

    PARAMS = (
        IntParam("max_parameters", "Maximum parameters", default_value=engine.DEFAULT_MAX_PARAMETERS, minimum=1,
                 maximum=11, tooltip="Models with more parameters are not tried."),
        ChoiceParam("score", "Score", choices=engine.SCORES, default_value=engine.AICC,
                    tooltip="Lower is better. AICc and BIC charge each parameter, BIC more; reduced chi-squared "
                            "charges it little, and tends to prefer longer models."),
        IntParam("max_points", "Points used", default_value=engine.RANKED_POINTS, minimum=0, maximum=_MOST_POINTS,
                 step=1_000, special_text="All",
                 tooltip="A longer series is ranked on this many of its points, drawn at random. 0: all of them. "
                         "Fine fit always uses them all."),
        IntParam("max_iterations", "Maximum iterations", default_value=engine.DEFAULT_MAX_ITERATIONS, minimum=100,
                 maximum=1_000_000, step=1_000,
                 tooltip="Evaluations of each model before its fit is given up. Raise it when a model of interest "
                         "did not converge."),
        *(BoolParam(key, group, default_value=group in engine.DEFAULT_GROUPS, section="Models to try",
                    tooltip=_SLOWER if engine.always_searched(group) else "")
          for key, group in _GROUPS.items()),
        BoolParam("searched", "Also those that need Monte Carlo (slower)", section="Models to try",
                  tooltip="The other models of the groups ticked, each started from the best of many random tries: "
                          "seconds each instead of a moment."),
        IntParam("search_draws", "Monte Carlo iterations", default_value=engine.SEARCH_DRAWS, minimum=100,
                 maximum=1_000_000, step=1_000, section="Models to try",
                 tooltip="Random tries of each model before its fit, in each round of the search. More find a harder "
                         "start; the time grows in proportion."),
    )

    # ------------------------------------------------------------------
    # The window
    # ------------------------------------------------------------------

    def build_results_pane(self) -> QWidget:
        """The ranking over the chart of the model picked; the report on a page of its own."""
        self._picked: int | None = None
        #: The ranking on screen - a provisional one while the calculation runs - and the next one to show.
        self._shown: engine.AutofitResult | None = None
        self._provisional: engine.AutofitResult | None = None
        #: The model the user picked, kept as the ranking grows; "" follows the suggestion.
        self._picked_name = ""
        #: Points used as chosen, and how many the data have: the box stops there (_show_available).
        self._points_wanted = engine.RANKED_POINTS
        self._points_limit: int | None = None
        self._fit_wanted = False
        self._progress: list[int] = [0, 0]
        #: Fit Curve's settings for next_request (background_analysis hands them over).
        self.next_settings: dict[str, Any] | None = None
        self._title = self.windowTitle()
        self._ranking = QTableWidget(0, 0, self)
        self._ranking.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self._ranking.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self._ranking.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self._ranking.verticalHeader().hide()
        self._ranking.itemSelectionChanged.connect(self._on_picked)
        self._ranking.cellClicked.connect(self._on_clicked)
        self._figure = Figure(layout="constrained")
        self._canvas = FigureCanvasQTAgg(self._figure)
        self._canvas.setMinimumHeight(120)
        split = QSplitter(Qt.Orientation.Vertical, self)
        split.addWidget(self._ranking)
        split.addWidget(self._canvas)
        split.setSizes([200, 220])
        pages = self._pages = QTabWidget(self)
        pages.setDocumentMode(True)
        pages.addTab(split, _("Ranking"))
        pages.addTab(self._results_label, _("Report"))
        pages.setCurrentIndex(1)
        return pages

    def build_extra_action_buttons(self, layout: Any) -> None:
        self.fine_fit_button: QPushButton = create_action_button(
            parent=self, action_id="autofit_fine_fit", action=self.fine_fit, layout=layout)
        self.fine_fit_button.setEnabled(False)

    def inputs_changed(self) -> None:
        super().inputs_changed()
        self._forget_ranking()
        self._show_available()

    def available_points(self) -> int:
        """The rows with a value in every column cast: what there is to fit."""
        columns = [column for role in ("response", "factor", "error") for column in self.columns(role)]
        if not self.column("response") or not self.column("factor") or not set(columns) <= set(self._frame.columns):
            return 0
        return int(pd.concat([to_numbers(self._frame[column]) for column in columns], axis=1).notna().all(axis=1).sum())

    def _show_available(self) -> None:
        """Points used: "5000 of 52340", and no more than there are. The number chosen comes back with a longer table."""
        form = self._parameter_form_spec
        if form is None:
            return
        box, count = form.field("max_points"), self.available_points()
        if self._points_limit is None or box.value() < self._points_limit:
            self._points_wanted = box.value()
        elif 0 < self._points_wanted < self._points_limit:
            self._points_wanted = box.value()
        self._points_limit = count or None
        blocked = box.blockSignals(True)
        box.setMaximum(count or _MOST_POINTS)
        box.setValue(self._points_wanted)
        box.setSuffix(" " + _("of {count}").format(count=count) if count else "")
        box.setSpecialValueText(_("All ({count})").format(count=count) if count else _("All"))
        box.blockSignals(blocked)

    def _free_points(self) -> None:
        """Points used as chosen, whatever this table has: what is remembered, and what Revert starts from."""
        form = self._parameter_form_spec
        if form is not None and self._points_limit is not None:
            box = form.field("max_points")
            blocked = box.blockSignals(True)
            box.setMaximum(_MOST_POINTS)
            box.setValue(self._points_wanted)
            box.blockSignals(blocked)
            self._points_limit = None

    def remember_window(self) -> None:
        self._free_points()
        super().remember_window()
        self._show_available()  # OK remembers first: a number left changed would start the calculation again

    def revert_entries(self) -> None:
        self._free_points()
        super().revert_entries()

    def _forget_ranking(self) -> None:
        self._picked, self._shown, self._provisional = None, None, None
        if hasattr(self, "fine_fit_button"):  # the base calls inputs_changed while it builds the window
            self._pages.setTabText(0, _("Ranking"))
            self._ranking.setRowCount(0)
            self._figure.clear()
            self._canvas.draw_idle()
            self._pages.setCurrentIndex(1)
            self.fine_fit_button.setEnabled(False)

    # ------------------------------------------------------------------
    # The calculation
    # ------------------------------------------------------------------

    def problems(self) -> list[str]:
        found = super().problems()
        if not found and not any(self.parameter_values()[key] for key in _GROUPS):
            return [_("Tick at least one group of models to try.")]
        return found

    def compute(self, frame: pd.DataFrame, casting: ColumnCasting, params: Mapping[str, Any], model: str) -> Any:
        del model
        y, x = casting.columns("response")[0], casting.columns("factor")[0]
        error = casting.columns("error")
        return engine.autofit(
            to_numbers(frame[x]), to_numbers(frame[y]), to_numbers(frame[error[0]]) if error else None,
            groups=[group for key, group in _GROUPS.items() if params[key]],
            searched=bool(params["searched"]), max_parameters=int(params["max_parameters"]),
            score=str(params["score"]), max_points=int(params["max_points"]),
            max_iterations=int(params["max_iterations"]), search_draws=int(params["search_draws"]),
            x_name=x, y_name=y,
            should_stop=self.stop_requested, progress=self._progress, on_ranking=self._keep_provisional)

    def _keep_provisional(self, ranking: engine.AutofitResult) -> None:
        """On the worker's thread: kept for the window's timer (_show_progress), which draws it."""
        self._provisional = ranking

    def run_job(self, work: Any, on_done: Any, *, progress: list[int] | None = None) -> bool:
        self._progress = [0, 0]
        self._picked_name = ""
        self._forget_ranking()
        return super().run_job(work, on_done, progress=progress or self._progress)

    def _show_progress(self) -> None:
        """The count in the title too: all that shows of a minimised window."""
        super()._show_progress()
        done, total = self._progress
        if total:
            self.setWindowTitle(f"{done}/{total} · {self._title}")
        ranking, self._provisional = self._provisional, None
        if ranking is not None and self.job_running:
            self._show_ranking(ranking)
            self._pages.setTabText(0, _("Ranking so far ({done} of {total})").format(done=done, total=total))

    def _set_job_running(self, running: bool) -> None:
        super()._set_job_running(running)
        if not running:
            self._forget_ranking()  # the provisional one: the last one is drawn next, unless the run was stopped
            ready = self.isMinimized()
            self.setWindowTitle(f"{_('Done')} · {self._title}" if ready else self._title)
            if ready:
                QApplication.alert(self)  # the Dock or the taskbar calls; the window is not put in front of the work

    def changeEvent(self, event: Any) -> None:
        super().changeEvent(event)
        if event.type() == event.Type.WindowStateChange and not self.isMinimized() and not self.job_running:
            self.setWindowTitle(self._title)

    # ------------------------------------------------------------------
    # The ranking
    # ------------------------------------------------------------------

    def _draw_preview(self, result: engine.AutofitResult) -> bool:
        """In this window only: the project is not touched before OK."""
        self._show_ranking(result)
        return True

    def _show_ranking(self, result: engine.AutofitResult) -> None:
        self._shown = result
        table = self._ranking_table(result).drop(columns="Rank")  # its rows are in order
        table.insert(4, "Note", table.pop("Note"))  # in sight without scrolling
        widget = self._ranking
        widget.blockSignals(True)
        widget.setColumnCount(len(table.columns))
        widget.setHorizontalHeaderLabels([_(str(column)) for column in table.columns])
        rows = self.report_rows(table, digits=5)
        widget.setRowCount(len(rows))
        for row, cells in enumerate(rows):
            for column, text in enumerate(cells):
                item = QTableWidgetItem(str(text))
                if row == result.suggested:
                    font = item.font()
                    font.setBold(True)
                    item.setFont(font)
                widget.setItem(row, column, item)
        widget.resizeColumnsToContents()
        widget.resizeRowsToContents()
        widget.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        widget.blockSignals(False)
        self._pages.setCurrentIndex(0)
        names = [candidate.name for candidate in result.candidates]
        row = names.index(self._picked_name) if self._picked_name in names else result.suggested or 0
        picked_name = self._picked_name
        widget.clearSelection()
        widget.selectRow(row)
        self._picked_name = picked_name  # this row was not picked by the user

    @staticmethod
    def _ranking_table(result: engine.AutofitResult) -> pd.DataFrame:
        table = result.ranking()
        table["Model"] = [_(name) for name in table["Model"]]
        table["Note"] = [_("suggested") if row == result.suggested else _(note) for row, note in enumerate(table["Note"])]
        return table

    def _on_picked(self) -> None:
        rows = self._ranking.selectionModel().selectedRows()
        self._picked = rows[0].row() if rows else None
        self.fine_fit_button.setEnabled(self._picked is not None and not self.job_running)
        if self._picked is not None and self._shown is not None:
            self._picked_name = self._shown.candidates[self._picked].name
            self._draw_model(self._shown, self._picked)

    def _on_clicked(self, row: int, _column: int) -> None:
        if self._shown is not None:
            self._picked_name = self._shown.candidates[row].name

    def _draw_model(self, result: engine.AutofitResult, index: int) -> None:
        candidate, curve = result.candidates[index], result.curve(index)
        step = max(1, result.x.size // _DRAWN)
        x, y = result.x[::step], result.y[::step]
        self._figure.clear()
        top, bottom = self._figure.subplots(2, 1, sharex=True, height_ratios=(3, 1))
        if result.sigma is not None:
            top.errorbar(x, y, yerr=result.sigma[::step], fmt="none", ecolor="0.7", linewidth=0.8)
        top.plot(x, y, ".", color="#1f77b4", markersize=4)
        top.plot(curve["x"], curve["Fit"], color="#d62728", linewidth=1.6)
        top.set_title(_(candidate.name), fontsize=9)
        bottom.axhline(0.0, color="0.6", linewidth=0.8)
        bottom.plot(x, y - engine.evaluate(candidate.name, x, candidate.params), ".", color="#1f77b4", markersize=3)
        bottom.set_ylabel(_("Residuals"), fontsize=8)
        bottom.set_xlabel(result.x_name, fontsize=8)
        for axes in (top, bottom):
            axes.tick_params(labelsize=7)
        self._canvas.draw_idle()

    def _index(self, result: engine.AutofitResult) -> int:
        """The model picked in the ranking, else the one suggested, else the first."""
        if self._picked is not None and self._picked < len(result.candidates):
            return self._picked
        return result.suggested or 0

    # ------------------------------------------------------------------
    # The report
    # ------------------------------------------------------------------

    def report_body(self, result: engine.AutofitResult) -> str:
        parts = [report_html.section(_("Ranking"), self.report_table(self._ranking_table(result), digits=6))]
        for index in dict.fromkeys(i for i in (result.suggested, 0) if i is not None and i < len(result.candidates)):
            candidate = result.candidates[index]
            values = pd.DataFrame({"Parameter": candidate.labels, "Estimate": candidate.params,
                                   "Std Error": candidate.std})
            parts.append(report_html.section(_(candidate.name), self.report_table(values)))
        if result.points < result.available:
            parts.append(report_html.note(_(
                "Ranked on {used} of the {all} points, drawn at random. Fine fit uses them all.").format(
                    used=result.points, all=result.available)))
        parts.append(report_html.note(_(
            "{count} models were fitted to the same data: the standard errors of the one chosen are too small, as "
            "they leave out the choice. The best of a list is not proof of the law behind the data.").format(
                count=len(result.candidates))))
        if any(c.family == engine.PERIODIC for c in result.candidates) and result.score != engine.REDUCED_CHI2:
            parts.append(report_html.note(_(
                "The score of a periodic model is raised for the many frequencies tried: the best of them fits "
                "noise too.")))
        if result.skipped:
            table = pd.DataFrame([(_(name), _(reason)) for name, reason in result.skipped], columns=["Model", "Why not"])
            parts.append(report_html.section(_("Not listed"), self.report_table(table)))
        return "".join(parts)

    def how_to_read(self, result: engine.AutofitResult) -> list[str]:
        if result.suggested is None:
            return [_("No model is suggested: every fit has a problem, said in its note.")]
        chosen, first = result.candidates[result.suggested], result.candidates[0]
        said = [_("{model} is suggested: R² {r2}, with {count} parameters.").format(
            model=_(chosen.name), r2=f"{chosen.r2:.4f}", count=chosen.parameters)]
        if result.score == engine.REDUCED_CHI2:
            said.append(_("It has the lowest reduced chi-squared. Near 1 means a fit as good as the errors allow.")
                        if result.weighted else
                        _("It has the lowest residual variance. Without errors for the points, how near it is to 1 "
                          "means nothing."))
        elif first is chosen:
            said.append(_("It has the best {score}. Models within 2 of it are as well supported by the data.").format(
                score=result.score))
        else:
            said.append(_("{first} is listed first, but is no better supported, or has the problem in its note: of "
                          "the models within 2 of the best, the one with fewest parameters is suggested.").format(
                              first=_(first.name)))
        return said

    # ------------------------------------------------------------------
    # OK, and on to Fit Curve
    # ------------------------------------------------------------------

    def _source_changed(self) -> bool:
        """The table was edited, renamed or deleted while this window was open beside the project's."""
        if self.reads_chart():
            return False  # its data was taken when the chart was chosen, and is written as a table by OK
        if self.table not in set(self._repo.list_user_tables()["Table"].astype(str)):
            return True
        return not self.table_frame(self.table).equals(self._frame)

    def _apply(self, result: engine.AutofitResult) -> bool:
        wanted, self._fit_wanted = self._fit_wanted, False
        if self._source_changed():
            self._result = None
            self._forget_ranking()
            if self.table in set(self._repo.list_user_tables()["Table"].astype(str)):
                self._on_table_changed()
                message = _("The table changed since the models were ranked: press Preview to rank them again.")
            else:
                self._load_tables(None)
                message = _("The table the models were ranked on is not in the project any more.")
            self.show_results(message)
            return False
        index = self._index(result)
        if not super()._apply(result):
            return False
        if wanted:
            self.next_request, self.next_settings = self._fit_step(result, index)
        return True

    def fine_fit(self) -> None:
        """OK, then Fit Curve on the same data with the picked model at the values found."""
        if self._result is None or self._picked is None or self.job_running:
            return
        self._fit_wanted = True
        self.ok()

    def _fit_step(self, result: engine.AutofitResult, index: int) -> tuple[NextStep, dict[str, Any]]:
        candidate = result.candidates[index]
        # On the figure just drawn when the points have errors: only a series carries them to Fit Curve.
        figure = self.created_figure_ids[0] if result.weighted and self.created_figure_ids else None
        setup = {"model": candidate.name, "stored": False, "weights": "none" if figure is None else "errors",
                 "table": [[repr(float(value)), "-inf", "inf", bool(std == 0.0 and label == "n")]  # a whole order, held
                           for value, std, label in zip(candidate.params, candidate.std, candidate.labels)],
                 "shared": [False] * candidate.parameters, "optimise": True}
        step = NextStep("", "Fit Curve", self.table, {"response": [result.y_name], "time": [result.x_name]},
                        {result.y_name: CONTINUOUS}, figure=figure)
        return step, {"fit": setup, "series": result.y_name if figure is not None else ""}

    def apply_results(self, result: engine.AutofitResult) -> list[dict[str, Any]]:
        index = self._index(result)
        candidate = result.candidates[index]
        names = self.write_result_tables({"autofit_ranking": result.ranking(), "autofit_curve": result.curve(index)})
        x, y = result.x_name, result.y_name
        roles = {"x": x, "y": y}
        if result.weighted:
            roles["yerr"] = self.column("error")
        sql, used = self.series_select(self.table, roles)
        series = [(y, sql, used, {"linestyle": "", "marker": "o"})]
        sql, used = self.series_select(names["autofit_curve"], {"x": "x", "y": "Fit"})
        series.append((_(candidate.name), sql, used, {"linestyle": "-", "marker": "", "color": "#d62728"}))
        panel = ("Scatter Plot", _("{y} by {x}").format(y=y, x=x), x, y, series)
        return self.draw_report(result, y, [panel], written=[{"table": name} for name in names.values()])
