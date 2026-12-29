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


def test_every_name_is_there_in_a_fresh_copy(tmp_path) -> None:
    """In a copy of the repository's files alone: a folder left empty by a move is not in it, and its names go too."""
    import shutil
    import subprocess
    import sys

    listed = subprocess.run(["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard", "app", "config.json"],
                            cwd=ROOT, capture_output=True, text=True)
    if listed.returncode:
        pytest.skip("not a git checkout")
    for name in filter(None, listed.stdout.split("\0")):
        if name.endswith((".py", ".json")) and (ROOT / name).is_file():
            (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(ROOT / name, tmp_path / name)
    script = ("import importlib, app; from app.utils.interface import MODULES; print(app.__file__);"
              "[importlib.import_module(name) for name in MODULES]")
    done = subprocess.run([sys.executable, "-B", "-c", script], cwd=tmp_path, capture_output=True, text=True)
    assert done.returncode == 0, done.stderr[-1500:]
    assert Path(done.stdout.splitlines()[0]).is_relative_to(tmp_path.resolve())
