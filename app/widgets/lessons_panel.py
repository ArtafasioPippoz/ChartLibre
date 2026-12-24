"""The Lessons panel (navigation rail): the lessons to choose from, then one lesson, a step at a time.

A step says what to do; "Show me" asks the main window to open the analysis with the columns already cast
(:attr:`show_me`), and Next is on once the step was done - by that button or by hand (app.utils.lessons.is_done).
The lesson's own project is opened by the main window too (:attr:`lesson_requested`), which then calls
:meth:`LessonsPanel.begin`.
"""
from __future__ import annotations

import html
from collections.abc import Callable
from pathlib import Path
from typing import Any

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QPalette, QShowEvent
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from app.styles.icons import colored_icon, load_icon
from app.utils import glossary, lessons
from app.utils.i18n import _
from app.utils.lessons import Lesson, Progress
from app.widgets.guided_panel import CARD_SPACING, PICTURE_SIZE, QuestionCard
from app.widgets.html_results import open_report_link
from app.widgets.nav_bar import NavPanel


class LessonsPanel(NavPanel):
    """The list of the lessons; the steps of the one that is open."""

    #: (lesson, from the start): open its project - a new one, or the one left half way.
    lesson_requested = Signal(object, bool)
    #: A step's action (app.utils.lessons) to do for the user, with the step's title.
    show_me = Signal(dict)

    def __init__(self, parent: QWidget | None = None, *, repo: Callable[[], Any],
                 project: Callable[[], Path | None], found: list[Lesson] | None = None) -> None:
        super().__init__(parent)
        self._repo = repo
        self._project = project
        self._lessons = lessons.lessons() if found is None else list(found)
        self._lesson: Lesson | None = None
        self._progress = Progress()
        #: The step shown: the one reached, or an earlier one read again.
        self._shown = 0
        #: Why the step shown cannot be done here (lessons.missing); "" when it can.
        self._missing = ""

        choose = QWidget(self)
        self._choose_layout = QVBoxLayout(choose)
        self._choose_layout.setContentsMargins(0, 0, 0, 0)
        self._choose_layout.setSpacing(CARD_SPACING)
        self._list_card = self.add_frame(_("Lessons"), choose, object_name="lessonsFrame").parentWidget()

        body = QWidget(self)
        layout = QVBoxLayout(body)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(CARD_SPACING)
        self._where = self._label(body, muted=True)
        self._title = self._label(body)
        self._text = self._label(body, links=True)
        self._do = self._label(body)
        self.show_button = QPushButton(_("Show me"), body)
        self.show_button.setToolTip(_("Open it for me, with the columns already chosen"))
        self.show_button.clicked.connect(self._on_show_me)
        self._state = self._label(body, muted=True)
        self._question = self._label(body)
        self.answer_button = QPushButton(_("Show the answer"), body)
        self.answer_button.clicked.connect(self._on_answer)
        self._answer = self._label(body, links=True)
        for widget in (self._where, self._title, self._text, self._do, self.show_button, self._state,
                       self._question, self.answer_button, self._answer):
            layout.addWidget(widget)
        row = QHBoxLayout()
        self.back_button = QPushButton(_("Back"), body)
        self.back_button.clicked.connect(lambda: self._show_step(self._shown - 1))
        self.next_button = QPushButton(_("Next"), body)
        self.next_button.setProperty("primary", True)
        self.next_button.clicked.connect(self._on_next)
        row.addWidget(self.back_button)
        row.addWidget(self.next_button)
        layout.addLayout(row)
        self._step_card: Any = self.add_frame(_("Lesson"), body, object_name="lessonStepFrame").parentWidget()

        leave = QWidget(self)
        leave_row = QHBoxLayout(leave)
        leave_row.setContentsMargins(0, 0, 0, 0)
        self.list_button = QPushButton(_("All lessons"), leave)
        self.list_button.clicked.connect(self.show_list)
        self.restart_button = QPushButton(_("Start again"), leave)
        self.restart_button.setToolTip(_("The lesson from its first step, on a new copy of its data"))
        self.restart_button.clicked.connect(self._on_restart)
        leave_row.addWidget(self.list_button)
        leave_row.addWidget(self.restart_button)
        self._leave_card = self.add_frame(_("This lesson"), leave, object_name="lessonLeaveFrame").parentWidget()
        self.show_list()

    @staticmethod
    def _label(parent: QWidget, *, muted: bool = False, links: bool = False) -> QLabel:
        label = QLabel(parent)
        label.setWordWrap(True)
        label.setTextFormat(Qt.TextFormat.RichText)
        if muted:
            label.setProperty("muted", True)
        if links:
            label.linkActivated.connect(lambda url: open_report_link(None, url))
        return label

    # ------------------------------------------------------------------
    # The list
    # ------------------------------------------------------------------

    def show_list(self) -> None:
        """The lessons, each with how far it got."""
        self._lesson = None
        while self._choose_layout.count():
            old = self._choose_layout.takeAt(0).widget()
            if old is not None:
                old.hide()
                old.deleteLater()
        icon = colored_icon(load_icon("nav_lessons"), self.palette().color(QPalette.ColorRole.Highlight),
                            PICTURE_SIZE)
        topic = ""
        for lesson in self._lessons:
            if lesson.topic != topic:
                topic = lesson.topic
                heading = self._label(self)
                heading.setText(f"<b>{html.escape(_(topic))}</b>")
                self._choose_layout.addWidget(heading)
            reached = lessons.progress(lesson)
            if reached.done:
                state = _("Finished")
            elif reached.step:
                state = _("Step {step} of {steps}").format(step=reached.step + 1, steps=len(lesson.steps))
            else:
                state = _("{minutes} minutes").format(minutes=lesson.minutes)
            hint = f"{html.escape(_(lesson.summary))}<br>{html.escape(_(lesson.level))} · {html.escape(state)}"
            card = QuestionCard(icon, html.escape(_(lesson.title)), hint, self)
            card.setAccessibleName(_(lesson.title))
            card.clicked.connect(lambda _checked=False, chosen=lesson: self._on_chosen(chosen))
            self._choose_layout.addWidget(card)
        note = self._label(self, muted=True)
        note.setText(html.escape(
            _("A lesson opens in a project of its own: yours is closed first, and not changed.") if self._lessons else
            _("There are no lessons: the pack they come in is off. Switch on Lessons, or another pack that has some, "
              "in Settings > Packages, then start ChartLibre again.")))
        self._choose_layout.addWidget(note)
        self._show_cards()

    def _show_cards(self) -> None:
        self._list_card.setVisible(self._lesson is None)
        self._step_card.setVisible(self._lesson is not None)
        self._leave_card.setVisible(self._lesson is not None)

    def _on_chosen(self, lesson: Lesson) -> None:
        reached = lessons.progress(lesson)
        self.lesson_requested.emit(lesson, reached.done or not reached.step)

    def _on_restart(self) -> None:
        if self._lesson is not None:
            self.lesson_requested.emit(self._lesson, True)

    # ------------------------------------------------------------------
    # A lesson
    # ------------------------------------------------------------------

    def begin(self, lesson: Lesson, *, restart: bool) -> None:
        """Show *lesson*, whose project is now the open one: from its first step, or from the one reached."""
        self._lesson = lesson
        # What its project holds already, a demo's analyses, is not the first step done.
        self._progress = Progress(since=lessons.last_operation(self._repo())) if restart else lessons.progress(lesson)
        lessons.set_progress(lesson, self._progress)
        self._show_cards()
        self._show_step(self._progress.step)

    def refresh(self) -> None:
        """The project changed: the step may be done now - or the lesson's project may not be the open one."""
        if self._lesson is None:
            return
        project = self._project()
        if project is None or project.stem != self._lesson.project_name:
            self.show_list()
            return
        self._show_state()

    def showEvent(self, event: QShowEvent) -> None:
        super().showEvent(event)
        self.refresh()

    def _step_done(self) -> bool:
        assert self._lesson is not None
        return self._progress.done or self._shown < self._progress.step or lessons.is_done(
            self._lesson.steps[self._shown], self._repo(), self._progress.since)

    def _show_step(self, index: int) -> None:
        lesson = self._lesson
        if lesson is None or not 0 <= index < len(lesson.steps):
            return
        self._shown = index
        step = lesson.steps[index]
        self._step_card.title_label.setText(_(lesson.title))
        self._where.setText(html.escape(_("Step {step} of {steps}").format(step=index + 1, steps=len(lesson.steps))))
        self._title.setText(f"<b>{html.escape(_(step.title))}</b>")
        seen: set[str] = set()
        self._text.setText(glossary.linked(_(step.text), seen))
        self._do.setText(f"<b>{html.escape(_('To do'))}</b><br>{html.escape(_(step.do))}" if step.do else "")
        self._question.setText(f"<b>{html.escape(_('Think about it'))}</b><br>{html.escape(_(step.question))}")
        self._answer.setText(glossary.linked(_(step.answer), seen))
        self._answer.hide()
        self._missing = lessons.missing(step)
        self.back_button.setEnabled(index > 0)
        self.next_button.setText(_("Finish") if index == len(lesson.steps) - 1 else _("Next"))
        self._show_state()

    def _show_state(self) -> None:
        assert self._lesson is not None
        step, done = self._lesson.steps[self._shown], self._step_done()
        self._do.setVisible(bool(step.do))
        self.show_button.setVisible(bool(step.do))
        self._state.setVisible(bool(step.do))
        self.show_button.setEnabled(not self._missing)
        self._state.setText("✓ " + html.escape(_("Done")) if done
                            else html.escape(self._missing or _("Next opens when this is done.")))
        self._question.setVisible(bool(step.question))
        self.answer_button.setVisible(bool(step.question) and self._answer.isHidden())
        self.next_button.setEnabled(done)

    def _on_show_me(self) -> None:
        if self._lesson is not None:
            step = self._lesson.steps[self._shown]
            self.show_me.emit({**step.action, "title": step.title})

    def _on_answer(self) -> None:
        self._answer.show()
        self.answer_button.hide()

    def _on_next(self) -> None:
        lesson = self._lesson
        if lesson is None or not self._step_done():
            return
        last = self._shown == len(lesson.steps) - 1
        if last:
            self._progress = Progress(self._shown, self._progress.since, done=True)
        elif self._shown == self._progress.step:
            self._progress = Progress(self._shown + 1, lessons.last_operation(self._repo()), self._progress.done)
        lessons.set_progress(lesson, self._progress)
        if last:
            self.show_list()
        else:
            self._show_step(self._shown + 1)
