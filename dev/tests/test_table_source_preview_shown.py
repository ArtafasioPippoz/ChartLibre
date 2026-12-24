"""A Preview on a table's columns shows the figure it was drawn on (Same figure / Same axis)."""
from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from app.data.sqlite_repo import SqliteRepo
from app.data_operations.smoothing_dialog import SeriesSmoothingDialog


@pytest.fixture
def figure_id(repo: SqliteRepo) -> int:
    t = np.linspace(0.0, 12.0, 60)
    repo.import_dataframe(pd.DataFrame({"t": t, "a": np.sin(t)}), table_name="sig", normalize_columns=False)
    figure = int(repo.create_figure_descriptor(name="f"))
    axis = int(repo.create_axis_descriptor(figure_id=figure, axis_index=0, chart_type="Scatter Plot",
                                           title="t", x_label="t", y_label="y", options={}))
    repo.create_series_descriptor(axis_id=axis, series_index=0, name="a", sql_query="SELECT t AS x, a AS y FROM sig",
                                  roles={"x": "x", "y": "y"}, style={})
    return figure


def test_the_table_figure_is_announced(qapp, repo: SqliteRepo, figure_id: int) -> None:
    dialog = SeriesSmoothingDialog(repo=repo, figure_id=figure_id, parent=None)
    shown: list[int] = []
    dialog.preview_drawn.connect(shown.append)
    dialog.source_table_radio.setChecked(True)
    dialog.table_source.set_spec("sig", "t", ["a"])
    assert dialog._table_figure_id is not None
    assert shown and shown[-1] == dialog._table_figure_id


@pytest.mark.parametrize("previewed", [False, True])
def test_the_report_goes_under_the_chart_of_the_table_not_under_the_one_that_was_open(
    qapp, repo: SqliteRepo, figure_id: int, monkeypatch, previewed: bool,
) -> None:
    from app.main_window import main_window

    opened: list[SeriesSmoothingDialog] = []

    def press_ok(dialog) -> int:
        opened.append(dialog)
        if previewed:
            assert dialog.preview()
        applied: list[bool] = []
        dialog.apply(then=applied.append)
        assert applied == [True]
        return 1

    monkeypatch.setattr(SeriesSmoothingDialog, "exec", press_ok)
    monkeypatch.setattr(main_window, "set_last_database", lambda _path: None)
    window = main_window.MainWindow(repo, repo.db_path)
    try:
        def notes() -> dict[int, str]:
            panels = [window._tabs.widget(index) for index in range(window._tabs.count())]
            return {int(panel.figure_id): panel.notes_html() for panel in panels}

        window._open_data_operation(SeriesSmoothingDialog, table_roles=("sig", {"time": ["t"], "response": ["a"]}))
        shown = int(window._current_chart_panel().figure_id)
        assert shown != figure_id and notes()[figure_id] == ""
        assert notes()[shown].count("<h3") == 1
        # On the open chart's own series, that chart says it.
        window._reload_tabs(select_figure_id=figure_id)
        window._open_data_operation(SeriesSmoothingDialog, settings={})
        assert not opened[-1].reads_table() and notes()[figure_id].count("<h3") == 1
    finally:
        window.close()
