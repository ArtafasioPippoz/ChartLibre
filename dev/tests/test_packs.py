"""Extension packs (app.utils.packs): found, switched, installed safely beside the application's plugins,
scanned by a plugin family."""
from __future__ import annotations

import json
import zipfile
from pathlib import Path

import pytest

from app.scanners.plugin_family import PluginFamily
from app.utils import config, packs

IMPORTER = '''
from app.plugin_api.importers import FileImporter

class TdmsLike(FileImporter):
    Name = "Pack reader"
    Suffixes = [".pk"]
'''


def make_pack(folder: Path, pack_id: str = "lab", *, manifest: dict | None = None, files: dict | None = None) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{pack_id}{packs.SUFFIX}"
    with zipfile.ZipFile(path, "w") as archive:
        if manifest is not False:
            archive.writestr(packs.MANIFEST, json.dumps({"id": pack_id, "name": "Lab pack", **(manifest or {})}))
        for name, text in (files or {"importers/reader.py": IMPORTER}).items():
            archive.writestr(name, text)
    return path


@pytest.fixture
def folders(tmp_path, monkeypatch):
    """The application's and the user's pack folders, and a user.json, of this test alone."""
    # Scanned now, from the application's own folders: a first import in here would list these for every later test.
    import app.scanners.axis_renderer_scanner
    import app.scanners.data_operation_scanner  # noqa: F401

    monkeypatch.delenv(packs.ALL_PACKS_ENV, raising=False)  # these tests are about the switches
    monkeypatch.setattr(packs, "APP_DIR", tmp_path / "app")
    monkeypatch.setattr(packs, "BUILTIN_DIR", tmp_path / "app" / "packages")
    monkeypatch.setattr(packs, "USER_DIR", tmp_path / "user_packages")
    user_json = tmp_path / "user.json"
    user_json.write_text("{}", encoding="utf-8")
    monkeypatch.setattr(config, "USER_CONFIG_PATH", user_json)
    return tmp_path


def family(tmp_path: Path) -> PluginFamily:
    builtin = packs.APP_DIR / "importers"
    builtin.mkdir(parents=True, exist_ok=True)
    return PluginFamily(label="", base_class="FileImporter", builtin_root=builtin, user_root=None,
                        module_prefix="_test_pack_importer", string_list_attrs=("Suffixes",),
                        pack_folder="importers")


def test_a_default_pack_of_the_application_is_scanned_and_names_itself(folders):
    make_pack(packs.BUILTIN_DIR, manifest={"default": True, "version": "1.2"})
    (pack,) = packs.find()
    assert (pack.id, pack.name, pack.version, pack.error) == ("lab", "Lab pack", "1.2", "")
    assert packs.is_enabled(pack)
    (entry,) = family(folders).discover()
    assert entry["value"] == "Pack reader" and entry["pack"] == "lab"
    # Its files are beside the application's own readers, in a folder of its own that git leaves alone.
    assert Path(entry["path"]) == packs.APP_DIR / "importers" / "lab" / "reader.py"
    assert (packs.APP_DIR / "importers" / "lab" / ".gitignore").read_text() == "*\n"
    assert packs.installed() == {"lab": pack.fingerprint}
    assert family(folders).load(entry).__name__ == "TdmsLike"


def test_switched_off_it_is_taken_out_and_an_unchanged_pack_is_not_installed_twice(folders):
    make_pack(packs.BUILTIN_DIR, manifest={"default": True})
    assert len(family(folders).discover()) == 1
    folder = packs.family_folder("importers", "lab")
    stamp = (folder / "reader.py").stat().st_mtime_ns
    assert len(family(folders).discover()) == 1
    assert (folder / "reader.py").stat().st_mtime_ns == stamp
    packs.set_switched_on("lab", False)
    assert family(folders).discover() == []
    assert not folder.exists() and packs.installed() == {}


def test_a_plugin_of_the_application_beside_the_packs_is_never_touched(folders):
    own = packs.APP_DIR / "importers" / "own.py"
    own.parent.mkdir(parents=True)
    own.write_text(IMPORTER.replace("Pack reader", "Own reader"))
    # A pack named as a folder the application already has there is refused, and the folder left alone.
    taken = packs.APP_DIR / "importers" / "taken"
    taken.mkdir()
    (taken / "mine.py").write_text("x = 1\n")
    make_pack(packs.BUILTIN_DIR, "taken", manifest={"default": True})
    make_pack(packs.BUILTIN_DIR, manifest={"default": True})
    names = {entry["value"]: entry.get("pack", "") for entry in family(folders).discover()}
    assert names == {"Own reader": "", "Pack reader": "lab"}
    packs.set_switched_on("lab", False)
    packs.uninstall("taken")
    family(folders).discover()
    assert own.is_file() and (taken / "mine.py").is_file() and packs.installed() == {}


def test_a_pack_the_user_added_runs_only_once_trusted_and_a_changed_file_asks_again(folders):
    path = make_pack(packs.USER_DIR)
    packs.set_switched_on("lab", True)
    (pack,) = packs.find()
    assert not pack.builtin and not packs.is_enabled(pack)
    assert family(folders).discover() == []
    packs.trust(pack)
    assert len(family(folders).discover()) == 1
    make_pack(packs.USER_DIR, files={"importers/reader.py": IMPORTER + "# changed\n"})
    assert path.exists() and not packs.is_enabled(packs.find()[0])


def test_a_changed_pack_replaces_what_was_installed(folders):
    make_pack(packs.BUILTIN_DIR, manifest={"default": True})
    family(folders).discover()
    make_pack(packs.BUILTIN_DIR, manifest={"default": True},
              files={"importers/other.py": IMPORTER.replace("Pack reader", "Second reader")})
    assert [entry["value"] for entry in family(folders).discover()] == ["Second reader"]
    assert sorted(item.name for item in packs.family_folder("importers", "lab").glob("*.py")) == ["other.py"]


@pytest.mark.parametrize(
    ("manifest", "said"),
    [
        (False, "no pack.json"),
        ({"id": "Bad Id"}, '"id"'),
        ({"needs_app": "99.0"}, "needs ChartLibre 99.0"),
    ],
)
def test_a_pack_that_cannot_be_used_is_listed_with_why_and_left_off(folders, manifest, said):
    make_pack(packs.BUILTIN_DIR, manifest=manifest if manifest is False else {"default": True, **manifest})
    (pack,) = packs.find()
    assert said in pack.error and not packs.is_enabled(pack)
    assert family(folders).discover() == []


def test_a_file_that_is_no_zip_and_a_second_pack_of_the_same_id_are_listed_not_used(folders):
    make_pack(packs.BUILTIN_DIR, manifest={"default": True})
    packs.BUILTIN_DIR.joinpath(f"broken{packs.SUFFIX}").write_text("not a zip")
    make_pack(packs.USER_DIR)
    by_place = {(pack.path.parent.name, pack.path.stem): pack.error for pack in packs.find()}
    assert by_place[("packages", "lab")] == ""
    assert "cannot be read" in by_place[("packages", "broken")]
    assert "already called" in by_place[("user_packages", "lab")]


@pytest.mark.parametrize("member", ["../outside.py", "/absolute.py", "importers/../../outside.py"])
def test_a_member_that_would_land_outside_the_folder_stops_the_installation(folders, member):
    make_pack(packs.BUILTIN_DIR, manifest={"default": True}, files={member: "x = 1\n"})
    (pack,) = packs.find()
    with pytest.raises(packs.PackError, match="outside its folder"):
        packs.install(pack)
    assert family(folders).discover() == []  # logged and left out, the application goes on
    assert not list(folders.rglob("outside.py")) and packs.installed() == {}


def test_a_packs_own_modules_are_importable_by_its_id(folders):
    make_pack(packs.BUILTIN_DIR, "labtools", manifest={"default": True},
              files={"lib/labtools/__init__.py": "ANSWER = 42\n", "importers/reader.py": IMPORTER})
    family(folders).discover()
    import labtools  # pyright: ignore[reportMissingImports] - the pack this test makes

    assert labtools.ANSWER == 42


def test_the_copies_a_syncing_service_leaves_beside_a_packs_files_are_taken_out(folders):
    """iCloud Drive keeps a replaced file as "reader 2.py": a second plugin of the same name, with old imports."""
    make_pack(packs.BUILTIN_DIR, manifest={"default": True})
    assert len(family(folders).discover()) == 1
    folder = packs.family_folder("importers", "lab")
    (folder / "reader 2.py").write_text((folder / "reader.py").read_text(), encoding="utf-8")
    (folder / "notes 2.py").write_text("x = 1\n", encoding="utf-8")  # no original beside it: not a copy
    (entry,) = family(folders).discover()
    assert entry["path"].endswith("reader.py")
    assert not (folder / "reader 2.py").exists() and (folder / "notes 2.py").exists()
