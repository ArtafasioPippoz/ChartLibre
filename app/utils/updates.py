"""Find a newer ChartLibre on GitHub and install it, keeping the user's settings, plugins, styles and packs.

The version check reads the repository's latest release (GitHub's ``releases/latest``) and compares its tag
(``v0.4.1``) with APP_VERSION. How the update is installed depends on how this ChartLibre was installed
(:func:`install_kind`):

``git``
    A clone of the repository (a developer's, or anyone working from the source): ``git pull --ff-only``.
``macos``
    The ready-made Mac package (Apple chip): ChartLibre-Mac.dmg is downloaded and its SHA-256 checked
    against the one GitHub lists for it; its ChartLibre folder is copied into .update/new.
``windows-setup``
    Installed by ChartLibre-Windows-Setup.exe: the new Setup is downloaded, checked, and run once the
    application has quit. It installs over the old version; user.json and user/ are not in it.
``windows-portable``
    The portable .zip: downloaded, checked and unpacked into .update/new.
``source``
    A source folder downloaded without git (an Intel Mac, Linux): the release's source .zip, unpacked into
    .update/new. GitHub gives no checksum for it: it is checked as a zip, over HTTPS.

For the last three, once the application has quit, app/utils/update_helper.py (run by the new Python, or
by this one for a source download) puts the new files in place - see its docstring for what is kept.

No Qt here: app.dialogs.update_dialog is the window, and runs these in a thread.
"""
from __future__ import annotations

import hashlib
import json
import platform
import re
import shutil
import subprocess
import sys
import urllib.request
import zipfile
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath
from typing import Any

from app import APP_NAME, APP_VERSION
from app.utils import update_helper
from app.utils.config import get_value, set_value
from app.utils.logger import applogger

REPOSITORY = "ArtafasioPippoz/ChartLibre"
LATEST_URL = f"https://api.github.com/repos/{REPOSITORY}/releases/latest"
RELEASES_PAGE = f"https://github.com/{REPOSITORY}/releases/latest"
#: The ChartLibre folder: where app/ is.
ROOT: Path = Path(__file__).resolve().parents[2]
#: The asset each kind of install downloads; "source" takes the release's source .zip instead.
ASSETS: dict[str, str] = {
    "macos": "ChartLibre-Mac.dmg",
    "windows-setup": "ChartLibre-Windows-Setup.exe",
    "windows-portable": "ChartLibre-Windows-Portable.zip",
}
#: user.json: check for a newer version each time the application starts (Settings > Advanced).
CHECK_AT_START_KEY = "check_updates_at_start"

Opener = Callable[..., Any]


class UpdateFailed(RuntimeError):
    """A check or a download that did not succeed, in words for the user."""


@dataclass(frozen=True)
class Asset:
    name: str
    url: str
    size: int = 0
    sha256: str = ""  # GitHub's "digest", without its "sha256:"; empty when it lists none


@dataclass(frozen=True)
class Release:
    version: str
    tag: str
    notes: str = ""
    page: str = RELEASES_PAGE
    source_zip: str = ""
    assets: dict[str, Asset] = field(default_factory=dict)


def check_at_start() -> bool:
    """Settings > Advanced: look for a newer version each time ChartLibre starts (on by default)."""
    return bool(get_value(CHECK_AT_START_KEY, True))


def set_check_at_start(on: bool) -> None:
    set_value(CHECK_AT_START_KEY, bool(on))


def parse_version(text: str) -> tuple[int, ...]:
    """``"v0.4.1"`` -> (0, 4, 1); a suffix (``-beta``) is ignored, a missing part counts as 0."""
    match = re.match(r"\s*v?(\d+(?:\.\d+)*)", text or "")
    if not match:
        return ()
    parts = tuple(int(part) for part in match.group(1).split("."))
    return parts + (0,) * (3 - len(parts))


def is_newer(release: Release, current: str = APP_VERSION) -> bool:
    """Whether *release* is a later version than *current*."""
    return parse_version(release.version) > parse_version(current)


def _open(url: str, opener: Opener | None, timeout: float, accept: str = "application/octet-stream") -> Any:
    request = urllib.request.Request(url, headers={"User-Agent": f"{APP_NAME}/{APP_VERSION}", "Accept": accept})
    if opener is None:
        from app.utils.data_sources import _web_fetch_ssl_context

        context = _web_fetch_ssl_context()
        return urllib.request.urlopen(request, timeout=timeout, context=context)
    return opener(request, timeout=timeout)


def parse_release(data: dict[str, Any]) -> Release:
    """A Release from GitHub's JSON for one release."""
    tag = str(data.get("tag_name") or "")
    if not parse_version(tag):
        raise UpdateFailed(f"The latest release on GitHub has no version number ({tag!r}).")
    assets = {}
    for item in data.get("assets") or []:
        digest = str(item.get("digest") or "")
        assets[str(item.get("name"))] = Asset(
            name=str(item.get("name")), url=str(item.get("browser_download_url") or ""),
            size=int(item.get("size") or 0),
            sha256=digest.split(":", 1)[1].lower() if digest.startswith("sha256:") else "")
    return Release(version=tag.lstrip("v"), tag=tag, notes=str(data.get("body") or ""),
                   page=str(data.get("html_url") or RELEASES_PAGE), source_zip=str(data.get("zipball_url") or ""),
                   assets=assets)


def fetch_latest(opener: Opener | None = None, timeout: float = 15.0) -> Release:
    """The latest release on GitHub. Raises UpdateFailed with a sentence for the user."""
    try:
        with _open(LATEST_URL, opener, timeout, accept="application/vnd.github+json") as response:
            data = json.loads(response.read().decode("utf-8"))
    except UpdateFailed:
        raise
    except Exception as exc:  # no network, GitHub down, rate limit: all the same to the user
        applogger.info("Update check failed: %s", exc)
        raise UpdateFailed(f"GitHub could not be reached ({exc}).") from exc
    return parse_release(data)


def install_kind(root: Path = ROOT, system: str = sys.platform, machine: str = "") -> str:
    """How the ChartLibre in *root* was installed: git, macos, windows-setup, windows-portable or source."""
    machine = machine or platform.machine()
    if (root / ".git").exists():
        return "git"
    packaged = (root / ".python").is_dir() and not (root / "requirements.txt").exists()
    if system == "darwin" and packaged and machine == "arm64":
        return "macos"
    if system == "win32" and packaged:
        return "windows-setup" if any(root.glob("unins*.exe")) else "windows-portable"
    return "source"


def download(url: str, destination: Path, sha256: str = "", progress: Callable[[int, int], None] | None = None,
             opener: Opener | None = None, size: int = 0, timeout: float = 60.0) -> Path:
    """Fetch *url* into *destination*, checking its SHA-256 when given; a damaged file is deleted."""
    destination.parent.mkdir(parents=True, exist_ok=True)
    digest = hashlib.sha256()
    done = 0
    try:
        with _open(url, opener, timeout) as response, destination.open("wb") as out:
            total = size or int(getattr(response, "headers", {}).get("Content-Length") or 0)
            while chunk := response.read(1024 * 1024):
                out.write(chunk)
                digest.update(chunk)
                done += len(chunk)
                if progress:
                    progress(done, total)
    except Exception as exc:
        destination.unlink(missing_ok=True)
        raise UpdateFailed(f"The download did not complete ({exc}).") from exc
    if sha256 and digest.hexdigest() != sha256.lower():
        destination.unlink(missing_ok=True)
        raise UpdateFailed("The downloaded file is damaged: its SHA-256 is not the one GitHub lists. Nothing was changed.")
    return destination


def _application_folder(folder: Path) -> Path:
    """The folder holding app/__init__.py in an unpacked download (at its top, or one level down)."""
    for candidate in (folder, *sorted(p for p in folder.iterdir() if p.is_dir())):
        if (candidate / "app" / "__init__.py").is_file():
            return candidate
    raise UpdateFailed("The download does not hold a ChartLibre application.")


def unpack_zip(archive: Path, destination: Path) -> Path:
    """Unzip *archive* into *destination* (no path may leave it); the ChartLibre folder inside."""
    shutil.rmtree(destination, ignore_errors=True)
    destination.mkdir(parents=True)
    try:
        with zipfile.ZipFile(archive) as source:
            for member in source.infolist():
                name = PurePosixPath(member.filename.replace("\\", "/"))
                if name.is_absolute() or ".." in name.parts:
                    raise UpdateFailed(f"The download holds a path outside its folder: {member.filename}")
            source.extractall(destination)
            # zipfile drops the executable bit: put it back where the zip recorded one (launchers, Python).
            for member in source.infolist():
                mode = member.external_attr >> 16
                if mode & 0o111:
                    (destination / member.filename).chmod(mode & 0o777)
    except zipfile.BadZipFile as exc:
        raise UpdateFailed(f"The download is not a valid zip ({exc}).") from exc
    return _application_folder(destination)


def unpack_dmg(image: Path, destination: Path) -> Path:
    """Copy the ChartLibre folder out of the disk image *image* into *destination*."""
    mount = destination.parent / "mount"
    shutil.rmtree(destination, ignore_errors=True)
    mount.mkdir(parents=True, exist_ok=True)
    subprocess.run(["hdiutil", "attach", "-nobrowse", "-readonly", "-noautoopen", "-mountpoint", str(mount),
                    str(image)], check=True, capture_output=True)
    try:
        shutil.copytree(_application_folder(mount), destination, symlinks=True)
    finally:
        subprocess.run(["hdiutil", "detach", str(mount), "-force"], capture_output=True)
    return destination


@dataclass
class Prepared:
    """A downloaded update, ready to be put in place when the application quits."""
    kind: str
    path: Path  # the new ChartLibre folder, or the Setup .exe


def work_dir(root: Path = ROOT) -> Path:
    return root / update_helper.WORK_DIR


def prepare(release: Release, kind: str, progress: Callable[[int, int], None] | None = None,
            root: Path = ROOT, opener: Opener | None = None) -> Prepared:
    """Download and unpack *release* for *kind* into .update; nothing of the running version is changed."""
    work = work_dir(root)
    work.mkdir(exist_ok=True)
    for leftover in work.iterdir():  # an earlier update's downloads; its log stays
        if leftover.name != "update.log":
            try:
                update_helper._remove(leftover)
            except OSError as exc:
                applogger.info("Update: %s left in place (%s)", leftover, exc)
    if kind == "source":
        if not release.source_zip:
            raise UpdateFailed("The release has no source download.")
        archive = download(release.source_zip, work / "source.zip", progress=progress, opener=opener)
        return Prepared(kind, unpack_zip(archive, work / "new"))
    asset = release.assets.get(ASSETS.get(kind, ""))
    if asset is None:
        raise UpdateFailed(f"The release {release.tag} has no {ASSETS.get(kind, kind)} to download.")
    archive = download(asset.url, work / asset.name, asset.sha256, progress, opener, asset.size)
    if kind == "windows-setup":
        return Prepared(kind, archive)
    if kind == "macos":
        folder = unpack_dmg(archive, work / "new")
    else:
        folder = unpack_zip(archive, work / "unpacked")
    archive.unlink(missing_ok=True)
    return Prepared(kind, folder)


def git_pull(root: Path = ROOT) -> str:
    """``git pull --ff-only`` in *root*; its output. Raises UpdateFailed when git refuses."""
    result = subprocess.run(["git", "-C", str(root), "pull", "--ff-only"], capture_output=True, text=True)
    if result.returncode:
        raise UpdateFailed((result.stderr or result.stdout).strip() or "git pull did not succeed.")
    return result.stdout.strip()


def helper_command(prepared: Prepared, pid: int, root: Path = ROOT) -> list[str]:
    """The command that puts *prepared* in place once the process *pid* has ended, then starts ChartLibre."""
    if prepared.kind == "windows-setup":
        # Inno Setup installs over the old version; CLOSEAPPLICATIONS waits for, or closes, this one.
        return [str(prepared.path), "/SILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/CLOSEAPPLICATIONS"]
    # The helper is copied out of app/, which it replaces, and run by the new version's Python where there
    # is one (the old one may be replaced while it runs), else by this one.
    script = shutil.copy2(update_helper.__file__, work_dir(root) / "update_helper.py")
    python = update_helper._python_of(prepared.path) or Path(sys.executable)
    return [str(python), str(script), "--pid", str(pid), "--new", str(prepared.path), "--target", str(root),
            "--relaunch"]


def start_helper(prepared: Prepared, pid: int, root: Path = ROOT) -> None:
    """Start the helper detached, to outlive this process."""
    command = helper_command(prepared, pid, root)
    applogger.info("Starting the update: %s", command)
    options: dict[str, Any] = {"cwd": str(work_dir(root)), "close_fds": True}
    if sys.platform == "win32":
        options["creationflags"] = 0x00000008 | 0x00000200  # DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP
    else:
        options["start_new_session"] = True
    subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                     **options)
