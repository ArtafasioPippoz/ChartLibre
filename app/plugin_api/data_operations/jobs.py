"""A data operation's calculation: the jobs, one series at a time, and running them in the background with Stop
and a progress bar.

The functions taking *self* are methods of DataOperationDialogBase, which takes them in its class body: the bases
of the analysis windows derive straight from QDialog."""
from __future__ import annotations

import threading
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, Protocol

from PySide6.QtWidgets import QWidget

from app.analysis import Stopped
from app.data.data_source import parse_roles, row_value
from app.utils.background import run_in_background
from app.utils.i18n import _
from app.utils.logger import applogger

if TYPE_CHECKING:
    from app.plugin_api.data_operations.dialog_base import DataOperationDialogBase


class OperationJob(Protocol):
    """What prepare_job returns: an operation's inputs, read off the window.

    ``run`` is the calculation alone - no widget, no repository - so it can
    run on a worker thread. It polls *should_stop* where it can and raises
    app.analysis.Stopped when told to.
    """

    def run(self, should_stop: Callable[[], bool] | None = None) -> Any: ...


@dataclass(slots=True)
class CallJob:
    """A job that is one call: for an operation that computes all its series together.

    ``compute`` is prepared on the GUI thread with everything it needs
    already read, and must touch neither a widget nor the repository.
    """

    compute: Callable[[], Any]

    def run(self, should_stop: Callable[[], bool] | None = None) -> Any:
        if should_stop is not None and should_stop():
            raise Stopped()
        return self.compute()


@dataclass(slots=True)
class SeriesOutcome:
    """What a SeriesJob hands back: one outcome per series that worked, and why the others did not."""

    outcomes: list[tuple[str, Any]]
    errors: list[str]


@dataclass(slots=True)
class SeriesJob:
    """The usual job: every selected series read on the GUI thread, each computed on the worker.

    ``inputs`` holds (series name, data) pairs, read off the repository by
    ``read_series``; ``compute`` is the dialog's ``compute_series``, which
    must touch neither a widget nor the repository. ``progress`` is written
    here and read by the dialog's timer - ``[done, total]`` - which is how
    the bar moves without a signal crossing threads for every series.
    """

    inputs: list[tuple[str, Any]]
    settings: Any
    compute: Callable[[str, Any, Any], Any]
    errors: list[str] = field(default_factory=list)
    progress: list[int] = field(default_factory=lambda: [0, 0])

    def run(self, should_stop: Callable[[], bool] | None = None) -> SeriesOutcome:
        total = len(self.inputs)
        self.progress[:] = [0, total]
        outcomes: list[tuple[str, Any]] = []
        errors = list(self.errors)
        for done, (name, data) in enumerate(self.inputs):
            if should_stop is not None and should_stop():
                raise Stopped()
            try:
                outcomes.append((name, self.compute(name, data, self.settings)))
            except Stopped:
                raise
            except Exception as exc:
                errors.append(f"{name}: {exc}")
            self.progress[:] = [done + 1, total]
        return SeriesOutcome(outcomes, errors)


def busy_widgets(self: DataOperationDialogBase) -> list[QWidget]:
    """What is switched off while a calculation runs: whatever would start a second one."""
    return [self.preview_button, self.apply_button]


@property
def job_running(self: DataOperationDialogBase) -> bool:
    """A calculation is running in the background."""
    return self._job is not None and self._job.running


def run_job(self: DataOperationDialogBase, work: Callable[[threading.Event], Any], on_done: Callable[[Any], None], *,
            progress: list[int] | None = None) -> bool:
    """Run *work(cancel_event)* in the background and hand its outcome to *on_done*, on the GUI thread.

    False when a calculation is running already. *progress*: a [done, total] the work updates, shown
    on the bar. *on_done* is not called when the run is stopped or fails: the reason is shown instead.
    """
    if self.job_running:
        return False
    self._job_progress = progress
    self._set_job_running(True)

    def finished(outcome: Any) -> None:
        # Stopped, but the work ended before it looked: nothing is written all the same.
        stopped = task.cancel_event.is_set()
        self._set_job_running(False)
        if stopped:
            self._job_failed(Stopped())
            return
        try:
            on_done(outcome)
        except Exception as exc:
            self._job_failed(exc)

    # The libraries the calculation may need are imported here, on the GUI thread, before the worker
    # starts: a first import on a worker thread can crash PySide6 (app/utils/warm_up.py).
    from app.utils import warm_up

    warm_up.finish_now()
    task = self._job = run_in_background(work, finished, self._job_failed)
    return True


def stop(self: DataOperationDialogBase) -> None:
    """Ask the calculation to stop at its next step (and the window to close: nothing is written)."""
    if self._job is not None and self._job.running:
        self._job.cancel()


def stop_requested(self: DataOperationDialogBase) -> bool:
    """True once Stop was pressed (or the window closed) during the calculation; poll it in long loops."""
    return self._job is not None and self._job.cancel_event.is_set()


def _job_failed(self: DataOperationDialogBase, error: BaseException) -> None:
    self._set_job_running(False)
    if isinstance(error, Stopped):
        self.show_results(_("Stopped. Nothing was changed."))
        return
    applogger.error("%s failed: %s", self.Name or type(self).__name__, error)
    self.show_failure(error, headline=_(self.FAILURE_HEADLINE))


def _set_job_running(self: DataOperationDialogBase, running: bool) -> None:
    # The buttons go off at once - a second click must not start a second run - but Stop and the
    # bar wait: most runs end before they would have been read.
    for widget in self.busy_widgets():
        widget.setEnabled(not running)
    if running:
        self._busy_since = 0
        self._busy_timer.start()
        return
    # Over for this window as its outcome arrives: the task calls itself finished one queued event later, and a
    # run started in between was refused without a word.
    self._job = None
    self._busy_timer.stop()
    self.stop_button.setVisible(False)
    self.progress_bar.setVisible(False)


def _show_progress(self: DataOperationDialogBase) -> None:
    """Every 100 ms of a run: Stop and the bar once it is slow, then the count."""
    self._busy_since += 100
    if self._busy_since < self.BUSY_DELAY_MS:
        return
    bar = self.progress_bar
    if not self.stop_button.isVisible():
        self.stop_button.setVisible(True)
        bar.setVisible(True)
        self.show_results(_("Working... press Stop to end it early."))
    progress = self._job_progress
    done, total = (progress[0], progress[1]) if progress else (0, 0)
    if total > 1:
        bar.setRange(0, total)
        bar.setValue(done)
    else:
        bar.setRange(0, 0)  # one series, or work that does not count: busy, not a percentage


def series_settings(self: DataOperationDialogBase) -> Any:
    """Everything compute_series needs besides the data, read on the GUI thread.

    ``(model, parameters)`` for an operation with MODELS, else the parameters.
    """
    if self.MODELS:
        return self.current_model(), self.parameter_values()
    return self.parameter_values()


def read_series(self: DataOperationDialogBase, row: Any, name: str) -> Any:
    """One selected series' data, read on the GUI thread; x and y by default."""
    if self.READS_SURFACES:
        return self.read_curve_or_surface(row, name)
    return self.series_xy(row, name)


def read_curve_or_surface(self: DataOperationDialogBase, row: Any, name: str) -> tuple[bool, Any]:
    """``(True, series_grid_xyz)`` for a series with a z role - a surface -
    else ``(False, series_xy)``: for the operations that handle both."""
    if parse_roles(row_value(row, "roles", default={})).get("z"):
        return True, self.series_grid_xyz(row, name)
    return False, self.series_xy(row, name)


def compute_series(self: DataOperationDialogBase, name: str, data: Any, settings: Any) -> Any:
    """The calculation for one series, on whatever thread runs the job.

    Must not touch a widget, the repository or the logger's dialogs:
    everything it needs arrives in *data* and *settings*. Whatever it
    returns goes to finish_series, back on the GUI thread.
    """
    raise NotImplementedError


def finish_series(self: DataOperationDialogBase, name: str, outcome: Any, settings: Any) -> Any:
    """Turn compute_series' outcome into a result, on the GUI thread (notes go to the log here)."""
    del name, settings
    return outcome


def _computes_per_series(self: DataOperationDialogBase) -> bool:
    from app.plugin_api.data_operations.dialog_base import DataOperationDialogBase

    return type(self).compute_series is not DataOperationDialogBase.compute_series


def prepare_job(self: DataOperationDialogBase, **options: Any) -> OperationJob | None:
    """Read the widgets into a job, on the GUI thread; None when there is nothing to do.

    The job carries everything the calculation needs - data, parameters,
    and whatever names the result will need later - so the window can be
    changed while it runs without mixing two runs. *options* are the
    operation's own (the fit's ``optimise``, for one).

    An operation with compute_series gets a SeriesJob: the selected
    series are read here, one by one, and a series that cannot be read
    is reported with the ones that fail to compute.
    """
    if not self._computes_per_series():
        raise NotImplementedError(
            f"{type(self).__name__} implements neither prepare_job nor compute_results"
        )
    del options
    settings = self.series_settings()
    inputs: list[tuple[str, Any]] = []
    failures: list[str] = []
    for row in self.selected_series():
        name = str(row_value(row, "name", "series_name", default="Series"))
        try:
            inputs.append((name, self.read_series(row, name)))
        except Exception as exc:
            failures.append(f"{name}: {exc}")
    if not inputs and not failures:
        return None
    return SeriesJob(inputs, settings, self.compute_series, failures)


def finish_job(self: DataOperationDialogBase, job: OperationJob, outcome: Any) -> Sequence[Any]:
    """Turn a job's outcome into this dialog's results, on the GUI thread."""
    if isinstance(job, SeriesJob) and isinstance(outcome, SeriesOutcome):
        results = [self.finish_series(name, value, job.settings) for name, value in outcome.outcomes]
        # One bad series should not hide the good ones; only when none
        # worked is it an error.
        if outcome.errors and not results:
            raise ValueError("; ".join(outcome.errors))
        for message in outcome.errors:
            applogger.warning(message)
        return results
    del job
    return list(outcome) if isinstance(outcome, (list, tuple)) else [outcome]


def evaluate(
    self,
    on_results: Callable[[Sequence[Any]], None],
    *,
    background: bool | None = None,
    **options: Any,
) -> None:
    """Compute the results and hand them to *on_results*, on the GUI thread.

    In the background when *background* says so (RUN_IN_BACKGROUND when it does not), through
    run_job: the series are counted on the progress bar, Stop is polled between them.
    *on_results* is not called when the run is stopped or fails; the reason is shown instead.
    """
    if self.job_running:
        return
    job = self.prepare_job(**options)
    if job is None:
        return
    if not (self.RUN_IN_BACKGROUND if background is None else background):
        on_results(self.finish_job(job, job.run()))
        return
    self.run_job(lambda cancel: job.run(should_stop=cancel.is_set),
                 lambda outcome: on_results(self.finish_job(job, outcome)),
                 progress=getattr(job, "progress", None))  # a job that counts (SeriesJob)


def _runs_in_background(self: DataOperationDialogBase) -> bool:
    from app.plugin_api.data_operations.dialog_base import DataOperationDialogBase

    return bool(
        self.RUN_IN_BACKGROUND
        and DataOperationDialogBase.BACKGROUND_ENABLED
        and (self._computes_per_series()
             or type(self).prepare_job is not DataOperationDialogBase.prepare_job)
    )
