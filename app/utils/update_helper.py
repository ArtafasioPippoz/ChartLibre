"""Put a new ChartLibre in place of the running one, keeping what belongs to the user.

Run as a script, by the *new* version's own Python, once the application has quit:

    python update_helper.py --pid 1234 --new <folder>/.update/new --target <folder> [--relaunch]

Standard library only and importing nothing from ``app``: it runs while the application's files are being
replaced (app.utils.updates prepares the new folder and starts this).

What it does with the ChartLibre folder (``target``), entry by entry of the new folder:

* the rest of the user's own - user/ (settings, plugins, projects), logs, .git, .venv*, .update - are never touched;
* dev/ and user/Sample Files/ are merged: the new version's files are added or replaced, a file only the user has
  (the developer tools installed apart, a sample of their own) stays;
* everything else (app/, config.json, the launchers, .python...) is replaced as a whole: the old one is moved
  into .update/backup first, and put back if anything fails, so a failed update leaves the old version whole;
* an entry the new version lacks is left as it is (a source download has no .python; the launcher's is kept).

The log files in app/logs, and the styles and templates only the user has, are carried over into the new app/. Extension packs installed into app/ are
installed again at the next start (app.utils.packs.sync), from app/packages and user/packages.
"""
from __future__ import annotations

import argparse
import filecmp
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

#: Top-level entries that belong to the user, never replaced: settings, their own plugins and packs, logs,
#: a developer's repository and environments, and this update's own working folder.
PROTECTED: frozenset[str] = frozenset({"user.json", "user", "logs", ".git", ".update"})
#: Folders whose new files are added, keeping the files only the user has.
MERGED: frozenset[str] = frozenset({"dev"})
#: The same inside a folder that is otherwise the user's.
MERGED_INSIDE: tuple[str, ...] = ("user/Sample Files",)
#: Inside a replaced folder, files to carry over from the old one where the new has none: (folder, file name prefix).
CARRY_OVER: tuple[tuple[str, str], ...] = (
    ("app/logs", "chartlibre.log"), ("app/mplstyles", ""), ("app/templates", ""))
#: The folder (inside the ChartLibre folder) an update is prepared and backed up in.
WORK_DIR = ".update"


class UpdateError(RuntimeError):
    """An update that could not be applied; the old version was put back."""


def protected(name: str) -> bool:
    """Whether the top-level entry *name* belongs to the user."""
    return name in PROTECTED or name.startswith(".venv")


def _move(source: Path, destination: Path) -> None:
    """Move *source* to *destination*: a rename where it can (fast, same disk), else a copy."""
    try:
        os.replace(source, destination)
    except OSError:
        # Windows refuses to rename a folder holding a running program (this script's own Python), and
        # another disk cannot be renamed onto: copied instead, links kept as links.
        if source.is_dir() and not source.is_symlink():
            shutil.copytree(source, destination, symlinks=True)
        else:
            shutil.copy2(source, destination, follow_symlinks=False)


def _remove(path: Path) -> None:
    if path.is_dir() and not path.is_symlink():
        shutil.rmtree(path)
    elif path.exists() or path.is_symlink():
        path.unlink()


def _merge(source: Path, destination: Path, added: list[Path]) -> None:
    """Copy *source*'s files into *destination*, replacing those with the same name, removing none."""
    for entry in sorted(source.rglob("*")):
        relative = entry.relative_to(source)
        target = destination / relative
        if entry.is_dir() and not entry.is_symlink():
            target.mkdir(parents=True, exist_ok=True)
            continue
        target.parent.mkdir(parents=True, exist_ok=True)
        if target.exists() and not target.is_symlink() and filecmp.cmp(entry, target, shallow=False):
            continue
        added.append(target)
        shutil.copy2(entry, target, follow_symlinks=False)


def apply_update(new_root: Path, target: Path, backup: Path) -> list[str]:
    """Put *new_root*'s application files into *target*; the replaced entries go to *backup*.

    Returns the top-level names replaced or merged. On any error everything replaced is put back from
    *backup* and UpdateError is raised.
    """
    new_root, target, backup = Path(new_root), Path(target), Path(backup)
    if not (new_root / "app" / "__init__.py").is_file():
        raise UpdateError(f"{new_root} does not hold a ChartLibre application.")
    _remove(backup)
    backup.mkdir(parents=True)
    replaced: list[str] = []
    merged: list[Path] = []
    done: list[str] = []
    try:
        for entry in sorted(new_root.iterdir()):
            name = entry.name
            if protected(name):
                continue
            old = target / name
            if name in MERGED and entry.is_dir() and old.is_dir():
                _merge(entry, old, merged)
                done.append(name)
                continue
            if old.exists() or old.is_symlink():
                os.replace(old, backup / name)
                replaced.append(name)
            _move(entry, old)
            done.append(name)
        for name in MERGED_INSIDE:
            if (new_root / name).is_dir():
                _merge(new_root / name, target / name, merged)
        for folder, prefix in CARRY_OVER:
            old_folder = backup / folder
            if not old_folder.is_dir() or not (target / folder).is_dir():
                continue
            for kept in old_folder.rglob(f"{prefix}*"):
                place = target / folder / kept.relative_to(old_folder)
                if kept.is_file() and not place.exists():
                    place.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(kept, place)
    except Exception as exc:  # put the old version back whole
        for name in replaced:
            _remove(target / name)
            os.replace(backup / name, target / name)
        for name in done:
            if name not in replaced and name not in MERGED:
                _remove(target / name)  # new entries the old version did not have
        raise UpdateError(f"The update could not be applied ({exc}); the previous version was kept.") from exc
    # The merged folders' new files are not rolled back above: they only add or refresh shipped files.
    return done


def wait_for_exit(pid: int, timeout: float = 120.0) -> bool:
    """Wait until the process *pid* has ended; False if it is still running after *timeout* seconds."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if not _running(pid):
            return True
        time.sleep(0.25)
    return False


def _running(pid: int) -> bool:
    if pid <= 0:
        return False
    if sys.platform == "win32":
        import ctypes

        synchronize, still_active = 0x00100000, 0x103
        kernel = ctypes.windll.kernel32  # type: ignore[attr-defined]
        handle = kernel.OpenProcess(synchronize | 0x1000, False, pid)  # | PROCESS_QUERY_LIMITED_INFORMATION
        if not handle:
            return False
        try:
            code = ctypes.c_ulong()
            kernel.GetExitCodeProcess(handle, ctypes.byref(code))
            return code.value == still_active
        finally:
            kernel.CloseHandle(handle)
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def launch_command(folder: Path) -> list[str]:
    """How ChartLibre in *folder* is started again: its launcher for this system, else its Python."""
    folder = Path(folder)
    if sys.platform == "darwin" and (folder / "ChartLibre.app").is_dir():
        return ["open", "-n", str(folder / "ChartLibre.app")]
    if sys.platform == "win32" and (folder / "ChartLibre.exe").is_file():
        return [str(folder / "ChartLibre.exe")]
    if sys.platform.startswith("linux") and (folder / "ChartLibre.sh").is_file():
        return [str(folder / "ChartLibre.sh")]
    return [sys.executable, str(folder / "ChartLibre.py")]


def _python_of(folder: Path) -> Path | None:
    """The Python ChartLibre in *folder* runs on: its .python (the launchers'), else its .venv."""
    for candidate in (".python/bin/python3", ".python/python.exe", ".venv/bin/python3", ".venv/Scripts/python.exe"):
        if (folder / candidate).is_file():
            return folder / candidate
    return None


def install_requirements_if_changed(target: Path, backup: Path, log) -> None:
    """When requirements.txt changed and the Python was kept (a source download), install the new ones."""
    new, old = target / "requirements.txt", backup / "requirements.txt"
    if not new.is_file() or (old.is_file() and filecmp.cmp(new, old, shallow=False)):
        return
    if (backup / ".python").exists():  # a package: its new .python already holds every library
        return
    python = _python_of(target)
    if python is None:
        return
    log(f"requirements.txt changed: installing it into {python}")
    result = subprocess.run([str(python), "-m", "pip", "install", "-r", str(new)],
                            capture_output=True, text=True)
    log(result.stdout[-4000:] + result.stderr[-4000:])


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--pid", type=int, default=0, help="the application's process, waited for")
    parser.add_argument("--new", required=True, help="the new version's ChartLibre folder")
    parser.add_argument("--target", required=True, help="the ChartLibre folder to update")
    parser.add_argument("--relaunch", action="store_true", help="start ChartLibre again afterwards")
    args = parser.parse_args(argv)
    target = Path(args.target)
    work = target / WORK_DIR
    work.mkdir(exist_ok=True)
    log_path = work / "update.log"

    def log(text: str) -> None:
        with log_path.open("a", encoding="utf-8") as out:
            out.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')} {text}\n")

    log(f"Updating {target} from {args.new}")
    if not wait_for_exit(args.pid):
        log("ChartLibre is still running: nothing was changed.")
        return 1
    backup = work / "backup"
    try:
        names = apply_update(Path(args.new), target, backup)
    except UpdateError as exc:
        log(str(exc))
        if args.relaunch:
            subprocess.Popen(launch_command(target), cwd=str(target))
        return 1
    log("Replaced or merged: " + ", ".join(names))
    install_requirements_if_changed(target, backup, log)
    for leftover in (backup, Path(args.new)):
        shutil.rmtree(leftover, ignore_errors=True)
    if args.relaunch:
        subprocess.Popen(launch_command(target), cwd=str(target))
    log("Done.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
