"""The axis' settings show a renderer's own Options beside its Kwargs, and write only those changed."""
from __future__ import annotations

from typing import Any

import pytest

from app.data.sqlite_repo import SqliteRepo
from app.scanners.axis_renderer_scanner import get_renderer, import_class_from_file
from app.widgets.chart_properties.axis_properties import AxisPropertiesWidget
from app.widgets.dictionary_editor import DictEditorPanel
from dev.tests._figure_factory import SHOWCASE_CHART_TYPES


@pytest.mark.parametrize("chart", SHOWCASE_CHART_TYPES)
def test_every_charts_options_can_be_shown(qapp: Any, chart: str) -> None:
    renderer = import_class_from_file(get_renderer(chart))
    editor = DictEditorPanel({**renderer.Kwargs, **renderer.Options}, None)
    assert set(editor.get_values()) == set(renderer.Kwargs) | set(renderer.Options)


def test_only_an_option_changed_is_written(qapp: Any, tmp_path) -> None:
    repo = SqliteRepo(db_path=tmp_path / "o.dhub")
    try:
        figure_id = repo.create_figure_descriptor(name="f", nrows=1, ncols=1, options={})
        axis_id = repo.create_axis_descriptor(figure_id=figure_id, axis_index=0, chart_type="3D Line Plot", title="",
                                              x_label="", y_label="", options={"projection": "3d"})
        widget = AxisPropertiesWidget()
        widget.set_connected_figure(repo, figure_id, None)
        widget.rebuild_kwargs_editor(axis_id)
        editor = widget._kwargs_editor
        assert editor is not None and "fill" in editor.config
        assert "fill" not in widget.clean_kwargs() and "elev" not in widget.clean_kwargs()
        editor.set_values({**editor.get_values(), "fill": "under"})
        written = widget.clean_kwargs()
        assert written["fill"] == "under" and "fill_to" not in written
    finally:
        repo.close()
