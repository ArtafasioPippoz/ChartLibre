"""The comparison cases run in JMP 17: a folder with the tables and a JSL script, then JMP's numbers read back.

    python3 dev/tools/jmp_compare.py run [folder]     # all of it: write, open in JMP, wait, read, compare
    python3 dev/tools/jmp_compare.py write [folder]   # the cases' tables as CSV and run_all.jsl
    python3 dev/tools/jmp_compare.py read [folder]    # JMP's results into dev/tests/reference/jmp/<case>.json

The folder (dev/test_results/jmp_compare by default) can be copied to any computer with JMP: open run_all.jsl
there and run it (Edit > Run Script). The script finds its tables beside itself, runs each case's platform with
the same roles, and writes every table of each report - all of them, so a renamed table does not lose the
others - to jmp_results/<case>.txt, one cell a line: table, outline title, column, heading, row, value. Copy the folder back and
read it: each number of the case is found by its "jmp" path (dev/tools/compare_results.py) and kept with JMP's
version and the date, so the comparison runs without JMP from then on.

A "jmp" path is "Outline/Row/Column" (a cell), "Outline/Column" (the table's first row) or "Outline/Row" (the
table's numbers column). A row is named by its text cells together ("25.0% quartile", "Brown-Forsythe").
"""
from __future__ import annotations

import datetime
import json
import os
import sys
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


# ----------------------------------------------------------------------
# The script
# ----------------------------------------------------------------------
#: Writes every Table Box of a report, a cell a line, with the title of the outline it is in.
_DUMP = r'''dumpReport = Function( {rep, file},
	{Default Local},
	text = "JMP\!t" || JMP Version() || "\!N";
	boxes = rep << XPath( "//TableBox" );
	For( b = 1, b <= N Items( boxes ), b++,
		tb = boxes[b];
		title = "";
		p = tb << Parent;
		guard = 0;
		While( title == "" & guard < 50,
			guard++;
			If( Is Empty( p ), Break() );
			If( (p << Class Name) == "OutlineBox",
				title = p << Get Title,
				p = p << Parent
			);
		);
		c = tb << Child;
		k = 0;
		While( !Is Empty( c ),
			k++;
			Try(
				head = c << Get Heading;
				v = c << Get;
				If( Is List( v ),
					For( i = 1, i <= N Items( v ), i++,
						text ||= Char( b ) || "\!t" || title || "\!t" || Char( k ) || "\!t" || head || "\!t" || Char( i ) || "\!t"
						 || Char( v[i] ) || "\!N"
					),
					For( i = 1, i <= N Rows( v ), i++,
						text ||= Char( b ) || "\!t" || title || "\!t" || Char( k ) || "\!t" || head || "\!t" || Char( i ) || "\!t"
						 || Char( v[i], 40 ) || "\!N"
					)
				)
			);
			c = c << Sib;
		);
	);
	Save Text File( file, text );
);
'''


def _column(name: str) -> str:
    return ':Name("' + name.replace('"', '\\"') + '")'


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
    raise ValueError(f"No JMP platform for {case['analysis']}.")


def _modelling_types(case: dict[str, Any], frame: Any) -> list[str]:
    """The roles' columns set as JMP should read them: text nominal, numbers continuous unless the case says."""
    roles = case["roles"]
    kinds: dict[str, str] = {}
    for key in ("y", "x"):
        if key in roles:
            kinds[roles[key]] = "Continuous" if frame[roles[key]].dtype.kind in "fiu" else "Nominal"
    for name, kind in roles.get("factors", {}).items():
        kinds[name] = "Continuous" if kind == "continuous" else kind.capitalize()
    return [f'Column( dt, "{name}" ) << Set Modeling Type( "{kind}" );' for name, kind in kinds.items()]


def _jsl_folder(folder: Path) -> str:
    """*folder* as a JSL string's text, with its closing slash: JMP takes "/" on every system."""
    text = folder.resolve().as_posix().replace("\\", "\\\\").replace('"', '\\"')
    return text if text.endswith("/") else text + "/"


def case_script(case: dict[str, Any]) -> str:
    out = f'here || "{RESULTS}/{case["name"]}.txt"'
    body = [f'dt = Open( here || "{case["name"]}.csv" );',
            *_modelling_types(case, cr.case_table(case)),
            _launch(case),
            f"dumpReport( Report( obj ), {out} );",
            "obj << Close Window;",
            "Close( dt, No Save );"]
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
              "// ChartLibre's comparison cases, for JMP 17. The //! above makes JMP run it as it opens it (else:",
              "// Edit > Run Script); it reads the CSV files beside it and writes jmp_results/<case>.txt.",
              "Names Default To Here( 1 );",
              "// The folder ChartLibre wrote the cases in; else (the folder copied to another computer) the",
             "// folder of this script, opened from its file.",
             f'here = "{_jsl_folder(folder)}";',
             f'If( !File Exists( here || "{first}.csv" ), here = Get Default Directory() );',
             f'If( !File Exists( here || "{first}.csv" ),',
             f'\tThrow( "The cases\' CSV files are not in " || here || ". Open run_all.jsl from its folder." )',
             ");",
             f'Create Directory( here || "{RESULTS}" );']
    parts = ["\n".join(header), _DUMP]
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
def find_jmp() -> Path | None:
    """JMP's application on this Mac (17 preferred, Pro or not, on any disk Spotlight indexes); None elsewhere."""
    if sys.platform != "darwin":
        return None
    import subprocess

    found: list[Path] = []
    try:
        query = "kMDItemCFBundleIdentifier == 'com.sas.jmp*'"
        found += [Path(line) for line in subprocess.run(["mdfind", query], capture_output=True, text=True,
                                                        timeout=20).stdout.splitlines() if line.endswith(".app")]
    except (OSError, subprocess.SubprocessError):
        pass
    for folder in (Path("/Applications"), Path.home() / "Applications"):
        found += sorted(folder.glob("JMP*.app")) + sorted(folder.glob("*/JMP*.app"))
    found = [path for path in dict.fromkeys(found) if path.exists()]
    return next((path for path in found if " 17" in path.name), found[0] if found else None)


def open_in_jmp(script: Path) -> str:
    """Open *script* in JMP (it runs itself: //!); what was done, in words."""
    import subprocess

    if sys.platform == "darwin":
        jmp = find_jmp()
        if jmp is not None:
            subprocess.run(["open", "-a", str(jmp), str(script)], check=False)
            return f"Opened in {jmp.name}."
    elif sys.platform == "win32":
        try:
            os.startfile(script)  # type: ignore[attr-defined]  # .jsl opens in JMP where JMP is installed
            return "Opened with the program .jsl files open in."
        except OSError:
            pass
    return "JMP was not found: open run_all.jsl in JMP yourself."


def wait_for_jmp(folder: Path, timeout: float = 3600.0, every: float = 1.0) -> bool:
    """True once the script has written done.txt; False after *timeout* seconds."""
    import time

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
    for case in (folder / RESULTS).glob("*.txt"):
        text = case.read_text(encoding="utf-8", errors="replace")
        if text.startswith("ERROR\t"):
            print(f"{case.stem} failed in JMP: {text[6:].strip()}")
    not_found = read(folder)
    print("Not found in JMP's results:\n  " + "\n  ".join(not_found) if not_found
          else "Every number found in JMP's results.")
    print()
    print(cr.report("jmp"))
    return 0


# ----------------------------------------------------------------------
# Reading JMP's results back
# ----------------------------------------------------------------------
def _norm(text: str) -> str:
    return " ".join(str(text).replace("’", "'").split()).casefold()


def _number(text: str) -> float | None:
    try:
        return float(text)
    except ValueError:
        return None


#: The report's words in an Italian JMP 17, in English: titles, column headings and row labels are written in
#: JMP's own language, and the cases name them in English. Another language is added the same way.
TRANSLATIONS: dict[str, str] = {
    # titles
    "Quantili": "Quantiles", "Statistiche di riepilogo": "Summary Statistics", "Riepilogo della stima": "Summary of Fit",
    "Analisi della varianza": "Analysis of Variance", "Stime dei parametri": "Parameter Estimates",
    "Test degli effetti": "Effect Tests", "Verifica che le varianze siano uguali": "Tests that the Variances are Equal",
    "Test di Welch": "Welch's Test",
    # headings
    "Rapporto F": "F Ratio", "Stima": "Estimate", "Errore std": "Std Error", "Termine": "Term", "Origine": "Source",
    # row labels
    "massimo": "maximum", "mediana": "median", "minimo": "minimum", "Media": "Mean", "Dev std": "Std Dev",
    "Errore std della media": "Std Err Mean", "Media superiore al 95%": "Upper 95% Mean",
    "Media inferiore al 95%": "Lower 95% Mean", "Asimmetria": "Skewness", "Curtosi": "Kurtosis",
    "R-quadro": "RSquare", "R-quadro corretto": "RSquare Adj", "Scarto quadratico medio": "Root Mean Square Error",
    "Media della risposta": "Mean of Response", "Osservazioni (o somme pesate)": "Observations (or Sum Wgts)",
    "Intercetta": "Intercept",
}
_ENGLISH = {" ".join(key.split()).casefold(): value for key, value in TRANSLATIONS.items()}


def _english(text: str) -> str:
    return _ENGLISH.get(" ".join(text.split()).casefold(), text)


def parse_results(text: str) -> tuple[str, list[dict[str, Any]]]:
    """JMP's version, and its tables: {"title", "columns": [{"heading", "values": [str]}]} in report order."""
    version = ""
    found: dict[int, dict[str, Any]] = {}
    for line in text.lstrip("\ufeff").splitlines():
        cells = line.split("\t")
        if cells[0] == "JMP" and len(cells) == 2:
            version = cells[1]
            continue
        if len(cells) != 6 or not cells[0].isdigit():
            continue
        table = found.setdefault(int(cells[0]), {"title": _english(cells[1]), "columns": {}})
        column = table["columns"].setdefault(int(cells[2]), {"heading": _english(cells[3]), "values": []})
        column["values"].append(_english(cells[5]))
    tables = [found[key] for key in sorted(found)]
    for table in tables:
        table["columns"] = [table["columns"][key] for key in sorted(table["columns"])]
    return version, tables


def _text_columns(table: dict[str, Any]) -> list[dict[str, Any]]:
    return [column for column in table["columns"]
            if any(value.strip() not in ("", ".") and _number(value) is None for value in column["values"])]


def _row_of(table: dict[str, Any], label: str) -> int | None:
    texts = _text_columns(table)
    rows = max((len(column["values"]) for column in texts), default=0)
    for i in range(rows):
        cells = [column["values"][i] for column in texts if i < len(column["values"])]
        if _norm(" ".join(cells)) == _norm(label) or any(_norm(cell) == _norm(label) for cell in cells):
            return i
    return None


def _column_of(table: dict[str, Any], heading: str) -> dict[str, Any] | None:
    return next((column for column in table["columns"] if _norm(column["heading"]) == _norm(heading)), None)


def find(tables: list[dict[str, Any]], path: str) -> float | None:
    """The number at a case's "jmp" path, or None when no table has it."""
    title, *rest = path.split("/")
    for table in (table for table in tables if _norm(table["title"]) == _norm(title)):
        value: str | None = None
        if len(rest) == 2:
            row, column = _row_of(table, rest[0]), _column_of(table, rest[1])
            if row is not None and column is not None and row < len(column["values"]):
                value = column["values"][row]
        elif len(rest) == 1:
            column = _column_of(table, rest[0])
            if column is not None and column["values"]:
                value = column["values"][0]
            else:
                row = _row_of(table, rest[0])
                numbers = [column for column in table["columns"] if column not in _text_columns(table)]
                if row is not None and numbers and row < len(numbers[0]["values"]):
                    value = numbers[0]["values"][row]
        if value is not None and _number(value) is not None:
            return _number(value)
    return None


def read(folder: Path = DEFAULT_FOLDER) -> list[str]:
    """JMP's numbers for every case it ran, kept in dev/tests/reference/jmp/<case>.json; returns what was not
    found ("case: number"), which needs its "jmp" path corrected."""
    folder = Path(folder)
    missing: list[str] = []
    JMP_DIR.mkdir(parents=True, exist_ok=True)
    for path in cr.case_paths():
        case = cr.load_case(path)
        results = folder / RESULTS / f"{case['name']}.txt"
        if not results.exists():
            missing.append(f"{case['name']}: not run")
            continue
        version, tables = parse_results(results.read_text(encoding="utf-8", errors="replace"))
        values: dict[str, float] = {}
        for number in case["numbers"]:
            value = find(tables, number["jmp"])
            if value is None:
                missing.append(f"{case['name']}: {number['name']} ({number['jmp']})")
            else:
                values[number["name"]] = value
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
              f"then copy it back here and choose \"Read JMP's results\" (or: jmp_compare.py read {target}).")
    elif action == "read":
        not_found = read(target)
        print("Not found in JMP's results:\n  " + "\n  ".join(not_found) if not_found
              else "Every number found in JMP's results.")
        print()
        print(cr.report("jmp"))
    else:
        sys.exit(f"Unknown action {action!r}: write or read.")
