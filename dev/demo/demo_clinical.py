"""Demo of the clinical trials pack: a synthetic two-arm trial, no patient in it real.

The baseline table, the time to event and the subgroups are made by the pack's own dialogs, pressed OK; the means over visits
and the CONSORT diagram are figures of the pack's chart types. Run ``python -m dev.demo.demo_clinical`` to rebuild
``dev/packs/clinical_trials/demo/``; the pack's .clpack must be built.
"""
from __future__ import annotations

import os
import shutil
import tempfile
from pathlib import Path
from typing import Any

from app.data.demos import REPO_ROOT, DemoProject
from app.data.sqlite_repo import SqliteRepo

FOLDER = REPO_ROOT / "dev" / "packs" / "clinical_trials" / "demo"

DEMO = DemoProject(
    file_name="Clinical trial - a synthetic two-arm study", figures=(), folder=FOLDER, category="Scientific Packs",
    preview="visits",
    summary=("A synthetic randomised trial of 300 subjects, no patient real: baseline characteristics, time to "
             "progression with death as a competing event, a symptom score over 24 weeks, the CONSORT diagram and "
             "the effect on progression by subgroup, adverse events, liver tests, patient-level figures and the "
             "boundaries of its interim looks."),
)


def _analyse(repo: SqliteRepo, dialog_class: Any, table: str, roles: dict[str, list[str]], params: dict[str, Any],
             name: str) -> None:
    from dev.demo.demo_operations import _wait_for_background

    dialog = dialog_class(repo=repo, table=table)
    try:
        dialog.roles_widget.set_casting(roles)
        if params:
            dialog._parameter_form_spec.set_values(params)
        dialog.ok()
        _wait_for_background(dialog)
        if not dialog.created_figure_ids:
            raise RuntimeError(f"{dialog_class.__name__} drew no figure: {dialog.problems()}")
        figure_id = int(dialog.created_figure_ids[-1])
    finally:
        dialog.close()
    figure = repo.load_figure_descriptor(figure_id)
    repo.set_figure_properties(figure_id, figure.nrows, figure.ncols, name, repo.get_figure_options(figure_id))


def _generate(repo: SqliteRepo, dialog_class: Any, params: dict[str, Any], name: str) -> None:
    """A dialog that reads no table: opened on a scratch figure, which is then taken away."""
    from dev.demo.demo_operations import _wait_for_background

    scratch = int(repo.create_figure_descriptor(name="scratch", nrows=1, ncols=1, options={}))
    repo.create_axis_descriptor(figure_id=scratch, axis_index=0, chart_type="Scatter Plot", title="", x_label="",
                                y_label="", options={})
    dialog = dialog_class(repo=repo, figure_id=scratch)
    try:
        dialog._parameter_form_spec.set_values(params)
        dialog.ok()
        _wait_for_background(dialog)
        figure_id = int(dialog.created_figure_ids[-1])
    finally:
        dialog.close()
    repo.delete_figure(scratch)
    figure = repo.load_figure_descriptor(figure_id)
    repo.set_figure_properties(figure_id, figure.nrows, figure.ncols, name, repo.get_figure_options(figure_id))


def _chart(repo: SqliteRepo, name: str, chart: str, sql: str, roles: list[str], x_label: str = "",
           y_label: str = "") -> None:
    figure_id = int(repo.create_figure_descriptor(name=name, nrows=1, ncols=1, options={}))
    axis_id = int(repo.create_axis_descriptor(figure_id=figure_id, axis_index=0, chart_type=chart, title=name,
                                              x_label=x_label, y_label=y_label, options={}))
    repo.create_series_descriptor(axis_id=axis_id, series_index=0, name=chart, sql_query=sql,
                                  roles={role: role for role in roles}, style={})


def build_clinical_demo(directory: Path = FOLDER) -> Path:
    """Write the clinical trial demo into *directory* and return its path."""
    from PySide6.QtWidgets import QApplication

    from app.utils import config, packs

    app = QApplication.instance() or QApplication([])
    real_user_config = config.USER_CONFIG_PATH
    # A copy, not an empty file: the packs switched on are read from it.
    config.USER_CONFIG_PATH = Path(tempfile.mkdtemp(prefix="chartlibre-demo-")) / "user.json"
    if real_user_config.is_file():
        shutil.copy2(real_user_config, config.USER_CONFIG_PATH)
    try:
        packs.set_switched_on("clinical_trials", True)
        packs.sync()
        from clinical_trials.demo import trial
        from dev.packs.clinical_trials.data_operations.adverse_events_dialog import AdverseEventsDialog
        from dev.packs.clinical_trials.data_operations.baseline_table_dialog import BaselineDialog
        from dev.packs.clinical_trials.data_operations.interim_dialog import InterimDialog
        from dev.packs.clinical_trials.data_operations.subgroup_dialog import SubgroupDialog
        from dev.packs.clinical_trials.data_operations.time_to_event_dialog import TimeToEventDialog

        path = Path(directory) / DEMO.path_name
        for suffix in ("", "-wal", "-shm", ".undo.db"):
            Path(f"{path}{suffix}").unlink(missing_ok=True)
        repo = SqliteRepo(db_path=path)
        for table, frame in trial().items():
            repo.import_dataframe(frame, table_name=table, normalize_columns=False)
        _analyse(repo, BaselineDialog, "subjects",
                 {"arm": ["arm"], "variables": ["age", "sex", "bmi", "diabetes", "stage", "site"]}, {},
                 "01 · Baseline characteristics")
        _analyse(repo, TimeToEventDialog, "outcomes",
                 {"response": ["months"], "status": ["status"], "group": ["arm"]}, {"times": "12, 24"},
                 "02 · Progression, death competing")
        _chart(repo, "03 · Symptom score over visits", "Means over Visits",
               'SELECT "week" AS x, "score" AS y, "arm" AS "group" FROM "visits"', ["x", "y", "group"],
               "Week", "Score")
        _chart(repo, "04 · CONSORT", "CONSORT Diagram",
               'SELECT "stage" AS stage, "n" AS count, "arm" AS arm, "reason" AS reason FROM "flow"',
               ["stage", "count", "arm", "reason"])
        tables = trial()
        joined = tables["outcomes"].merge(tables["subjects"].drop(columns="arm"), on="subject")
        repo.import_dataframe(joined[["subject", "arm", "months", "status", "sex", "diabetes", "stage", "site"]],
                              table_name="outcomes_by_subgroup", normalize_columns=False)
        _analyse(repo, SubgroupDialog, "outcomes_by_subgroup",
                 {"arm": ["arm"], "response": ["months"], "status": ["status"],
                  "subgroups": ["sex", "diabetes", "stage", "site"]}, {}, "05 · Progression by subgroup")
        events = tables["subjects"][["subject", "arm"]].merge(tables["adverse_events"].drop(columns="arm"),
                                                             on="subject", how="left")
        repo.import_dataframe(events, table_name="adverse_events_by_subject", normalize_columns=False)
        _analyse(repo, AdverseEventsDialog, "adverse_events_by_subject",
                 {"arm": ["arm"], "subject": ["subject"], "term": ["preferred_term"], "soc": ["system_organ_class"]},
                 {}, "06 · Adverse events")
        repo.import_dataframe(tables["liver_tests"], table_name="liver_tests", normalize_columns=False)
        _chart(repo, "07 · Liver tests (eDISH)", "eDISH", 'SELECT subject, arm AS "group", alt, bilirubin, alp FROM "liver_tests"',
               ["alt", "bilirubin", "alp", "group", "subject"])
        for name in ("follow_up", "tumours"):
            repo.import_dataframe(tables[name], table_name=name, normalize_columns=False)
        _chart(repo, "08 · Swimmer plot", "Swimmer Plot",
               'SELECT subject, month AS "end", arm AS "group", event, ongoing FROM "follow_up"',
               ["subject", "end", "group", "event", "ongoing"], "Months", "")
        _chart(repo, "09 · Tumour size over time", "Spider Plot",
               'SELECT subject, month AS "time", change, arm AS "group" FROM "tumours"',
               ["subject", "time", "change", "group"], "Months", "")
        _chart(repo, "10 · Best tumour response", "Tumour Response",
               'SELECT subject, month AS "time", change, arm AS "group" FROM "tumours"',
               ["subject", "time", "change", "group"])
        _generate(repo, InterimDialog, {"looks": 4, "fixed_size": 200}, "11 · Interim looks")
        repo.close()
        Path(f"{path}.undo.db").unlink(missing_ok=True)
        return path
    finally:
        config.USER_CONFIG_PATH = real_user_config
        del app


if __name__ == "__main__":
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from dev.demo.build_demos import describe_demo

    built = build_clinical_demo()
    describe_demo(DEMO, built)
    print(built)
