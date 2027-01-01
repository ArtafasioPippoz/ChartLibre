#import "helpers.typ": *

= Getting started <getting-started>

== Installing ChartLibre

Nothing else needs installing — not even Python. Download one file from the project's page on GitHub (#link("https://github.com/ArtafasioPippoz/ChartLibre")[github.com/ArtafasioPippoz/ChartLibre]):

#defs(
  [*Mac with an Apple chip*], [`ChartLibre-Mac.dmg`: open it, drag the *ChartLibre* folder onto *Applications*, then double-click *Applications → ChartLibre → ChartLibre.app*.],
  [*Windows 10 and 11*], [`ChartLibre-Windows-Setup.exe`: open it and follow the installer (no administrator password is needed), then start ChartLibre from the Start menu. To remove it: *Settings → Apps → Installed apps → ChartLibre → Uninstall*; your projects are kept.],
  [*Windows, without installing*], [`ChartLibre-Windows-Portable.zip`: unzip it anywhere, a USB stick too, and double-click `ChartLibre.exe` inside. It keeps everything in that folder - settings, cache, and new projects in `projects` - so it leaves nothing on the computer, and on a USB stick it finds its projects again on any computer, whatever letter the stick gets. Deleting the folder removes it.],
)

#note[
  *The first time*, the Mac says it could not verify that `ChartLibre.app` is free of malware, because ChartLibre is not registered with Apple: click *Done*, open *System Settings → Privacy & Security*, click *Open Anyway* at the bottom, then *Open*. Windows may show *Windows protected your PC*: click *More info*, then *Run anyway*.
]

=== Intel Mac, Linux, or the source code

On an Intel Mac or on Linux, download the source folder instead (*Code → Download ZIP* on the project's page) and unzip it anywhere. Then double-click `ChartLibre.app` on a Mac, or run `./ChartLibre.sh` in a terminal on Linux (which also adds ChartLibre to the applications menu).

The first launch asks, then downloads what ChartLibre needs into the folder itself: its own copy of Python and the scientific libraries (Qt, Matplotlib, NumPy, SciPy, ...) — about 400 MB to download, 1.7 GB on disk. It needs an internet connection and takes a few minutes; ChartLibre opens by itself when it is ready. Every later launch starts straight away and needs no internet. Nothing is installed anywhere else, so deleting the folder removes ChartLibre completely.

#note[
  *On Linux*, Qt needs a few system libraries that a desktop usually has. If one is missing, the first launch says which and how to install it — typically `sudo apt install libxcb-cursor0`.

  *If ChartLibre stops starting*, delete the hidden `.python` folder inside the ChartLibre folder (on macOS, Cmd+Shift+. shows hidden files in Finder) and open ChartLibre again: it downloads Python and the libraries again.
]

=== The first start

The first time, ChartLibre prepares itself: a small window says so while it loads, which can take a minute, longer on Windows when the antivirus reads each file. The next starts are quicker.

The very first start asks which extension packs to enable — the packs add analyses, chart types and file readers for a field, such as medicine or meteorology. Untick what you do not need; *Settings > Packages* changes it at any time.

== Process control and wafer test: where to start <spc-first-steps>

Keep _Quality and process_ and _Semiconductor analysis_ ticked at the first start, then open a demo (see @demos) or your own file:

#defs(
  [*Measurements*], [A table with one row per measurement. Drop the file onto the window, open *Analysis* and choose *Control Chart*. The demo _Lithography - line width of 30 cassettes, between and within_ shows why X-bar and R can signal everywhere and what I-MR-R/S says instead.],
  [*A tester's lot*], [Import the STDF file and choose the _Dies_ dataset, then run *Part Average Testing*. The demo _Wafer test - part average testing of a tester's lot_ has it done, on an invented lot.],
  [*The report*], [*Export…*, then the HTML or PDF report of the project (see @output).],
)

The guide #link("https://github.com/ArtafasioPippoz/ChartLibre/blob/main/app/docs/guides/spc-semiconductor.md")[Semiconductor SPC and wafer test, from the file to the report] goes through both cases click by click, with the two files to download.

== Opening a project

On first launch, or whenever no project is open, ChartLibre asks what to open:

#defs(
  [*New*], [Creates an empty `.dhub` project at a path you choose.],
  [*Open*], [Opens an existing `.dhub` file.],
  [*Demo*], [Opens one of the demo projects (see below).],
)

The last project is reopened automatically next time, and the *File* page lists the recent ones.

== Saving, and undoing

A project is a database, and every change is written to it as it is made: there is no unsaved work to lose. The commands on the *File* page are:

#defs(
  [*Export…*], [There is no Save: every change is kept as it is made. *Export…* with the format *ChartLibre project* saves a copy under a new name, and goes on in it if asked, leaving the original untouched.],
)

*Undo* (in the main menu, and in the macOS Edit menu) takes back the last recorded action — an import, a table edit, a data operation, deleting a figure, hiding points, applying a template — up to the last ten, and names the action it is about to undo. Settings changed in Chart properties are not recorded: change them back by hand.

== Demo projects <demos>

*Demo* (on the *File* page) opens a ready-made project with data and charts already built. More than fifty demos ship with ChartLibre; those named after a goal — *Relate*, *Classify*, *Describe and compare*, and *Quick answers* — start from what you want to find out and go the way *Help me choose* leads. The window lists them by category — *Getting Started*, *Guided Analysis*, *Graph*, *Statistics*, *Curves and Functions*, *Signal and Time Series*, *Quality and Process*, *Scientific Packs* (materials, chemistry, semiconductors) and *Matplotlib Examples*; the drop-down above the list shows one category, or all of them under a heading each, and remembers the choice. Beside the list are a picture of the chosen demo's chart and a short summary, so you can see what you are opening.

Between them they cover every chart family and give most data operations a dataset built for them: a sparse curve for *Interpolation*, a drifting spectrum for *Baseline Correction*, a three-tone signal for *Filtering* and *Spectral Analysis*, a Gaussian bump and a saddle for the surface operations, the NIST reference data sets for *Fit Curve*, and a *Diagnostic plots* demo with Q-Q and P-P plots, a survival study, a forest plot, a mosaic and a two-factor experiment — whose notes suggest which *Statistics* model to try on each.

A demo opens as a copy in your home folder, under the demo's own name, so you can change it freely. Loading the same demo again replaces that copy with a fresh one.

#use[Exploring ChartLibre before you have data of your own; copying a chart's settings or a series' query into a real project.]
