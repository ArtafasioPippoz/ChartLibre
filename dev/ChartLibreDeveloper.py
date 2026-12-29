"""ChartLibre Developer: the contributors' tools in one window - not part of the app, not packaged.

    python.nosync/bin/python3 dev/ChartLibreDeveloper.py

Laid out as Preferences: a sidebar of sections - Write code (the creators, the workpads, the Qt style),
Localization (the catalogue and the translators' keys), Check (tests, NIST, other programs, size, chart previews) and Ship (bundle, libraries, manuals) - each page
a heading with its icon and sentence over its buttons. The long ones run one at a time in the log below, with Stop. In English only: it is for people working on the code.
"""
from __future__ import annotations

import csv
import os
import shlex
import sys
import xml.etree.ElementTree as ET
from collections.abc import Callable
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.utils.qt_plugins import ensure_visible_plugins  # noqa: E402

ensure_visible_plugins()  # before Qt: macOS may have flagged the environment's Qt plugins hidden

from PySide6.QtCore import QProcess, QProcessEnvironment, QSize, Qt, QUrl  # noqa: E402
from PySide6.QtGui import QDesktopServices, QFont, QTextCursor  # noqa: E402
from PySide6.QtWidgets import (  # noqa: E402
    QApplication,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QPlainTextEdit,
    QSplitter,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

from app.styles.style import (  # noqa: E402
    action_presentation,
    apply_platform_style,
    create_action_button,
    ensure_icon_theme,
    load_icon,
    tile_icon,
)
from app.utils.config import get_value, set_value  # noqa: E402
from app.styles.icons import mac_look  # noqa: E402
from app.utils.machine_translation import DEEPL_KEY_SETTING, MYMEMORY_EMAIL_SETTING  # noqa: E402
from app.widgets.nav_bar import NavBarItem, NavButton, NavigationBar, NavPanel  # noqa: E402
from app.utils.screen_fit import fit_on_show  # noqa: E402

from libreui.dialogs.card_dialog import CardDialog  # noqa: E402 - after app.styles, which connects the package
from libreui.widgets.tool_card import CARD_PICTURE, ToolCard  # noqa: E402

#: The one environment: .python, a link to python.nosync (out of iCloud), as the launchers use it.
PYTHON = str(ROOT / "python.nosync" / "bin" / "python3") if (ROOT / "python.nosync").exists() else sys.executable
RESULTS = ROOT / "dev" / "test_results"
JUNIT = RESULTS / "junit.xml"
#: Outside the Desktop: iCloud tags files there while codesign reads them (build_bundle --work).
BUILD_WORK = Path.home() / "Library" / "Caches" / "ChartLibre-build"


#: The sections: (title, icon, tile colour, sentence).
SECTIONS: tuple[tuple[str, str, str, str], ...] = (
    ("Write code", "function_creator", "#3b82f6", "Helpers that write code for you, the workpads and the Qt style."),
    ("Localization", "edit_localization", "#8b5cf6", "Edit the translation catalogue and set the keys of the online translators."),
    ("Check", "run", "#22a06b", "Run the tests, the NIST report, the comparison with other programs, the size and the chart previews."),
    ("Ship", "export_rows", "#e8860c", "Build the package, update the libraries, compile the manuals."),
)


class DeveloperWindow(QMainWindow):
    """The tools in sections of a navigation bar; at their right the log of the one running."""

    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("ChartLibre Developer")
        self._process: QProcess | None = None
        self._finished: Callable[[int], None] | None = None
        self._result: Path | None = None

        builders = {"Write code": self._code_page, "Localization": self._localization_page,
                    "Check": self._check_page, "Ship": self._ship_page}
        #: The bar's keys, in its order: the sections' titles.
        self.PAGES = [section[0] for section in SECTIONS]
        self.navigation = NavigationBar({"Developer": {
            title: NavBarItem(title, load_icon(icon_id), builders[title](sentence, colour), sentence)
            for title, icon_id, colour, sentence in SECTIONS
        }}, self, bar_width=170, panel_margins=(12, 12, 12, 12), panel_min_width=360, mac_rows=mac_look())
        self.navigation.select(self.PAGES[0])

        # The log as a titled card of the app's pages, its buttons in the title's row.
        log_page = NavPanel(self)
        log_box = QWidget(log_page)
        log_layout = QVBoxLayout(log_box)
        log_layout.setContentsMargins(0, 0, 0, 0)
        bar = QHBoxLayout()
        self._status = QLabel("Ready.", log_box)
        self._status.setProperty("muted", True)
        bar.addWidget(self._status, 1)
        self._open_button = create_action_button(
            parent=log_box, action_id="open", action=self._open_result, layout=bar,
            presentation=(load_icon("open"), "Open result", "Open what the last job wrote"))
        self._stop_button = create_action_button(
            parent=log_box, action_id="operation_stop", action=self._stop, layout=bar,
            presentation=(load_icon("operation_stop"), "Stop", "Stop the job that is running"))
        for button in (self._open_button, self._stop_button):
            button.setEnabled(False)
        log_layout.addLayout(bar)
        self._log = QPlainTextEdit(log_box)
        self._log.setReadOnly(True)
        self._log.setFrameShape(QPlainTextEdit.Shape.NoFrame)
        self._log.setFont(QFont("Menlo" if sys.platform == "darwin" else "Consolas", 11))
        self._log.setMaximumBlockCount(20000)
        log_layout.addWidget(self._log)
        log_page.add_frame("Log", log_box, stretch=1)

        split = QSplitter(Qt.Orientation.Horizontal, self)
        split.addWidget(self.navigation)
        split.addWidget(log_page)
        for page in (split, log_page):  # the page the app's panels sit on (the toolboxPage rule of each style sheet)
            page.setProperty("toolboxPage", True)
            page.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        log_page.layout().setContentsMargins(0, 12, 12, 12)
        split.setStretchFactor(0, 0)
        split.setStretchFactor(1, 1)
        self.setCentralWidget(split)
        self.resize(1180, 700)
        split.setSizes([640, 540])
        fit_on_show(self)

    # ------------------------------------------------------------------
    # The sections
    # ------------------------------------------------------------------

    def _page(self, sentence: str, colour: str, tools: list[NavButton]) -> NavPanel:
        """A section's page: its sentence, then a card per tool."""
        page = NavPanel(self)
        words = QLabel(sentence, page)
        words.setProperty("muted", True)
        words.setWordWrap(True)
        page.add_widget(words)
        for tool in tools:
            _icon, text, tooltip = action_presentation(tool.action_id)
            picture = tile_icon(load_icon(tool.action_id), colour, CARD_PICTURE).pixmap(CARD_PICTURE, CARD_PICTURE)
            card = ToolCard(picture, tool.text or text, tool.tooltip or tooltip, page)
            card.clicked.connect(lambda _checked=False, run=tool.handler: run())
            page.add_widget(card)
        return page

    def _code_page(self, sentence: str, colour: str) -> NavPanel:
        from dev.developer.data_operation_helper import DataOperationBuilderDialog
        from dev.developer.function_creator_helper import FunctionCreatorDialog
        from dev.developer.renderer_helper import RendererHelperDialog

        page = self._page(sentence, colour, [
            NavButton("data_operation_builder", lambda: DataOperationBuilderDialog(self).exec()),
            NavButton("function_creator", lambda: FunctionCreatorDialog(self).exec()),
            NavButton("renderer_helper", lambda: RendererHelperDialog(self).exec()),
            NavButton("database_info", self._tables_inventory, text="Project tables",
                      tooltip="Every table of a project file, the app's own included, with a preview of its rows."),
            NavButton("packs", self._build_pack, text="Build a pack",
                      tooltip="Check a pack's folder (pack.json, charts/, data_operations/, importers/...) and "
                              "write its .clpack file."),
            NavButton("nav_sql_workpad", self._sql_workpad, text="SQL workpad",
                      tooltip="SQL on a project file; changes are made on a copy and kept only with Apply."),
            NavButton("settings", self._qss_editor, text="Qt style editor",
                      tooltip="Edit one of LibreUi's styles (.qss) and try it live on the app's widgets, light or dark."),
        ])
        return page

    def _localization_page(self, sentence: str, colour: str) -> NavPanel:
        from dev.developer.localization_helper import EditLocalizationDialog

        page = self._page(sentence, colour, [
            NavButton("edit_localization", lambda: EditLocalizationDialog(self).exec()),
        ])
        # The one secret here: kept in user.json on this computer, sent to nobody but DeepL.
        key = QLineEdit(str(get_value(DEEPL_KEY_SETTING, "") or ""), self)
        key.setEchoMode(QLineEdit.EchoMode.PasswordEchoOnEdit)
        key.setPlaceholderText("Free plan keys end in :fx")
        key.setToolTip("Used by Edit Localization to translate with DeepL; empty: Google or MyMemory.")
        key.editingFinished.connect(lambda: set_value(DEEPL_KEY_SETTING, key.text().strip()))
        page.add_frame("DeepL API key", key)
        # MyMemory: 5,000 characters a day without an address, 50,000 with one (sent only to MyMemory).
        email = QLineEdit(str(get_value(MYMEMORY_EMAIL_SETTING, "") or ""), self)
        email.setPlaceholderText("you@example.org - 50,000 characters a day instead of 5,000")
        email.setToolTip("Sent to MyMemory with each request, and to nobody else; kept in user.json.")
        email.editingFinished.connect(lambda: set_value(MYMEMORY_EMAIL_SETTING, email.text().strip()))
        page.add_frame("MyMemory e-mail", email)
        return page

    def _tables_inventory(self) -> None:
        from dev.developer.tables_inventory import TablesInventoryDialog

        TablesInventoryDialog(self).exec()

    def _build_pack(self) -> None:
        """A pack's folder -> its .clpack beside it; what is wrong with the folder is listed instead."""
        from PySide6.QtWidgets import QFileDialog

        from app.utils import packs
        from dev.tools import make_pack

        folder = QFileDialog.getExistingDirectory(self, "The pack's folder (it holds pack.json)")
        if not folder:
            return
        try:
            written = make_pack.build(Path(folder))
        except (packs.PackError, OSError) as exc:
            QMessageBox.warning(self, "Build a pack", f"Not built.\n\n{exc}")
            return
        QMessageBox.information(self, "Build a pack", f"Written {written}\n\nAdd it in Settings > Packages, or "
                                                      "copy it into app/packages/ to ship it with ChartLibre.")

    def _sql_workpad(self) -> None:
        from dev.developer.sql_workpad_dialog import SqlWorkpadDialog

        SqlWorkpadDialog(self).exec()

    def _qss_editor(self) -> None:
        from libreui.dialogs.style_editor import StyleEditorDialog

        StyleEditorDialog(self).exec()

    def _check_page(self, sentence: str, colour: str) -> NavPanel:
        page = self._page(sentence, colour, [
            NavButton("run", lambda: self._run_tests(changed_only=False), text="Run the tests",
                      tooltip="The whole suite, 6 at a time; a report of what failed at the end."),
            NavButton("run", lambda: self._run_tests(changed_only=True), text="Run the changed tests",
                      tooltip="Only the test files changed since the last commit."),
            NavButton("column_stats", lambda: self._script("NIST report", ["dev/tools/nist_report.py"],
                                                          result=ROOT / "dev" / "test_results" / "nist_report.html"),
                      text="NIST report",
                      tooltip="The correct digits ChartLibre gets on NIST's reference datasets."),
            NavButton("export_rows", lambda: self._script("Compare with JMP", ["dev/tools/jmp_compare.py", "run"],
                                                          result=ROOT / "dev" / "test_results" / "comparison.html"),
                      text="Compare with JMP",
                      tooltip="Write the cases and run_all.jsl, open it in JMP (any version from 17, any "
                              "language; it runs itself, else run it "
                              "yourself), wait for it, then compare JMP's numbers with ChartLibre's."),
            NavButton("database_info", self._project_size, text="Project size",
                      tooltip="Lines of code and files now, and at each commit (dev/appsize.csv)."),
            NavButton("reload", lambda: self._script("Chart previews", ["dev/tools/make_chart_previews.py"],
                                                     result=ROOT / "app" / "charts" / "previews"),
                      text="Make chart previews",
                      tooltip="Draw again the example of every chart type that New plot shows."),
        ])
        return page

    def _ship_page(self, sentence: str, colour: str) -> NavPanel:
        page = self._page(sentence, colour, [
            NavButton("export_rows", self._build_bundle, text="Build the bundle",
                      tooltip="The installable package for this computer (.dmg on a Mac), in dist/."),
            NavButton("reload", lambda: self._dependencies(apply=False), text="Check library updates",
                      tooltip="What a library update would change; nothing is installed."),
            NavButton("reload", lambda: self._dependencies(apply=True), text="Update Python libraries",
                      tooltip="Install the latest releases and write them into requirements.txt; then run the "
                              "tests."),
            NavButton("project_report", self._compile_manual, text="Compile the user manual",
                      tooltip="app/docs/manual/user_manual.typ to PDF with Typst."),
            NavButton("operation_history", self._developer_manual, text="Developer manual",
                      tooltip="dev/DEVELOPMENT.md: how the code is laid out and how to extend it."),
        ])
        return page

    # ------------------------------------------------------------------
    # Running one long job
    # ------------------------------------------------------------------

    def _start(self, title: str, program: str, arguments: list[str], *, result: Path | None = None,
               finished: Callable[[int], None] | None = None, env: dict[str, str] | None = None) -> None:
        """Run *program* in the log; one job at a time."""
        if self._process is not None:
            QMessageBox.information(self, "Busy", "Another job is running: stop it first.")
            return
        self._log.clear()
        self._log.appendPlainText(f"$ {shlex.join([program, *arguments])}\n")
        self._status.setText(f"{title}: running...")
        self._result = result
        self._finished = finished
        self._open_button.setEnabled(False)
        process = QProcess(self)
        process.setWorkingDirectory(str(ROOT))
        process.setProcessChannelMode(QProcess.ProcessChannelMode.MergedChannels)
        environment = QProcessEnvironment.systemEnvironment()
        environment.insert("PYTHONUNBUFFERED", "1")
        environment.insert("CHARTLIBRE_ALL_PACKS", "1")  # tests and tools see every pack, not one person's switches
        for name, value in (env or {}).items():
            environment.insert(name, value)
        process.setProcessEnvironment(environment)
        process.readyReadStandardOutput.connect(self._read)
        process.finished.connect(lambda code, _status, title=title: self._done(title, code))
        process.errorOccurred.connect(lambda error, title=title: self._failed(title, error))
        self._process = process
        self._stop_button.setEnabled(True)
        process.start(program, arguments)

    def _script(self, title: str, arguments: list[str], **kwargs) -> None:
        self._start(title, PYTHON, arguments, **kwargs)

    def _read(self) -> None:
        if self._process is None:
            return
        data = self._process.readAllStandardOutput()
        text = data.data().decode("utf-8", "replace") # pyright: ignore[reportAttributeAccessIssue]
        self._log.moveCursor(QTextCursor.MoveOperation.End)
        self._log.insertPlainText(text)
        self._log.moveCursor(QTextCursor.MoveOperation.End)

    def _done(self, title: str, code: int) -> None:
        self._read()
        self._process = None
        self._stop_button.setEnabled(False)
        self._status.setText(f"{title}: {'done' if code == 0 else f'failed (exit {code})'}.")
        self._open_button.setEnabled(self._result is not None and self._result.exists())
        finished, self._finished = self._finished, None
        if finished is not None:
            finished(code)

    def _failed(self, title: str, error: QProcess.ProcessError) -> None:
        if error == QProcess.ProcessError.FailedToStart:
            self._log.appendPlainText(f"\nCould not start: {self._process.program() if self._process else ''}")
            self._process = None
            self._stop_button.setEnabled(False)
            self._status.setText(f"{title}: could not start.")

    def _stop(self) -> None:
        if self._process is not None:
            self._log.appendPlainText("\nStopping...")
            self._process.terminate()
            if not self._process.waitForFinished(3000):
                self._process.kill()

    def _open_result(self) -> None:
        if self._result is not None:
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(self._result)))

    def closeEvent(self, event) -> None:  # noqa: N802 - Qt's name
        self._stop()
        super().closeEvent(event)

    # ------------------------------------------------------------------
    # The jobs
    # ------------------------------------------------------------------

    def _run_tests(self, *, changed_only: bool) -> None:
        files = ["dev/tests"]
        if changed_only:
            import subprocess

            out = subprocess.run(["git", "status", "--porcelain"], cwd=ROOT, capture_output=True, text=True).stdout
            files = sorted({line[3:].split(" -> ")[-1] for line in out.splitlines()
                            if line[3:].startswith("dev/tests/test_") and line[3:].endswith(".py")})
            if not files:
                QMessageBox.information(self, "Tests", "No test file changed since the last commit.")
                return
        RESULTS.mkdir(parents=True, exist_ok=True)
        self._start("Tests", PYTHON, ["-m", "pytest", "-q", "-n", "6", f"--junitxml={JUNIT}", *files],
                    env={"QT_QPA_PLATFORM": "offscreen"}, finished=lambda _code: self._test_report())

    def _test_report(self) -> None:
        """What failed, from the JUnit file pytest wrote: each test, where, and the first line of why."""
        try:
            suites = ET.parse(JUNIT).getroot()
        except (OSError, ET.ParseError):
            return
        cases = list(suites.iter("testcase"))
        failed = [case for case in cases if case.find("failure") is not None or case.find("error") is not None]
        skipped = sum(1 for case in cases if case.find("skipped") is not None)
        lines = ["", "=" * 70, f"Report: {len(cases) - len(failed) - skipped} passed, {len(failed)} failed, "
                 f"{skipped} skipped."]
        for case in failed:
            problem = case.find("failure") if case.find("failure") is not None else case.find("error")
            message = (problem.get("message") or "").splitlines()[0][:200] if problem is not None else ""
            where = f"{case.get('file') or case.get('classname', '').replace('.', '/') + '.py'}"
            lines.append(f"  FAILED {where}::{case.get('name')}")
            if message:
                lines.append(f"         {message}")
        self._log.appendPlainText("\n".join(lines))
        self._status.setText(f"Tests: {len(failed)} failed of {len(cases)}.")

    def _project_size(self) -> None:
        """Today's size, and the last commits' from dev/appsize.csv."""
        def count(folder: str) -> tuple[int, int]:
            files = list((ROOT / folder).rglob("*.py"))
            return sum(len(path.read_text(errors="replace").splitlines()) for path in files), len(files)

        app_lines, app_files = count("app")
        test_lines, test_files = count("dev/tests")
        lines = [f"Now: app/ {app_lines:,} lines in {app_files} files; dev/tests {test_lines:,} lines in "
                 f"{test_files} files.", ""]
        rows: list[dict[str, str]] = []
        table = ROOT / "dev" / "appsize.csv"
        if table.exists():
            with table.open(newline="") as handle:
                rows = list(csv.DictReader(handle))
            lines.append("Last commits (dev/appsize.csv):")
            for row in rows[-15:]:  # the whole history is in the chart
                lines.append("  " + "  ".join(f"{key}={value}" for key, value in row.items()))
        self._log.clear()
        self._log.appendPlainText("\n".join(lines))
        self._status.setText("Project size.")
        if table.exists():
            self._size_chart(rows)

    def _size_chart(self, rows: list[dict[str, str]]) -> None:
        """Lines of code and of tests at each commit, against its date, in a window of its own."""
        from datetime import datetime

        from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg
        from matplotlib.figure import Figure

        dates: list[datetime] = [datetime.strptime(row["date"], "%Y-%m-%d %H:%M") for row in rows]
        figure = Figure(figsize=(8, 4.5), layout="constrained")
        axes = figure.add_subplot()
        for key, label in (("lines", "app/ lines"), ("code_lines", "app/ code lines"), ("test_lines", "test lines")):
            axes.plot(dates, [int(row[key]) for row in rows], label=label, linewidth=1.6) # pyright: ignore[reportArgumentType]
        axes.set_ylabel("lines")
        axes.set_title(f"ChartLibre's size, {len(rows)} commits")
        axes.grid(alpha=0.3)
        axes.legend()
        figure.autofmt_xdate()
        dialog = CardDialog(self, "Project size", QSize(900, 560))
        dialog.body.addWidget(FigureCanvasQTAgg(figure), 1)
        dialog.add_close()
        dialog.show()  # not modal: the log stays usable

    def _build_bundle(self) -> None:
        BUILD_WORK.mkdir(parents=True, exist_ok=True)
        self._script("Bundle", ["dev/tools/build_bundle.py", "--work", str(BUILD_WORK)], result=ROOT / "dist")

    def _dependencies(self, *, apply: bool) -> None:
        arguments = ["dev/tools/update_dependencies.py", "--python", PYTHON]
        if not apply:
            self._script("Library updates", [*arguments, "--dry-run"])
            return
        answer = QMessageBox.question(
            self, "Update libraries",
            "Install the latest releases into .python and write them into requirements.txt?\n"
            "The tests run afterwards; git restores requirements.txt if something breaks.")
        if answer == QMessageBox.StandardButton.Yes:
            self._script("Library update", [*arguments, "--write-pins", "--test"])

    def _compile_manual(self) -> None:
        import shutil

        typst = shutil.which("typst") or str(Path.home() / ".local" / "bin" / "typst")
        if not Path(typst).exists():
            QMessageBox.information(self, "Typst", "Typst is not installed: https://typst.app/open-source "
                                                   "(brew install typst).")
            return
        source = ROOT / "app" / "docs" / "manual" / "user_manual.typ"
        self._start("User manual", typst, ["compile", str(source)], result=source.with_suffix(".pdf"))

    def _developer_manual(self) -> None:
        path = ROOT / "dev" / "DEVELOPMENT.md"
        dialog = CardDialog(self, "Developer manual", QSize(900, 680))
        view = QTextBrowser(dialog)
        view.setOpenExternalLinks(True)
        view.setMarkdown(path.read_text(encoding="utf-8"))
        dialog.body.addWidget(view, 1)
        dialog.add_button("Open in the editor", lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(str(path))),
                          left=True)
        dialog.add_close()
        dialog.exec()


def main() -> int:
    os.chdir(ROOT)
    app = QApplication(sys.argv)
    app.setApplicationName("ChartLibre Developer")
    # As ChartLibre.py starts: the same sheet, palette and icon theme.
    apply_platform_style(app)
    ensure_icon_theme()
    window = DeveloperWindow()
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
