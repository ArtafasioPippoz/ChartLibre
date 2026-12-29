"""An installation of before December 2026 finds its settings, styles and samples in the folders read now."""
from __future__ import annotations

import json
from pathlib import Path

from app.data import demos
from app.main_window.main_window import USER_MANUAL_PATH
from app.utils import config
from app.utils.folder_layout import bring_up_to_date


def _write(root: Path, files: dict[str, str]) -> None:
    for name, text in files.items():
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_text(text, encoding="utf-8")


def test_what_was_beside_the_application_is_moved_once(tmp_path: Path) -> None:
    _write(tmp_path, {
        "user.json": '{"language": "it"}', "user/functions/mine.py": "mine",
        "mplstyles/Default.mplstyle": "same", "mplstyles/journals/Mine.mplstyle": "mine", "mplstyles/Old.mplstyle": "old",
        "app/mplstyles/Default.mplstyle": "same", "app/mplstyles/Old.mplstyle": "new",
        "Templates/Mine.json": "mine", "Sample Files/a.csv": "a", "projects/Birds.dhub": "a project"})
    assert bring_up_to_date(tmp_path) == ["user.json", "mplstyles", "Templates", "Sample Files"]

    def read(name: str) -> str:
        return (tmp_path / name).read_text(encoding="utf-8")

    assert json.loads(read("user/user.json")) == {"language": "it"} and not (tmp_path / "user.json").exists()
    assert read("app/mplstyles/journals/Mine.mplstyle") == "mine" and read("app/templates/Mine.json") == "mine"
    assert read("user/Sample Files/a.csv") == "a" and not (tmp_path / "Sample Files").exists()
    # What differs is not thrown away, nor put over the new one; projects are left where the recent list knows them.
    assert read("mplstyles/Old.mplstyle") == "old" and read("app/mplstyles/Old.mplstyle") == "new"
    assert read("projects/Birds.dhub") == "a project" and read("user/functions/mine.py") == "mine"
    assert bring_up_to_date(tmp_path) == []


def test_settings_in_both_places_are_joined(tmp_path: Path) -> None:
    _write(tmp_path, {"user.json": '{"language": "fr", "a": 1}', "user/user.json": '{"language": "it", "b": 2}'})
    bring_up_to_date(tmp_path)
    assert json.loads((tmp_path / "user/user.json").read_text()) == {"language": "fr", "a": 1, "b": 2}
    _write(tmp_path, {"user.json": "not json"})
    assert bring_up_to_date(tmp_path) == []  # unreadable: neither file is touched
    assert (tmp_path / "user.json").exists() and "b" in (tmp_path / "user/user.json").read_text()


def test_every_folder_read_is_where_it_is_said_to_be() -> None:
    assert list(demos.DEMO_DIR.glob("*.dhub")) and list(config.TEMPLATES_DIR.glob("*.json"))
    assert (config.MPLSTYLES_DIR / "ChartLibreDefault.mplstyle").is_file() and USER_MANUAL_PATH.is_file()


def test_settings_read_before_the_move_are_read_again(tmp_path: Path, monkeypatch) -> None:
    """An import had asked for a setting: "none" was remembered for a second, and the first one saved erased the rest."""
    monkeypatch.setattr(config, "USER_CONFIG_PATH", tmp_path / "user" / "user.json")
    assert config.get_value("language_of_this_test") is None
    _write(tmp_path, {"user.json": '{"language_of_this_test": "it"}'})
    bring_up_to_date(tmp_path)
    config.set_value("another", 1)
    assert json.loads((tmp_path / "user/user.json").read_text()) == {"language_of_this_test": "it", "another": 1}
