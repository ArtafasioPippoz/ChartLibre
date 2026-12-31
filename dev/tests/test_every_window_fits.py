"""Every window fits a laptop in the Windows style: 1280 x 720 (1920 x 1080 at 150 %) less the task bar and a title.

fit_to_screen shrinks a window to the screen, never below what its layout asks for: past that, OK and Cancel are under
the task bar, as the Query Builder's were.
"""
from __future__ import annotations

from collections.abc import Callable, Iterator
from pathlib import Path

import pandas as pd
import pytest
from PySide6.QtWidgets import QApplication, QComboBox, QStackedWidget, QTabWidget, QWidget

from app.data.sqlite_repo import SqliteRepo

WIDTH, HEIGHT = 1280, 640


@pytest.fixture(scope="module", autouse=True)
def windows_style() -> Iterator[None]:
    from app.styles.style import apply_platform_style

    app = QApplication.instance() or QApplication([])
    apply_platform_style(app, "fluent_win11")
    yield
    apply_platform_style(app)


@pytest.fixture
def repo(tmp_path: Path) -> Iterator[SqliteRepo]:
    built = SqliteRepo(db_path=tmp_path / "fits.dhub")
    built.import_dataframe(pd.DataFrame(
        {"group": list("aabb") * 5, "when": ["2026-01-01"] * 20, **{f"value {i}": range(20) for i in range(12)}}),
        table_name="t", normalize_columns=False)
    yield built
    built.close()


def _figure(repo: SqliteRepo) -> int:
    figure = int(repo.create_figure_descriptor(name="F"))
    repo.create_axis_descriptor(figure_id=figure, axis_index=0, chart_type="Scatter Plot", title="t", x_label="x",
                                y_label="y", options={})
    return figure


def _wizard(repo: SqliteRepo) -> QWidget:
    from app.dialogs.guided_wizard_dialog import GuidedWizardDialog
    from app.plugin_api.data_operations.table_profile import profile

    frame = repo.query_df('SELECT * FROM "t"')
    return GuidedWizardDialog("t", frame, profile("t", frame))


def _of(module: str, name: str, *arguments: object, **options: object) -> Callable[[SqliteRepo], QWidget]:
    """A builder of *module*'s window *name*; "repo" and "figure" stand for this test's own."""
    def build(repo: SqliteRepo) -> QWidget:
        import importlib

        own = {"repo": lambda: repo, "figure": lambda: _figure(repo)}
        filled = [own[a]() if isinstance(a, str) and a in own else a for a in arguments]
        return getattr(importlib.import_module(module), name)(*filled, **options)

    build.__name__ = name
    return build


WINDOWS = [
    _of("app.dialogs.chart_builder_window", "ChartBuilderWindow", "repo", table="t"),
    _of("app.dialogs.column_info_dialog", "ColumnInfoDialog", "repo", "t", "value 1"),
    _of("app.dialogs.connect_database_dialog", "ConnectDatabaseDialog"),
    _of("app.dialogs.create_chart_dialog", "NewPlotTabDialog", "repo", current_table="t"),
    _of("app.dialogs.credits_dialog", "CreditsDialog"),
    _of("app.dialogs.doe_dialog", "DOEExperimentDialog", "repo"),
    _of("app.dialogs.edit_mpl_styles_dialog", "MplStyleEditorDialog"),
    _of("app.dialogs.first_run_packs_dialog", "FirstRunPacksDialog"),
    _of("app.dialogs.function_trust_dialog", "FunctionTrustDialog",
        [{"name": f"f{i}", "category": "c", "source": "def f(x):\n    return x\n" * 9} for i in range(9)]),
    _wizard,
    _of("app.dialogs.icon_library_dialog", "IconLibraryDialog", "repo"),
    _of("app.dialogs.images_dialog", "ImagesDialog", "repo"),
    _of("app.dialogs.import_data_dialog", "_AddWebSourceDialog"),
    _of("app.dialogs.import_data_dialog", "ImportDataDialog", "repo"),
    _of("app.dialogs.operation_history_dialog", "OperationHistoryDialog", "repo", "t"),
    _of("app.dialogs.predict_dialog", "PredictDialog", "repo"),
    _of("app.dialogs.project_report_dialog", "ProjectReportDialog", "repo"),
    _of("app.dialogs.query_builder_dialog", "QueryBuilderDialog", "repo"),
    _of("app.dialogs.settings_dialog", "SettingsDialog"),
    _of("app.dialogs.table_editor_dialog", "TableEditorDialog", "repo", "t"),
    _of("app.dialogs.table_tools_dialogs", "GroupAggregateDialog", "repo", "t"),
    _of("app.dialogs.table_tools_dialogs", "ComputedColumnDialog", "repo", "t"),
    _of("app.dialogs.table_tools_dialogs", "FillMissingDialog", "value 1"),
    _of("app.dialogs.table_tools_dialogs", "DateToolDialog", "when", ["2026-01-01"]),
    _of("app.dialogs.table_tools_dialogs", "FindReplaceDialog", "group"),
    _of("app.dialogs.update_dialog", "UpdateDialog"),
    _of("app.dialogs.log_viewer_dialog", "LogViewerDialog", None),
    _of("app.widgets.function_helper_dialog", "FunctionHelperDialog"),
    _of("app.dialogs.cycler_editor_dialog", "CyclerEditorDialog"),
    _of("app.widgets.drop_down_controls.path_effect_dialog", "PathEffectDialog"),
]


def _needs(window: QWidget) -> tuple[int, int]:
    """The least size *window* can be, over every page of its tabs and stacks and every choice that changes them."""
    app = QApplication.instance()
    window.show()
    app.processEvents()
    widths, heights = [], []

    def note() -> None:
        app.processEvents()
        hint = window.minimumSizeHint().expandedTo(window.minimumSize())
        widths.append(hint.width())
        heights.append(hint.height())

    note()
    for pages in [*window.findChildren(QTabWidget), *window.findChildren(QStackedWidget)]:
        if isinstance(pages, QStackedWidget) and isinstance(pages.parentWidget(), QTabWidget):
            continue
        first = pages.currentIndex()
        for index in range(pages.count()):
            pages.setCurrentIndex(index)
            note()
        pages.setCurrentIndex(first)
    for combo in [c for c in (getattr(window, "_operation_combo", None),) if isinstance(c, QComboBox)]:
        for index in range(combo.count()):
            combo.setCurrentIndex(index)
            note()
    return max(widths), max(heights)


@pytest.mark.parametrize("build", WINDOWS, ids=lambda build: build.__name__.strip("_"))
def test_a_window_fits_a_laptop(qapp, repo: SqliteRepo, build) -> None:
    window = build(repo)
    try:
        width, height = _needs(window)
        assert width <= WIDTH and height <= HEIGHT, f"needs {width} x {height}"
    finally:
        window.close()


def test_the_query_builder_s_forms_scroll_and_are_never_cut(qapp, repo: SqliteRepo) -> None:
    """The form scrolls on a laptop and is whole on a larger screen, always as wide as its column; Write SQL shows."""
    from PySide6.QtWidgets import QPushButton

    from app.dialogs.query_builder_dialog import QueryBuilderDialog

    window = QueryBuilderDialog(repo)
    try:
        window.show()
        write = next(b for b in window.findChildren(QPushButton) if b.text() == "Write SQL")
        for height in (HEIGHT, 900):
            window.setFixedHeight(height)
            for index in range(window._operation_combo.count()):
                window._operation_combo.setCurrentIndex(index)
                for _turn in range(6):
                    qapp.processEvents()
                name = window._operation_combo.currentText()
                view, form = window._operation_scroll.viewport(), window._operation_stack
                assert form.width() <= view.width(), f"{name} at {height}: {form.width()} > {view.width()}"
                assert write.mapTo(window, write.rect().bottomLeft()).y() < height, name
                if height == 900:
                    assert form.height() <= view.height(), f"{name}: {form.height()} > {view.height()}"
    finally:
        window.close()


def _operations() -> list[type]:
    from _operations import operation_modules
    from app.plugin_api.data_operations.dialog_base import DataOperationDialogBase

    return [value for module in operation_modules(packages=True) for value in vars(module).values()
            if isinstance(value, type) and issubclass(value, DataOperationDialogBase)
            and value.__module__ == module.__name__]


@pytest.mark.parametrize("operation", _operations(), ids=lambda cls: cls.__name__)
def test_a_data_operation_fits_a_laptop(qapp, repo: SqliteRepo, operation) -> None:
    window = operation(repo=repo, figure_id=_figure(repo), parent=None)
    try:
        width, height = _needs(window)
        assert width <= WIDTH and height <= HEIGHT, f"needs {width} x {height}"
    finally:
        window.close()


def test_the_main_window_fits_a_laptop(qapp, repo: SqliteRepo) -> None:
    from app.main_window.main_window import MainWindow

    window = MainWindow(repo=repo, db_path=Path(str(repo.db_path)))
    try:
        hint = window.minimumSizeHint().expandedTo(window.minimumSize())
        assert hint.width() <= WIDTH and hint.height() <= HEIGHT, f"needs {hint.width()} x {hint.height()}"
    finally:
        window.close()
