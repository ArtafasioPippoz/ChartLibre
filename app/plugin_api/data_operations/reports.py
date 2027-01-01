"""A data operation's report: its frame, the "How to read this" box, "What next?" and "Try a change".

The functions are methods of DataOperationDialogBase, which takes them in its class body: the bases of the
analysis windows derive straight from QDialog."""
from __future__ import annotations

import threading
from collections.abc import Callable, Mapping, Sequence
from typing import TYPE_CHECKING, Any

import pandas as pd

from app.data.data_source import row_value
from app.plugin_api import reading_guide
from app.plugin_api.data_operations import next_steps as next_step_links
from app.plugin_api.data_operations import try_change
from app.plugin_api.data_operations.series_input import xy_columns
from app.utils import report_html
from app.utils.i18n import _
from app.utils.logger import applogger

if TYPE_CHECKING:
    from app.plugin_api.data_operations.dialog_base import DataOperationDialogBase, OperationJob


def next_steps(self: DataOperationDialogBase, result: Any) -> list[next_step_links.NextStep]:
    """The questions this result leads to, as "What next?" links; none by default."""
    del result
    return []


def what_next(self: DataOperationDialogBase, result: Any) -> str:
    """The "What next?" section of *result*'s report, empty when turned off or there is none."""
    return next_step_links.section_html(self.next_steps(result)) if next_step_links.enabled() else ""


def answer_report(self: DataOperationDialogBase, result: Any, reading: Callable[[], list[str]]) -> str:
    """*result*'s quick answer in a section of its own, named for its series and its N: the sentences, a
    "How to read this" box with the lines *reading* gives (asked only when the guide is on), and the
    "What next?" links."""
    from app.plugin_api.data_operations.quick_answer import answer_html

    answer = result.answer
    box = report_html.reading_guide(_("How to read this"), reading()) if reading_guide.enabled() else ""
    body = report_html.section(f"{result.source_name} (N = {answer.rows})",
                               report_html.with_reading_guide(answer_html(answer), box))
    return body + self.what_next(result)


def results_document(self: DataOperationDialogBase, subtitle: str, *sections: str) -> str:
    """The Results pane's document, the same frame for every operation: its name, *subtitle*, *sections*."""
    return report_html.document(_(self.operation_label), subtitle, *sections)


def format_results(self: DataOperationDialogBase, results: Sequence[Any], /) -> str:
    """The Results pane, framed by results_document: the RESULT_COLUMNS table, else a section per result.

    An operation says what it has to say through result_row or result_section; the frame, the empty
    case and the subtitle are the same for all.
    """
    if not results:
        return report_html.note(_("No results."))
    if self.RESULT_COLUMNS:
        body = report_html.section(_("Results"), report_html.table(
            tuple(_(heading) for heading, _align in self.RESULT_COLUMNS),
            [self.result_row(result) for result in results],
            align=tuple(align for _heading, align in self.RESULT_COLUMNS),
            empty_message=_("No results for this selection."),
        ))
        return self.results_document(self.results_subtitle(results), body)
    return self.results_document(self.results_subtitle(results),
                                 *(self.result_section(result) for result in results))


def how_to_read(self: DataOperationDialogBase, results: Sequence[Any], /) -> list[str]:
    """The "How to read this" box: the numbers the report hinges on, each in two sentences
    (app.plugin_api.reading_guide); none by default."""
    del results
    return []


def results_report(self: DataOperationDialogBase, results: Sequence[Any]) -> str:
    """The Results pane: format_results, with the "How to read this" box under its first section."""
    report = self.format_results(results)
    if not report or not results or not reading_guide.enabled():
        return report
    try:
        box = report_html.reading_guide(_("How to read this"), self.how_to_read(results))
    except Exception:
        applogger.exception("%s: could not explain the report.", type(self).__name__)
        return report
    return report_html.with_reading_guide(report, box)


def offer_try_change(self: DataOperationDialogBase, report: str) -> str:
    """*report* with the Try a change links, for an analysis that offers them."""
    if not self.TRY_A_CHANGE:
        return report
    try:
        return try_change.with_links(report, self.possible_changes())
    except Exception:
        applogger.exception("%s: could not offer Try a change.", type(self).__name__)
        return report


def possible_changes(self: DataOperationDialogBase) -> list[str]:
    """The changes that can be made to at least one selected series."""
    frames = []
    for row in self.selected_series():
        try:
            frames.append(self._series_frame(row))
        except Exception:
            continue  # the run has said why this series could not be read
    return [change for change in try_change.CHANGES
            if any(try_change.changed(frame, change, [xy_columns(frame, roles)[1]]) is not None
                   for frame, roles in frames)]


def run_try_change(self: DataOperationDialogBase, change: str) -> None:
    """The report on all the rows of each selected series, next to the one with *change* made to them."""
    if self.job_running:
        return
    left_out: dict[str, str] = {}

    def alter(row: Any, frame: pd.DataFrame, roles: Mapping[str, Any]) -> pd.DataFrame:
        # A series' query calls its columns x and y: the sentence names the series instead.
        name = str(row_value(row, "name", "series_name", default="Series"))
        made = try_change.changed(frame, change, [xy_columns(frame, roles)[1]], name=name)
        if made is None:
            return frame
        left_out[name] = made[1]
        return made[0]

    try:
        whole = self.prepare_job()
        fewer = self._with_frame_change(alter, self.prepare_job)
    except Exception as exc:
        applogger.warning("%s: Try a change could not read the series: %s", self.operation_label, exc)
        return
    if whole is None or fewer is None or not left_out:
        return

    def report(job: OperationJob, outcome: Any) -> str:
        return self.format_results(list(self.finish_job(job, outcome)))

    def done(outcomes: tuple[Any, Any]) -> None:
        # Writing a report may keep what it fitted (Save as model): that stays the run's on screen.
        kept = list(self.fitted_models) if hasattr(self, "fitted_models") else None
        try:
            before = report(whole, outcomes[0])
            try:
                after = self._with_frame_change(alter, lambda: report(fewer, outcomes[1]))
            except ValueError as exc:
                after = report_html.note(str(exc))  # no series could be computed on what is left
        finally:
            if kept is not None:
                self.remember_models(kept)
        # "Left out: ..." names its series; with several, each "half" sentence is given its own.
        several = len(left_out) > 1 and change == try_change.HALF
        sentences = [f"{name}: {sentence}" if several else sentence for name, sentence in left_out.items()]
        self.show_comparison(change, before, after, sentences)

    self.run_or_call(lambda cancel: (whole.run(cancel.is_set), fewer.run(cancel.is_set)), done)


def _with_frame_change(self: DataOperationDialogBase, alter: Callable[..., pd.DataFrame], call: Callable[[], Any]) -> Any:
    """*call* with *alter* made to every series' rows as they are read."""
    self._frame_change = alter
    try:
        return call()
    finally:
        self._frame_change = None


def run_or_call(self: DataOperationDialogBase, work: Callable[[threading.Event], Any], done: Callable[[Any], None]) -> None:
    """run_job, or at once where nothing runs in the background."""
    from app.plugin_api.data_operations.dialog_base import DataOperationDialogBase

    if DataOperationDialogBase.BACKGROUND_ENABLED:
        self.run_job(work, done)
    else:
        done(work(threading.Event()))


def show_comparison(self: DataOperationDialogBase, change: str, before: str, after: str, sentences: Sequence[str]) -> None:
    """The two reports side by side, in a window over this one."""
    self.comparison = try_change.CompareDialog(self, change, before, after, sentences)
    self.comparison.show()


def results_subtitle(self: DataOperationDialogBase, results: Sequence[Any]) -> str:
    """The line under the operation's name: the model chosen for a table of results, else the first's."""
    if self.RESULT_COLUMNS:
        return self.current_model()
    return str(getattr(results[0], "model_name", "") or "")


def result_row(self: DataOperationDialogBase, result: Any) -> Sequence[Any]:
    """The cells of *result*'s row in the RESULT_COLUMNS table (HTML)."""
    raise NotImplementedError


def result_section(self: DataOperationDialogBase, result: Any) -> str:
    """*result*'s section: its series, model and settings (OperationResult.to_html), and its metrics."""
    series = ", ".join(getattr(result, "series", ()) or ()) or str(getattr(result, "source_name", "") or "")
    body = result.to_html() if hasattr(result, "to_html") else report_html.note(str(result))
    metrics = getattr(result, "metrics", None)
    if isinstance(metrics, Mapping) and metrics:
        body += report_html.summary_table((str(key), value) for key, value in metrics.items())
    return report_html.section(series or _("Result"), body)
