"""The manual's appendix on matplotlib's gallery, written from dev/plans/matplotlib_gallery_coverage.csv.

    python -m dev.manual.make_gallery_table      # app/docs/manual/sections/gallery.typ
"""
from __future__ import annotations

import csv
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
COVERAGE = ROOT / "dev" / "plans" / "matplotlib_gallery_coverage.csv"
OUTPUT = ROOT / "app" / "docs" / "manual" / "sections" / "gallery.typ"

SECTIONS: dict[str, str] = {
    "lines_bars_and_markers": "Lines, bars and markers", "images_contours_and_fields": "Images, contours and fields",
    "statistics": "Statistics", "pie_and_polar_charts": "Pie and polar charts", "scales": "Scales",
    "text_labels_and_annotations": "Text, labels and annotations", "shapes_and_collections": "Shapes and collections",
    "specialty_plots": "Specialty plots", "mplot3d": "3D plots",
}
STATUS: dict[str, str] = {"covered": "yes", "partly": "in part", "missing": "no", "left out": "left out"}


def _text(value: str) -> str:
    """A Typst string: nothing in it is read as markup."""
    return '"' + value.replace("\\", "\\\\").replace('"', '\\"') + '"'


def table() -> str:
    with COVERAGE.open(newline="", encoding="utf-8") as handle:
        rows = [row for row in csv.DictReader(handle) if row["section"] != "section"]
    lines = [
        "// Written by dev/manual/make_gallery_table.py: edit the .csv it reads, not this file.",
        '#import "helpers.typ": *', "",
        "= Matplotlib's gallery in ChartLibre <gallery>", "",
        "The examples of Matplotlib's gallery (#link(\"https://matplotlib.org/stable/gallery/\")[matplotlib.org/stable/gallery])",
        "and how each is made in ChartLibre. The demos of the category *Matplotlib Examples* (#emph[File > Demo]) hold a",
        "figure for every example marked #emph[yes] or #emph[in part], on made-up data. #emph[Left out] is for examples",
        "about the programming interface or about windows, which have nothing to draw.", "",
    ]
    count = Counter(row["status"] for row in rows)
    lines += ["#table(columns: 5, stroke: 0.4pt + rgb(\"#d0d0d6\"), inset: 4pt,",
              "  fill: (_, row) => if row == 0 { rgb(\"#eef3fb\") },",
              "  table.header([*Gallery section*], [*Yes*], [*In part*], [*No*], [*Left out*]),"]
    for section, title in SECTIONS.items():
        own = Counter(row["status"] for row in rows if row["section"] == section)
        lines.append("  " + ", ".join([_text(title), *(_text(str(own[key])) for key in STATUS)]) + ",")
    lines += ["  " + ", ".join(["[*All*]", *(f"[*{count[key]}*]" for key in STATUS)]) + ",", ")", "",
              "#[", "#set text(size: 7.6pt)", "#set par(justify: false)", ""]
    for section, title in SECTIONS.items():
        lines += [f"== {title}", "", "#table(columns: (1.5fr, 0.5fr, 1.6fr, 1.7fr), stroke: 0.4pt + rgb(\"#d0d0d6\"), inset: 3pt,",
                  "  fill: (_, row) => if row == 0 { rgb(\"#eef3fb\") },",
                  "  table.header([*Example*], [*Done*], [*In ChartLibre*], [*Missing or note*]),"]
        for row in rows:
            if row["section"] == section:
                lines.append("  " + ", ".join(_text(value) for value in (
                    row["example"], STATUS[row["status"]], row["chartlibre"], row["what is missing"])) + ",")
        lines += [")", ""]
    return "\n".join([*lines, "]", ""])


def main() -> None:
    OUTPUT.write_text(table(), encoding="utf-8")
    print(OUTPUT)


if __name__ == "__main__":
    main()
