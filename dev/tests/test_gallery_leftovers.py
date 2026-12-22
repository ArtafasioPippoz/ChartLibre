"""A surface played by a column, and a picture faded by a second matrix (matplotlib gallery, the last points)."""
from __future__ import annotations

import numpy as np
import pandas as pd
from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.figure import Figure

from app.charts.image_plot import ImagePlotAxisRenderer
from app.data.sqlite_repo import SqliteRepo
from app.plugin_api.charts import animation as anim
from app.plugin_api.charts.base import SeriesData
from app.plugin_api.charts.render_figure import render_figure_from_descriptor


def _figure() -> Figure:
    figure = Figure()
    FigureCanvasAgg(figure)
    return figure


def test_a_surface_played_by_a_column_rests_on_its_first_frame_and_keeps_z(tmp_path) -> None:
    grid = np.linspace(0.0, 1.0, 5)
    x, y = [c.ravel() for c in np.meshgrid(grid, grid)]
    rows = pd.concat([pd.DataFrame({"x": x, "y": y, "z": scale * (x + y), "phase": scale}) for scale in (1, 3)])
    repo = SqliteRepo(db_path=tmp_path / "wave.dhub")
    try:
        repo.import_dataframe(rows, table_name="wave", normalize_columns=False)
        figure_id = repo.create_figure_descriptor(name="wave", nrows=1, ncols=1,
                                                  options={"animation": {"column": "phase"}})
        axis_id = repo.create_axis_descriptor(figure_id=figure_id, axis_index=0, chart_type="Surface Plot", title="",
                                              x_label="", y_label="", options={"projection": "3d"})
        repo.create_series_descriptor(axis_id=axis_id, series_index=0, name="s", sql_query="SELECT x, y, z FROM wave",
                                      roles={"x": "x", "y": "y", "z": "z"}, style={})
        descriptor = repo.load_figure_descriptor(figure_id)
        figure = _figure()
        render_figure_from_descriptor(figure=figure, descriptor=descriptor, repo=repo)
        assert figure.axes[0].collections  # not the empty axes of a grid given twice
        settings = anim.AnimationSettings.from_options(descriptor.options)
        limits = anim._family_limits(figure, descriptor, repo, settings, anim.frames(repo, descriptor, settings))
        assert len(limits[0]) == 3 and limits[0][2][1] >= 6.0
    finally:
        repo.close()


def _series(name: str, matrix: np.ndarray) -> SeriesData:
    return SeriesData(name=name, df=pd.DataFrame(matrix, columns=list("abc")[:matrix.shape[1]]), roles={}, style={})


def test_the_second_series_is_the_opacity_of_the_picture() -> None:
    ax = _figure().add_subplot()
    picture = np.arange(6.0).reshape(2, 3)
    weights = np.array([[0.0, 5.0, 10.0], [10.0, 5.0, 0.0]])
    ImagePlotAxisRenderer().render_axis(ax, [_series("p", picture), _series("w", weights)], {"colorbar": False})
    assert len(ax.images) == 1
    np.testing.assert_allclose(ax.images[0].get_alpha(), (weights / 10)[::-1])


def test_an_opacity_of_another_size_is_left_out() -> None:
    ax = _figure().add_subplot()
    ImagePlotAxisRenderer().render_axis(ax, [_series("p", np.ones((2, 3))), _series("w", np.ones((3, 2)))],
                                        {"colorbar": False})
    assert len(ax.images) == 1 and ax.images[0].get_alpha() is None
