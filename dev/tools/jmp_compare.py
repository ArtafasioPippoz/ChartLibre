"""The comparison cases run in JMP: a folder with the tables and a JSL script, then JMP's numbers read back.

    python3 dev/tools/jmp_compare.py run [folder]     # all of it: write, open in JMP, wait, read, compare
    python3 dev/tools/jmp_compare.py write [folder]   # the cases' tables as CSV and run_all.jsl
    python3 dev/tools/jmp_compare.py read [folder]    # JMP's results into dev/tests/reference/jmp/<case>.json

The folder (dev/test_results/jmp_compare by default) holds each case's rows as CSV and run_all.jsl. The script
finds the tables in the folder ChartLibre wrote them in, or beside itself when the folder is copied to another
computer; //! on its first line makes JMP run it as it opens it. For each case it launches the platform with the
same roles and asks the report for each number by its English names - the outline's title and the column's
heading, which JMP matches in every language it speaks - and the row's place: jmp_results/<case>.txt has one
"name, value" line a number, "FAIL" where the report has no such cell. Reading it keeps JMP's numbers, version and
the date in dev/tests/reference/jmp/<case>.json, so the comparison runs without JMP from then on.

A case's "jmp" is {"outline": title (or titles, outer first), "column": heading or place, "row": place}, places
counted from 1 - with "group": place when the platform gives one report per By group or per response - or
{"jsl": expression} for a number no table shows (a cluster's size, from the saved clusters): the case's
"jmp_prepare" lines run first and leave what the expressions read.
"""
from __future__ import annotations

import datetime
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

PROJECT_DIR = Path(__file__).resolve().parents[2]
if str(PROJECT_DIR) not in sys.path:
    sys.path.insert(0, str(PROJECT_DIR))

from dev.tools import compare_results as cr

DEFAULT_FOLDER = PROJECT_DIR / "dev" / "test_results" / "jmp_compare"
RESULTS = "jmp_results"
SCRIPT = "run_all.jsl"
#: Written by the script once every case has run.
DONE = "done.txt"
JMP_DIR = cr.REFERENCE_DIR / "jmp"
FAILED = "FAIL"


# ----------------------------------------------------------------------
# The script
# ----------------------------------------------------------------------
def _string(text: str) -> str:
    """*text* as a JSL string literal (JSL escapes with \\!: \\!" a quote, \\!\\ a backslash)."""
    return '"' + str(text).replace("\\", "\\!\\").replace('"', '\\!"') + '"'


def _column(name: str) -> str:
    return f":Name( {_string(name)} )"


def _launch(case: dict[str, Any]) -> str:
    """The platform launched on dt with the case's roles, as obj."""
    roles = case["roles"]
    if case["analysis"] == "Distribution":
        return (f"obj = dt << Distribution( Continuous Distribution( Column( {_column(roles['y'])} ),\n"
                "\t\tCustomize Summary Statistics( Skewness( 1 ), Kurtosis( 1 ) ) ) );")
    if case["analysis"] == "Oneway":
        return (f"obj = dt << Oneway( Y( {_column(roles['y'])} ), X( {_column(roles['x'])} ),\n"
                "\t\tMeans/Anova( 1 ), Unequal Variances( 1 ) );")
    if case["analysis"] == "Fit Model":
        effects = ", ".join(_column(name) for name in roles["factors"])
        return (f"obj = dt << Fit Model( Y( {_column(roles['y'])} ), Effects( {effects} ),\n"
                '\t\tPersonality( "Standard Least Squares" ), Emphasis( "Effect Leverage" ), Run );')
    if case["analysis"] == "Bivariate":
        return f"obj = dt << Bivariate( Y( {_column(roles['y'])} ), X( {_column(roles['x'])} ), Fit Line );"
    if case["analysis"] in ("Contingency", "Logistic"):
        return f"obj = dt << {case['analysis']}( Y( {_column(roles['y'])} ), X( {_column(roles['x'])} ) );"
    if case["analysis"] == "Nonlinear":
        model = case["model"]
        start = ", ".join(f"{name} = {float(value)!r}" for name, value in model["start"].items())
        return (f'dt << New Column( "ChartLibre model", Numeric, Continuous,\n'
                f'\t\tFormula( Parameter( {{{start}}}, {model["jsl"]} ) ) );\n'
                f'obj = dt << Nonlinear( Y( {_column(roles["y"])} ), X( :Name( "ChartLibre model" ) ), Newton, Finish );')
    if case["analysis"] == "Hierarchical Cluster":
        columns = ", ".join(_column(name) for name in roles["columns"])
        return (f'obj = dt << Hierarchical Cluster( Y( {columns} ), Method( "Ward" ), Standardize Data( 1 ),\n'
                f'\t\tNumber of Clusters( {int(roles["clusters"])} ) );')
    if case["analysis"] == "Partition":
        factors = ", ".join(_column(name) for name in roles["factors"])
        return (f"obj = dt << Partition( Y( {_column(roles['y'])} ), X( {factors} ),\n"
                f"\t\tMinimum Size Split( {int(roles['min_leaf'])} ) );")
    if case["analysis"].startswith("Clinical "):
        return _launch_clinical(case)
    raise ValueError(f"No JMP platform for {case['analysis']}.")


def _launch_clinical(case: dict[str, Any]) -> str:
    """The platforms of the clinical trials cases; with a By, or several terms, obj is a list."""
    roles = case["roles"]
    by = f", By( {', '.join(_column(name) for name in roles['by'])} )" if roles.get("by") else ""
    if case["analysis"] in ("Clinical baseline", "Clinical visits"):
        parts = [f"Continuous Distribution( Column( {_column(name)} ) )" for name in roles["continuous"]]
        parts += [f"Nominal Distribution( Column( {_column(name)} ) )" for name in roles.get("nominal", [])]
        return f"obj = dt << Distribution( {', '.join(parts)}{by} );"
    arm = _column(roles["arm"])
    if case["analysis"] == "Clinical risk difference":
        terms = ", ".join(_column(name) for name in roles["terms"])
        return (f"obj = dt << Contingency( Y( {terms} ), X( {arm} ), Two Sample Test for Proportions( 1 ),\n"
                "\t\tFisher's Exact Test( 1 ) );")
    events = ", ".join(str(int(code)) for code in roles["events"])
    censored = (f'dt << New Column( "ChartLibre censored", Numeric, "Nominal",\n\t\tSet Each Value( '
                f'If( Contains( {{{events}}}, {_column(roles["status"])} ), 0, 1 ) ) );\n')
    time = f'Y( {_column(roles["time"])} ), Censor( :Name( "ChartLibre censored" ) ), Censor Code( 1 )'
    if case["analysis"] == "Clinical survival":
        return censored + f"obj = dt << Survival( {time}, Grouping( {arm} ) );"
    if case["analysis"] == "Clinical hazard ratio":
        # No Get Text on this report: it crashes JMP 17.0.0 on macOS. Reading its columns does not.
        other = _column(roles["interaction"]) if "interaction" in roles else ""
        effects = f"{arm}, {other}, {arm} * {other}" if other else arm
        return censored + (f"obj = dt << Fit Model( {time}, Effects( {effects} ){by},\n"
                           '\t\tPersonality( "Proportional Hazard" ), '
                           "Run( Likelihood Ratio Tests( 1 ), Risk Ratios( 1 ) ) );")
    raise ValueError(f"No JMP platform for {case['analysis']}.")


def _modelling_types(case: dict[str, Any], frame: Any) -> list[str]:
    """The roles' columns set as JMP should read them: text nominal, numbers continuous unless the case says."""
    roles = case["roles"]
    kinds: dict[str, str] = {}
    for key in ("y", "x"):
        if key in roles:
            kinds[roles[key]] = "Continuous" if frame[roles[key]].dtype.kind in "fiu" else "Nominal"
    factors = roles.get("factors", {})
    for name, kind in (factors.items() if isinstance(factors, dict) else ((name, "continuous") for name in factors)):
        kinds[name] = "Continuous" if kind == "continuous" else kind.capitalize()
    for name in roles.get("columns", []):
        kinds[name] = "Continuous"
    return [f'Column( dt, {_string(name)} ) << Set Modeling Type( "{kind}" );' for name, kind in kinds.items()]


def _jsl_folder(folder: Path) -> str:
    """*folder* as a JSL string's text, with its closing slash: JMP takes "/" on every system."""
    text = folder.resolve().as_posix()
    return _string(text if text.endswith("/") else text + "/")[1:-1]


def _cell(jmp: dict[str, Any]) -> str:
    """The JSL that reads one number: a cell of the report rep - its outline and column by English name, its row by
    place - or the case's own JSL expression ({"jsl": ...}), computed after its "jmp_prepare" lines."""
    if "jsl" in jmp:
        return f"({jmp['jsl']})"
    column = jmp["column"]
    column_box = f"Number Col Box( {int(column)} )" if isinstance(column, int) else f"Number Col Box( {_string(column)} )"
    outlines = [jmp["outline"]] if isinstance(jmp["outline"], str) else jmp["outline"]
    path = "".join(f"[Outline Box( {_string(title)} )]" for title in outlines)
    report = f"Report( obj[{int(jmp['group'])}] )" if "group" in jmp else "rep"
    return f"({report}{path}[{column_box}] << Get)[{int(jmp['row'])}]"


def case_script(case: dict[str, Any]) -> str:
    out = f'here || "{RESULTS}/{case["name"]}.txt"'
    body = [f'dt = Open( here || "{case["name"]}.csv" );',
            *_modelling_types(case, cr.case_table(case)),
            _launch(case),
            "If( !Is List( obj ), rep = Report( obj ) );",
            *case.get("jmp_prepare", []),
            'text = "JMP\\!t" || JMP Version() || "\\!N";']
    for number in case["numbers"]:
        body.append(f'text ||= {_string(number["name"])} || "\\!t" || '
                    f'Try( Char( {_cell(number["jmp"])} ), "{FAILED}" ) || "\\!N";')
    body += [f"Save Text File( {out}, text );", "If( Is List( obj ), obj[1], obj ) << Close Window;", "Close( dt, No Save );"]
    # A case that fails writes why, and the others still run.
    return "\n".join([f"// {case['name']}: {case['analysis']}", "Try(",
                      *("\t" + line.replace("\n", "\n\t") for line in body),
                      f'\t, Save Text File( {out}, "ERROR\\!t" || Char( exception_msg ) )',
                      ");"])


def write(folder: Path = DEFAULT_FOLDER) -> Path:
    """The cases' tables (CSV, the rows each case analyses) and run_all.jsl in *folder*; returns the script."""
    folder = Path(folder)
    (folder / RESULTS).mkdir(parents=True, exist_ok=True)
    cases = [cr.load_case(path) for path in cr.case_paths()]
    first = cases[0]["name"]
    header = ["//!",
              "// ChartLibre's comparison cases, for JMP 17 or later in any language. The //! above makes JMP run",
              "// it as it opens it (else: Edit > Run Script); it writes jmp_results/<case>.txt.",
              "Names Default To Here( 1 );",
              "// The folder ChartLibre wrote the cases in; else (the folder copied to another computer) the",
              "// folder of this script, opened from its file.",
              f'here = "{_jsl_folder(folder)}";',
              f'If( !File Exists( here || "{first}.csv" ), here = Get Default Directory() );',
              f'If( !File Exists( here || "{first}.csv" ),',
              '\tThrow( "The cases\' CSV files are not in " || here || ". Open run_all.jsl from its folder." )',
              ");",
              f'Create Directory( here || "{RESULTS}" );']
    parts = ["\n".join(header)]
    for case in cases:
        cr.case_table(case).to_csv(folder / f"{case['name']}.csv", index=False)
        parts.append(case_script(case))
    parts.append(f'Save Text File( here || "{RESULTS}/{DONE}", "{len(cases)} cases" );\n'
                 f'Show( "ChartLibre cases done: {len(cases)}" );')
    script = folder / SCRIPT
    script.write_text("\n\n".join(parts) + "\n", encoding="utf-8")
    return script


# ----------------------------------------------------------------------
# Running it in JMP
# ----------------------------------------------------------------------
def _version(path: Path) -> tuple[int, ...]:
    """The version in a JMP install's path ("JMP Pro 17.app", "SAS/JMP/18/jmp.exe"), for the newest first."""
    numbers = re.findall(r"\b(\d{2})\b", str(path))
    return tuple(int(n) for n in numbers[-1:]) or (0,)


def _mac_installs() -> list[Path]:
    found: list[Path] = []
    try:  # Spotlight: any folder, any disk it indexes
        query = "kMDItemCFBundleIdentifier == 'com.sas.jmp*'"
        found += [Path(line) for line in subprocess.run(["mdfind", query], capture_output=True, text=True,
                                                        timeout=20).stdout.splitlines() if line.endswith(".app")]
    except (OSError, subprocess.SubprocessError):
        pass
    for folder in (Path("/Applications"), Path.home() / "Applications"):
        found += sorted(folder.glob("JMP*.app")) + sorted(folder.glob("*/JMP*.app"))
    return found


def _windows_installs() -> list[Path]:
    found: list[Path] = []
    roots = {os.environ.get(name, "") for name in ("ProgramW6432", "ProgramFiles", "ProgramFiles(x86)", "LOCALAPPDATA")}
    for root in filter(None, roots):
        for pattern in ("SAS/JMP*/*/jmp.exe", "SAS/JMP*/jmp.exe", "JMP*/*/jmp.exe", "Programs/SAS/JMP*/*/jmp.exe"):
            found += Path(root).glob(pattern)
    return found


def find_jmp() -> Path | None:
    """The newest JMP installed on this computer, wherever it is (a Mac's .app, Windows' jmp.exe); None when none
    is found (JMP does not run on Linux)."""
    found = _mac_installs() if sys.platform == "darwin" else _windows_installs() if sys.platform == "win32" else []
    found = [path for path in dict.fromkeys(found) if path.exists()]
    return max(found, key=_version) if found else None


def open_in_jmp(script: Path) -> str:
    """Open *script* in JMP (it runs itself: //!); what was done, in words."""
    jmp = find_jmp()
    try:
        if sys.platform == "darwin":
            if jmp is not None:
                subprocess.run(["open", "-a", str(jmp), str(script)], check=True)
                return f"Opened in {jmp}."
            # Spotlight off: Launch Services still knows the application by its identifier.
            if subprocess.run(["open", "-b", "com.sas.jmp", str(script)], check=False).returncode == 0:
                return "Opened in JMP."
        elif sys.platform == "win32":
            if jmp is not None:
                subprocess.Popen([str(jmp), str(script)])
                return f"Opened in {jmp}."
            os.startfile(script)  # type: ignore[attr-defined]  # .jsl files open in JMP where it is installed
            return "Opened with the program .jsl files open in."
    except (OSError, subprocess.SubprocessError):
        pass
    return "JMP was not found: open run_all.jsl in JMP yourself; this waits for it."


def wait_for_jmp(folder: Path, timeout: float = 3600.0, every: float = 1.0) -> bool:
    """True once the script has written done.txt; False after *timeout* seconds."""
    done = Path(folder) / RESULTS / DONE
    started = last = time.monotonic()
    while not done.exists():
        now = time.monotonic()
        if now - started > timeout:
            return False
        if now - last >= 30:
            print(f"  still waiting ({int(now - started)} s)...", flush=True)
            last = now
        time.sleep(every)
    return True


def run(folder: Path = DEFAULT_FOLDER) -> int:
    """Write the folder, have JMP run it (or wait for the user to), read the results and print the comparison."""
    folder = Path(folder)
    script = write(folder)
    for old in (folder / RESULTS).glob("*.txt"):
        old.unlink()
    print(f"Written {script}.", flush=True)
    print(open_in_jmp(script), flush=True)
    print("Waiting for JMP to finish (Stop to give up)...", flush=True)
    if not wait_for_jmp(folder):
        print("JMP did not finish within an hour.")
        return 1
    print("JMP has finished.\n", flush=True)
    not_found = read(folder)
    print("Not found in JMP's results:\n  " + "\n  ".join(not_found) if not_found
          else "Every number found in JMP's results.")
    print()
    print(cr.report_table())
    print(f"As a page: {cr.write_pages()}")
    return 0


# ----------------------------------------------------------------------
# Reading JMP's results back
# ----------------------------------------------------------------------
def parse_results(text: str) -> tuple[str, dict[str, float], str]:
    """JMP's version, the numbers it gave by name (FAIL and unreadable cells left out), and the error that
    stopped the case ("" when none)."""
    version, values = "", {}
    for line in text.lstrip("\ufeff").splitlines():
        name, _, value = line.partition("\t")
        if name == "ERROR":
            return version, values, value.strip()
        if name == "JMP":
            version = value.strip()
            continue
        try:
            values[name] = float(value)
        except ValueError:
            pass
    return version, values, ""


def read(folder: Path = DEFAULT_FOLDER) -> list[str]:
    """JMP's numbers for every case it ran, kept in dev/tests/reference/jmp/<case>.json; returns what is missing
    ("case: number", "case: not run", "case: failed in JMP: why")."""
    folder = Path(folder)
    missing: list[str] = []
    JMP_DIR.mkdir(parents=True, exist_ok=True)
    for path in cr.case_paths():
        case = cr.load_case(path)
        results = folder / RESULTS / f"{case['name']}.txt"
        if not results.exists():
            missing.append(f"{case['name']}: not run")
            continue
        version, values, error = parse_results(results.read_text(encoding="utf-8", errors="replace"))
        if error:
            missing.append(f"{case['name']}: failed in JMP: {error}")
            continue
        values = {name: values[name] for name in cr.number_names(case) if name in values}
        missing += [f"{case['name']}: {number['name']} ({number['jmp']})" for number in case["numbers"]
                    if number["name"] not in values]
        kept = {"program": "JMP", "version": version, "date": datetime.date.today().isoformat(), "values": values}
        (JMP_DIR / f"{case['name']}.json").write_text(json.dumps(kept, indent=2) + "\n", encoding="utf-8")
    return missing


if __name__ == "__main__":
    action = sys.argv[1] if len(sys.argv) > 1 else "write"
    target = Path(sys.argv[2]) if len(sys.argv) > 2 else DEFAULT_FOLDER
    if action == "run":
        sys.exit(run(target))
    if action == "write":
        written = write(target)
        print(f"Written {written} and the cases' tables beside it.\n"
              "Copy the folder to a computer with JMP 17, open run_all.jsl and run it (Edit > Run Script);\n"
              f"then copy it back here and run: jmp_compare.py read {target}.")
    elif action == "read":
        not_found = read(target)
        print("Not found in JMP's results:\n  " + "\n  ".join(not_found) if not_found
              else "Every number found in JMP's results.")
        print()
        print(cr.report_table())
        print(f"As a page: {cr.write_pages()}")
    else:
        sys.exit(f"Unknown action {action!r}: run, write or read.")
