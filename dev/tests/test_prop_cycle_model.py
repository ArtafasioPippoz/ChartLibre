"""The cycler editor's model, CycleSpec: the cycle as a table, without Qt (dev/plans/cycler_editor_plan.txt, step 2)."""
from __future__ import annotations

import cycler
import pytest
from matplotlib.colors import to_hex

from app.styles.prop_cycle import CycleSpec, colormap_colors


def _journal() -> CycleSpec:
    spec = CycleSpec.from_text("cycler('color', ['000000', 'D55E00']) + cycler('linestyle', ['-', '--'])")
    assert spec is not None
    return spec


def test_a_text_is_a_table_and_back() -> None:
    spec = _journal()
    assert spec.properties == ["color", "linestyle"] and len(spec) == 2
    assert spec.value(1, "linestyle") == "--"
    assert spec.to_text() == "cycler('color', ['000000', 'D55E00']) + cycler('linestyle', ['-', '--'])"
    assert spec.error() is None


def test_a_product_is_written_out_step_by_step() -> None:
    spec = CycleSpec.from_cycler(cycler.cycler(color=["red", "blue"]) * cycler.cycler(marker=["o", "s"]))
    assert len(spec) == 4
    assert [spec.value(i, "marker") for i in range(4)] == ["o", "s", "o", "s"]


def test_text_that_is_not_a_cycle_gives_none() -> None:
    assert CycleSpec.from_text("cycler(") is None


def test_a_new_step_differs_from_the_ones_before() -> None:
    spec = _journal()
    at = spec.insert_step()
    assert at == 2 and len(spec) == 3
    assert to_hex(str(spec.value(2, "color"))) not in {"#000000", "#d55e00"}
    assert spec.value(2, "linestyle") == "-."


def test_a_step_inserted_in_the_middle_and_moved() -> None:
    spec = _journal()
    spec.insert_step(0)
    assert spec.value(1, "color") == "#000000"
    spec.move_step(0, 2)
    assert [spec.value(i, "color") for i in range(2)] == ["#000000", "#D55E00"]


def test_the_last_step_and_the_last_property_stay() -> None:
    spec = CycleSpec.from_text("cycler('color', ['red'])")
    assert spec is not None
    spec.remove_step(0)
    spec.remove_property("color")
    assert len(spec) == 1 and spec.properties == ["color"]


def test_a_property_added_fills_every_step_and_is_taken_away() -> None:
    spec = _journal()
    spec.add_property("marker")
    spec.add_property("linewidth")
    assert spec.columns["marker"] == ["o", "s"] and spec.columns["linewidth"] == [1.5, 1.5]
    assert spec.error() is None
    spec.remove_property("linestyle")
    assert spec.properties == ["color", "marker", "linewidth"]


def test_colours_from_a_colormap_set_the_length_of_the_cycle() -> None:
    spec = _journal()
    colors = colormap_colors("viridis", 5)
    assert len(colors) == 5 and colors[0] == to_hex("#440154")
    spec.set_colors(colors)
    assert len(spec) == 5
    assert spec.columns["linestyle"] == ["-", "--", "-", "--", "-"]


def test_a_qualitative_map_gives_its_own_colours() -> None:
    assert colormap_colors("tab10", 3) == ["#1f77b4", "#ff7f0e", "#2ca02c"]


@pytest.mark.parametrize("text", ["cycler('colour', ['red'])", "cycler('linestyle', ['zigzag'])"])
def test_what_matplotlib_refuses_is_said(text: str) -> None:
    spec = CycleSpec.from_text(text)
    assert spec is not None and spec.error()
