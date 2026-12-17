"""The "Matplotlib Examples" demos: the figures of dev/tools/make_gallery_project.py, one per covered example of
matplotlib's gallery on made-up data, a project for each section of the gallery."""
from __future__ import annotations

from functools import partial
from pathlib import Path

from dev.demo.catalogue import MATPLOTLIB_SECTIONS, matplotlib_demo_name
from dev.tools.make_gallery_project import build


def _build_section(section: str, title: str, directory: Path) -> Path:
    path = Path(directory) / f"{matplotlib_demo_name(title)}.dhub"
    build(path, section)
    return path


# One builder per section, named as app/data/demos.py asks for it: build_<section>.
for _section, _title, _preview in MATPLOTLIB_SECTIONS:
    globals()[f"build_{_section}"] = partial(_build_section, _section, _title)
