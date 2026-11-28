"""dev/plans/axis_layout_map_plan.txt, step A: a preset and a grid change are each one Undo step, a grid or a span
larger than six is kept, and axes that share a scale still share it after one is moved or deleted."""
from __future__ import annotations

import time

import pytest
from matplotlib.figure import Figure

from app.data import figure_templates
from app.data.sqlite_repo import SqliteRepo
from app.main_window.main_window import MainWindow
from app.plugin_api.charts import layout_presets
from app.plugin_api.charts.render_figure import render_figure_from_descriptor


def _spin(qapp, seconds: float) -> None:
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        qapp.processEvents()
        time.sleep(0.005)


def _figure(repo: SqliteRepo, axes: int, shared: str = "") -> tuple[int, list[int]]:
    """A figure of *axes* stacked axes, named A, B...; those named in *shared* have "share x" on."""
    figure_id = repo.create_figure_descriptor(name="layout")
    repo.set_figure_grid(figure_id, nrows=axes, ncols=1)
    ids = [repo.create_axis_descriptor(figure_id=figure_id, axis_index=index, chart_type="Scatter Plot",
                                       title=name, x_label="", y_label="",
                                       options={"sharex": True} if name in shared else {})
           for index, name in enumerate("ABCDEFGH"[:axes])]
    return figure_id, ids


def _sharing(repo: SqliteRepo, figure_id: int) -> set[str]:
    """The groups of two or more axes drawn on one x scale, as {"AB", ...}."""
    figure = Figure()
    descriptor = repo.load_figure_descriptor(figure_id)
    assert descriptor is not None
    render_figure_from_descriptor(figure=figure, descriptor=descriptor, repo=repo)
    names = {int(axis.id): str(axis.title) for axis in descriptor.axes}
    by_name = {names[ax._chartlibre_axis_id]: ax for ax in figure.axes}  # pyright: ignore[reportAttributeAccessIssue]
    groups = set()
    for ax in by_name.values():
        group = "".join(sorted(name for name, other in by_name.items() if ax.get_shared_x_axes().joined(ax, other)))
        if len(group) > 1:
            groups.add(group)
    return groups


@pytest.fixture
def repo(tmp_path):
    repository = SqliteRepo(db_path=tmp_path / "layout.dhub")
    yield repository
    repository.close()


@pytest.fixture
def window(qapp, repo, tmp_path):
    """A shown window with the Chart properties of a three-axis figure open."""
    _figure(repo, 3)
    main = MainWindow(repo, tmp_path / "layout.dhub")
    main.resize(1200, 700)
    main.show()
    main._left_panel.select("chart_properties")
    _spin(qapp, 0.6)
    yield main
    main.close()


def _grid(repo: SqliteRepo, figure_id: int) -> tuple[int, int]:
    descriptor = repo.load_figure_descriptor(figure_id)
    assert descriptor is not None
    return int(descriptor.nrows), int(descriptor.ncols)


# 1 and 2: Undo ----------------------------------------------------------------------------------------------------
def test_each_preset_is_one_undo_step(qapp, repo, window) -> None:
    figure_id = window._properties_figure_id
    window._on_layout_preset_requested(layout_presets.SIDE_BY_SIDE_SHARED_Y)
    window._on_layout_preset_requested(layout_presets.MAIN_AND_SECONDARY)  # at once: still a step of its own
    assert _grid(repo, figure_id) == (2, 2)
    repo.undo_last()
    assert _grid(repo, figure_id) == (1, 3)
    repo.undo_last()
    assert _grid(repo, figure_id) == (3, 1)


def test_one_undo_brings_the_old_grid_back(qapp, repo, window) -> None:
    figure_id = window._properties_figure_id
    panel = window._figure_widget
    panel._apply_all()  # the figure's options stored once, as after any first edit
    _spin(qapp, 0.6)
    window._last_snapshot_label = ""
    before = len(repo.undo_entries())
    panel._ncols_combo.setCurrentIndex(panel._ncols_combo.findData(2))
    panel._apply_all()
    _spin(qapp, 0.6)
    assert _grid(repo, figure_id) == (3, 2)
    assert len(repo.undo_entries()) == before + 1
    repo.undo_last()
    assert _grid(repo, figure_id) == (3, 1)


# 3: larger than six -----------------------------------------------------------------------------------------------
def test_a_grid_of_more_than_six_rows_is_shown_and_kept(qapp, repo) -> None:
    from app.widgets.chart_properties.figure_properties import FigurePropertiesWidget

    figure_id, _ids = _figure(repo, 8)
    panel = FigurePropertiesWidget(None)
    sent: list[dict] = []
    panel.figure_options_requested.connect(sent.append)
    panel.set_connected_figure(repo, figure_id, Figure())
    assert panel._nrows_combo.currentData() == 8
    panel._apply_all()
    assert sent[-1]["nrows"] == 8 and sent[-1]["ncols"] == 1


def test_a_span_of_more_than_six_cells_is_shown_and_kept(qapp) -> None:
    from app.widgets.chart_properties.axis_properties import AxisPropertiesWidget

    page = AxisPropertiesWidget()
    page._load_extended_axis_options({"col_span": 7})
    assert page._extended_axis_options_payload()["col_span"] == 7
    page._load_extended_axis_options({})
    assert page._col_span_spin.value() == 1


# 4: sharing follows the axes --------------------------------------------------------------------------------------
def test_a_sharing_axis_moved_first_keeps_the_old_first_one(repo) -> None:
    figure_id, (a, b, _c) = _figure(repo, 3, shared="BC")
    assert _sharing(repo, figure_id) == {"ABC"}
    repo.swap_axis_indexes(figure_id=figure_id, first_axis_id=a, second_axis_id=b)
    assert _sharing(repo, figure_id) == {"ABC"}


def test_an_axis_that_shares_nothing_stays_alone_when_moved_first(repo) -> None:
    figure_id, (a, _b, c) = _figure(repo, 3, shared="B")
    repo.swap_axis_indexes(figure_id=figure_id, first_axis_id=a, second_axis_id=c)
    assert _sharing(repo, figure_id) == {"AB"}
    repo.swap_axis_indexes(figure_id=figure_id, first_axis_id=a, second_axis_id=c)  # and back
    assert _sharing(repo, figure_id) == {"AB"}


def test_true_means_the_first_axis_even_when_another_has_id_one(repo) -> None:
    figure_id, (a, b, c) = _figure(repo, 3)
    assert a == 1
    repo.swap_axis_indexes(figure_id=figure_id, first_axis_id=a, second_axis_id=b)  # B A C
    repo.set_axis_options(c, {"sharex": True})
    assert _sharing(repo, figure_id) == {"BC"}


def test_deleting_the_first_axis_leaves_the_others_sharing_among_themselves(repo) -> None:
    figure_id, (a, b, c, d) = _figure(repo, 4, shared="BC")
    repo.swap_axis_indexes(figure_id=figure_id, first_axis_id=b, second_axis_id=d)  # A D C B
    repo.delete_axis(a)  # D, which shares nothing, is now the first
    assert _sharing(repo, figure_id) == {"BC"}
    repo.delete_axis(c)
    assert _sharing(repo, figure_id) == set()


def test_the_axis_page_checks_and_unchecks_a_group_that_is_not_the_first_axis(qapp, repo, window) -> None:
    figure_id, (a, b, c, d) = _figure(repo, 4, shared="BC")
    repo.swap_axis_indexes(figure_id=figure_id, first_axis_id=a, second_axis_id=d)
    repo.delete_axis(a)  # D B C: the group does not hold the first axis
    assert _sharing(repo, figure_id) == {"BC"}
    window._properties_figure_id = figure_id

    def check(axis_id: int, on: bool) -> None:
        window._on_axis_options_requested({"axis_id": axis_id, "sharex": on})

    check(b, True)  # an edit of the same axis with the box as it is changes nothing
    assert _sharing(repo, figure_id) == {"BC"}
    check(d, True)  # joins the group there is
    assert _sharing(repo, figure_id) == {"BCD"}
    check(d, False)  # the first axis leaves it
    assert _sharing(repo, figure_id) == {"BC"}


def test_a_template_keeps_a_group_that_is_not_the_first_axis(repo) -> None:
    figure_id, (a, _b, c) = _figure(repo, 3, shared="B")
    repo.swap_axis_indexes(figure_id=figure_id, first_axis_id=a, second_axis_id=c)  # C B A
    descriptor = repo.load_figure_descriptor(figure_id)
    assert descriptor is not None
    template = figure_templates.to_template(descriptor, "shared")
    target, _ids = _figure(repo, 3)
    figure_templates.apply_template(repo, target, template)
    assert len(_sharing(repo, target)) == 1 and len(next(iter(_sharing(repo, target)))) == 2
    descriptor = repo.load_figure_descriptor(target)
    assert descriptor is not None
    shared = [index for index, axis in enumerate(descriptor.axes) if (axis.options or {}).get("sharex")]
    assert shared == [1, 2]
