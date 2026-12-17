"""The gallery project (dev/tools/make_gallery_project.py): every covered or partly covered example has its
figure, and every figure draws with no error and no warning."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))


def test_every_covered_example_draws(qapp, tmp_path) -> None:
    import make_gallery_project as gallery

    path = tmp_path / "gallery.dhub"
    made = gallery.build(path)
    assert [example for _id, example in made] == [row["example"] for row in gallery.rows_of_coverage()]
    assert gallery.draw(path, made, None) == {}


def test_one_demo_for_each_section_of_the_gallery() -> None:
    import make_gallery_project as gallery

    from dev.demo.catalogue import MATPLOTLIB_SECTIONS

    assert {section for section, _title, _preview in MATPLOTLIB_SECTIONS} == {
        row["section"] for row in gallery.rows_of_coverage()}
