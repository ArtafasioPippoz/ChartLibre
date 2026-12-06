"""The chart builder: a small floating window that adds an axis to the chart shown, one role at a time.

The columns are the ones selected in the Data page; a press of a role's button gives them to the role, a second
press takes them away. The chart changes at each press. Until the chosen chart type has its required roles the
axis is a *sketch* - the first chart guided_plan offers for the columns held - with the roles still missing named
under the buttons; OK waits for them. Cancel always puts the chart back as it was.

The writing is app.data.chart_draft's: one Undo snapshot per edit (LiveEdit), each change made from that state
again. Nothing here knows the main window: it is given the figure, the axis to go beside, a table profiler and the
selection, and says when the chart changed (``chart_changed``).
"""
from __future__ import annotations

from collections.abc import Callable
from typing import Any

from PySide6.QtCore import QPoint, Qt, QTimer, Signal
from PySide6.QtWidgets import (
    QComboBox,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QSizePolicy,
    QTreeWidget,
    QTreeWidgetItem,
    QWidget,
)

from app.data import chart_draft
from app.data.chart_draft import LiveEdit, SeriesDraft
from app.dialogs.two_panels_dialog_base import PanelDialog
from app.scanners.axis_renderer_scanner import renderers
from app.styles.style import load_icon, repolish_widget
from app.utils.config import get_value, set_value
from app.utils.i18n import _, tr
from app.utils.logger import applogger
from app.widgets.renderer_picker import CATEGORY_ORDER, recent_charts, remember_chart

#: How long the window waits after a change before the chart is written and drawn again.
REDRAW_DELAY_MS: int = 150
#: Where the window was last left, on the screen.
_POSITION_KEY = "chart_builder_position"
#: The window's width: small, so it hides little of the chart it edits.
WIDTH: int = 340
#: The Undo entry's label.
UNDO_LABEL: str = "Chart builder"
#: The sides offered, as read.
SIDE_LABELS: dict[str, str] = {"below": "Below", "above": "Above", "left": "Left of", "right": "Right of"}

#: A role holding columns: lit in the accent blue.
#: Drawn by the style sheet whether lit or not, so the two look alike but for the colour on every platform style.
_ROLE_STYLE = """
QPushButton#chartBuilderRole { border: 1px solid palette(mid); border-radius: 6px; padding: 4px 6px;
    background: palette(button); color: palette(button-text); }
QPushButton#chartBuilderRole:hover { border-color: #2f6fe0; }
QPushButton#chartBuilderRole[assigned="true"] { background: #2f6fe0; color: white; border-color: #2f6fe0; }
QPushButton#chartBuilderRole[required="true"] { font-weight: 600; }
"""


class ChartBuilderWindow(PanelDialog):
    """Add an axis to figure *figure_id* from role buttons; *beside_axis_id* is where it goes (None: the last)."""

    #: The figure was written again: draw it.
    chart_changed = Signal(int)

    def __init__(
        self,
        repo: Any,
        *,
        figure_id: int | None,
        beside_axis_id: int | None = None,
        table: str | None = None,
        columns: list[str] | None = None,
        profile_of: Callable[[str], Any] | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent, title=_("Chart builder"), icon=load_icon("chart_builder"), size=None)
        self.setModal(False)
        # Above the main window, as a palette: the chart and the Data page stay in sight and clickable.
        self.setWindowFlag(Qt.WindowType.Tool, True)
        self.setObjectName("chartBuilderWindow")
        self.setStyleSheet(_ROLE_STYLE)
        self.setFixedWidth(WIDTH)
        self._repo = repo
        self._figure_id = int(figure_id) if figure_id is not None else None
        self._beside_axis_id = beside_axis_id
        self._profile_of = profile_of
        self._profiles: dict[str, Any] = {}
        self._table = str(table or "")
        self._columns = [str(c) for c in columns or []]
        #: role -> the columns given to it, all of one table: ``_roles_table``.
        self._roles: dict[str, list[str]] = {}
        self._roles_table = ""
        self._role_buttons: dict[str, QPushButton] = {}
        self._live = LiveEdit(repo, UNDO_LABEL)
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self._redraw)
        self._finished = False

        self._build()
        self.set_selection(self._table, self._columns)
        self._fill_tree()
        self._rebuild_roles()
        self._sync()

    # ------------------------------------------------------------------
    # Building
    # ------------------------------------------------------------------
    def _build(self) -> None:
        card = self.add_card(_("Chart type"), "chartBuilderTypes")
        self._search = QLineEdit(card)
        self._search.setPlaceholderText(_("Search"))
        self._search.setClearButtonEnabled(True)
        self._search.textChanged.connect(self._filter_tree)
        card.layout().addWidget(self._search)
        self._tree = QTreeWidget(card)
        self._tree.setHeaderHidden(True)
        self._tree.setRootIsDecorated(True)
        self._tree.setFixedHeight(170)
        self._tree.currentItemChanged.connect(self._on_type_changed)
        card.layout().addWidget(self._tree)

        card = self.add_card(_("Roles"), "chartBuilderRoles")
        self._selection_label = QLabel(card)
        self._selection_label.setWordWrap(True)
        self._selection_label.setProperty("role", "muted")
        card.layout().addWidget(self._selection_label)
        self._roles_host = QWidget(card)
        self._roles_grid = QGridLayout(self._roles_host)
        self._roles_grid.setContentsMargins(0, 0, 0, 0)
        self._roles_grid.setSpacing(4)
        card.layout().addWidget(self._roles_host)
        self._status = QLabel(card)
        self._status.setWordWrap(True)
        self._status.setObjectName("chartBuilderStatus")
        card.layout().addWidget(self._status)

        card = self.add_card(_("Position"), "chartBuilderPosition")
        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        self._side = QComboBox(card)
        for side in chart_draft.SIDES:
            self._side.addItem(_(SIDE_LABELS[side]), side)
        self._side.currentIndexChanged.connect(lambda _index: self._schedule())
        row.addWidget(self._side)
        self._beside_label = QLabel(card)
        self._beside_label.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        row.addWidget(self._beside_label, 1)
        card.layout().addLayout(row)

        self._ok = self.add_action("apply", self._on_ok)
        self.add_action("close", self.reject)

    def _fill_tree(self) -> None:
        """The chart types by Category, in New Chart's order; the most recent chart, else Scatter Plot, chosen."""
        charts = [chart for chart in renderers if chart.get("value")]
        present = {str(chart.get("category") or "") for chart in charts}
        order = [c for c in CATEGORY_ORDER if c in present] + sorted(present - set(CATEGORY_ORDER))
        names = [str(chart["value"]) for chart in charts]
        wanted = (recent_charts(names) or ["Scatter Plot"])[0]
        chosen: QTreeWidgetItem | None = None
        self._tree.blockSignals(True)
        for category in order:
            parent = QTreeWidgetItem(self._tree, [tr(category)])
            parent.setFlags(parent.flags() & ~Qt.ItemFlag.ItemIsSelectable)
            parent.setData(0, Qt.ItemDataRole.UserRole + 1, category)
            for chart in sorted((c for c in charts if str(c.get("category") or "") == category),
                                key=lambda c: tr(str(c["value"])).lower()):
                name = str(chart["value"])
                item = QTreeWidgetItem(parent, [tr(name)])
                item.setData(0, Qt.ItemDataRole.UserRole, name)
                description = str(chart.get("description") or "")
                if description:
                    item.setToolTip(0, tr(description))
                if name == wanted or chosen is None and name == "Scatter Plot":
                    chosen = item
        self._tree.blockSignals(False)
        if chosen is not None:
            chosen.parent().setExpanded(True)
            self._tree.setCurrentItem(chosen)

    # ------------------------------------------------------------------
    # The chart type
    # ------------------------------------------------------------------
    @property
    def chart_type(self) -> str:
        item = self._tree.currentItem()
        value = item.data(0, Qt.ItemDataRole.UserRole) if item is not None else None
        return str(value) if value else ""

    def select_chart_type(self, name: str) -> bool:
        """Choose the chart type *name*; whether there is one."""
        for index in range(self._tree.topLevelItemCount()):
            parent = self._tree.topLevelItem(index)
            for child in range(parent.childCount()):
                item = parent.child(child)
                if item.data(0, Qt.ItemDataRole.UserRole) == name:
                    parent.setExpanded(True)
                    self._tree.setCurrentItem(item)
                    return True
        return False

    def _filter_tree(self, text: str) -> None:
        """Only the charts whose name or category holds *text*; their categories opened while searching."""
        needle = text.strip().lower()
        for index in range(self._tree.topLevelItemCount()):
            parent = self._tree.topLevelItem(index)
            category_hit = needle in parent.text(0).lower()
            shown = 0
            for child in range(parent.childCount()):
                item = parent.child(child)
                hit = not needle or category_hit or needle in item.text(0).lower() \
                    or needle in str(item.data(0, Qt.ItemDataRole.UserRole)).lower()
                item.setHidden(not hit)
                shown += hit
            parent.setHidden(shown == 0)
            if needle:
                parent.setExpanded(shown > 0)

    def _on_type_changed(self, current: QTreeWidgetItem | None, _previous: object = None) -> None:
        if current is None or not current.data(0, Qt.ItemDataRole.UserRole):
            return
        self._rebuild_roles()
        self._sync()
        self._schedule()

    def _renderer(self):
        return chart_draft.renderer_class(self.chart_type)

    # ------------------------------------------------------------------
    # The roles
    # ------------------------------------------------------------------
    def _rebuild_roles(self) -> None:
        """One button per role of the chart type, required first; the roles held kept where the type has them."""
        renderer = self._renderer()
        names = chart_draft.role_names(renderer, "all")
        required = {name.lower() for name in chart_draft.role_names(renderer, "required")}
        held = {role.lower(): columns for role, columns in self._roles.items()}
        self._roles = {name: held[name.lower()] for name in names if name.lower() in held}
        while self._roles_grid.count():
            widget = self._roles_grid.takeAt(0).widget()
            if widget is not None:
                widget.deleteLater()
        self._role_buttons = {}
        for index, name in enumerate(names):
            button = QPushButton(self._roles_host)
            button.setObjectName("chartBuilderRole")
            button.setProperty("role_name", name)
            button.setProperty("required", name.lower() in required)
            button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            button.setToolTip(chart_draft.role_tooltip(renderer, name))
            button.clicked.connect(lambda _checked=False, role=name: self.press_role(role))
            self._roles_grid.addWidget(button, index // 3, index % 3)
            self._role_buttons[name] = button
        self._paint_roles()

    def _paint_roles(self) -> None:
        for name, button in self._role_buttons.items():
            columns = self._roles.get(name, [])
            button.setText(f"{name} ({len(columns)})" if len(columns) > 1 else name)
            if button.property("assigned") != bool(columns):
                button.setProperty("assigned", bool(columns))
                repolish_widget(button)

    def press_role(self, role: str) -> None:
        """A role without columns takes the selected ones; one with columns gives them back."""
        if self._roles.get(role):
            del self._roles[role]
        elif not self._columns or not self._table:
            self._status.setText(_("Select the columns in the Data page first, then press a role."))
            return
        else:
            if self._roles_table and self._roles_table != self._table:
                self._roles.clear()  # the roles read one table: another one's columns start again
            self._roles_table = self._table
            self._roles[role] = list(self._columns)
        if not self._roles:
            self._roles_table = ""
        self._paint_roles()
        self._sync()
        self._schedule()

    def roles(self) -> dict[str, list[str]]:
        """Each role held and its columns."""
        return {role: list(columns) for role, columns in self._roles.items()}

    def set_selection(self, table: str, columns: list[str]) -> None:
        """The Data page's table and selected columns: what the next press of a role takes."""
        self._table = str(table or "")
        self._columns = [str(column) for column in columns or []]
        if not self._table:
            text = _("No table selected.")
        elif not self._columns:
            text = _("{table}: select columns in the Data page.").format(table=self._table)
        else:
            text = _("{table}: {columns}").format(table=self._table, columns=", ".join(self._columns))
        self._selection_label.setText(text)

    # ------------------------------------------------------------------
    # What is drawn
    # ------------------------------------------------------------------
    def drafts(self) -> list[SeriesDraft]:
        """The series the roles make: one per column of the role holding most, the other roles shared."""
        if not self._roles:
            return []
        source = self._repo.get_data_source(self._roles_table) if self._roles_table else None
        count = max(len(columns) for columns in self._roles.values())
        many = next((role for role, columns in self._roles.items() if len(columns) == count), "")
        drafts = []
        for index in range(count):
            roles = {role: columns[min(index, len(columns) - 1)] for role, columns in self._roles.items()}
            name = roles[many] if count > 1 else " / ".join(dict.fromkeys(roles.values()))
            drafts.append(SeriesDraft(name=name, sql=chart_draft.series_sql(source, roles), roles=dict(roles)))
        return drafts

    def problems(self) -> list[str]:
        """What keeps OK off: the chosen chart type's missing roles, or no figure to add to."""
        if self._figure_id is None:
            return [_("Open a chart first: the builder adds an axis to the chart shown.")]
        return chart_draft.problems(chart_draft.ChartDraft(self.chart_type, self._roles_table, self.drafts()))

    def _missing(self) -> list[str]:
        renderer = self._renderer()
        drafts = self.drafts()
        return chart_draft.missing_roles(renderer, drafts[0] if drafts else SeriesDraft("", "", {}))

    def _sketch(self) -> tuple[str, list[SeriesDraft], str] | None:
        """(chart type, its series, its title) of the first chart guided_plan offers for the columns held."""
        if self._profile_of is None or not self._roles_table:
            return None
        from app.plugin_api.data_operations import guided_plan

        if self._roles_table not in self._profiles:
            try:
                self._profiles[self._roles_table] = self._profile_of(self._roles_table)
            except Exception as exc:  # a table that cannot be read draws no sketch, and says so in the log
                applogger.warning("Chart builder: no profile of %s: %s", self._roles_table, exc)
                self._profiles[self._roles_table] = None
        profile = self._profiles[self._roles_table]
        if profile is None:
            return None
        columns = list(dict.fromkeys(column for columns in self._roles.values() for column in columns))
        ideas = guided_plan.plan(profile, columns).charts
        if not ideas:
            return None
        idea = ideas[0]
        sql, roles = guided_plan.chart_sql(self._roles_table, idea)
        title = _(idea.title).format(**idea.values)
        return idea.chart_type, [SeriesDraft(name=", ".join(idea.values.values()), sql=sql, roles=roles)], title

    def _sync(self) -> None:
        """The status line, the place's label and OK, from the roles held."""
        problems = self.problems()
        self._ok.setEnabled(not problems)
        if self._figure_id is None:
            self._status.setText(problems[0])
        elif not self._roles:
            self._status.setText(_("Select columns in the Data page, then press a role."))
        else:
            missing = self._missing()
            if missing:
                sketch = self._sketch()
                needs = _("{chart} needs {roles}").format(chart=tr(self.chart_type), roles=", ".join(missing))
                self._status.setText(_("Sketch: {sketch}. {needs}.").format(sketch=tr(sketch[0]), needs=needs)
                                     if sketch else needs + ".")
            else:
                self._status.setText(problems[0] if problems else "")
        self._beside_label.setText(self._beside_text())

    def _beside_text(self) -> str:
        if self._figure_id is None:
            return ""
        axes = self._repo.list_axes_for_figure(self._figure_id) if self._repo is not None else []
        if not axes:
            return _("the first cell")
        by_id = {int(axis_id): (index, title) for axis_id, index, title in axes}
        axis_id = self._beside_axis_id if self._beside_axis_id in by_id else max(by_id, key=lambda a: by_id[a][0])
        title = by_id[axis_id][1] or _("axis {number}").format(number=by_id[axis_id][0] + 1)
        return _("the axis “{title}”").format(title=title)

    def _schedule(self) -> None:
        if not self._finished:
            self._timer.start(REDRAW_DELAY_MS)

    def _redraw(self) -> None:
        """The chart as the roles make it: the window's earlier axes taken back, the new ones written."""
        if self._figure_id is None or self._finished:
            return
        reverted = self._live.revert()
        written = False
        if self._roles:
            chosen = self.chart_type
            if not self._missing():
                drafts = self.drafts()
                groups = chart_draft.axis_groups(self._renderer(), drafts)
                plan = (chosen, groups, None)
            else:
                sketch = self._sketch()
                plan = (sketch[0], [sketch[1]], [sketch[2]]) if sketch else None
            if plan is not None:
                chart_type, groups, titles = plan
                try:
                    self._live.begin()
                    axis_ids = chart_draft.write_axes(self._repo, self._figure_id, chart_type, groups,
                                                      titles=titles, grow=False)
                    beside = self._beside_axis_id
                    for axis_id in axis_ids:
                        chart_draft.place_new_axis(self._repo, self._figure_id, axis_id, beside,
                                                   str(self._side.currentData()))
                        beside = axis_id
                    chart_draft.write_series(self._repo, axis_ids, groups)
                    written = True
                except Exception as exc:  # the database refused: said in the window, the edit taken back
                    applogger.warning("Chart builder could not write the axis: %s", exc)
                    self._live.revert()
                    self._status.setText(_("Could not draw it: {reason}").format(reason=str(exc)))
        if reverted or written:
            self.chart_changed.emit(self._figure_id)

    # ------------------------------------------------------------------
    # OK, Cancel
    # ------------------------------------------------------------------
    def _on_ok(self) -> None:
        if self.problems():
            return
        if self._timer.isActive():
            self._timer.stop()
            self._redraw()
        self._finished = True
        self._live.keep()
        remember_chart(self.chart_type)
        self.accept()

    def done(self, result: int) -> None:  # noqa: D401 - Qt override: every way out (OK, Cancel, Esc, close)
        self._timer.stop()
        if not self._finished:
            self._finished = True
            if self._live.revert() and self._figure_id is not None:
                self.chart_changed.emit(self._figure_id)
        try:
            set_value(_POSITION_KEY, [int(self.x()), int(self.y())])
        except Exception as exc:  # a settings file that cannot be written does not keep the window open
            applogger.warning("Chart builder: the window's place was not kept: %s", exc)
        super().done(result)

    def showEvent(self, event) -> None:  # noqa: N802 - Qt override
        super().showEvent(event)
        if getattr(self, "_placed", False):
            return
        self._placed = True
        stored = get_value(_POSITION_KEY, None)
        screen = self.screen()
        if isinstance(stored, list) and len(stored) == 2 and screen is not None:
            point = QPoint(int(stored[0]), int(stored[1]))
            if screen.availableGeometry().contains(point):
                self.move(point)
                return
        parent = self.parentWidget()
        if parent is not None:
            # At the right of the main window, where the chart's own panels are not.
            frame = parent.frameGeometry()
            self.move(frame.right() - self.width() - 24, frame.top() + 80)
