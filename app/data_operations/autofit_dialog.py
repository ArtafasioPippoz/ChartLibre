"""Autofit (Analysis): the library's models tried on one curve, ranked by fit and number of parameters.

See app.analysis.autofit. The window holds the ranking: the model picked there is drawn in the figure, the ranking
under it, and opened in Fit Curve by Fine fit, its parameters already at the values found. The window can be minimised
while it computes, and the project used beside it (app.main_window.background_analysis): its Preview is a LivePreview.
"""
from __future__ import annotations

import html
from collections.abc import Mapping
from typing import Any, ClassVar

import pandas as pd
from PySide6.QtCore import QTimer
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QHeaderView,
    QLabel,
    QPushButton,
    QStackedWidget,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from app import SVG
from app.analysis import autofit as engine
from app.analysis import autofit_combined, autofit_learned
from app.data_operations import sympy_store
from app.functions import library
from app.plugin_api.data_operations.column_roles import CONTINUOUS, ColumnCasting, ColumnRole
from app.plugin_api.data_operations.live_preview import LivePreview
from app.plugin_api.data_operations.next_steps import NextStep
from app.plugin_api.data_operations.parameter_spec import BoolParam, ChoiceParam, IntParam, MultiChoiceParam
from app.plugin_api.data_operations.roles_base import RolesOperationDialogBase
from app.styles.style import create_action_button
from app.utils import report_html
from app.utils.coercion import to_numbers
from app.utils.i18n import _
from app.utils.logger import applogger

#: An excellent fit and a poor one, in the ranking and in the report: readable on a light and on a dark background.
_COLORS = {"good": "#2e9e4f", "bad": "#d13438"}
#: Milliseconds before the model picked is drawn - the arrow keys run down the ranking - and before trying again
#: while something else holds the project.
_DRAW_AFTER, _TRY_AGAIN = 150, 400
_MOST_POINTS = 10_000_000
_SLOWER = "Every model of this group is started by Monte Carlo: seconds each instead of a moment."
_LEARNED = ("Regression's models without a formula: isotonic, random forest, gradient boosting, support vector, nearest "
            "neighbors. Ranked by their error on points left out of the fit.")


def _model_name(name: str) -> str:
    """A model's name in the user's language; of a combination with a line, the library model's in it."""
    base, form = autofit_combined.split(name)
    if form == autofit_combined.PLUS:
        return _("{model} + line").format(model=_(base))
    return _("{model} × line").format(model=_(base)) if form else _(name)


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
    #: See app.main_window.background_analysis.
    RUNS_IN_BACKGROUND: ClassVar[bool] = True
    WINDOW_SIZE = (1040, 560)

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
        MultiChoiceParam("groups", "Groups", choices=engine.GROUPS, default_value=engine.DEFAULT_GROUPS,
                         section="Models to try",
                         presets=(("All", engine.GROUPS), ("None", ()), ("Most common", engine.DEFAULT_GROUPS)),
                         choice_tooltips={engine.LEARNED: _LEARNED,
                                          **{group: _SLOWER for group in engine.GROUPS if engine.always_searched(group)}}),
        BoolParam("searched", "Also those that need Monte Carlo (slower)", section="Models to try",
                  tooltip="The other models of the groups ticked, each started from the best of many random tries: "
                          "seconds each instead of a moment."),
        BoolParam("combined", "Also combined with a line", section="Models to try",
                  tooltip="Each model f(x) that is not a polynomial is also tried as f(x) + C·x, a sloping background, "
                          "and as A + B·f(x) + C·x·f(x), a size that changes along x. A and B are left out where f's own "
                          "parameters already hold them. Three to five times slower."),
        IntParam("search_draws", "Monte Carlo iterations", default_value=engine.SEARCH_DRAWS, minimum=100,
                 maximum=1_000_000, step=1_000, section="Models to try",
                 tooltip="Random tries of each model before its fit, in each round of the search. More find a harder "
                         "start; the time grows in proportion."),
    )

    # ------------------------------------------------------------------
    # The window
    # ------------------------------------------------------------------

    def build_results_pane(self) -> QWidget:
        """The ranking, or in its place what there is to say; the chart and the report are drawn in the figure."""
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
        #: What the ranking leaves out; each reason in the tooltip.
        self._left_out = QLabel(self)
        self._left_out.setWordWrap(True)
        ranked = QWidget(self)
        column = QVBoxLayout(ranked)
        column.setContentsMargins(0, 0, 0, 0)
        self._so_far = QLabel(ranked)
        column.addWidget(self._so_far)
        column.addWidget(self._ranking, 1)
        column.addWidget(self._left_out)
        pages = self._pages = QStackedWidget(self)
        pages.addWidget(ranked)
        pages.addWidget(self._results_label)
        pages.setCurrentIndex(1)
        #: The Preview in the project, and the timer that draws the next one.
        self._live: LivePreview | None = None
        self._draw_timer = QTimer(self)
        self._draw_timer.setSingleShot(True)
        self._draw_timer.timeout.connect(self._draw_picked)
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
            self._draw_timer.stop()
            self._so_far.clear()
            self._so_far.hide()
            self._ranking.setRowCount(0)
            self._pages.setCurrentIndex(1)
            self.fine_fit_button.setEnabled(False)

    # ------------------------------------------------------------------
    # The calculation
    # ------------------------------------------------------------------

    def problems(self) -> list[str]:
        found = super().problems()
        if not found and not self.parameter_values()["groups"]:
            return [_("Tick at least one group of models to try.")]
        return found

    def compute(self, frame: pd.DataFrame, casting: ColumnCasting, params: Mapping[str, Any], model: str) -> Any:
        del model
        y, x = casting.columns("response")[0], casting.columns("factor")[0]
        error = casting.columns("error")
        return engine.autofit(
            to_numbers(frame[x]), to_numbers(frame[y]), to_numbers(frame[error[0]]) if error else None,
            groups=list(params["groups"]),
            searched=bool(params["searched"]), combined=bool(params["combined"]), max_parameters=int(params["max_parameters"]),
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
            self._so_far.setText(_("Ranking so far ({done} of {total})").format(done=done, total=total))
            self._so_far.show()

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

    def show_results(self, content: str) -> None:
        """A message takes the ranking's place; the report does not: it is drawn under the chart."""
        if self._result is None:
            super().show_results(content)
            self._pages.setCurrentIndex(1)

    def show_failure(self, error: BaseException | str, *, headline: str = "") -> None:
        super().show_failure(error, headline=headline)
        self._pages.setCurrentIndex(1)

    def _draw_preview(self, result: engine.AutofitResult) -> bool:
        self._show_ranking(result)
        self._draw_timer.start(0)
        return True

    def _draw_picked(self) -> None:
        """The model picked, in the figure: once the window is in sight and nothing else holds the project."""
        if self._result is None or self._picked is None or self.job_running:
            return
        modal = QApplication.activeModalWidget()
        if self.isMinimized() or self._repo.preview_savepoint_active or (modal is not None and modal is not self):
            self._draw_timer.start(_TRY_AGAIN)
            return
        if self._source_changed():
            return  # OK says it
        self._take_preview_away()
        self._live = LivePreview(self._repo, self.current_figure_id)
        self._previewing = True  # no undo step
        try:
            self.created_figure_ids = []
            self._write_chart_source()
            self.apply_results(self._result)
        except Exception as exc:
            applogger.exception("Autofit: the preview could not be drawn")
            self._live.finish()
            self._discard_preview()
            self.show_failure(exc)
            return
        finally:
            self._previewing = False
        self._live.finish()
        self.preview_drawn.emit(self.created_figure_ids[0] if self.created_figure_ids else -1)

    def _take_preview_away(self) -> bool:
        """Whether there was one."""
        live, self._live = self._live, None
        if live is None:
            return False
        live.remove()
        self.created_figure_ids = []
        return True

    def _discard_preview(self) -> None:
        self._draw_timer.stop()
        if self._take_preview_away():
            self.preview_drawn.emit(-1)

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
            color = _COLORS.get(result.quality(row))
            for column, text in enumerate(cells):
                item = QTableWidgetItem(str(text))
                if color:
                    item.setForeground(QColor(color))
                if row == result.suggested:
                    font = item.font()
                    font.setBold(True)
                    item.setFont(font)
                widget.setItem(row, column, item)
        widget.resizeColumnsToContents()
        widget.resizeRowsToContents()
        widget.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        widget.blockSignals(False)
        self._left_out.setVisible(bool(result.skipped))
        self._left_out.setText(_("{count} models not listed: rest the pointer here to read why.").format(
            count=len(result.skipped)))
        self._left_out.setToolTip("<br>".join(
            f"<b>{html.escape(_model_name(name))}</b>: {html.escape(_(reason))}" for name, reason in result.skipped))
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
        table["Model"] = [_model_name(name) for name in table["Model"]]
        table["Note"] = [_("suggested") if row == result.suggested else _(note) for row, note in enumerate(table["Note"])]
        return table

    def _on_picked(self) -> None:
        rows = self._ranking.selectionModel().selectedRows()
        self._picked = rows[0].row() if rows else None
        self.fine_fit_button.setEnabled(self._picked is not None and not self.job_running)
        if self._picked is not None and self._shown is not None:
            self._picked_name = self._shown.candidates[self._picked].name
            if self._shown is self._result:
                self._draw_timer.start(_DRAW_AFTER)

    def _on_clicked(self, row: int, _column: int) -> None:
        if self._shown is not None:
            self._picked_name = self._shown.candidates[row].name

    def _index(self, result: engine.AutofitResult) -> int:
        """The model picked in the ranking, else the one suggested, else the first."""
        if self._picked is not None and self._picked < len(result.candidates):
            return self._picked
        return result.suggested or 0

    # ------------------------------------------------------------------
    # The report
    # ------------------------------------------------------------------

    def report_document(self, result: engine.AutofitResult) -> str:
        """The ranking and nothing else, under the chart: an excellent fit in green, a poor one in red."""
        table = self._ranking_table(result)
        rows = []
        for index, cells in enumerate(self.report_rows(table, digits=6)):
            color = _COLORS.get(result.quality(index))
            if index == result.suggested:
                cells = [f"<b>{cell}</b>" for cell in cells]
            rows.append([f"<span style='color:{color}'>{cell}</span>" if color else cell for cell in cells])
        # The model's name is the label, after its place.
        align = ["right", "left", *["right"] * (len(table.columns) - 3), "left"]
        return report_html.table([_(str(name)) for name in table.columns], rows, align=align)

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
            self._discard_preview()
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
        """OK, then Fit Curve on the same data with the picked model at the values found (Regression for a learned one)."""
        if self._result is None or self._picked is None or self.job_running:
            return
        self._fit_wanted = True
        self.ok()

    def _fit_step(self, result: engine.AutofitResult, index: int) -> tuple[NextStep, dict[str, Any]]:
        candidate = result.candidates[index]
        if candidate.family == engine.LEARNED:
            step = NextStep("", "Regression", self.table, {"response": [result.y_name], "time": [result.x_name]},
                            {result.y_name: CONTINUOUS})
            return step, {"parameters": {"model": candidate.name, **autofit_learned.MODELS[candidate.name][1]}}
        # On the figure just drawn when the points have errors: only a series carries them to Fit Curve.
        figure = self.created_figure_ids[0] if result.weighted and self.created_figure_ids else None
        name = candidate.name if candidate.entry is None else self._keep_formula(result, candidate)
        setup = {"model": name, "stored": candidate.entry is not None, "weights": "none" if figure is None else "errors",
                 "table": [[repr(float(value)), "-inf", "inf", bool(std == 0.0 and label == "n")]  # a whole order, held
                           for value, std, label in zip(candidate.params, candidate.std, candidate.labels)],
                 "shared": [False] * candidate.parameters, "optimise": True}
        step = NextStep("", "Fit Curve", self.table, {"response": [result.y_name], "time": [result.x_name]},
                        {result.y_name: CONTINUOUS}, figure=figure)
        return step, {"fit": setup, "series": result.y_name if figure is not None else ""}

    def _keep_formula(self, result: engine.AutofitResult, candidate: engine.Candidate) -> str:
        """A combination is not in the library: its formula becomes a function of the project, for Fit Curve to read."""
        assert candidate.entry is not None
        base, form = autofit_combined.split(candidate.name)
        stem = f"{library.identifier(base)}_{'plus' if form == autofit_combined.PLUS else 'times'}_line"
        grid = sympy_store.GridRange(float(result.x.min()), float(result.x.max()), 200)
        row = sympy_store.entry_row(self._repo, candidate.entry, stem, candidate.params, grid, grid,
                                    f"{candidate.name} (from Autofit)")
        sympy_store.save(self._repo, row)
        return str(row["function_name"])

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
        series.append((_model_name(candidate.name), sql, used, {"linestyle": "-", "marker": "", "color": "#d62728"}))
        panel = ("Scatter Plot", _("{y} by {x}").format(y=y, x=x), x, y, series)
        return self.draw_report(result, y, [panel], written=[{"table": name} for name in names.values()])
