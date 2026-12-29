"""Lessons: a concept of statistics explained by doing it, a step at a time (dev/plans/lessons_plan.txt).

A lesson is a JSON file in the lessons/ folder of an extension pack that is on (app.utils.packs; the application's own
are the pack Lessons, dev/packs/lessons), its texts in English and shown through ``_``: a title, a level, the tables
it starts from, and its steps. A step has a text and may have what to do (``do``, checked through ``action``) and a
question with its answer. A lesson runs in a project of its own, in user/projects/, so nothing of the user's is touched;
how far each one got is kept in user.json.

What it starts from: ``"tables": {table: {column: [values]}}``, written in the file; or ``"demo": name``, a copy of
that demo project (<name>.dhub in its pack's demo/, or in the application's), its charts and analyses included; or
  both, the tables added to the copy.
The analyses a demo holds are not a step done, but a chart it holds is: ask for one it has not.
``"functions": {name: {"expression": formula of x, "from": , "to": , "points": , "description": }}`` are stored
functions of the project, for the lessons on calculus.

An action is one of:

* ``{"analysis": name, "table": table, "roles": {role: [columns]}, "kinds": {column: type}}``: that
  analysis was applied with those columns; ``kinds`` are the types "Show me" gives them. Fit Model's
  ``"effects": [[column], [column, column]]`` are the model's effects, a square as its column twice;
  ``"parameters": {name: value}`` are those of the analysis' window the step asks for;
* ``{"hide": table, "rows": [ids]}``: those rows are hidden;
* ``{"chart": type, "table": table, "roles": {role: column}, "options": {...}}``: a chart of that type reads those
  columns; ``options`` are what "Show me" sets on it.

``"function": name`` in place of the table and its roles asks for that stored function: a chart that draws it, or an
analysis of a series that does (Calculus). ``"draw_on"`` (new_figure...) is where "Show me" puts the result; not checked.
"""
from __future__ import annotations

import json
import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from app.utils.config import get_value, set_value
from app.utils.logger import applogger

#: user.json: {lesson id: {"step": the step reached, "since": the last analysis recorded before it, "done": bool}}.
PROGRESS_KEY = "lessons"
#: The texts of a lesson, and of a step, that are shown.
_LESSON_TEXTS = ("title", "topic", "level", "summary")
_STEP_TEXTS = ("title", "text", "do", "question", "answer")


@dataclass(frozen=True, slots=True)
class Step:
    """One step: untranslated texts, empty when it has none."""

    title: str
    text: str
    do: str = ""
    question: str = ""
    answer: str = ""
    action: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class Lesson:
    """One lesson, as its file says."""

    id: str
    title: str
    topic: str
    level: str
    summary: str
    minutes: int
    source: str
    tables: dict[str, dict[str, list[Any]]]
    steps: tuple[Step, ...]
    #: The demo project it starts from, by its file's name; "" for one that has only its tables.
    demo: str = ""
    #: The demo/ folder of the lesson's pack, looked in before the application's.
    demo_folder: Path | None = None
    #: Its stored functions, by name.
    functions: dict[str, dict[str, Any]] = field(default_factory=dict)
    #: Its place among the lessons of its topic; those of the same place by title.
    order: int = 0

    @property
    def project_name(self) -> str:
        """The file name, without extension, of the project it runs in."""
        return "Lesson - " + re.sub(r'[\\/:*?"<>|]', " ", self.title)


@dataclass(frozen=True, slots=True)
class Progress:
    """How far a lesson got."""

    step: int = 0
    since: int = 0
    done: bool = False


def load(path: Path) -> Lesson:
    """The lesson of the file *path*; ValueError, saying what is wrong, when it is not one."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        steps = tuple(Step(**step) for step in data["steps"])
        lesson = Lesson(
            id=str(data["id"]), title=str(data["title"]), topic=str(data["topic"]), level=str(data["level"]),
            summary=str(data["summary"]), minutes=int(data.get("minutes", 10)), source=str(data.get("source", "")),
            tables=dict(data.get("tables") or {}), steps=steps, demo=str(data.get("demo", "")),
            demo_folder=path.parent.parent / "demo",
            functions=dict(data.get("functions") or {}), order=int(data.get("order", 0)))
    except (OSError, KeyError, TypeError, ValueError) as exc:
        raise ValueError(f"{path.name}: {type(exc).__name__}: {exc}") from exc
    if not steps:
        raise ValueError(f"{path.name}: no steps")
    if not (lesson.tables or lesson.functions or lesson.demo):
        raise ValueError(f"{path.name}: no tables, functions or demo to start from")
    if lesson.demo and not _demo(lesson).source_path.is_file():
        raise ValueError(f"{path.name}: no demo {lesson.demo!r}")
    for number, step in enumerate(steps, 1):
        action = step.action
        if bool(action) != bool(step.do):
            raise ValueError(f"{path.name}: step {number}: 'do' and 'action' go together")
        if bool(step.question) != bool(step.answer):
            raise ValueError(f"{path.name}: step {number}: 'question' and 'answer' go together")
        if action and not ({"hide", "rows"} <= action.keys() or (
                bool({"analysis", "chart"} & action.keys())
                and ("function" in action or {"table", "roles"} <= action.keys()))):
            raise ValueError(f"{path.name}: step {number}: unknown action {sorted(action)}")
    return lesson


def lessons(folder: Path | None = None) -> list[Lesson]:
    """Every lesson of the packs installed now, or of *folder*, by topic, order and title.

    A file that is not a lesson, or has the id of one already read, is logged and left out.
    """
    from app.utils import packs

    found: dict[str, Lesson] = {}
    folders = [folder] if folder else packs.lesson_folders()
    for path in (path for each in folders for path in sorted(each.glob("*.json"))):
        try:
            lesson = load(path)
            if lesson.id in found:
                raise ValueError(f"{path.name}: another lesson is already called {lesson.id!r}")
            found[lesson.id] = lesson
        except ValueError as exc:
            applogger.error("Lesson left out - %s", exc)
    return sorted(found.values(), key=lambda lesson: (lesson.topic, lesson.order, lesson.title))


def texts(folder: Path) -> set[str]:
    """Every string of the lessons in *folder* their pack's catalogue should hold (Edit Localization)."""
    found = set()
    for lesson in lessons(folder):
        found.update(getattr(lesson, name) for name in _LESSON_TEXTS)
        found.update(getattr(step, name) for step in lesson.steps for name in _STEP_TEXTS)
    return found - {""}


def _demo(lesson: Lesson) -> Any:
    from app.data.demos import DemoProject

    own = DemoProject(file_name=lesson.demo, summary="", figures=(), folder=lesson.demo_folder)
    return own if own.source_path.is_file() else DemoProject(file_name=lesson.demo, summary="", figures=())


def write_project(lesson: Lesson, path: Path) -> None:
    """The project *lesson* starts from, new at *path* - which must not be open: what was there goes."""
    import pandas as pd

    from app.data.demos import copy_demo_project, project_side_files
    from app.data.sqlite_repo import SqliteRepo

    path.parent.mkdir(parents=True, exist_ok=True)
    for old in (path, *project_side_files(path)):
        old.unlink(missing_ok=True)
    if lesson.demo:
        copy_demo_project(_demo(lesson), path)
    repo = SqliteRepo(db_path=path)
    try:
        for name, columns in lesson.tables.items():
            repo.import_dataframe(pd.DataFrame(columns), table_name=name, normalize_columns=False)
        for name, function in lesson.functions.items():
            from app.data_operations import sympy_store

            sympy_store.save(repo, {
                "function_name": name, "source_type": "expression", "symbols": "", "code_string": function["expression"],
                **{key: str(function[key]) for key in ("from", "to", "points", "description") if key in function}})
    finally:
        repo.close()


# ----------------------------------------------------------------------
# Checks and progress
# ----------------------------------------------------------------------

def last_operation(repo: Any) -> int:
    """The id of the last analysis recorded in the project; 0 when there is none."""
    return max((record.id for record in repo.operations()), default=0)


def missing(step: Step) -> str:
    """Why *step* cannot be done here - its analysis or chart is in a pack that is off -, for the user; or ""."""
    from app.scanners.axis_renderer_scanner import get_renderer
    from app.scanners.data_operation_scanner import data_operations
    from app.utils import packs
    from app.utils.i18n import _

    if "analysis" in step.action:
        family, name = "data_operations", str(step.action["analysis"])
        found = any(entry.get("value") == name for entry in data_operations)
    elif "chart" in step.action:
        family, name = "charts", str(step.action["chart"])
        found = get_renderer(name) is not None
    else:
        return ""
    return "" if found else packs.needed_note(family, name) or _("{name} is not installed.").format(name=name)


def is_done(step: Step, repo: Any, since: int = 0) -> bool:
    """Whether what *step* asks was done: an analysis counts when recorded after the one of id *since*."""
    action = step.action
    if "analysis" in action:
        return any(record.id > since and record.operation == action["analysis"]
                   and _reads_all(record.sources, action)
                   # A data operation keeps its model among the entries.
                   and _set_as_asked({"model": record.entries.get("model_combo"), **record.parameters}, action)
                   for record in repo.operations())
    if "hide" in action:
        return set(action["rows"]) <= set(repo.hidden_rowids(action["hide"]))
    if "chart" in action:
        return any(axis["chart_type"] == action["chart"] and any(
            _draws(str(series["sql_query"]), action) for series in repo.get_series(int(axis["id"])))
            for figure_id, _name in repo.load_figures_from_db() for axis in repo.get_axes(int(figure_id)) or [])
    return True


def figure_of(function: str, repo: Any) -> int | None:
    """The first figure with a series that draws the stored *function*."""
    return next((int(figure_id) for figure_id, _name in repo.load_figures_from_db()
                 for axis in repo.get_axes(int(figure_id)) or [] for series in repo.get_series(int(axis["id"]))
                 if _draws(str(series["sql_query"]), {"function": function})), None)


def _draws(query: str, action: Mapping[str, Any]) -> bool:
    """Whether a series' *query* reads what *action* names: a stored function, or a table and all its columns."""
    from app.data.repo.function_sql import function_names

    if "function" in action:
        return action["function"] in function_names([query])
    return _query_reads(query, action["table"], action["roles"].values())


def _reads_all(sources: Sequence[Mapping[str, Any]], action: Mapping[str, Any]) -> bool:
    """Whether *sources*, as an analysis recorded them, have the columns *action* asks for.

    An analysis by roles records one source, its table and columns: those asked and no other. A data operation
    (Distribution) records one for each series, with the query that reads it: each column asked is in one of them.
    """
    queries = [str(source["sql_query"]) for source in sources if source.get("sql_query")]
    if "function" in action:
        return any(_draws(query, action) for query in queries)
    if not queries:
        return any(_reads(source, action) for source in sources)
    return all(any(_query_reads(query, action["table"], [column]) for query in queries)
               for columns in action["roles"].values() for column in columns)


def _set_as_asked(parameters: Mapping[str, Any], action: Mapping[str, Any]) -> bool:
    """Whether an analysis recorded with *parameters* has the values *action* asks for, and a model its effects:
    those and no other, in any order."""
    if any(parameters.get(name) != value for name, value in action.get("parameters", {}).items()):
        return False
    return "effects" not in action or (
        {tuple(sorted(term)) for term in parameters.get("terms") or ()}
        == {tuple(sorted(term)) for term in action["effects"]})


def _query_reads(query: str, table: str, columns: Iterable[str]) -> bool:
    """Whether a series' *query*, as the application writes it, names *table* and each of *columns*."""
    return all(_quoted(name) in query for name in (table, *columns))


def _quoted(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


def _reads(source: Mapping[str, Any], action: Mapping[str, Any]) -> bool:
    """Whether *source* - an analysis' table and roles - has the columns *action* asks for, in any order."""
    roles = source.get("roles") or {}
    return source.get("table") == action["table"] and all(
        set(roles.get(role) or ()) == set(columns) for role, columns in action["roles"].items())


def progress(lesson: Lesson) -> Progress:
    """How far *lesson* got on this computer."""
    stored = (get_value(PROGRESS_KEY, {}) or {}).get(lesson.id) or {}
    try:
        step = min(max(int(stored.get("step", 0)), 0), len(lesson.steps) - 1)
        return Progress(step, int(stored.get("since", 0)), bool(stored.get("done")))
    except (AttributeError, TypeError, ValueError):
        return Progress()


def set_progress(lesson: Lesson, value: Progress) -> None:
    stored = dict(get_value(PROGRESS_KEY, {}) or {})
    stored[lesson.id] = {"step": value.step, "since": value.since, "done": value.done}
    set_value(PROGRESS_KEY, stored)
