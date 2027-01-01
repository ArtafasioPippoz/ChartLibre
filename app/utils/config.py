"""The application's own catalogue, and the settings a person accumulates.

Two files, and the difference between them is who writes them:

``config.json``
    Ships with the application.  The action catalogue and the message
    catalogue - every button's label, icon and tooltip, every message box's
    wording - plus the constants catalogue, the numeric knobs (a timeout, a
    row limit, a minimum size) read one at a time through
    :func:`get_constant`.  Versioned, reviewed, translated where applicable,
    and never written at runtime.

``user.json``
    Written by the application as it runs, and by nothing else.  The last
    database opened, where the windows were, what each dialog was set to last
    time, the chosen style, language and save format.  Not versioned - it
    describes one person's machine.

They used to be one file, and the cost of that showed up in the repository
rather than in a bug report: running the test suite rewrote ``last_database``
to a pytest temporary directory and left it in ``git status`` every time, so
a real diff had to be picked out from around it.  ``app_style``, the window
geometry and twelve dialogs' remembered entries were versioned the same way -
committed by whoever happened to run the application before committing.

Which file a key belongs to is deliberately *not* decided by a list of user
keys.  Such a list needs extending every time a feature remembers something
new, and forgetting to extend it loses the setting silently.  It is the other
way round: :data:`APPLICATION_SECTIONS` is a closed set of three, and anything
written while the application runs is a user setting by definition.

Everything goes through :func:`get_section` / :func:`set_section` rather than
through one accessor pair per key.  Why: every feature that wanted to remember
something was otherwise adding two near-identical functions, and the
read-modify-write dance around ``load_config``/``save_config`` was copied with
it - which is how a section gets silently dropped by a writer that saved a
stale copy of the whole document.
"""
from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path
from typing import Any

from app.utils.logger import applogger
from app.utils.i18n import AUTO_LANGUAGE


def _repo_root() -> Path:
    """Repository root: parent of the 'app' package directory."""
    return Path(__file__).resolve().parent.parent


CONFIG_PATH = _repo_root().parent / "config.json"
USER_CONFIG_PATH = _repo_root().parent / "user" / "user.json"
MPLSTYLES_DIR = _repo_root() / "mplstyles"
#: Figure templates (app.data.figure_templates), beside mplstyles.
TEMPLATES_DIR = _repo_root() / "templates"

#: Where a user-authored plugin (a renderer, a data operation, a fit
#: function) lives, one subfolder per kind, mirroring the shipped folder it
#: extends - see dev/developer/renderer_helper.py and its
#: siblings. Kept in user/, beside app/, with user.json and the sample files, rather than inside
#: app/ itself: a packaged build's own app/ tree may be read-only, and
#: user-authored code has no business living alongside the app's own shipped
#: source anyway. Each scanner (axis_renderer_scanner.py,
#: data_operation_scanner.py, functions_scanner.py) reads both its
#: built-in folder and the matching one here.
USER_CONTENT_DIR = _repo_root().parent / "user"
USER_CHARTS_DIR = USER_CONTENT_DIR / "charts"
USER_DATA_OPERATIONS_DIR = USER_CONTENT_DIR / "data_operations"
USER_FUNCTIONS_DIR = USER_CONTENT_DIR / "functions"


#: The ChartLibre folder: the one that holds app/, user/ and, packaged, .python.
APP_ROOT: Path = _repo_root().parent


def is_portable(root: Path | None = None, system: str = sys.platform) -> bool:
    """The Windows portable version (unzipped anywhere - a USB stick too): packaged, without an uninstaller.

    It keeps everything in its own folder - settings, cache, new projects - and remembers the projects in
    that folder relative to it, so it works the same when the stick gets another drive letter.
    """
    root = root or APP_ROOT
    packaged = (root / ".python").is_dir() and not (root / "requirements.txt").exists()
    return system == "win32" and packaged and not any(root.glob("unins*.exe"))


def projects_dir() -> Path:
    """Where a new project goes by default: the home folder, or the portable version's own user/projects/."""
    if is_portable():
        folder = APP_ROOT / "user" / "projects"
        folder.mkdir(parents=True, exist_ok=True)
        return folder
    return Path.home()


def _stored_path(path: Path | str) -> str:
    """*path* as user.json keeps it: relative to the folder for a project inside the portable version."""
    if is_portable():
        try:
            return str(Path(path).resolve().relative_to(APP_ROOT.resolve()))
        except (ValueError, OSError):
            pass
    return str(path)


def _loaded_path(raw: Any) -> Path:
    """A path read from user.json: a relative one is inside the ChartLibre folder (the portable version)."""
    path = Path(str(raw)).expanduser()
    return path if path.is_absolute() else APP_ROOT / path


def user_cache_dir() -> Path:
    """The application's folder in the user's cache: what it holds can always be made again.

    ~/Library/Caches on macOS, %LOCALAPPDATA% on Windows, $XDG_CACHE_HOME (or ~/.cache) elsewhere - a
    folder the system may empty, and never the repository. The portable version keeps it in its own
    folder, .cache, so it leaves nothing on the computer it runs on.
    """
    if is_portable():
        return APP_ROOT / ".cache"
    if sys.platform == "darwin":
        base = Path.home() / "Library" / "Caches"
    elif sys.platform == "win32":
        base = Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local")
    else:
        base = Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache")
    return base / "ChartLibre"

#: The only top-level keys ``config.json`` owns.  Closed on purpose: a key
#: that is not in here and is found in config.json is a setting left over from
#: before the split, and is moved out on the next load.
APPLICATION_SECTIONS: frozenset[str] = frozenset({"actions", "messages", "constants"})


# Each file parsed once, with the signature it was parsed from, plus the
# merged view the readers actually get.  See _read for why this is worth it.
_cache: dict[Path, dict[str, Any]] = {}
_cache_stamp: dict[Path, tuple[int, int] | None] = {}
#: When each file's stamp was last checked (time.monotonic()).
_checked_at: dict[Path, float] = {}

#: Seconds a checked file is trusted before it is looked at again. Building
#: the main window asks for settings ~500 times; a stat is microseconds on
#: macOS but costs far more on Windows - more again with an antivirus or a
#: synced folder - and a hand edit is still picked up within a second.
RECHECK_INTERVAL_S: float = 1.0
_merged: dict[str, Any] | None = None
_merged_stamp: tuple[Any, Any] | None = None
_migrated_from: Path | None = None


def _file_stamp(path: Path) -> tuple[int, int] | None:
    """Return (mtime_ns, size) of *path*, or None when it is missing."""
    try:
        info = path.stat()
    except OSError:
        return None
    return (info.st_mtime_ns, info.st_size)


def _read(path: Path) -> dict[str, Any]:
    """Return one file's contents, or an empty mapping if unreadable.

    Cached against the file's mtime and size.  This matters more than it
    looks: config.json holds the action catalogue, and resolving one button's
    icon, label and tooltip asks for it several times - so every menu and
    every toolbar was re-reading and re-parsing the whole file dozens of times
    while building.  Keying on the stamp rather than caching forever keeps a
    hand-edit picked up on the next call.
    """
    now = time.monotonic()
    if path in _cache and now - _checked_at.get(path, -RECHECK_INTERVAL_S) < RECHECK_INTERVAL_S:
        return _cache[path]
    _checked_at[path] = now
    stamp = _file_stamp(path)
    if stamp is None:
        _cache[path], _cache_stamp[path] = {}, None
        return {}
    if _cache_stamp.get(path) == stamp and path in _cache:
        return _cache[path]

    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):  # unreadable, or not JSON (a hand edit gone wrong)
        applogger.exception("Failed to load config: %s", path)
        _cache[path], _cache_stamp[path] = {}, stamp
        return {}

    _cache[path] = data if isinstance(data, dict) else {}
    _cache_stamp[path] = stamp
    return _cache[path]


def forget_read_files() -> None:
    """Read the files again at the next call: one of them was put in place by something else."""
    global _merged
    for remembered in (_cache, _cache_stamp, _checked_at):
        remembered.clear()
    _merged = None


def _write(path: Path, data: dict[str, Any]) -> bool:
    """Write one file, pretty-printed.  True when it reached the disk.

    ``indent=2`` and ``sort_keys=False`` are deliberate: both files are meant
    to be opened and read by a person, and reordering them on every save would
    make every diff unreadable.
    """
    global _merged
    try:
        path.parent.mkdir(parents=True, exist_ok=True)  # user/ may not be there yet
        path.write_text(json.dumps(data, indent=2), encoding="utf-8")
    except (OSError, TypeError, ValueError):  # unwritable, or a value JSON cannot hold
        applogger.exception("Failed to save config: %s", path)
        return False

    # Adopt what was just written instead of invalidating: a save is usually
    # followed by a read, and the writer already holds the whole document.
    _cache[path], _cache_stamp[path] = data, _file_stamp(path)
    _checked_at[path] = time.monotonic()
    _merged = None
    return True


def load_config() -> dict[str, Any]:
    """Return both files as one mapping, the user's settings winning.

    A read-only view: mutating the result changes nothing on disk, and which
    of the two files a key came from is not something a reader should have to
    know.
    """
    global _merged, _merged_stamp

    _migrate_user_keys()
    application = _read(CONFIG_PATH)
    user = _read(USER_CONFIG_PATH)

    stamp = (_cache_stamp.get(CONFIG_PATH), _cache_stamp.get(USER_CONFIG_PATH))
    if _merged is not None and stamp == _merged_stamp:
        return _merged

    _merged = {**application, **user}
    _merged_stamp = stamp
    return _merged


def load_user_config() -> dict[str, Any]:
    """Return the user's settings alone, without the shipped catalogue."""
    _migrate_user_keys()
    return _read(USER_CONFIG_PATH)


def save_user_config(cfg: dict[str, Any]) -> None:
    """Replace the user's settings wholesale.

    A caller wanting to change one thing wants :func:`set_section` or
    :func:`update_section`: this overwrites everything, including the sections
    the caller never looked at and may have read minutes ago.
    """
    _write(USER_CONFIG_PATH, cfg)


# ----------------------------------------------------------------------
# Migration
# ----------------------------------------------------------------------
def _migrate_user_keys() -> None:
    """Move settings left in config.json into user.json, once per file.

    A settings file cannot be split by editing the repository's copy: the file
    on a person's machine is the one holding their windows, their language and
    their last database, and shipping a stripped config.json would simply lose
    them.  So the split happens where the real data is - on the first load
    after the update - and config.json is left holding the two catalogues.

    Rewriting config.json is attempted but not required: an application
    installed into a read-only directory keeps working, because until the keys
    can be moved they are still read from where they are.  Anything already in
    user.json wins, being by definition newer than what is still in
    config.json.
    """
    global _migrated_from
    if _migrated_from == CONFIG_PATH:
        return

    application = _read(CONFIG_PATH)
    settings = {
        name: value
        for name, value in application.items()
        if name not in APPLICATION_SECTIONS
    }
    if not settings:
        _migrated_from = CONFIG_PATH
        return

    user = dict(_read(USER_CONFIG_PATH))
    moved = sorted(name for name in settings if name not in user)
    if not _write(USER_CONFIG_PATH, {**settings, **user}):
        return

    _migrated_from = CONFIG_PATH
    _write(
        CONFIG_PATH,
        {
            name: value
            for name, value in application.items()
            if name in APPLICATION_SECTIONS
        },
    )
    applogger.info(
        "Moved %d setting(s) out of %s into %s: %s",
        len(moved),
        CONFIG_PATH.name,
        USER_CONFIG_PATH.name,
        ", ".join(moved) or "none that were not already there",
    )


# ----------------------------------------------------------------------
# Sections
# ----------------------------------------------------------------------
def get_section(name: str, default: dict[str, Any] | None = None) -> dict[str, Any]:
    """Return one top-level object from either file, the user's winning.

    A missing or non-object section reads as *default* (empty by default), so
    callers never have to guard against a hand-edited file.
    """
    value = load_config().get(name)
    if isinstance(value, dict):
        return value
    return dict(default or {})


def get_constant(name: str, default: Any = None) -> Any:
    """Return one tunable from the ``constants`` catalogue in config.json.

    A thin wrapper over :func:`get_section`, for modules that want a single
    named value rather than the whole section - a numeric knob (a timeout, a
    row limit, a minimum size) that a person can retune by editing
    config.json without touching the code that uses it.
    """
    return get_section("constants").get(name, default)


#: How many databases the Open recent list keeps - the File page's list
#: scrolls, so it can hold a working set of projects, not just the last few.
MAX_RECENT_DATABASES: int = get_constant("max_recent_databases", 30)

CONFIG_RECENT_DATABASES: str = "recent_databases"


def set_section(name: str, value: dict[str, Any]) -> None:
    """Replace one top-level object in user.json, leaving the rest untouched.

    Always user.json, whatever the section is called: a section written while
    the application runs is a setting, and a catalogue is not edited by the
    program that reads it.  A caller naming a catalogue section is doing
    something wrong and is told so, rather than quietly overwriting a shipped,
    translated, reviewed file.
    """
    if name in APPLICATION_SECTIONS:
        applogger.warning(
            "Refusing to write section %r: it belongs to the catalogue in %s.",
            name,
            CONFIG_PATH.name,
        )
        return

    cfg = dict(load_user_config())
    cfg[name] = value
    save_user_config(cfg)


def update_section(name: str, **values: Any) -> None:
    """Merge *values* into one top-level object."""
    section = get_section(name)
    section.update(values)
    set_section(name, section)


#: Whether the SymPy workpad has its row in the navigation bar (Settings > Advanced). A first install turns it
#: off (app.dialogs.first_run_packs_dialog); someone who already had ChartLibre keeps it.
WORKPAD_NAVIGATION_KEY = "workpad_in_navigation"


def workpad_in_navigation() -> bool:
    return bool(get_value(WORKPAD_NAVIGATION_KEY, True))


def get_value(name: str, default: Any = None) -> Any:
    """Return one top-level scalar from either file, the user's winning."""
    return load_config().get(name, default)


def set_value(name: str, value: Any) -> None:
    """Write one top-level scalar to user.json, leaving the rest untouched."""
    cfg = dict(load_user_config())
    cfg[name] = value
    save_user_config(cfg)


# ----------------------------------------------------------------------
# Named preferences
# ----------------------------------------------------------------------
#: Settings > Advanced: the log file emptied when the application starts, so it holds this session only.
CLEAR_LOG_KEY = "clear_log_at_start"


def clear_log_at_start() -> bool:
    """True when Settings' "Clear the log at start" is on."""
    return bool(get_value(CLEAR_LOG_KEY, False))


#: Settings > Charts: how the points whose table rows are Selected show on a chart. "bold" draws the series' own
#: marker again, in a darker solid colour and a heavy edge - how JMP marks selected rows; "ring" circles them;
#: "fill" fills them with the selection colour.
SELECTED_STYLE_KEY = "selected_points_style"
SELECTED_STYLES: tuple[str, ...] = ("bold", "ring", "fill")
#: ... and how big, as a percentage of the series' own marker (its diameter).
SELECTED_SIZE_KEY = "selected_points_size"
SELECTED_SIZE_RANGE: tuple[int, int] = (50, 400)


def selected_points_style() -> str:
    """The style of the selected points: one of SELECTED_STYLES, "bold" when unset or not one of them."""
    value = str(get_value(SELECTED_STYLE_KEY, "bold") or "bold")
    return value if value in SELECTED_STYLES else "bold"


def selected_points_size() -> int:
    """The size of the selected points' marker, in percent of the series' own (100 when unset or not a number)."""
    try:
        value = int(get_value(SELECTED_SIZE_KEY, 100))
    except (TypeError, ValueError):
        return 100
    return min(max(value, SELECTED_SIZE_RANGE[0]), SELECTED_SIZE_RANGE[1])


#: "Fast", on the bar above the charts: large series drawn with at most max_drawn_points() points each.
FAST_CHARTS_KEY = "fast_charts"
MAX_POINTS_KEY = "max_drawn_points"
MAX_POINTS_RANGE: tuple[int, int] = (100, 10_000_000)
DECIMATION_KEY = "decimation_method"
#: How the points to draw are chosen (app.data.decimation).
DECIMATION_METHODS: tuple[str, ...] = ("stride", "minmax", "lttb", "random")


def fast_charts() -> bool:
    """Whether large series are decimated; on when unset."""
    return bool(get_value(FAST_CHARTS_KEY, True))


def max_drawn_points() -> int:
    """The most points drawn for one series when Fast is on."""
    default = int(get_constant("default_downsample_threshold", 1_000))
    try:
        value = int(get_value(MAX_POINTS_KEY, default))
    except (TypeError, ValueError):
        return default
    return min(max(value, MAX_POINTS_RANGE[0]), MAX_POINTS_RANGE[1])


def decimation_method() -> str:
    """One of DECIMATION_METHODS, "stride" when unset or not one of them."""
    value = str(get_value(DECIMATION_KEY, "stride") or "stride")
    return value if value in DECIMATION_METHODS else "stride"


def speed_settings() -> tuple[bool, int, str]:
    """What decides which points are drawn: a chart drawn with another value is out of date."""
    return fast_charts(), max_drawn_points(), decimation_method()


def get_last_database() -> Path | None:
    """Return the last opened database, or None if it is gone."""
    raw = get_value("last_database")
    if not raw:
        return None
    path = _loaded_path(raw)
    return path if path.exists() else None


def set_last_database(db_path: Path) -> None:
    """Remember the database to reopen at the next start, and in the menu.

    Both, from one call, deliberately: every place that makes a database
    the current one is by definition a place it belongs at the top of the
    recent list, and two functions to call would eventually be one.
    """
    set_value("last_database", _stored_path(db_path))
    remember_recent_database(db_path)


def get_recent_databases() -> list[Path]:
    """Return the recently opened databases, most recent first.

    Paths that no longer exist are dropped rather than listed: a menu
    entry that can only fail is worse than a shorter menu, and a project
    file gets renamed and moved like any other file.
    """
    raw = get_value(CONFIG_RECENT_DATABASES, [])
    if not isinstance(raw, list):
        return []

    seen: set[Path] = set()
    found: list[Path] = []
    for entry in raw:
        try:
            path = _loaded_path(entry)
        except (TypeError, ValueError):
            continue
        if path in seen or not path.exists():
            continue
        seen.add(path)
        found.append(path)
    return found[:MAX_RECENT_DATABASES]


def remember_recent_database(db_path: Path) -> None:
    """Put one database at the top of the recent list."""
    path = Path(db_path).expanduser()
    remaining = [entry for entry in get_recent_databases() if entry != path]
    set_value(
        CONFIG_RECENT_DATABASES,
        [_stored_path(path), *(_stored_path(entry) for entry in remaining)][:MAX_RECENT_DATABASES],
    )


#: The projects the application made itself, untitled, at a start with nothing to reopen: asked a name
#: (or thrown away) when they are closed.
UNTITLED_PROJECTS_KEY = "untitled_projects"


def remember_untitled_database(db_path: Path) -> None:
    """Note *db_path* as a project the application made untitled (app.utils.startup)."""
    known = [str(entry) for entry in get_value(UNTITLED_PROJECTS_KEY, []) or []
             if _loaded_path(entry) != Path(db_path)]
    set_value(UNTITLED_PROJECTS_KEY, [*known, _stored_path(db_path)])


def is_untitled_database(db_path: Path | None) -> bool:
    """True when *db_path* is a project the application made untitled and nobody has named yet."""
    return db_path is not None and Path(db_path) in [_loaded_path(entry)
                                                     for entry in get_value(UNTITLED_PROJECTS_KEY, []) or []]


def forget_database(db_path: Path) -> None:
    """Drop *db_path* from the untitled projects, the recent list and the one to reopen: it is gone."""
    path = Path(db_path)
    set_value(UNTITLED_PROJECTS_KEY, [str(entry) for entry in get_value(UNTITLED_PROJECTS_KEY, []) or []
                                      if _loaded_path(entry) != path])
    set_value(CONFIG_RECENT_DATABASES, [str(entry) for entry in get_value(CONFIG_RECENT_DATABASES, []) or []
                                        if _loaded_path(entry) != path])
    last = get_value("last_database")
    if last and _loaded_path(last) == path:
        set_value("last_database", "")


def clear_recent_databases() -> None:
    """Forget every recent database. The current one is not reopened by it."""
    set_value(CONFIG_RECENT_DATABASES, [])


def get_language() -> str:
    """Return the configured UI language *setting*, which may be "auto".

    Returned as stored, not resolved: ``i18n.set_language`` turns "auto" into
    the platform's language, and the Settings dialog needs the raw value to
    show Auto back as the choice that was made rather than as the language it
    happened to resolve to.

    No stored language means a fresh installation, and a fresh installation
    should speak the language the machine is set to rather than English - so
    the fallback is "auto" and not a code.
    """
    return str(get_value("language", AUTO_LANGUAGE) or AUTO_LANGUAGE)


def get_import_data_dialog_config() -> dict[str, Any]:
    """Return the remembered entries of the import dialog."""
    return get_section("import_data_dialog")


def set_import_data_dialog_config(dialog_cfg: dict[str, Any]) -> None:
    """Remember the entries of the import dialog."""
    set_section("import_data_dialog", dialog_cfg)


def get_connect_database_config() -> dict[str, Any]:
    """Return the last connection the connect-to-database dialog accepted.

    Never a password: see ``DatabaseConnection``, which keeps them out of the
    project file for the same reason they are kept out of this one - a
    settings file is copied, synced and looked at, and none of those are
    things to do with a credential.
    """
    return get_section("connect_database_dialog")


def set_connect_database_config(dialog_cfg: dict[str, Any]) -> None:
    """Remember the connection and table the user just picked."""
    set_section("connect_database_dialog", dialog_cfg)


def get_user_web_sources() -> list[dict[str, Any]]:
    """Return the web sources this user added themselves.

    A list of {name, url, description}, layered onto the bundled catalogue
    in web_sources.json by ``app.utils.data_sources.load_web_data_sources`` -
    that file ships with the application and is never written here.
    """
    entries = get_section("web_sources").get("entries")
    return [entry for entry in entries if isinstance(entry, dict)] if isinstance(entries, list) else []


def set_user_web_sources(entries: list[dict[str, Any]]) -> None:
    """Remember the web sources the user has added themselves."""
    set_section("web_sources", {"entries": entries})
