#import "helpers.typ": *

= Settings, styles and the log <settings-chapter>

== Settings

*Settings* (the ChartLibre menu on macOS, the rail on Windows and Linux) holds the preferences of this installation — they belong to the computer, not to a project:

#defs(
  [*App style*], [The look of the interface. The platform's native style, plus any Qt styles installed on the system (Breeze, Fusion, ...) and *Browse…* for a Qt stylesheet (`.qss`) of your own.],
  [*Theme*], [*Light*, *Dark*, or *Same as the system*.],
  [*Language*], [*Auto* follows the operating system's language, falling back to English. Each language is listed under its own name: English, *Italiano* and *Français* are complete; *Español* and *Deutsch* are only started and still read mostly English.],
  [*Default export format*], [The format *Save figure* proposes: PNG, JPEG, SVG or PDF.],
  [*Default chart style*], [The chart style of every figure that has none of its own (see below).],
  [*Selected points*], [How the points of *Selected* rows show on a chart: *Bold, like JMP* (the series' own marker, darker and solid), *Ring*, or *Highlight colour*, and their size as a percentage of the series' marker.],
  [*Reports*], [A *How to read this* box under each report's main result, a *What next?* section at the end of every table analysis, and how many of the analyses opened last the navigation bar lists under *Recent* (0 hides the section).],
  [*Packages*], [The extension packs, each with a check box: a pack adds analyses, chart types or file readers for a field. The first start asks the same question. See @packs.],
  [*Advanced*], [Closed unless something in it was changed: the settings below.],
  [*SQL guard*], [*Refuse SQL that would change the database* (on by default, shown in red): `UPDATE`, `DELETE`, `DROP` and the like are refused when a query is saved or typed and when a project is opened. Switch it off only if you know why you need to.],
  [*Database*], [*Optimize the project's database...* checks the open project's database, offers to fix what is wrong, then compacts it.],
  [*Functions and scripts*], [*Filter unsafe commands* (on by default) refuses imports, `eval`, `exec`, `open`, NumPy's file and pickle functions and names starting with `_` in the workpad, and reads every formula before SymPy runs it: text in quotes, `.attribute` and names that are not maths are refused. It stops mistakes and lines pasted from the web; it is not a sandbox. Code from a project made on another computer - its functions, its analysis functions, its models - runs only once you trust it, whatever this setting says. *Show Functions and scripts in the navigation bar* is off on a new installation: tick it to have it under *Tools*.],
  [*Log*], [*Clear the log at start* keeps only the current session in the log; *View the log…* opens it.],
)

The style and the language are applied the next time ChartLibre starts, as the window says: changing them in a running application would leave half the window in the old style or language.

== Chart styles

A *Matplotlib style* sets the base look of every chart in a figure: colours, fonts, line widths, grid, tick direction. Each figure picks its style on the Figure tab, under *Style*: Matplotlib's built-in styles, the *SciencePlots* styles for journal figures, the *Apps* styles that look like JMP, Minitab and SPSS charts, or a `.mplstyle` file of your own. *Apply to all figures* gives every figure of the project the same style (undoable). A figure with no style of its own uses the *Default chart style* chosen in *Settings*.

The *Edit* button beside the style opens the *Matplotlib Style Editor*:

- a *style stack* to combine several styles (each overriding the previous one);
- a *parameter editor* to add, change or reset individual settings (rcParams), with an editor suited to each — colour picker, check box, number, line style, marker, colormap, font list;
- a live *preview* of the current figure with the edited style;
- *Save* writes the result as a `.mplstyle` file, which can then be chosen for any figure.

The *property cycle* (`axes.prop_cycle`) is what the series of a chart take in turn: the first series the first colour, the second the second, and so on, starting again after the last. Its *Edit…* button opens it as a table, a row for each place in the cycle and a column for each property: colour, line style, marker, line width, marker size, opacity. *Add row*, *Remove row*, *Up* and *Down* change the rows; a new row takes a colour, line style or marker not yet used. The property menu beside them adds or removes a column. *Colours from* fills the colour column at once, with colours taken from a colormap at even steps or with another style's colours. Below are a preview, a line for each row, and the cycle as the style file writes it, which can also be typed. *OK* waits for a cycle Matplotlib can use and says what is wrong with one it cannot.

A series whose line style or marker is *Default* takes those of its place in the cycle, as it takes its colour: a style that alternates solid, dashed and dotted lines, as journal styles do for black-and-white printing, draws each series in its own. A series with a line style or a marker of its own keeps it.

== The log <log>

The *Log viewer* (*Settings > Log > View the log…*, or the link in the status bar after an error) shows what ChartLibre has done and what went wrong: projects opened, imports, operations, rows a chart could not use, errors. It is the first place to look when a chart is emptier than expected, and the thing to attach to a bug report.

*Clear log* (in red) empties the log after asking for confirmation.

== The assistant <assistant>

The *Assistant* panel answers questions about the project in a conversation. The model asks for what it needs - a table's columns, a query, an analysis, a chart - and ChartLibre runs each step itself, then hands back the result. The status bar turns blue while it works, and *Stop* ends it. It is optional: everything else works without it.

#note[
  *The assistant is under development and not tested*, and it is off on a new installation: *Settings > Assistant > Show the Assistant in the navigation bar* turns it on.
]

*Settings > Assistant* chooses the provider and how far it may go: read only; analyses and charts; or changes to the data, each confirmed first and undoable. A provider that sends data asks your consent before anything is sent. A key is kept in the system's keychain, not in the project or the settings.

#table(
  columns: (auto, 1fr),
  [*Claude*], [Anthropic's models, with your API key. The data leave the computer. Meant for analyses and charts.],
  [*GitHub Models*], [With your GitHub token. The data leave the computer.],
  [*Ollama*], [A model on your computer, or on another one if you give its address (the data then go there, and consent is asked). *Context* sets how much of the conversation it holds: more takes more memory. On 8 GB use a small model such as `llama3.2`: a larger one can slow the whole computer, and *Try* warns about it.],
  [*Apple Foundation Models*], [The model built into macOS 26 or newer, on an Apple chip with Apple Intelligence on: no key, and nothing leaves the Mac. It needs Apple's command line tools the first time (`xcode-select --install`), and only reads the project: its 4096 tokens do not leave room for analyses.],
)

Small local models answer simple questions about the data well, but often choose the wrong step for an analysis or a chart. Check what they report against the tables and the figures they name.

== Credits

*Credits* (in the ChartLibre menu on macOS, the *Menu* button elsewhere) names the application and its version, and the open-source libraries it is built on — Qt and PySide6, Matplotlib, NumPy, pandas, SciPy, statsmodels, scikit-learn and others, each with its installed version and licence. It also credits the work of others that ships with ChartLibre or that it draws on — the SciencePlots styles by John D. Garrett, the system icon sets — and the sources of the demo data: the Palmer penguins, NOAA's Mauna Loa CO₂ record, WDC-SILSO's sunspot number, NASA's GISTEMP, the USGS earthquake catalogue, the UCI Yeast dataset, Anscombe's quartet, Will Burtin's antibiotic data, the NIST StRD reference data sets and others. Each name links to its source.
