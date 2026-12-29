"""A colour cycle of RGB tuples survives the style editor's table (issue #7: "invalid RGBA argument")."""
from __future__ import annotations

import cycler
import numpy as np
from matplotlib.colors import to_rgba

from app.dialogs import edit_mpl_styles_dialog as editor


def test_a_cycler_of_rgb_tuples_is_written_as_hex_and_read_back() -> None:
    original = cycler.cycler("color", [(0.12, 0.47, 0.71), (1.0, 0.5, 0.05, 0.5)])
    text = editor._to_table_str(original)
    assert "(" not in text.split("[", 1)[1]  # no tuple left inside the list
    restored = editor._parse_cycler_text(text)
    assert restored is not None
    colours = [entry["color"] for entry in restored]
    got = np.array([to_rgba(c) for c in colours])
    want = np.array([to_rgba((0.12, 0.47, 0.71)), to_rgba((1.0, 0.5, 0.05, 0.5))])
    np.testing.assert_allclose(got, want, atol=0.01)


def test_a_table_string_that_already_holds_tuples_is_read_too() -> None:
    """Styles saved before the fix hold "(r, g, b)" strings."""
    restored = editor._parse_cycler_text("cycler('color', ['(0.12, 0.47, 0.71)', '1f77b4', 'red'])")
    assert restored is not None
    for entry in restored:
        to_rgba(entry["color"])  # raises "Invalid RGBA argument" if unreadable


def test_ordinary_hex_cyclers_are_unchanged() -> None:
    text = editor._to_table_str(cycler.cycler("color", ["#1f77b4", "#ff7f0e"]))
    assert text == "cycler('color', ['1f77b4', 'ff7f0e'])"
    restored = editor._parse_cycler_text(text)
    assert [e["color"] for e in restored] == ["#1f77b4", "#ff7f0e"]


def test_text_that_is_not_a_cycler_gives_none() -> None:
    assert editor._parse_cycler_text("cycler(") is None


# --- Cyclers of more than one property, numbers, the keyword form (dev/plans/cycler_editor_plan.txt, step 1) ---

from pathlib import Path

import matplotlib as mpl
import pytest

_STYLES = sorted((Path(__file__).resolve().parents[2] / "app" / "mplstyles").rglob("*.mplstyle"))


def _same_cycle(got: cycler.Cycler, want: cycler.Cycler) -> None:
    assert set(got.keys) == set(want.keys)
    got_by, want_by = got.by_key(), want.by_key()
    for prop, values in want_by.items():
        if prop == "color":
            np.testing.assert_allclose([to_rgba(c) for c in got_by[prop]], [to_rgba(c) for c in values], atol=0.01)
        else:
            assert list(got_by[prop]) == list(values)


@pytest.mark.parametrize("path", [p for p in _STYLES if "prop_cycle" in p.read_text(encoding="utf-8")],
                         ids=lambda p: p.stem)
def test_every_shipped_cycle_reads_back_from_the_table(path: Path) -> None:
    original = mpl.rc_params_from_file(str(path), use_default_template=False)["axes.prop_cycle"]
    restored = editor._parse_cycler_text(editor._to_table_str(original))
    assert restored is not None
    _same_cycle(restored, original)


def test_a_colour_and_a_line_style_are_written_colour_first_and_read_back() -> None:
    original = cycler.cycler("linestyle", ["-", "--"]) + cycler.cycler("color", ["#000000", "#d55e00"])
    text = editor._to_table_str(original)
    assert text.startswith("cycler('color'")
    restored = editor._parse_cycler_text(text)
    assert restored is not None
    _same_cycle(restored, original)


def test_numbers_stay_numbers() -> None:
    text = editor._to_table_str(cycler.cycler("linewidth", [1.0, 2.5]))
    assert text == "cycler('linewidth', [1.0, 2.5])"
    restored = editor._parse_cycler_text(text)
    assert restored is not None and restored.by_key()["linewidth"] == [1.0, 2.5]


def test_the_keyword_form_and_a_product_are_read() -> None:
    restored = editor._parse_cycler_text("cycler(color=['red', 'blue'], marker=['o', 's'])")
    assert restored is not None and set(restored.keys) == {"color", "marker"} and len(restored) == 2
    product = editor._parse_cycler_text("cycler('color', ['red', 'blue']) * cycler('marker', ['o', 's', '^'])")
    assert product is not None and len(product) == 6


@pytest.mark.parametrize("text", ["cycler('color')", "cycler('color', [])", "print(1)", "cycler('color', [x])"])
def test_what_is_not_a_cycler_gives_none(text: str) -> None:
    assert editor._parse_cycler_text(text) is None


def test_an_unreadable_cycle_loses_only_its_own_key(qapp) -> None:
    """Before, it emptied the whole style: the preview, Save and Apply lost every changed parameter."""
    dialog = editor.MplStyleEditorDialog()
    try:
        dialog._load_dict_into_table({"axes.prop_cycle": "cycler('color', ['red'", "lines.linewidth": "3"})
        valid, invalid = dialog._collect_overrides()
        assert valid.get("lines.linewidth") == 3
        assert [key for key, *_ in invalid] == ["axes.prop_cycle"]
    finally:
        dialog.close()
        dialog.deleteLater()
