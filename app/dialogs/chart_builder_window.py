"""The chart builder: a small floating window that makes a new chart, one role at a time.

On opening it makes a new figure, which the main window shows in a chart tab of its own; the axes are drawn
there. The columns are the ones selected in the Data page; a press of a role's button gives them to the role, a
second press takes them away. The chart changes at each press. Until the chosen chart type has its required roles
the axis is a *sketch* - the first chart guided_plan offers for the columns held - with the roles still missing
named under the buttons; OK waits for them. *Add axis* keeps the axis and starts the next one in the same figure,
above, below, left or right of the figure's selected axis. Cancel always takes the whole figure away.

The writing is app.data.chart_draft's: one Undo snapshot taken before the figure is made (LiveEdit), so OK leaves
one Undo step and Cancel reverts to it. Between changes only the axis being drafted is taken back - deleted, the
figure's grid put back as it was - so nothing else is touched while the window is open. Nothing here knows the
main window: it is given a table profiler, the selection and how to read the figure's selected axis, and says
when the chart changed (``chart_changed``).
"""
from __future__ import annotations

from collections.abc import Callable, Sequence
from typing import Any

from PySide6.QtCore import QPoint, QSize, Qt, QTimer, Signal
from PySide6.QtWidgets import (
    QComboBox,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QTreeWidget,
    QTreeWidgetItem,
    QWidget,
)

from app.data import chart_draft
from app.data.chart_draft import LiveEdit, SeriesDraft
from app.dialogs.two_panels_dialog_base import PanelDialog
from app.scanners.axis_renderer_scanner import renderers
from app.styles.style import create_action_button, dress_search_field, load_icon, repolish_widget, stdSizeAndlayout
from app.utils.config import get_value, set_value
from app.utils.i18n import _, tr
from app.utils.logger import applogger
from app.widgets.renderer_picker import CATEGORY_ORDER, remember_chart

#: How long the window waits after a change before the chart is written and drawn again.
REDRAW_DELAY_MS: int = 150
#: Where the window was last left, on the screen.
_POSITION_KEY = "chart_builder_position"
#: The window's width: small, so it hides little of the chart it edits.
WIDTH: int = 340
#: The chart type chosen on opening, always: the one almost every new chart turns out to be.
DEFAULT_CHART: str = "Scatter Plot"
#: The tallest the window opens: with a title bar and a task bar or menu bar, it fits a 720-pixel screen.
MAX_HEIGHT: int = 600
#: A role button's height, and the gap between two: the same on every platform style.
ROLE_HEIGHT: int = 26
ROLE_SPACING: int = 8
#: The rows of roles in sight at least: a chart with more scrolls them when the window has no room for all.
ROLE_ROWS_IN_SIGHT: int = 3
#: The series list's height: two rows and a half, a third one there to scroll to.
SERIES_LIST_HEIGHT: int = 52
#: The Undo entry's label.
UNDO_LABEL: str = "Chart builder"
#: The sides offered, as read.
SIDE_LABELS: dict[str, str] = {"below": "Below", "above": "Above", "left": "Left of", "right": "Right of"}

#: A role holding columns: lit in the accent blue.
#: Drawn by the style sheet whether lit or not, so the two look alike but for the colour on every platform style.
_ROLE_STYLE = """
QPushButton#chartBuilderRole { border: 1px solid palette(mid); border-radius: 6px; padding: 0 6px; margin: 0;
    background: palette(button); color: palette(button-text); }
QPushButton#chartBuilderRole:hover { border-color: #2f6fe0; }
QPushButton#chartBuilderRole[assigned="true"] { background: #2f6fe0; color: white; border-color: #2f6fe0; }
QPushButton#chartBuilderRole[required="true"] { font-weight: 600; }
"""


#: The roles that hold what a chart measures, first found first; and those it is drawn against.
MEASURED_ROLES = ("y", "value", "z", "size", "x")
BY_ROLES = ("x", "group", "category", "color")
#: The key of the Group by button among the roles held: no role, a column the series is split by.
GROUP_BY: str = "group by"


def _measured(roles: dict[str, str]) -> str:
    """A series' name: the column it measures (y, a violin's value...), the first role's when none of those."""
    return next((roles[role] for role in MEASURED_ROLES if roles.get(role)), next(iter(roles.values()), ""))


def _axis_title(group: Sequence[SeriesDraft]) -> str:
    """"body_mass_g by species": what the axis' series measure, and what they are drawn against."""
    # A series split by Group by is named after a value: the title says what it measures, and the value only when
    # the axis holds that one series (a chart of one series per axis: each axis is a value).
    if len(group) == 1 and group[0].group_by:
        return f"{_axis_title([SeriesDraft(_measured(group[0].roles), '', group[0].roles)])} ({group[0].name})"
    measured = list(dict.fromkeys(_measured(draft.roles) if draft.group_by else draft.name
                                  for draft in group if draft.name))
    by = next((draft.roles[role] for draft in group for role in BY_ROLES
               if draft.roles.get(role) and draft.roles[role] not in measured), "")
    what = ", ".join(measured[:3]) + ("..." if len(measured) > 3 else "")
    return _("{measured} by {by}").format(measured=what, by=by) if what and by else what


def _rows_height(rows: int) -> int:
    return rows * ROLE_HEIGHT + max(0, rows - 1) * ROLE_SPACING


class _RolesView(QScrollArea):
    """The role buttons, all in sight where there is room, else scrolled."""

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self.setObjectName("chartBuilderRolesView")
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setWidgetResizable(True)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        self.setStyleSheet("QScrollArea#chartBuilderRolesView, QWidget#chartBuilderRolesHost { background: transparent; }")

    def sizeHint(self) -> QSize:  # noqa: N802 - Qt override
        return QSize(super().sizeHint().width(), self.maximumHeight())


class ChartBuilderWindow(PanelDialog):
    """A new figure made from role buttons; *selected_axis(figure_id)* is the axis the next one goes beside."""

    #: The figure was written again: draw it.
    chart_changed = Signal(int)

    def __init__(
        self,
        repo: Any,
        *,
        table: str | None = None,
        selected_axis: Callable[[int], int | None] | None = None,
        columns: list[str] | None = None,
        profile_of: Callable[[str], Any] | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent, title=_("Chart builder"), icon=load_icon("chart_builder"), size=None)
        self.setModal(False)
        # A toolbox above the main window, as a palette: the chart and the Data page stay in sight and clickable.
        # Only a title to drag it by - no close, minimise or zoom buttons: OK and Cancel are how it ends.
        self.setWindowFlags(Qt.WindowType.Tool | Qt.WindowType.CustomizeWindowHint | Qt.WindowType.WindowTitleHint)
        self.setObjectName("chartBuilderWindow")
        self.setStyleSheet(_ROLE_STYLE)
        self.setFixedWidth(WIDTH)
        self._repo = repo
        self._selected_axis = selected_axis
        #: The axes kept by Add axis, and the ones being drafted, which the next change takes back.
        self._kept_axes: list[int] = []
        self._current_axes: list[int] = []
        self._layout_before: Any = None
        self._profile_of = profile_of
        self._profiles: dict[str, Any] = {}
        self._table = str(table or "")
        self._columns = [str(c) for c in columns or []]
        #: Each series' roles: role -> the columns given to it, all of one table, ``_roles_table``. The role
        #: buttons show and change the current one.
        self._series: list[dict[str, list[str]]] = [{}]
        self._current = 0
        self._roles_table = ""
        self._role_buttons: dict[str, QPushButton] = {}
        self._live = LiveEdit(repo, UNDO_LABEL)
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self._redraw)
        self._finished = False
        self._figure_id = self._make_figure(table)

        self._build()
        self.set_selection(self._table, self._columns)
        self._fill_tree()
        self._rebuild_roles()
        self._fill_series_list()
        self._sync()

    # ------------------------------------------------------------------
    # Building
    # ------------------------------------------------------------------
    def _build(self) -> None:
        # The tree takes the height the window has to spare; the other frames are as tall as what they show.
        card = self.add_card(_("Chart type"), "chartBuilderTypes", stretch=1)
        self._search = QLineEdit(card)
        dress_search_field(self._search, _("Search chart types..."))
        self._search.setToolTip(_("Filter by name or category."))
        self._search.textChanged.connect(self._filter_tree)
        card.layout().addWidget(self._search)
        self._tree = QTreeWidget(card)
        self._tree.setHeaderHidden(True)
        self._tree.setRootIsDecorated(True)
        self._tree.setMinimumHeight(96)
        self._tree.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self._tree.currentItemChanged.connect(self._on_type_changed)
        card.layout().addWidget(self._tree, 1)

        card = self.add_card(_("Roles"), "chartBuilderRoles")
        self._selection_label = QLabel(card)
        self._selection_label.setWordWrap(True)
        self._selection_label.setProperty("role", "muted")
        # The series, as New Chart lists them: its Add series and Delete buttons over the list, the line
        # saying what the next press takes beside them; the role buttons below show the series selected.
        series_header = QHBoxLayout()
        stdSizeAndlayout(series_header)
        series_header.addWidget(self._selection_label, 1)
        self._add_series = create_action_button(card, "add_series", lambda _checked=False: self.add_series(),
                                                series_header)
        self._add_series.setToolTip(_("Add series: another series on this axis, its x kept; press its other roles"))
        self._remove_series = create_action_button(card, "delete", lambda _checked=False: self.remove_series(),
                                                   series_header)
        self._remove_series.setToolTip(_("Remove the selected series"))
        card.layout().addLayout(series_header)
        self._series_list = QListWidget(card)
        self._series_list.setObjectName("chartBuilderSeries")
        self._series_list.setFixedHeight(SERIES_LIST_HEIGHT)
        self._series_list.currentRowChanged.connect(self._on_series_chosen)
        card.layout().addWidget(self._series_list)
        self._roles_host = QWidget(card)
        self._roles_host.setObjectName("chartBuilderRolesHost")
        self._roles_grid = QGridLayout(self._roles_host)
        self._roles_grid.setContentsMargins(0, 0, 0, 0)
        self._roles_grid.setHorizontalSpacing(ROLE_SPACING)
        self._roles_grid.setVerticalSpacing(ROLE_SPACING)
        self._roles_view = _RolesView(card)
        self._roles_view.setWidget(self._roles_host)
        card.layout().addWidget(self._roles_view)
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
        # Where the next axis goes only means something once there is an axis kept to put it beside.
        self._position = card.parentWidget()
        self._position.setVisible(False)

        self._add_axis = self.add_action("chart_builder_add_axis", self.add_axis, left=True)
        self._ok = self.add_action("apply", self._on_ok)
        self.add_action("close", self.reject)

    def _make_figure(self, table: str | None) -> int | None:
        """The new figure the chart is drawn in, after the snapshot that Cancel goes back to; None if refused."""
        try:
            self._live.begin()
            return int(self._repo.create_figure_descriptor(name=str(table or "") or _("Chart"), nrows=1, ncols=1))
        except Exception as exc:  # the database refused: the window says it has nowhere to draw
            applogger.warning("Chart builder could not make its figure: %s", exc)
            self._live.revert()
            return None

    @property
    def figure_id(self) -> int | None:
        """The figure the window draws in."""
        return self._figure_id

    def _fill_tree(self) -> None:
        """The chart types by Category, in New Chart's order; the most recent chart, else Scatter Plot, chosen."""
        charts = [chart for chart in renderers if chart.get("value")]
        present = {str(chart.get("category") or "") for chart in charts}
        order = [c for c in CATEGORY_ORDER if c in present] + sorted(present - set(CATEGORY_ORDER))
        names = [str(chart["value"]) for chart in charts]
        wanted = DEFAULT_CHART if DEFAULT_CHART in names else (names[0] if names else "")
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
                if name == wanted:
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
    # The series
    # ------------------------------------------------------------------
    @property
    def _roles(self) -> dict[str, list[str]]:
        """The current series' roles."""
        return self._series[self._current]

    def _held(self) -> bool:
        """Whether any series holds a role."""
        return any(self._series)

    def series(self) -> list[dict[str, list[str]]]:
        """Each series' roles and their columns."""
        return [{role: list(columns) for role, columns in roles.items()} for roles in self._series]

    def _series_label(self, index: int) -> str:
        roles = self._series[index]
        columns = list(dict.fromkeys(column for held in roles.values() for column in held))
        text = " / ".join(columns) if columns else _("no roles yet")
        return _("Series {number}: {columns}").format(number=index + 1, columns=text)

    def _fill_series_list(self) -> None:
        self._series_list.blockSignals(True)
        self._series_list.clear()
        for index in range(len(self._series)):
            self._series_list.addItem(self._series_label(index))
        self._series_list.setCurrentRow(self._current)
        self._series_list.blockSignals(False)

    def _on_series_chosen(self, row: int) -> None:
        if 0 <= row < len(self._series) and row != self._current:
            self._current = row
            self._paint_roles()
            self._sync()

    def _can_add_series(self) -> bool:
        """The current series has its roles, and the chart type draws more than one series on an axis."""
        if not self._roles or chart_draft.missing_roles(self._renderer(), self._series_drafts(self._roles)[0]):
            return False
        return chart_draft.max_series(self._renderer()) != 1

    def add_series(self) -> None:
        """A new series after the others, the current one's x kept (most charts share it); its roles then pressed."""
        if not self._can_add_series():
            return
        shared = {role: list(columns) for role, columns in self._roles.items() if role.lower() == "x"}
        self._series.append(shared)
        self._current = len(self._series) - 1
        self._after_series_change()

    def remove_series(self) -> None:
        """The current series gone; the last one left is only emptied."""
        if len(self._series) > 1:
            del self._series[self._current]
            self._current = min(self._current, len(self._series) - 1)
        else:
            self._series[0].clear()
        if not self._held():
            self._roles_table = ""
        self._after_series_change()
        self._schedule()

    def _after_series_change(self) -> None:
        self._fill_series_list()
        self._paint_roles()
        self._sync()

    # ------------------------------------------------------------------
    # The roles
    # ------------------------------------------------------------------
    def _rebuild_roles(self) -> None:
        """One button per role of the chart type, required first; the roles held kept where the type has them."""
        renderer = self._renderer()
        names = chart_draft.role_names(renderer, "all")
        required = {name.lower() for name in chart_draft.role_names(renderer, "required")}
        # Group by only for a chart without a group role of its own: one way to ask for groups, as New Chart.
        if names and "group" not in {name.lower() for name in names}:
            names = [*names, GROUP_BY]
        for index, roles in enumerate(self._series):
            held = {role.lower(): columns for role, columns in roles.items()}
            self._series[index] = {name: held[name.lower()] for name in names if name.lower() in held}
        while self._roles_grid.count():
            widget = self._roles_grid.takeAt(0).widget()
            if widget is not None:
                widget.hide()  # gone at once: deleteLater waits for the event loop, and it showed under the new ones
                widget.deleteLater()
        self._role_buttons = {}
        for index, name in enumerate(names):
            button = QPushButton(self._roles_host)
            button.setObjectName("chartBuilderRole")
            button.setProperty("role_name", name)
            button.setProperty("required", name.lower() in required)
            button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            button.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
            button.setFixedHeight(ROLE_HEIGHT)
            button.setToolTip(_("Split the series into one per value of this column, each with its own colour and "
                                "legend entry.") if name == GROUP_BY else chart_draft.role_tooltip(renderer, name))
            button.clicked.connect(lambda _checked=False, role=name: self.press_role(role))
            self._roles_grid.addWidget(button, index // 3, index % 3)
            self._role_buttons[name] = button
        # The rows' height held whatever the window is given: squeezed, a native style drew them over each other.
        rows = (len(names) + 2) // 3
        self._roles_host.setFixedHeight(_rows_height(rows))
        self._roles_view.setMaximumHeight(_rows_height(rows))
        self._roles_view.setMinimumHeight(_rows_height(min(rows, ROLE_ROWS_IN_SIGHT)))
        self._roles_view.updateGeometry()
        self._paint_roles()

    def _paint_roles(self) -> None:
        for name, button in self._role_buttons.items():
            columns = self._roles.get(name, [])
            text = _("Group by") if name == GROUP_BY else name
            button.setText(f"{text} ({len(columns)})" if len(columns) > 1 else text)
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
        elif role == GROUP_BY and len(self._columns) > 1:
            self._status.setText(_("Group by takes one column: select only one."))
            return
        else:
            if self._roles_table and self._roles_table != self._table:
                # The series read one table: another one's columns start them all again.
                self._series, self._current = [{}], 0
            self._roles_table = self._table
            self._roles[role] = list(self._columns)
        if not self._held():
            self._roles_table = ""
        self._after_series_change()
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
        """The series the roles make, in the list's order; those of a series with no role yet left out."""
        return [draft for roles in self._series if roles for draft in self._series_drafts(roles)]

    def _series_drafts(self, held: dict[str, list[str]]) -> list[SeriesDraft]:
        """One series' drafts: one per column of the role holding most, the other roles shared."""
        held = dict(held)
        group_by = next(iter(held.pop(GROUP_BY, [])), None)
        if not held:
            return [SeriesDraft("", "", {}, group_by=group_by)]
        source = self._repo.get_data_source(self._roles_table) if self._roles_table else None
        count = max(len(columns) for columns in held.values())
        many = next((role for role, columns in held.items() if len(columns) == count), "")
        drafts = []
        for index in range(count):
            roles = {role: columns[min(index, len(columns) - 1)] for role, columns in held.items()}
            name = roles[many] if count > 1 else _measured(roles)
            drafts.append(SeriesDraft(name=name, sql=chart_draft.series_sql(source, roles), roles=dict(roles),
                                      group_by=group_by))
        return drafts

    def problems(self) -> list[str]:
        """What keeps OK off: the chosen chart type's missing roles, or no figure to add to."""
        if self._figure_id is None:
            return [_("The new chart could not be made.")]
        if not self._held() and self._kept_axes:
            return []  # the axes kept are the chart; nothing drafted after them
        empty = [_("Series {number}: no roles yet").format(number=n + 1)
                 for n, roles in enumerate(self._series) if not roles and self._held()]
        found = empty + chart_draft.problems(
            chart_draft.ChartDraft(self.chart_type, self._roles_table, self.drafts()))
        if not found:
            try:
                self._split(self.drafts())
            except chart_draft.GroupError as exc:
                found = [self._group_problem(exc)]
        return found

    def _split(self, drafts: list[SeriesDraft]) -> list[SeriesDraft]:
        """*drafts* as they are written: those with a Group by column, one per value of it."""
        return chart_draft.split_by_group(self._repo, self._roles_table, drafts, limit=chart_draft.MAX_GROUPS)

    def _group_problem(self, error: chart_draft.GroupError) -> str:
        if error.reason:
            return _("Could not group by {column}: {reason}").format(column=error.column, reason=error.reason)
        return _("{column} has more than {limit} values: too many to group by.").format(
            column=error.column, limit=chart_draft.MAX_GROUPS)

    def _complete_drafts(self) -> list[SeriesDraft]:
        """The drafts of the series that have all their required roles."""
        renderer = self._renderer()
        return [draft for roles in self._series
                if roles and not chart_draft.missing_roles(renderer, self._series_drafts(roles)[0])
                for draft in self._series_drafts(roles)]

    def _missing(self) -> tuple[int, list[str]]:
        """The first series held that lacks a required role, and those roles; (-1, []) when none does."""
        renderer = self._renderer()
        for index, roles in enumerate(self._series):
            if roles:
                missing = chart_draft.missing_roles(renderer, self._series_drafts(roles)[0])
                if missing:
                    return index, missing
        return -1, []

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
        columns = list(dict.fromkeys(column for roles in self._series for held in roles.values() for column in held))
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
        self._add_axis.setEnabled(self._held() and not problems)
        self._add_series.setEnabled(self._can_add_series())
        self._remove_series.setEnabled(len(self._series) > 1 or bool(self._roles))
        for index in range(min(self._series_list.count(), len(self._series))):
            self._series_list.item(index).setText(self._series_label(index))
        if self._figure_id is None:
            self._status.setText(problems[0])
        elif not self._held():
            self._status.setText(_("Select columns in the Data page, then press a role.") if not self._kept_axes
                                 else _("Press roles for the next axis, or OK."))
        else:
            where, missing = self._missing()
            if missing:
                sketch = None if self._complete_drafts() else self._sketch()
                needs = _("{chart} needs {roles}").format(chart=tr(self.chart_type), roles=", ".join(missing))
                if len(self._series) > 1:
                    needs = _("Series {number}: {needs}").format(number=where + 1, needs=needs)
                self._status.setText(_("Sketch: {sketch}. {needs}.").format(sketch=tr(sketch[0]), needs=needs)
                                     if sketch else needs + ".")
            else:
                self._status.setText(problems[0] if problems else "")
        self._beside_label.setText(self._beside_text())
        self._position.setVisible(bool(self._kept_axes))
        self._fit_height()

    def _fit_height(self) -> None:
        """Room for the lines of text as they wrap now, and the window grown to it, up to MAX_HEIGHT.

        A layout's minimum counts a wrapped label as if it were on fewer lines: a longer one was drawn over the
        role buttons above it.
        """
        for label in (self._selection_label, self._status):
            if label.width() > 0 and label.isVisible():
                label.setMinimumHeight(max(label.heightForWidth(label.width()), 0))
        if getattr(self, "_placed", False):
            self.layout().activate()
            wanted = max(self.minimumSizeHint().height(), min(self.sizeHint().height(), MAX_HEIGHT))
            if wanted > self.height():
                self.resize(self.width(), wanted)

    def _beside_text(self) -> str:
        if self._figure_id is None:
            return ""
        axes = [axis for axis in self._repo.list_axes_for_figure(self._figure_id)
                if int(axis[0]) not in self._current_axes]
        if not axes:
            return _("the first cell")
        by_id = {int(axis_id): (index, title) for axis_id, index, title in axes}
        axis_id = self._beside()
        axis_id = axis_id if axis_id in by_id else max(by_id, key=lambda a: by_id[a][0])
        title = by_id[axis_id][1] or _("axis {number}").format(number=by_id[axis_id][0] + 1)
        return _("the axis “{title}”").format(title=title)

    def _beside(self) -> int | None:
        """The axis the drafted one goes beside: the figure's selected axis, when one of those kept."""
        selected = self._selected_axis(self._figure_id) if self._selected_axis and self._figure_id else None
        return selected if selected in self._kept_axes else None

    def _take_back_current(self) -> bool:
        """Delete the axes being drafted and put the figure's grid back as it was before them."""
        if not self._current_axes:
            return False
        from app.plugin_api.charts import layout_edit

        for axis_id in self._current_axes:
            self._repo.delete_axis(axis_id)
        self._current_axes = []
        before: layout_edit.FigureLayout = self._layout_before
        now = {axis_id: options for axis_id, _index, options in
               layout_edit.FigureLayout.of(self._repo.load_figure_descriptor(self._figure_id)).axes}
        placements = [(axis_id, index, {**options, **{key: None for key in now.get(axis_id, {}) if key not in options}})
                      for axis_id, index, options in before.axes if axis_id in now]
        if placements:
            self._repo.apply_axis_layout(figure_id=self._figure_id, nrows=before.nrows, ncols=before.ncols,
                                         placements=placements)
        else:
            self._repo.set_figure_grid(self._figure_id, nrows=before.nrows, ncols=before.ncols)
        return True

    def add_axis(self) -> None:
        """Keep the axis drafted and start the next one in the same figure: the roles empty again."""
        if not self._held() or self.problems():
            return
        if self._timer.isActive():
            self._timer.stop()
            self._redraw()
        self._kept_axes += self._current_axes
        self._current_axes = []
        self._series, self._current = [{}], 0
        self._roles_table = ""
        self._after_series_change()

    def _schedule(self) -> None:
        if not self._finished:
            self._timer.start(REDRAW_DELAY_MS)

    def _redraw(self) -> None:
        """The chart as the roles make it: the window's earlier axes taken back, the new ones written."""
        if self._figure_id is None or self._finished:
            return
        from app.plugin_api.charts import layout_edit

        reverted = self._take_back_current()
        written = False
        if self._held():
            chosen = self.chart_type
            # The series that have their roles are the chart; one still being pressed joins it when it has them.
            # Only with none complete is a sketch drawn instead.
            drafts = self._complete_drafts()
            complete = bool(drafts)
            try:
                drafts = self._split(drafts)
            except chart_draft.GroupError as exc:
                self._status.setText(self._group_problem(exc))
                drafts = []
            if drafts:
                groups = chart_draft.axis_groups(self._renderer(), drafts)
                plan = (chosen, groups, None)
            else:
                sketch = None if complete else self._sketch()
                plan = (sketch[0], [sketch[1]], [sketch[2]]) if sketch else None
            if plan is not None:
                chart_type, groups, titles = plan
                try:
                    self._layout_before = layout_edit.FigureLayout.of(
                        self._repo.load_figure_descriptor(self._figure_id))
                    axis_ids = chart_draft.write_axes(self._repo, self._figure_id, chart_type, groups,
                                                      titles=titles or [_axis_title(group) for group in groups],
                                                      grow=False, grid=True)
                    self._current_axes = list(axis_ids)
                    beside = self._beside()
                    for axis_id in axis_ids:
                        chart_draft.place_new_axis(self._repo, self._figure_id, axis_id, beside,
                                                   str(self._side.currentData()))
                        beside = axis_id
                    chart_draft.write_series(self._repo, axis_ids, groups, chart_type)
                    written = True
                except Exception as exc:  # the database refused: said in the window, the edit taken back
                    applogger.warning("Chart builder could not write the axis: %s", exc)
                    self._take_back_current()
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
            self._live.revert()  # the new figure, and all drawn in it, gone: the caller hears it from finished
        try:
            set_value(_POSITION_KEY, [int(self.x()), int(self.y())])
        except Exception as exc:  # a settings file that cannot be written does not keep the window open
            applogger.warning("Chart builder: the window's place was not kept: %s", exc)
        super().done(result)

    def _show_choice(self) -> None:
        """The chosen chart in sight with its family's name above it, not scrolled away."""
        current = self._tree.currentItem()
        if current is not None and current.parent() is not None:
            self._tree.scrollToItem(current.parent(), QTreeWidget.ScrollHint.PositionAtTop)
            self._tree.scrollToItem(current, QTreeWidget.ScrollHint.EnsureVisible)

    def showEvent(self, event) -> None:  # noqa: N802 - Qt override
        super().showEvent(event)
        if getattr(self, "_placed", False):
            return
        self._placed = True
        # Every frame as tall as it asks, the tree giving way first: the whole window on a 1280 x 720 screen.
        self.resize(WIDTH, max(self.minimumSizeHint().height(), min(self.sizeHint().height(), MAX_HEIGHT)))
        QTimer.singleShot(0, self, self._fit_height)  # once the labels have their width
        QTimer.singleShot(0, self._show_choice)  # once the tree has its height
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
