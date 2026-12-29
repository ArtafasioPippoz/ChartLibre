"""ChartLibre's look, controls and logger are the libreui package, connected to its settings (app.utils.interface)."""
from __future__ import annotations

import importlib
from pathlib import Path

import libreui
import pytest

from app.utils import interface

ROOT = Path(__file__).resolve().parents[2]


@pytest.mark.parametrize("name", sorted(interface.MODULES))
def test_the_name_is_the_packages_own_module(name: str) -> None:
    module = importlib.import_module(name)
    assert module is importlib.import_module(interface.MODULES[name])
    assert module.__spec__.name == interface.MODULES[name]
    # A file of that name here would never be read: the package's comes first.
    assert not (ROOT / (name.replace(".", "/") + ".py")).exists()


def test_the_package_reads_chartlibres_catalogue_and_drawings() -> None:
    from app import SVG
    from app.styles.catalogue import action
    from app.utils import config
    from libreui import SVG as shared
    from libreui import config as package_config

    assert package_config.get_section("actions") is config.get_section("actions")
    assert action("new").text == config.get_section("actions")["new"]["text"]
    assert shared.MAC_SYMBOLS == SVG.MAC_SYMBOLS and set(SVG.ACTIONS) <= set(shared.ACTIONS)


def test_the_installed_package_is_at_least_the_one_required() -> None:
    required = next(line for line in (ROOT / "requirements.txt").read_text(encoding="utf-8").splitlines()
                    if line.startswith("libreui @"))
    tag = required.rsplit("/v", 1)[1].removesuffix(".tar.gz")
    assert tuple(map(int, libreui.__version__.split("."))) >= tuple(map(int, tag.split(".")))
