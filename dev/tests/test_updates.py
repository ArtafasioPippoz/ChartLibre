"""Help > Check for Updates (app/utils/updates.py, app/utils/update_helper.py, app/dialogs/update_dialog.py).

No network: GitHub's answers and the downloads are served by a fake opener.
"""
from __future__ import annotations

import hashlib
import io
import json
import zipfile
from pathlib import Path

import pytest

from app import APP_VERSION
from app.utils import update_helper, updates

RELEASE_JSON = {
    "tag_name": "v99.1.0",
    "body": "## New\n\n- something",
    "html_url": "https://github.com/ArtafasioPippoz/ChartLibre/releases/tag/v99.1.0",
    "zipball_url": "https://api.github.com/repos/ArtafasioPippoz/ChartLibre/zipball/v99.1.0",
    "assets": [{"name": "ChartLibre-Windows-Portable.zip", "size": 3,
                "browser_download_url": "https://example.invalid/portable.zip",
                "digest": "sha256:" + "ab" * 32}],
}


class _Response(io.BytesIO):
    headers: dict[str, str] = {}

    def __enter__(self):
        return self

    def __exit__(self, *exc) -> None:
        self.close()


def _opener(pages: dict[str, bytes]):
    def open_(request, timeout=0):
        if request.full_url not in pages:
            raise OSError("no network in tests")
        return _Response(pages[request.full_url])
    return open_


def test_versions_compare_as_numbers() -> None:
    assert updates.parse_version("v0.10.0") > updates.parse_version("0.9.9")
    assert updates.parse_version("1.2") == (1, 2, 0)
    assert updates.parse_version("v1.0.0-beta") == (1, 0, 0)
    assert updates.parse_version("latest") == ()
    release = updates.Release(version="0.4.0", tag="v0.4.0")
    assert not updates.is_newer(release, "0.4.0")
    assert updates.is_newer(release, "0.3.2")


def test_the_latest_release_is_read_from_github() -> None:
    release = updates.fetch_latest(_opener({updates.LATEST_URL: json.dumps(RELEASE_JSON).encode()}))
    assert release.version == "99.1.0" and updates.is_newer(release, APP_VERSION)
    asset = release.assets["ChartLibre-Windows-Portable.zip"]
    assert asset.sha256 == "ab" * 32 and asset.size == 3
    assert release.source_zip.endswith("zipball/v99.1.0")


def test_no_network_is_said_in_words() -> None:
    with pytest.raises(updates.UpdateFailed, match="GitHub could not be reached"):
        updates.fetch_latest(_opener({}))


def test_a_damaged_download_is_refused_and_deleted(tmp_path: Path) -> None:
    good = b"chartlibre"
    url = "https://example.invalid/file"
    path = updates.download(url, tmp_path / "ok", hashlib.sha256(good).hexdigest(), opener=_opener({url: good}))
    assert path.read_bytes() == good
    with pytest.raises(updates.UpdateFailed, match="damaged"):
        updates.download(url, tmp_path / "bad", "00" * 32, opener=_opener({url: good}))
    assert not (tmp_path / "bad").exists()


def test_the_kind_of_install_is_recognised(tmp_path: Path) -> None:
    assert updates.install_kind(tmp_path, "darwin", "arm64") == "source"
    (tmp_path / ".python").mkdir()
    assert updates.install_kind(tmp_path, "darwin", "arm64") == "macos"
    assert updates.install_kind(tmp_path, "darwin", "x86_64") == "source"  # the dmg is for Apple chips
    assert updates.install_kind(tmp_path, "win32") == "windows-portable"
    (tmp_path / "unins000.exe").touch()
    assert updates.install_kind(tmp_path, "win32") == "windows-setup"
    (tmp_path / "requirements.txt").touch()  # a source folder whose launcher made .python
    assert updates.install_kind(tmp_path, "win32") == "source"
    (tmp_path / ".git").mkdir()
    assert updates.install_kind(tmp_path, "darwin") == "git"


def _tree(root: Path, files: dict[str, str]) -> Path:
    for name, text in files.items():
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_text(text, encoding="utf-8")
    return root


def _installed(tmp_path: Path) -> Path:
    return _tree(tmp_path / "ChartLibre", {
        "app/__init__.py": "old", "app/gone.py": "old", "app/logs/chartlibre.log": "the log",
        "config.json": "old", "user/user.json": '{"language": "it"}', "user/functions/mine.py": "mine",
        "app/mplstyles/ChartLibreDefault.mplstyle": "old", "app/mplstyles/journals/Mine.mplstyle": "mine",
        "app/templates/Mine.json": "mine", "user/Sample Files/a.csv": "old", "user/Sample Files/mine.csv": "mine",
        "user/projects/Birds.dhub": "a project", "dev/tools/mine.py": "developer tools",
        ".python/bin/python3": "old python", ".venv/keep": "venv",
    })


def _new_version(tmp_path: Path) -> Path:
    return _tree(tmp_path / "new", {
        "app/__init__.py": "new", "app/logs/logger.py": "new", "config.json": "new", "user/user.json": "{}",
        "user/functions/mine.py": "theirs", "app/mplstyles/ChartLibreDefault.mplstyle": "new",
        "app/templates/Slide.json": "new", "user/Sample Files/a.csv": "new", "dev/tools/launcher/chartlibre.png": "icon", ".python/bin/python3": "new",
    })


def test_an_update_replaces_the_application_and_keeps_the_users_files(tmp_path: Path) -> None:
    target = _installed(tmp_path)
    done = update_helper.apply_update(_new_version(tmp_path), target, target / ".update" / "backup")
    read = lambda name: (target / name).read_text(encoding="utf-8")  # noqa: E731
    assert set(done) >= {"app", "config.json", ".python", "dev"}
    # The application's own files are the new version's; a file it no longer has is gone.
    assert read("app/__init__.py") == "new" and read("config.json") == "new" and read(".python/bin/python3") == "new"
    assert not (target / "app/gone.py").exists()
    # The user's own: settings, plugins, environments, untouched; the log carried over.
    assert read("user/user.json") == '{"language": "it"}' and read("user/functions/mine.py") == "mine"
    assert read(".venv/keep") == "venv" and read("app/logs/chartlibre.log") == "the log"
    assert read("user/projects/Birds.dhub") == "a project"
    # The shipped style and sample refreshed; the user's style, template and sample and the developer tools kept.
    assert read("app/mplstyles/ChartLibreDefault.mplstyle") == "new"
    assert read("app/mplstyles/journals/Mine.mplstyle") == "mine"
    assert read("app/templates/Mine.json") == "mine" and read("app/templates/Slide.json") == "new"
    assert read("user/Sample Files/a.csv") == "new" and read("user/Sample Files/mine.csv") == "mine"
    assert read("dev/tools/mine.py") == "developer tools"


def test_a_failed_update_puts_the_old_version_back(tmp_path: Path, monkeypatch) -> None:
    target = _installed(tmp_path)
    new = _new_version(tmp_path)
    real_move = update_helper._move

    def failing(source: Path, destination: Path) -> None:
        if source.name == "config.json":
            raise OSError("disk full")
        real_move(source, destination)

    monkeypatch.setattr(update_helper, "_move", failing)
    with pytest.raises(update_helper.UpdateError, match="previous version was kept"):
        update_helper.apply_update(new, target, target / ".update" / "backup")
    assert (target / "app/__init__.py").read_text() == "old" and (target / "app/gone.py").exists()
    assert (target / "config.json").read_text() == "old" and (target / ".python/bin/python3").read_text() == "old python"


def test_a_folder_without_chartlibre_is_refused(tmp_path: Path) -> None:
    target = _installed(tmp_path)
    with pytest.raises(update_helper.UpdateError):
        update_helper.apply_update(_tree(tmp_path / "other", {"README": "x"}), target, tmp_path / "backup")
    assert (target / "app/__init__.py").read_text() == "old"


def test_a_downloaded_zip_is_unpacked_to_its_chartlibre_folder(tmp_path: Path) -> None:
    archive = tmp_path / "source.zip"
    with zipfile.ZipFile(archive, "w") as out:
        out.writestr("ArtafasioPippoz-ChartLibre-abc123/app/__init__.py", "new")
        out.writestr("ArtafasioPippoz-ChartLibre-abc123/ChartLibre.py", "x")
    folder = updates.unpack_zip(archive, tmp_path / "unpacked")
    assert folder.name == "ArtafasioPippoz-ChartLibre-abc123" and (folder / "app/__init__.py").is_file()
    with zipfile.ZipFile(archive, "w") as out:
        out.writestr("../escape.py", "x")
    with pytest.raises(updates.UpdateFailed, match="outside"):
        updates.unpack_zip(archive, tmp_path / "unpacked")


def test_prepare_downloads_checks_and_unpacks_a_portable_zip(tmp_path: Path) -> None:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as out:
        out.writestr("ChartLibre/app/__init__.py", "new")
    data = buffer.getvalue()
    asset = updates.Asset("ChartLibre-Windows-Portable.zip", "https://example.invalid/p.zip", len(data),
                          hashlib.sha256(data).hexdigest())
    release = updates.Release("99.0.0", "v99.0.0", assets={asset.name: asset})
    root = tmp_path / "ChartLibre"
    root.mkdir()
    prepared = updates.prepare(release, "windows-portable", root=root, opener=_opener({asset.url: data}))
    assert prepared.kind == "windows-portable" and (prepared.path / "app/__init__.py").read_text() == "new"
    assert prepared.path.is_relative_to(root / ".update")  # same disk: the swap is a rename
    command = updates.helper_command(prepared, 1234, root)
    assert command[1].endswith("update_helper.py") and Path(command[1]).parent == root / ".update"
    assert command[command.index("--target") + 1] == str(root)


def test_the_check_at_start_is_a_setting_on_by_default() -> None:
    assert updates.check_at_start()
    updates.set_check_at_start(False)
    try:
        assert not updates.check_at_start()
    finally:
        updates.set_check_at_start(True)


def test_the_dialog_shows_a_newer_version_and_fits_a_laptop_screen(qapp) -> None:
    from app.dialogs.update_dialog import MAX_HEIGHT, MAX_WIDTH, UpdateDialog

    release = updates.parse_release(RELEASE_JSON)
    dialog = UpdateDialog(release=release, kind="windows-portable")
    dialog.show()
    qapp.processEvents()
    assert dialog.update_button.isEnabled() and dialog.notes.isVisible()
    assert "99.1.0" in dialog.status.text()
    size = dialog.frameGeometry()
    assert size.width() <= MAX_WIDTH + 40 and size.height() <= MAX_HEIGHT + 60
    assert MAX_WIDTH < 1280 and MAX_HEIGHT < 720 - 80
    dialog.close()

    same = UpdateDialog(release=updates.Release(APP_VERSION, "v" + APP_VERSION), kind="git")
    assert not same.update_button.isEnabled() and APP_VERSION in same.status.text()
    same.close()


def test_help_has_check_for_updates(qapp) -> None:
    from app.utils.config import load_config

    actions = load_config()["actions"]
    assert {"check_updates", "install_update"} <= set(actions)
    source = (Path(updates.__file__).parents[1] / "main_window" / "main_window.py").read_text(encoding="utf-8")
    assert 'action_menu_item("check_updates", self._on_check_updates)' in source


@pytest.mark.skipif(__import__("sys").platform != "darwin", reason="hdiutil is macOS's")
def test_the_mac_package_is_copied_out_of_its_disk_image(tmp_path: Path) -> None:
    import subprocess

    staging = _tree(tmp_path / "staging", {"ChartLibre/app/__init__.py": "new", "ChartLibre/ChartLibre.py": "x"})
    (staging / "Applications").symlink_to("/Applications")  # as in the real one
    image = tmp_path / "ChartLibre-Mac.dmg"
    subprocess.run(["hdiutil", "create", "-volname", "ChartLibre", "-srcfolder", str(staging), "-ov",
                    "-format", "UDZO", str(image)], check=True, capture_output=True)
    folder = updates.unpack_dmg(image, tmp_path / "work" / "new")
    assert (folder / "app/__init__.py").read_text() == "new"
    assert not any((tmp_path / "work" / "mount").iterdir())  # detached
