"""The Windows portable version keeps everything in its own folder, and finds its projects again on another
drive letter."""
from __future__ import annotations

from pathlib import Path

import pytest

from app.utils import config


def _packaged(root: Path, *, setup: bool = False) -> Path:
    (root / ".python").mkdir(parents=True)
    if setup:
        (root / "unins000.exe").write_bytes(b"")
    return root


def test_only_the_unzipped_windows_package_is_portable(tmp_path: Path) -> None:
    assert config.is_portable(_packaged(tmp_path / "zip"), system="win32")
    assert not config.is_portable(_packaged(tmp_path / "setup", setup=True), system="win32")
    assert not config.is_portable(_packaged(tmp_path / "mac"), system="darwin")
    source = tmp_path / "source"
    source.mkdir()
    (source / "requirements.txt").write_text("")
    assert not config.is_portable(source, system="win32")


@pytest.fixture
def portable(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    root = tmp_path / "E" / "ChartLibre"
    root.mkdir(parents=True)
    monkeypatch.setattr(config, "APP_ROOT", root)
    monkeypatch.setattr(config, "is_portable", lambda root=None, system="": True)
    monkeypatch.setattr(config, "USER_CONFIG_PATH", root / "user.json")
    return root


def test_the_cache_and_new_projects_stay_in_the_folder(portable: Path) -> None:
    from app.utils.startup import _new_database_path

    assert config.user_cache_dir() == portable / ".cache"
    assert config.projects_dir() == portable / "user" / "projects" and (portable / "user" / "projects").is_dir()
    assert _new_database_path().parent == portable / "user" / "projects"


def test_projects_inside_are_remembered_relative_to_the_folder(portable: Path, tmp_path: Path,
                                                               monkeypatch: pytest.MonkeyPatch) -> None:
    project = config.projects_dir() / "Birds.dhub"
    project.write_bytes(b"")
    outside = tmp_path / "Elsewhere.dhub"
    outside.write_bytes(b"")
    config.set_last_database(outside)
    config.set_last_database(project)
    config.remember_untitled_database(project)
    assert config.get_value("last_database") == str(Path("user") / "projects" / "Birds.dhub")
    assert config.get_value(config.CONFIG_RECENT_DATABASES)[1] == str(outside)

    # The stick on another computer, another letter: the same folder elsewhere.
    moved = tmp_path / "F" / "ChartLibre"
    moved.parent.mkdir()
    portable.rename(moved)
    monkeypatch.setattr(config, "APP_ROOT", moved)
    monkeypatch.setattr(config, "USER_CONFIG_PATH", moved / "user.json")
    assert config.get_last_database() == moved / "user" / "projects" / "Birds.dhub"
    assert config.get_recent_databases()[0] == moved / "user" / "projects" / "Birds.dhub"
    assert config.is_untitled_database(moved / "user" / "projects" / "Birds.dhub")
    config.forget_database(moved / "user" / "projects" / "Birds.dhub")
    assert config.get_last_database() is None and not config.is_untitled_database(moved / "user" / "projects" / "Birds.dhub")
