"""Advanced SPC: the control limits of one measurement taken by one or several machines.

The Data page casts the measurement, and optionally the machine, the time and
the subgroup; the Outliers page proposes the points to leave out of the limits,
which the person ticks and explains; Preview and OK report each machine's
limits beside the global ones and keep them in the project's "SPC limits" table.
app.analysis.spc_study does the arithmetic (dev/plans/advanced_spc_plan.txt).
"""
from __future__ import annotations

import html
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any, ClassVar

import pandas as pd
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QComboBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from app import SVG
from app.analysis import control_charts as cc
from app.analysis import spc_compare as compare
from app.analysis import spc_events as events
from app.analysis import spc_groups as groups
from app.analysis import spc_partition as partition
from app.analysis import spc_patterns as patterns
from app.analysis import spc_process as process
from app.analysis import spc_study as spc
from app.analysis import special_charts as special
from app.analysis import time_series as tsa
from app.analysis.capability import parse_limit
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
    TextParam,
)
from app.plugin_api.data_operations.roles_base import RolesOperationDialogBase
from app.utils import report_html
from app.utils.i18n import _

_ANY = (CONTINUOUS, NOMINAL, ORDINAL)
#: The Outliers page's ways to find candidates: the chart's limits, or a robust detector on the values.
BY_LIMITS = "limits"
_COLUMNS = ("Leave out", "Machine", "Point", "When", "Value", "Cause", "Found by")
_CAUSE = 5
#: The two activities: setting the limits, or looking into what the machines do.
SET_LIMITS, TROUBLESHOOT = "limits", "troubleshoot"
#: The limits judged by: computed from the data, or those saved in the project.
SAVED = "saved"
#: The most periods a multi-vari chart can show side by side.
MOST_PERIODS = 30
#: The names a column of an events table is guessed by.
_EVENT_GUESSES = {"date": ("date", "time", "data", "ora", "when"), "machine": ("machine", "macchina", "source"),
                  "kind": ("event", "type", "kind", "evento", "tipo")}
#: How long a kind of event can be said to last (spc_events: points, seconds, or until the next).
_LASTING = (("3 points", "p3"), ("5 points", "p5"), ("10 points", "p10"), ("20 points", "p20"), ("1 hour", "t3600"),
            ("4 hours", "t14400"), ("8 hours", "t28800"), ("1 day", "t86400"), ("1 week", "t604800"),
            ("Until the next one", events.NEXT))
#: The most machines given a chart of their own.
MOST_CHARTS = 8
_RED, _GREEN, _GREY = "#c62828", "#2e7d32", "#7f7f7f"
#: A limit's line: drawn, and left out of the legend.
_LINE: dict[str, Any] = {"linestyle": "-", "marker": "", "linewidth": 1.1, "show_in_legend": False}
_COLOURS = ("#1f77b4", "#ff7f0e", "#2ca02c", "#9467bd", "#8c564b", "#e377c2", "#17becf", "#bcbd22")


@dataclass(slots=True)
class SpcResult:
    measure: str
    study: spc.Study
    proposal: spc.Proposal
    notes: list[spc.Sentence]
    #: The input rows left out, with the cause written for each.
    causes: dict[int, str]
    reason: str
    comparison: spc.Comparison | None
    #: Whether a column orders the values: the charts' x is it, else the point's number.
    timed: bool
    #: The machines as subgroups; None for one machine, or when asked not to or not possible (a note says why).
    groups: groups.Groups | None = None
    activity: str = SET_LIMITS
    #: Whether the limits judged by are those saved in the project.
    saved: bool = False
    #: Troubleshooting: the order of attention, and every value with its machine and period.
    ranked: list[compare.Ranked] | None = None
    values: pd.DataFrame | None = None
    #: Troubleshooting: the tree of what separates the values or the signals.
    tree: partition.Partition | None = None
    #: Troubleshooting: what is not random in each machine's record.
    patterns: patterns.Patterns | None = None
    #: Troubleshooting: season, residuals, spread, common causes and the data itself.
    process: process.Process | None = None
    #: What to put right before the chart is read.
    checks: list[spc.Sentence] = field(default_factory=list)
    #: The events of another table set against the charts, when one is chosen.
    events: events.Events | None = None


class SpcStudyDialog(RolesOperationDialogBase):
    Name = "Advanced SPC"
    Description = ("Control limits of one measurement on one or several machines: the chart proposed, outliers "
                   "left out with their cause, each machine's limits beside the global ones, kept in the project.")
    Category = "Quality and Process"
    Order = 60
    Icon = SVG.SPC_STUDY
    Keywords: str = (
        "spc advanced controllo statistico di processo carte di controllo control charts limiti limits calcolo "
        "macchine machines sorgenti sources fase I phase I outliers cpk capability pooled troubleshooting"
    )
    Goals: ClassVar[list[str]] = ["process"]

    ROLES = (
        ColumnRole("response", "Measurement", "The measured values.", kinds=(CONTINUOUS, ORDINAL),
                   minimum=1, maximum=1),
        ColumnRole("machine", "Machine", "Optional: which machine or source each value comes from. Without it, "
                   "one machine.", kinds=(NOMINAL, ORDINAL), maximum=1),
        ColumnRole("time", "Time or order", "Optional: the date or number that orders the values. Without it, "
                   "the rows' order.", kinds=_ANY, maximum=1),
        ColumnRole("subgroup", "Subgroup", "Optional: the batch, wafer or shift whose values are one point. "
                   "Without it, each value is a point.", kinds=_ANY, maximum=1),
        ColumnRole("factor", "Other factors", "Optional, for troubleshooting: shift, operator, lot or recipe, to "
                   "see which of them separates the values.", kinds=_ANY),
    )
    DISTINCT_ROLES = tuple(
        (role, other, "The measurement, the machine, the time and the subgroup must be different columns.")
        for role, other in (("response", "machine"), ("response", "time"), ("response", "subgroup"),
                            ("machine", "subgroup")))
    PARAMETERS_TAB = "Study"
    PARAMS = (
        ChoiceParam("activity", "Activity", choices=(("Calculate limits", SET_LIMITS),
                                                     ("Troubleshoot the machines", TROUBLESHOOT)),
                    default_value=SET_LIMITS,
                    tooltip="Calculate limits keeps them in the project; troubleshooting compares the machines and "
                            "says which to look at first, and saves no limits."),
        ChoiceParam("explain", "Partition", choices=(("The measurement", partition.VALUE),
                                                     ("Which points signal", partition.SIGNAL)),
                    default_value=partition.VALUE, visible_for={"activity": (TROUBLESHOOT,)},
                    tooltip="What the tree separates by machine, the other factors, the calendar and run order."),
        ChoiceParam("splits", "Splits", choices=tuple((str(n), str(n)) for n in range(1, 7)), default_value="3",
                    visible_for={"activity": (TROUBLESHOOT,)}),
        BoolParam("log", "Log the signals in the project", default_value=True,
                  visible_for={"activity": (TROUBLESHOOT,), "limits_from": (SAVED,)},
                  tooltip="Each new signal is added to the SPC signal log table, where the data checked, the cause "
                          "and the action are written. Rows already there are not changed."),
        ChoiceParam("limits_from", "Limits", choices=(("Computed from these data", ""),
                                                      ("Saved in the project", SAVED)), default_value="",
                    visible_for={"activity": (TROUBLESHOOT,)},
                    tooltip="Saved: the limits in force in the SPC limits table, with their chart and signal rules."),
        ChoiceParam("chart", "Chart", choices=(("Automatic", ""), cc.CHART_INDIVIDUALS, cc.CHART_XBAR_R,
                                               cc.CHART_XBAR_S, special.CHART_EWMA,
                                               special.CHART_CUSUM), default_value="",
                    tooltip="Automatic: individuals without a subgroup; X-bar and R up to 8 values in a "
                            "subgroup, X-bar and S from 9 or with unequal subgroups. EWMA and CUSUM are for small "
                            "shifts of the mean: they add up what one point at a time does not show."),
        FloatParam("ewma_lambda", "EWMA weight (lambda)", default_value=spc.EWMA_LAMBDA, minimum=0.05, maximum=1.0,
                   decimals=2, step=0.05, visible_for={"chart": (special.CHART_EWMA,)},
                   tooltip="The weight of the newest point: small sees small shifts, 1 is a Shewhart chart."),
        FloatParam("cusum_k", "CUSUM reference (k, sigmas)", default_value=spc.CUSUM_K, minimum=0.1, maximum=2.0,
                   decimals=2, step=0.1, visible_for={"chart": (special.CHART_CUSUM,)},
                   tooltip="Half the shift to detect, in sigmas: 0.5 looks for a shift of one sigma."),
        FloatParam("cusum_h", "CUSUM decision (h, sigmas)", default_value=spc.CUSUM_H, minimum=1.0, maximum=10.0,
                   decimals=1, step=0.5, visible_for={"chart": (special.CHART_CUSUM,)},
                   tooltip="The sum that signals, in sigmas: 4 or 5 is usual."),
        FloatParam("sigma_limit", "Limits at (sigmas)", default_value=3.0, minimum=1.0, maximum=6.0, decimals=2,
                   step=0.5),
        ChoiceParam("rules", "Signals", choices=(("Beyond the limits, or nine on one side", "1,2"),
                                                  ("Beyond the limits only", "1"),
                                                  ("All eight Nelson rules", "all")), default_value="1,2",
                    tooltip="Choose before looking: the more rules, the more false alarms on a stable process."),
        TextParam("lsl", "Lower specification (LSL)", placeholder="optional"),
        TextParam("usl", "Upper specification (USL)", placeholder="optional"),
        TextParam("target", "Target", placeholder="optional"),
        TextParam("reason", "Reason for new limits", placeholder="optional",
                  tooltip="Kept with the limits: the process change that justifies replacing the earlier ones."),
        ChoiceParam("period", "Period (machines as subgroups)", choices=(
            ("Automatic", ""), ("Each time value", groups.EACH_TIME), ("Shift of 8 hours", groups.SHIFT),
            ("Day", groups.DAY), ("Week", groups.WEEK), ("Month", groups.MONTH)), default_value="",
                    tooltip="With two machines or more, what brings their values together. Automatic: the Subgroup "
                            "column, else each time value the machines share, else the day."),
        BoolParam("as_subgroups", "Machines as subgroups", default_value=True, tab="charts"),
        BoolParam("by_machine", "One chart per machine", default_value=True, tab="charts"),
        BoolParam("spread", "Spread beside it (moving range, R or S)", default_value=True, tab="charts",
                  visible_for={"by_machine": (True,)}),
        BoolParam("overlaid", "All machines on one axis", default_value=True, tab="charts"),
        BoolParam("standardised", "Standardised (in each machine's sigmas)", default_value=True, tab="charts"),
        BoolParam("intervals", "Limits compared", default_value=True, tab="charts"),
        BoolParam("events_chart", "Events on the charts (when a table is chosen)", default_value=True,
                  tab="charts"),
        BoolParam("diagnosis", "Distributions and multi-vari (troubleshooting)", default_value=True, tab="charts"),
        BoolParam("partitioning", "Partition (troubleshooting)", default_value=True, tab="charts"),
        BoolParam("in_time", "Patterns in time (troubleshooting)", default_value=True, tab="charts"),
        BoolParam("underneath", "Season and residual charts (troubleshooting)", default_value=True, tab="charts"),
    )

    # ------------------------------------------------------------------
    # The Outliers page
    # ------------------------------------------------------------------

    def build_extra_inputs(self, layout: QVBoxLayout) -> None:
        del layout
        self._build_events_page()
        page = self.roles_widget.add_tab(_("Outliers"))
        row = QHBoxLayout()
        self._method = QComboBox()
        self._method.addItem(_("Beyond the chart's limits"), BY_LIMITS)
        self._method.addItem(_("Gross errors: median absolute deviation"), spc.GROSS_ERROR_METHODS[0])
        self._method.addItem(_("Gross errors: interquartile range"), spc.GROSS_ERROR_METHODS[1])
        row.addWidget(self._method, 1)
        self._find = QPushButton(_("Find outliers"))
        self._find.clicked.connect(lambda _checked=False: self.find_outliers())
        row.addWidget(self._find)
        page.addLayout(row)
        self._run_rules = QCheckBox(_("Also propose the points that break the chosen run rules"))
        page.addWidget(self._run_rules)
        self.exclusions = QTableWidget(0, len(_COLUMNS))
        self.exclusions.setHorizontalHeaderLabels([_(name) for name in _COLUMNS])
        self.exclusions.verticalHeader().setVisible(False)
        self.exclusions.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.exclusions.horizontalHeader().setStretchLastSection(True)
        self.exclusions.setMinimumHeight(180)
        self.exclusions.itemChanged.connect(lambda _item: self.inputs_changed())
        page.addWidget(self.exclusions, 1)
        self._found_note = QLabel(_("Press Find outliers: nothing is left out until it is ticked here."))
        self._found_note.setWordWrap(True)
        self._found_note.setProperty("muted", True)
        page.addWidget(self._found_note)
        #: The SPC limits table as read for this run, for troubleshooting against it.
        self._saved_table: pd.DataFrame | None = None
        #: The table and casting the exclusions were found on: their rows mean nothing on others.
        self._screened: tuple[str, str] | None = None

    def _data_key(self) -> tuple[str, str]:
        return str(self.table), repr(self.roles_widget.casting().roles)

    def inputs_changed(self) -> None:
        screened = getattr(self, "_screened", None)
        if screened is not None and screened != self._data_key():
            self._screened = None
            self.exclusions.setRowCount(0)
            self._found_note.setText(_("The data changed: press Find outliers again."))
        super().inputs_changed()

    def _sources(self) -> list[spc.Source]:
        return spc.split_sources(self._frame, self.column("response"), source=self.column("machine"),
                                 time=self.column("time"), subgroup=self.column("subgroup"))[0]

    def find_outliers(self) -> None:
        """Fill the Outliers page with the candidates, ticked; the person unticks what stays."""
        problems = self.problems()
        if problems:
            self._found_note.setText("\n".join(problems))
            return
        try:
            sources = self._sources()
            method = str(self._method.currentData())
            notes: list[spc.Sentence] = []
            if method == BY_LIMITS:
                params = self.parameter_values()
                found, notes = spc.suggest_exclusions(
                    sources, self._chart(sources, params), sigma_limit=float(params["sigma_limit"]),
                    rules=self._rules(params) if self._run_rules.isChecked() else (1,))
            else:
                found = spc.suggest_gross_errors(sources, method)
        except ValueError as exc:
            self._found_note.setText(str(exc))
            return
        by_name = {source.name: source for source in sources}
        table = self.exclusions
        table.blockSignals(True)
        table.setRowCount(len(found))
        for row, exclusion in enumerate(found):
            source = by_name[exclusion.source]
            # A point's own time: of a subgroup, its first value's.
            first = exclusion.point if source.groups is None else int((source.groups == exclusion.point).argmax())
            cells = ("", exclusion.source, str(exclusion.point + 1), str(source.when[first]),
                     f"{source.points[exclusion.point]:.6g}", "", "; ".join(_(rule) for rule in exclusion.rules))
            for column, text in enumerate(cells):
                item = QTableWidgetItem(text)
                if column == 0:
                    item.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsUserCheckable)
                    item.setCheckState(Qt.CheckState.Checked)
                    item.setData(Qt.ItemDataRole.UserRole, list(exclusion.rows))
                elif column != _CAUSE:
                    item.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable)
                table.setItem(row, column, item)
        table.resizeColumnsToContents()
        table.setColumnWidth(_CAUSE, 160)
        table.blockSignals(False)
        self._screened = self._data_key()
        lines = [_("Points proposed: {count}. Untick what stays and write the cause of the others.")
                 .format(count=len(found))]
        lines += [_(template).format(**values) for template, values in notes]
        self._found_note.setText("\n".join(lines))
        self.inputs_changed()

    def excluded_rows(self) -> dict[int, str]:
        """The rows of the ticked points, each with its cause."""
        found: dict[int, str] = {}
        for row in range(self.exclusions.rowCount()):
            tick, cause = self.exclusions.item(row, 0), self.exclusions.item(row, _CAUSE)
            if tick is not None and tick.checkState() == Qt.CheckState.Checked:
                for position in tick.data(Qt.ItemDataRole.UserRole):
                    found[int(position)] = cause.text().strip() if cause is not None else ""
        return found

    # ------------------------------------------------------------------
    # Events
    # ------------------------------------------------------------------

    def _build_events_page(self) -> None:
        page = self.roles_widget.add_tab(_("Events"))
        note = QLabel(_("A log of what happened (maintenance, new lot, setting changed...): a table with a date, "
                        "a machine and a kind of event. Its events are set against the charts."))
        note.setWordWrap(True)
        note.setProperty("muted", True)
        page.addWidget(note)
        form = QFormLayout()
        self.events_table = QComboBox()
        self.events_table.addItem(_("(none)"), "")
        for name in (str(n) for n in self._repo.list_user_tables()["Table"]):
            if name != self.table and not name.startswith(("spc_", "SPC ")):
                self.events_table.addItem(name, name)
        form.addRow(_("Events table"), self.events_table)
        self.events_columns = {role: QComboBox() for role in _EVENT_GUESSES}
        for role, label in (("date", _("Date column")), ("machine", _("Machine column")),
                            ("kind", _("Event column"))):
            form.addRow(label, self.events_columns[role])
        page.addLayout(form)
        said = QLabel(_("How long each kind of event acts: a while (maintenance, a stop) or until the next one of "
                        "its kind (a new lot, a new setting)."))
        said.setWordWrap(True)
        page.addWidget(said)
        self.events_kinds = QTableWidget(0, 2)
        self.events_kinds.setHorizontalHeaderLabels([_("Event"), _("Lasts")])
        self.events_kinds.verticalHeader().setVisible(False)
        self.events_kinds.horizontalHeader().setStretchLastSection(True)
        self.events_kinds.setMinimumHeight(140)
        page.addWidget(self.events_kinds, 1)
        self.events_table.currentIndexChanged.connect(lambda _index: self._events_table_changed())
        for role in ("date", "machine"):
            self.events_columns[role].currentIndexChanged.connect(lambda _index: self.inputs_changed())
        self.events_columns["kind"].currentIndexChanged.connect(lambda _index: self._list_event_kinds())
        self._events_log: pd.DataFrame | None = None
        self._events_table_changed()

    def _events_table_changed(self) -> None:
        """Offer the chosen table's columns, each guessed by its name."""
        name = self.events_table.currentData()
        columns = [str(row[1]) for row in self._repo.table_info(name) if str(row[1]) != "_id"] if name else []
        for role, combo in self.events_columns.items():
            combo.blockSignals(True)
            combo.clear()
            if role != "date":
                combo.addItem(_("(none)"), "")
            for column in columns:
                combo.addItem(column, column)
            for index in range(combo.count()):
                if any(word in str(combo.itemData(index)).lower() for word in _EVENT_GUESSES[role]):
                    combo.setCurrentIndex(index)
                    break
            combo.blockSignals(False)
        self._list_event_kinds()

    def _list_event_kinds(self) -> None:
        """A row for each kind of event in the log, keeping what was chosen for it."""
        chosen = self.events_lasting()
        name, column = self.events_table.currentData(), self.events_columns["kind"].currentData()
        kinds: list[str] = []
        if name:
            if column:
                found = self._repo.query_df(f"SELECT DISTINCT {self.quoted(column)} AS k FROM {self.quoted(name)}")
                kinds = sorted({str(k).strip() or "event" for k in found["k"].fillna("event")})
            else:
                kinds = ["event"]
        self.events_kinds.setRowCount(len(kinds))
        for row, kind in enumerate(kinds):
            item = QTableWidgetItem(kind)
            item.setFlags(Qt.ItemFlag.ItemIsEnabled)
            self.events_kinds.setItem(row, 0, item)
            combo = QComboBox()
            for label, value in _LASTING:
                combo.addItem(_(label), value)
            combo.setCurrentIndex(combo.findData(chosen.get(kind, f"p{events.WINDOW}")))
            combo.currentIndexChanged.connect(lambda _index: self.inputs_changed())
            self.events_kinds.setCellWidget(row, 1, combo)
        if hasattr(self, "exclusions"):
            self.inputs_changed()

    def events_lasting(self) -> dict[str, str]:
        """Kind of event -> how long it lasts, as chosen."""
        table = self.events_kinds
        return {table.item(row, 0).text(): str(table.cellWidget(row, 1).currentData())
                for row in range(table.rowCount())}

    def _events_choice(self) -> dict[str, Any] | None:
        name = self.events_table.currentData()
        if not name:
            return None
        return {"table": name, "lasting": self.events_lasting(),
                **{role: str(combo.currentData() or "") for role, combo in self.events_columns.items()}}

    def parameter_values(self) -> dict[str, Any]:
        values = super().parameter_values()
        if hasattr(self, "events_table"):
            values["events"] = self._events_choice()
        if hasattr(self, "exclusions"):
            values["excluded"] = self.excluded_rows()
        return values

    # ------------------------------------------------------------------
    # The analysis
    # ------------------------------------------------------------------

    @staticmethod
    def _rules(params: Mapping[str, Any]) -> tuple[int, ...]:
        chosen = str(params.get("rules") or "")
        if chosen == "all":
            return spc.ALL_RULES
        return tuple(int(rule) for rule in chosen.split(",")) if chosen else spc.DEFAULT_RULES

    @staticmethod
    def _chart(sources: list[spc.Source], params: Mapping[str, Any]) -> str:
        """The chart chosen, or the one proposed; an error when it does not fit the subgroups."""
        chart = str(params.get("chart") or "") or spc.propose_chart(sources).chart
        subgrouped = sources[0].groups is not None
        if subgrouped and chart == cc.CHART_INDIVIDUALS:
            raise ValueError(_("An individuals chart has no subgroups: leave the Subgroup role empty."))
        if not subgrouped and chart in cc.SUBGROUPED_CHARTS:
            raise ValueError(_("An X-bar chart needs subgroups: cast a column as Subgroup."))
        return chart

    def compute(self, frame: pd.DataFrame, casting: ColumnCasting, params: Mapping[str, Any], model: str) -> Any:
        del model
        column = {role: next(iter(casting.columns(role)), "") for role in ("response", "machine", "time", "subgroup")}
        sources, notes = spc.split_sources(frame, column["response"], source=column["machine"],
                                           time=column["time"], subgroup=column["subgroup"])
        causes = dict(params.get("excluded") or {})
        activity = str(params.get("activity") or SET_LIMITS)
        fixed = None
        if activity == TROUBLESHOOT and params.get("limits_from") == SAVED:
            if self._saved_table is None:
                raise ValueError(_("No limits are saved in this project yet: calculate them first."))
            fixed = spc.read_limits(self._saved_table, column["response"])
            params = {**params, "chart": fixed.chart}
        chart = self._chart(sources, params)
        study = spc.study(sources, chart, sigma_limit=float(params["sigma_limit"]),
                          rules=fixed.rules if fixed else self._rules(params), excluded=causes, fixed=fixed,
                          lsl=parse_limit(params.get("lsl")), usl=parse_limit(params.get("usl")),
                          target=parse_limit(params.get("target")), smoothing=float(params["ewma_lambda"]),
                          cusum_k=float(params["cusum_k"]), cusum_h=float(params["cusum_h"]))
        notes = notes + study.notes
        grouped = labels = None
        if len(sources) > 1:
            try:
                labels, period = groups.period_labels(frame, time=column["time"], subgroup=column["subgroup"],
                                                      kind=str(params.get("period") or ""))
                grouped = groups.study_groups(study, labels, period, column["response"])
            except ValueError as exc:
                notes.append(("Machines as subgroups: {why}", {"why": str(exc)}))
        found = SpcResult(column["response"], study, spc.propose_chart(sources), notes, causes,
                          str(params.get("reason") or "").strip(), spc.compare_sources(study), bool(column["time"]),
                          grouped, activity, fixed is not None)
        found.checks = process.data_checks(study, frame, measure=column["response"], machine=column["machine"],
                                           time=column["time"])
        chosen = params.get("events")
        if chosen and self._events_log is not None:
            try:
                found.events = events.relate(study, self._events_log, date=chosen["date"], machine=chosen["machine"],
                                             kind=chosen["kind"], lasting=chosen["lasting"])
            except ValueError as exc:
                notes.append(("Events: {why}", {"why": str(exc)}))
        if activity == TROUBLESHOOT:
            found.ranked = compare.rank(study)
            found.values = self._values(study, labels if grouped is not None else None)
            try:
                found.tree = partition.partition_study(
                    study, frame, measure=column["response"], factors=list(casting.columns("factor")),
                    kinds=casting.kinds, time=column["time"], explain=str(params.get("explain") or partition.VALUE),
                    splits=int(params.get("splits") or 3))
            except ValueError as exc:
                notes.append(("Partition: {why}", {"why": str(exc)}))
            found.patterns = patterns.patterns(study, timed=bool(column["time"]))
            found.process = process.process(study, timed=bool(column["time"]))
        return found

    @staticmethod
    def _values(study: spc.Study, labels: pd.Series | None) -> pd.DataFrame:
        """Every value with its machine and, when there are periods, the number of its period."""
        parts = []
        for result in study.sources:
            source = result.source
            part = pd.DataFrame({"Machine": source.name, "Value": source.values})
            if labels is not None:
                part["label"] = labels.to_numpy()[source.rows]
            parts.append(part)
        values = pd.concat(parts, ignore_index=True)
        if labels is not None:
            values["Period"] = pd.factorize(values.pop("label"), sort=True)[0] + 1
        return values

    def _run_operation(self, *, commit: bool, then: Any = None) -> bool:
        """Saved limits are read here: compute() runs off the window's thread and may not touch the project."""
        self._saved_table = None
        values = self.parameter_values()
        chosen = values.get("events")
        if chosen:
            ids = self.row_ids  # table_frame notes the ids of what it reads: keep the measurements'
            self._events_log = self.table_frame(chosen["table"])
            self.row_ids = ids
        else:
            self._events_log = None
        if values.get("activity") == TROUBLESHOOT and values.get("limits_from") == SAVED:
            self._discard_preview()  # a Preview of new limits is not a saved set
            if spc.LIMITS_TABLE in set(self._repo.list_user_tables()["Table"]):
                self._saved_table = self._repo.table_frame(spc.LIMITS_TABLE)
        return super()._run_operation(commit=commit, then=then)

    def report_body(self, result: SpcResult) -> str:
        study = result.study
        lines = [_(result.proposal.reason[0]).format(**result.proposal.reason[1])]
        if study.chart != result.proposal.chart:
            lines = [_("The chart proposed was {chart}.").format(chart=result.proposal.chart)]
        lines += [_(template).format(**values) for template, values in result.proposal.warnings + result.notes]
        unstable = [found.source.name for found in study.sources if found.capability is not None
                    and any(not found.excluded.size or not found.excluded[v.index] for v in found.violations)]
        if unstable:
            lines.append(_("Capability is only a description for {machines}: their charts still signal, and an "
                           "unstable process has no capability to predict.").format(machines=", ".join(unstable)))
        chart = "".join(f"<p>{html.escape(line)}</p>" for line in lines)
        blocks = [report_html.section(_("Chart: {chart}").format(chart=study.chart), chart),
                  report_html.section(_("Limits"), self.report_table(study.table(), digits=5))]
        comparison = result.comparison
        if comparison is not None:
            tests = pd.DataFrame([
                {"Test": _("Spread (Levene)"), "Prob": comparison.spread_p},
                {"Test": _("Level (Welch ANOVA)"), "Prob": comparison.level_p}])
            verdict = _(comparison.verdict[0]).format(**comparison.verdict[1])
            blocks.insert(0, report_html.section(
                _("Comparison of the machines"),
                f"<p><b>{html.escape(verdict)}</b></p>"
                + self.report_table(tests, p_columns=("Prob",), digits=4)
                + self.report_table(comparison.pairs, p_columns=("Prob > q",), digits=4)))
        left_out = [(found.source.name, int(point), found) for found in study.sources
                    for point in found.excluded.nonzero()[0]]
        if left_out:
            rows = []
            for name, point, found in left_out:
                source = found.source
                inside = source.rows[point:point + 1] if source.groups is None else source.rows[source.groups == point]
                causes = sorted({result.causes.get(int(r), "") for r in inside} - {""})
                rows.append({"Machine": name, "Point": point + 1, "Value": float(source.points[point]),
                             "Cause": "; ".join(causes) or _("not given")})
            blocks.append(report_html.section(_("Left out of the limits"),
                                              self.report_table(pd.DataFrame(rows), digits=6)))
        if result.groups is not None:
            blocks.append(self._groups_section(result.groups))
        if result.events is not None:
            blocks.append(self._events_section(result.events))
        blocks.append(self._response_section())
        if result.ranked is not None:
            blocks.insert(0, self._diagnosis_section(result))
        if result.tree is not None:
            blocks.insert(1, self._partition_section(result.tree))
        if result.patterns is not None:
            blocks.insert(1, self._patterns_section(result.patterns))
        if result.process is not None:
            blocks.insert(2, self._process_section(result.process))
        if result.checks:
            blocks.insert(0, self._checks_section(result.checks))
        return "".join(blocks)

    def _checks_section(self, checks: list[spc.Sentence]) -> str:
        lines = "".join(f"<li>{html.escape(_(template).format(**values))}</li>" for template, values in checks)
        lead = html.escape(_("Put these right, or know why they are so, before reading the charts."))
        return report_html.section(_("Check the data first"), f"<p>{lead}</p><ul>{lines}</ul>")

    def _events_section(self, found: events.Events) -> str:
        lines = [_(template).format(**values) for template, values in found.findings + found.notes]
        lead = _("Each kind of event acts for as long as chosen; what follows it is compared with as much before it. "
                 "The p values compare with the same number of events at moments drawn at random; those below {alpha} "
                 "are said. An event that goes with a change is not thereby its cause.").format(alpha=events.ALPHA)
        body = f"<p>{html.escape(lead)}</p><ul>"
        body += "".join(f"<li>{html.escape(line)}</li>" for line in lines) + "</ul>"
        body += self.report_table(found.effects.assign(Lasts=[_(t) for t in found.effects["Lasts"]]), digits=3)
        if len(found.signals):
            body += self.report_table(found.signals, digits=3)
        return report_html.section(_("Events and the charts"), body)

    def _response_section(self) -> str:
        steps = [_("Check the reading: typed, copied and timed right?"),
                 _("Check the gauge: calibrated, and able to see this variation? The Gage R&R analysis says how much "
                   "of it the measuring system adds."),
                 _("Look for what changed at that moment on that machine: material, setting, person, maintenance."),
                 _("Act on the cause, then watch the next points. Do not adjust a process that shows no signal."),
                 _("Write what was checked, the cause and the action in the SPC signal log.")]
        body = "".join(f"<li>{html.escape(step)}</li>" for step in steps)
        return report_html.section(_("At a signal"), f"<ol>{body}</ol>")

    def _diagnosis_section(self, result: SpcResult) -> str:
        assert result.ranked is not None
        lines = []
        for entry in result.ranked:
            why = "; ".join(_(template).format(**values) for template, values in entry.reasons)
            lines.append(f"<li><b>{html.escape(entry.machine)}</b>: "
                         f"{html.escape(why or _('nothing that stands out'))}</li>")
        source = (_("Judged against the limits saved in the project.") if result.saved
                  else _("Judged against limits computed from these same data."))
        body = (f"<p>{html.escape(source)} {html.escape(_('An order of attention, not a verdict on any machine.'))}</p>"
                f"<ol>{''.join(lines)}</ol>"
                + self.report_table(compare.comparison_table(result.study), digits=4))
        return report_html.section(_("Where to look first"), body)

    def _groups_section(self, found: groups.Groups) -> str:
        outside = [row.Machine for row in found.anom.itertuples() if not row.Low <= found.grand <= row.High]
        lines = [_(found.period[0]).format(**found.period[1]),
                 _("Analysis of means: {machines} differ from the mean of all.").format(machines=", ".join(outside))
                 if outside else _("Analysis of means: no machine differs from the mean of all."),
                 _("With the period as the subgroup, the spread inside a subgroup includes the difference between "
                   "the machines: its limits do not see a machine that is always off.")]
        lines += [_(template).format(**values) for template, values in found.notes]
        body = "".join(f"<p>{html.escape(line)}</p>" for line in lines)
        body += self.report_table(found.anom.rename(columns={"Low": "Interval from", "High": "Interval to"}),
                                  digits=5)
        if len(found.components):
            body += self.report_table(found.components, digits=4)
        return report_html.section(_("Machines as subgroups"), body)

    def _partition_section(self, found: partition.Partition) -> str:
        tree = found.tree
        best = partition.pt.ranked_contributions(tree.contributions)
        best = best[best["Portion"] > 0]
        lead = (_("The measurement is separated mostly by {factor}.") if found.explain == partition.VALUE
                else _("Signalling points are separated mostly by {factor}."))
        lines = [lead.format(factor=best["Column"].iloc[0])] if len(best) else []
        lines += [_(template).format(**values) for template, values in found.notes]
        body = "".join(f"<p>{html.escape(line)}</p>" for line in lines)
        body += self.report_table(tree.leaves, digits=4) + self.report_table(best, digits=3)
        return report_html.section(_("Partition"), body)

    def _patterns_section(self, found: patterns.Patterns) -> str:
        lines = []
        for machine in found.machines:
            said = [_(template).format(**values) for template, values in machine.findings]
            said += [_(template).format(**values) for template, values in machine.notes]
            lines.append(f"<li><b>{html.escape(machine.machine)}</b>: "
                         f"{html.escape('; '.join(said) or _('nothing but random variation found'))}</li>")
        lead = _("Each test on each machine; only results with p below {alpha} are said, since many are run. "
                 "A trend or a step also makes the randomness tests fail.").format(alpha=patterns.ALPHA)
        body = f"<p>{html.escape(lead)}</p><ul>{''.join(lines)}</ul>"
        if len(found.rules):
            rules = found.rules.assign(Meaning=[_(text) for text in found.rules["Meaning"]])
            body += self.report_table(rules, digits=3)
        if len(found.tests):
            body += self.report_table(found.tests, digits=3)
        return report_html.section(_("Patterns in time"), body)

    def _process_section(self, found: process.Process) -> str:
        def said(items: list[spc.Sentence]) -> str:
            return "; ".join(_(template).format(**values) for template, values in items)

        body = ""
        for title, attribute, nothing in ((_("The process"), "process", _("nothing more found")),
                                          (_("The data"), "data", _("nothing odd found"))):
            lines = "".join(f"<li><b>{html.escape(m.machine)}</b>: "
                            f"{html.escape(said(getattr(m, attribute)) or nothing)}</li>" for m in found.machines)
            body += f"<p><b>{html.escape(title)}</b></p><ul>{lines}</ul>"
        if found.together:
            body += f"<p>{html.escape(said(found.together))}</p>"
        if len(found.correlations):
            body += self.report_table(found.correlations, digits=3)
        return report_html.section(_("Behind the record"), body)

    def how_to_read(self, result: SpcResult) -> list[str]:
        del result
        return [_("Pooled within limits come from the variation inside each machine: a machine far from the "
                  "others signals. Overall limits include the differences between machines, so they are wider."),
                _("Limits describe what the process does, not what it should do: the specification is judged by "
                  "Cpk and Ppk."),
                _("Read the spread first: while it signals, the sigma behind the other limits is not to be trusted. "
                  "Replaced limits stay in the SPC limits table, marked superseded.")]

    def apply_results(self, result: SpcResult) -> list[dict[str, Any]]:
        ids = self.row_ids
        row_ids = [int(i) for i in ids] if len(ids) == len(self._frame) and ids.notna().all() else None
        saving = result.activity == SET_LIMITS
        logging = result.saved and self.parameter_values().get("log", True)
        keeps = [spc.LIMITS_TABLE] if saving else [spc.LOG_TABLE] if logging else []
        names = self.write_result_tables({"spc_points": spc.points_table(result.study, timed=result.timed),
                                          "spc_intervals": result.study.table()[["Source", "CL", "LCL", "UCL"]]},
                                         also=keeps)
        written = [{"table": name} for name in names.values()]
        if saving:
            spc.save_limits(self._repo, spc.limits_table(result.study, result.measure, causes=result.causes,
                                                         row_ids=row_ids, reason=result.reason))
            written.insert(0, {"table": spc.LIMITS_TABLE})
        elif logging:
            spc.log_signals(self._repo, spc.signals_table(result.study, result.measure, timed=result.timed))
            if spc.LOG_TABLE in set(self._repo.list_user_tables()["Table"]):
                written.insert(0, {"table": spc.LOG_TABLE})
        if self.chart_enabled("by_machine"):
            panels = self._machine_panels(result, names["spc_points"])
            # A machine a row, its spread beside it; without the spread, up to three one under the other.
            beside = self.chart_enabled("spread")
            written = self._draw_filled(result, _("{measure} by machine").format(measure=result.measure), panels,
                                        written, columns=2 if beside or len(panels) > 3 else 1)
        if result.groups is not None and self.chart_enabled("as_subgroups"):
            written = self._draw_groups(result, result.groups, written)
        if result.events is not None and self.chart_enabled("events_chart"):
            written = self._draw_events(result, result.events, written)
        if result.values is not None and self.chart_enabled("diagnosis"):
            written = self._draw_diagnosis(result, result.values, written)
        if result.tree is not None and self.chart_enabled("partitioning"):
            written = self._draw_partition(result, result.tree, written)
        if result.patterns is not None and self.chart_enabled("in_time"):
            written = self._draw_patterns(result, result.patterns, written)
        if result.process is not None and self.chart_enabled("underneath"):
            written = self._draw_process(result, result.process, written)
        comparison = self._comparison_panels(result, names["spc_points"], names["spc_intervals"])
        if comparison:
            written = self._draw_filled(result, _("{measure} compared").format(measure=result.measure), comparison,
                                        written, columns=2 if len(comparison) > 1 else 1)
        return written

    # ------------------------------------------------------------------
    # The figures
    # ------------------------------------------------------------------

    def _draw_filled(self, result: SpcResult, title: str, panels: list[tuple[Any, ...]],
                     written: list[dict[str, Any]], *, columns: int) -> list[dict[str, Any]]:
        """draw_report on a grid of *columns* with no empty cell: a last panel alone on its row spans it."""
        if columns == 2 and len(panels) % 2:
            chart, name, x_label, y_label, series, *options = panels[-1]
            options = {**(options[0] if options else {}), "col_span": 2}
            panels = [*panels[:-1], (chart, name, x_label, y_label, series, options)]
        entries = self.draw_report(result, title, panels, written=written)
        if len(entries) > len(written):
            rows = -(-len(panels) // columns)
            self._repo.set_figure_grid(int(entries[-1]["figure"]), nrows=rows, ncols=columns)
        return entries

    def _series(self, table: str, name: str, x: str, y: str, style: Mapping[str, Any], machine: str | None = None,
                ) -> tuple[str, str, dict[str, str], dict[str, Any]]:
        """One series: *y* against *x* of the points, of one machine or of all, in the order of x."""
        where = "" if machine is None else f"{self.quoted('Machine')} = {self.literal(machine)}"
        sql, roles = self.series_select(table, {"x": x, "y": y}, where=where)
        return name, f"{sql} ORDER BY {self.quoted(x)}", roles, dict(style)

    def _options(self, result: SpcResult, table: str) -> dict[str, Any]:
        options: dict[str, Any] = {"show_rolling": False}
        first = result.study.sources[0].source.when
        if result.timed and first.dtype.kind not in "iuf":
            options.update(tsa.gap_options(self._repo.query_df(f"SELECT {self.quoted('When')} FROM "
                                                               f"{self.quoted(table)}")["When"]))
        return options

    def _draw_groups(self, result: SpcResult, found: groups.Groups,
                     written: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """The third figure: the periods as subgroups, the analysis of means, the three-way chart."""
        periods = spc.points_table(found.periods, timed=result.timed)
        cells = found.cells if result.timed else found.cells.assign(When=found.cells["Period"] + 1)
        names = self.write_result_tables({"spc_periods": periods, "spc_cells": cells, "spc_anom": found.anom})
        written = [*written, *({"table": name} for name in names.values())]
        table = names["spc_periods"]
        options = self._options(result, table)
        panels: list[tuple[Any, ...]] = []
        source = found.periods.sources[0]
        for value, signal, prefix, title, beyond in (
            ("Value", "Signal", "", _("Periods: X-bar (machines inside)"), bool(source.violations)),
            ("Spread", "Spread signal", "Spread ", _("Periods: S"),
             bool(spc.dispersion(source, found.periods.chart).signal.any())),
        ):
            lines = [("UCL", f"{prefix}UCL", {"color": _RED}), ("LCL", f"{prefix}LCL", {"color": _RED}),
                     ("CL", f"{prefix}CL", {"color": _GREEN})]
            series = self._chart_series(table, result.measure, value, lines, signal if beyond else "")
            panels.append(("Time Series", title, "", result.measure, series, options))

        sql, roles = self.series_select(names["spc_anom"], {"label": "Machine", "estimate": "Mean", "lower": "Low",
                                                            "upper": "High"})
        panels.append(("Forest Plot", _("Analysis of means (off the dashed line: different)"), result.measure, "",
                       [(_("Machines"), sql, roles, {})], {"null_value": found.grand, "value_format": ".5g"}))

        table = names["spc_cells"]
        machines = [found_machine.source.name for found_machine in result.study.sources]
        for value, limits, signal, title in (("Mean", "", "Signal", _("Three-way: machine means by period")),
                                             ("MR", "MR ", "MR Signal", _("Three-way: moving range of the means")),
                                             ("S", "S ", "S Signal", _("Three-way: S inside a period"))):
            if found.cells[value].notna().sum() == 0:
                continue
            series = [self._series(table, label, "When", f"{limits}{column}", {**_LINE, "color": colour})
                      for label, column, colour in (("UCL", "UCL", _RED), ("LCL", "LCL", _RED), ("CL", "CL", _GREEN))]
            series += [self._series(table, name, "When", value, {
                "linestyle": "-", "linewidth": 0.8, "marker": "o", "markersize": 3.5,
                "color": _COLOURS[i % len(_COLOURS)], "show_in_legend": value == "Mean"}, name)
                for i, name in enumerate(machines)]
            if found.cells[signal].notna().any():
                series.append(self._series(table, _("Signals"), "When", signal,
                                           {"linestyle": "", "marker": "o", "markersize": 8.0, "color": _RED,
                                            "show_in_legend": False}))
            panels.append(("Time Series", title, "", value, series, options))
        return self._draw_filled(result, _("{measure} by period").format(measure=result.measure), panels, written,
                                 columns=2)

    def _draw_diagnosis(self, result: SpcResult, values: pd.DataFrame,
                        written: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """The distributions side by side, and the multi-vari chart over the periods."""
        table = self.write_result_tables({"spc_values": values})["spc_values"]
        written = [*written, {"table": table}]
        sql, roles = self.series_select(table, {"value": "Value", "group": "Machine"})
        panels: list[tuple[Any, ...]] = [("Box Plot", _("Distribution by machine"), "", result.measure,
                                          [(result.measure, sql, roles, {})])]
        curves = []
        for i, found in enumerate(result.study.sources):
            name = found.source.name
            sql, roles = self.series_select(table, {"value": "Value"},
                                            where=f"{self.quoted('Machine')} = {self.literal(name)}")
            curves.append((name, sql, roles, {"color": _COLOURS[i % len(_COLOURS)]}))
        panels.append(("ECDF", _("Share of values up to"), result.measure, "", curves))
        if "Period" in values.columns and values["Period"].max() <= MOST_PERIODS:
            sql, roles = self.series_select(table, {"y": "Value", "x": "Period", "group": "Machine"})
            panels.append(("Multi-Vari Chart", _("Machines within each period"), _("Period"), result.measure,
                           [(result.measure, sql, roles, {})]))
        return self._draw_filled(result, _("{measure} diagnosed").format(measure=result.measure), panels, written,
                                 columns=2)

    def _draw_partition(self, result: SpcResult, found: partition.Partition,
                        written: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """The values in time coloured by leaf, the spread of each leaf, and what each factor contributes."""
        best = partition.pt.ranked_contributions(found.tree.contributions)
        best = best[best["Portion"] > 0]
        # Leaves as whole numbers in order, so the boxes read 1, 2, 3.
        names = self.write_result_tables({"spc_leaves": found.rows.sort_values("Leaf", kind="stable"),
                                          "spc_factors": best})
        table = names["spc_leaves"]
        written = [*written, *({"table": name} for name in names.values())]
        marked = []
        for i, leaf in enumerate(sorted(found.rows["Leaf"].unique())):
            sql, roles = self.series_select(table, {"x": "When", "y": "Value"},
                                            where=f"{self.quoted('Leaf')} = {int(leaf)}")
            marked.append((_("Leaf {leaf}").format(leaf=int(leaf)), sql, roles,
                           {"linestyle": "", "marker": "o", "markersize": 4.0, "color": _COLOURS[i % len(_COLOURS)]}))
        sql, roles = self.series_select(table, {"value": "Value", "group": "Leaf"})
        panels: list[tuple[Any, ...]] = [("Box Plot", _("{measure} by leaf").format(measure=result.measure), _("Leaf"),
                                          result.measure, [(result.measure, sql, roles, {})])]
        sql, roles = self.series_select(names["spc_factors"], {"X": "Column", "Y": "Portion"})
        panels.append(("Pareto Chart", _("What separates them"), "", _("Portion"),
                       [(_("Portion"), sql, roles, {})]))
        # Last: the odd panel takes the whole row.
        panels.append(("Time Series", _("Values by leaf"), "", result.measure, marked, {"show_rolling": False}))
        return self._draw_filled(result, _("{measure} partitioned").format(measure=result.measure), panels, written,
                                 columns=2)

    def _draw_patterns(self, result: SpcResult, found: patterns.Patterns,
                       written: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """CUSUM, autocorrelation, and the values by the calendar factor that separates them most."""
        if found.cusum.empty:
            return written
        frames = {"spc_cusum": found.cusum, "spc_acf": found.acf}
        if found.strongest:
            frames["spc_calendar"] = found.calendar.sort_values(found.strongest, kind="stable")
        if not found.heat.empty:
            frames["spc_heat"] = found.heat
        names = self.write_result_tables(frames)
        written = [*written, *({"table": name} for name in names.values())]
        machines = [machine.machine for machine in found.machines]

        def per_machine(table: str, x: str, y: str, style: dict[str, Any]) -> list[tuple[Any, ...]]:
            series = []
            for i, name in enumerate(machines):
                sql, roles = self.series_select(names[table], {"x": x, "y": y},
                                                where=f"{self.quoted('Machine')} = {self.literal(name)}")
                series.append((name, sql, roles, {**style, "color": _COLOURS[i % len(_COLOURS)]}))
            return series

        panels: list[tuple[Any, ...]] = [(
            "Time Series", _("CUSUM: a change of slope is a change of level"), "", _("Sum of deviations (sigmas)"),
            per_machine("spc_cusum", "When", "CUSUM", {"linestyle": "-", "marker": ""}), {"show_rolling": False})]
        lags = per_machine("spc_acf", "Lag", "ACF", {"linestyle": "-", "marker": "o", "markersize": 3.5})
        for bound in ("Upper", "Lower"):
            sql, roles = self.series_select(names["spc_acf"], {"x": "Lag", "y": bound},
                                            where=f"{self.quoted('Machine')} = {self.literal(machines[0])}")
            lags.append((bound, sql, roles, {"linestyle": "--", "marker": "", "color": _GREY,
                                             "show_in_legend": False}))
        panels.append(("Scatter Plot", _("Autocorrelation by lag"), _("Lag"), "ACF",
                       lags))
        if found.strongest:
            sql, roles = self.series_select(names["spc_calendar"], {"value": "Value", "group": found.strongest})
            panels.append(("Box Plot", _("{measure} by {factor}").format(measure=result.measure,
                                                                         factor=_(found.strongest)),
                           _(found.strongest), result.measure, [(result.measure, sql, roles, {})]))
        if not found.heat.empty:
            sql, roles = self.series_select(names["spc_heat"], {"x": "Hour", "y": "Weekday", "z": "Mean"})
            panels.append(("Heatmap", _("Mean {measure} by weekday and hour").format(measure=result.measure),
                           _("Hour"), _("Weekday (1 = Monday)"), [(result.measure, sql, roles, {})]))
        return self._draw_filled(result, _("{measure} in time").format(measure=result.measure), panels, written,
                                 columns=2)

    def _draw_process(self, result: SpcResult, found: process.Process,
                      written: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """Per machine, the chart of what is left after season and trend, or after the previous value."""
        panels: list[tuple[Any, ...]] = []
        for frame, name, value, title in (
            (found.remainder, "spc_remainder", "Remainder", _("{machine}: without season and trend")),
            (found.residual, "spc_residual", "Residual", _("{machine}: residuals of AR(1)")),
        ):
            if frame.empty:
                continue
            table = self.write_result_tables({name: frame})[name]
            written = [*written, {"table": table}]
            for machine in dict.fromkeys(frame["Machine"]):
                lines = [("UCL", "UCL", {"color": _RED}), ("LCL", "LCL", {"color": _RED}),
                         ("CL", "CL", {"color": _GREEN})]
                signals = frame.loc[frame["Machine"] == machine, "Signal"].notna().any()
                panels.append(("Time Series", title.format(machine=machine), "", value,
                               self._chart_series(table, machine, value, lines, "Signal" if signals else ""),
                               {"show_rolling": False}))
        if not panels:
            return written
        return self._draw_filled(result, _("{measure} underneath").format(measure=result.measure),
                                 panels[:MOST_CHARTS], written, columns=2)

    def _draw_events(self, result: SpcResult, found: events.Events,
                     written: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """Each machine's chart again, its events marked along the bottom, one colour for each kind."""
        frame = spc.points_table(result.study, timed=result.timed)
        low = float(frame[["Value", "LCL"]].min().min())
        high = float(frame[["Value", "UCL"]].max().max())
        foot = low - 0.06 * (high - low or 1.0)
        names = self.write_result_tables({"spc_event_points": frame, "spc_events": found.placed.assign(At=foot)})
        written = [*written, *({"table": name} for name in names.values())]
        options = self._options(result, names["spc_event_points"])
        options["ylim"] = [foot - 0.04 * (high - low or 1.0), high + 0.08 * (high - low or 1.0)]
        kinds = list(dict.fromkeys(found.placed["Event"]))
        panels = []
        for machine in result.study.sources[:MOST_CHARTS]:
            name = machine.source.name
            lines = [("UCL", "UCL", {"color": _RED}), ("LCL", "LCL", {"color": _RED}), ("CL", "CL", {"color": _GREEN})]
            series = self._chart_series(names["spc_event_points"], name, "Value", lines,
                                        "Signal" if machine.violations else "")
            mine = found.placed[found.placed["Machine"] == name]
            for i, kind in enumerate(kinds):
                if not (mine["Event"] == kind).any():
                    continue
                sql, roles = self.series_select(
                    names["spc_events"], {"x": "When", "y": "At"},
                    where=f"{self.quoted('Machine')} = {self.literal(name)} AND "
                          f"{self.quoted('Event')} = {self.literal(kind)}")
                series.append((kind, sql, roles, {"linestyle": "", "marker": "^", "markersize": 8.0,
                                                  "color": _COLOURS[(i + 1) % len(_COLOURS)]}))
            panels.append(("Time Series", name, "", result.measure, series, {**options, "show_rolling": False}))
        return self._draw_filled(result, _("{measure} and events").format(measure=result.measure), panels, written,
                                 columns=1 if len(panels) <= 3 else 2)

    def _machine_panels(self, result: SpcResult, table: str) -> list[tuple[Any, ...]]:
        """A chart per machine on one y scale, its limits and the pooled ones dashed; its spread after it."""
        frame = spc.points_table(result.study, timed=result.timed)
        options = self._options(result, table)
        location = self._scaled(options, frame, ("Value", "LCL", "UCL", "Pooled LCL", "Pooled UCL"))
        spread = self._scaled(options, frame, ("Spread", "Spread LCL", "Spread UCL"))
        beside = self.chart_enabled("spread")
        panels = []
        for found in result.study.sources[:MOST_CHARTS]:
            name = found.source.name
            lines = [("UCL", "UCL", {"color": _RED}), ("LCL", "LCL", {"color": _RED}), ("CL", "CL", {"color": _GREEN})]
            if "Pooled UCL" in frame.columns and len(result.study.sources) > 1:
                lines += [(_("Pooled UCL"), "Pooled UCL", {"color": _GREY, "linestyle": "--"}),
                          (_("Pooled LCL"), "Pooled LCL", {"color": _GREY, "linestyle": "--"})]
            series = self._chart_series(table, name, "Value", lines, "Signal" if found.violations else "")
            if found.excluded.any():
                series.append(self._series(table, _("Left out"), "When", "Excluded",
                                           {"linestyle": "", "marker": "X", "markersize": 10.0, "color": "#000000"},
                                           name))
            panels.append(("Time Series", name, "", result.measure, series, location))
            if beside:
                chart = spc.dispersion(found, result.study.chart)
                lines = [("UCL", "Spread UCL", {"color": _RED}), ("LCL", "Spread LCL", {"color": _RED}),
                         ("CL", "Spread CL", {"color": _GREEN})]
                series = self._chart_series(table, name, "Spread", lines,
                                            "Spread signal" if chart.signal.any() else "")
                panels.append(("Time Series", f"{name} - {chart.kind}", "", chart.kind, series, spread))
        return panels

    @staticmethod
    def _scaled(options: Mapping[str, Any], frame: pd.DataFrame, columns: tuple[str, ...]) -> dict[str, Any]:
        """*options* with a y scale that holds *columns* of every machine."""
        shown = [c for c in columns if c in frame.columns]
        low, high = float(frame[shown].min().min()), float(frame[shown].max().max())
        margin = 0.08 * (high - low or 1.0)
        return {**options, "ylim": [low - margin, high + margin]}

    def _chart_series(self, table: str, machine: str, value: str, lines: list[tuple[str, str, dict[str, Any]]],
                      signal: str) -> list[tuple[Any, ...]]:
        """A machine's limit lines, its points, and the signals when it has any."""
        series = [self._series(table, label, "When", column, {**_LINE, **style}, machine)
                  for label, column, style in lines]
        series.append(self._series(table, machine, "When", value, {
            "linestyle": "-", "marker": "o", "markersize": 4.0, "color": _COLOURS[0], "show_in_legend": False},
            machine))
        if signal:
            series.append(self._series(table, _("Signals"), "When", signal,
                                       {"linestyle": "", "marker": "o", "markersize": 8.0, "color": _RED}, machine))
        return series

    def _comparison_panels(self, result: SpcResult, points: str, intervals: str) -> list[tuple[Any, ...]]:
        """The machines on one axis, then standardised, then their limits as intervals."""
        sources = result.study.sources
        options = self._options(result, points)
        panels: list[tuple[Any, ...]] = []

        def machines(y: str) -> list[tuple[Any, ...]]:
            return [self._series(points, found.source.name, "When", y,
                                 {"linestyle": "-", "linewidth": 0.8, "marker": "o", "markersize": 3.5,
                                  "color": _COLOURS[i % len(_COLOURS)]},
                                 found.source.name) for i, found in enumerate(sources)]

        def line(label: str, y: str, color: str) -> tuple[Any, ...]:
            return self._series(points, label, "When", y, {**_LINE, "color": color})

        if self.chart_enabled("overlaid") and len(sources) > 1:
            series = machines("Value")
            if result.study.global_limits:
                series += [line(_("Pooled UCL"), "Pooled UCL", _RED), line(_("Pooled LCL"), "Pooled LCL", _RED),
                           line(_("Pooled CL"), "Pooled CL", _GREEN)]
            panels.append(("Time Series", _("All machines, pooled limits"), "", result.measure, series, options))
        if self.chart_enabled("standardised") and len(sources) > 1:
            series = machines("Z") + [line("+", "Z upper", _RED), line("-", "Z lower", _RED),
                                      line("0", "Z zero", _GREEN)]
            panels.append(("Time Series", _("Each machine against its own limits"), "", _("sigmas"), series, options))
        if self.chart_enabled("intervals"):
            # The dashed reference line: the mean of all the values, not the forest plot's usual zero.
            grand = next(iter(result.study.global_limits.values()), sources[0].limits).center
            sql, roles = self.series_select(intervals, {"label": "Source", "estimate": "CL", "lower": "LCL",
                                                        "upper": "UCL"})
            panels.append(("Forest Plot", _("Centre and limits"), result.measure, "",
                           [(_("Limits"), sql, roles, {})], {"null_value": grand, "value_format": ".5g"}))
        return panels

    def build_charts_tab(self) -> QWidget | None:
        """The study draws figures of its own: a new figure, or none."""
        return self.build_charts_page(
            tuple(spec for spec in self.PARAMS if spec.tab == "charts"),
            destinations=(self.DEST_NEW_FIGURE, self.DEST_NONE), default_destination=self.DEST_NEW_FIGURE,
            on_change=self.inputs_changed)
