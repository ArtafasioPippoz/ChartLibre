# ChartLibre

> **🚧 Work in progress** — ChartLibre is unfinished and under active development. It works, but expect rough edges, and check results that matter. The code is written by Claude, Anthropic's AI, directed and tested by the author ([how it was made](#how-it-was-made)). **Collaborators wanted**: testers, bug reports, fixes, translations, packaging, a Linux check — no code needed for much of it. See [Contributing](#contributing).

**A free, open-source desktop application for analysing data and turning it into scientific charts — a free alternative to JMP, Minitab and Origin for everyday work, without writing code and without a licence fee.**

Statistics and charting software is usually the expensive part of a small lab's or a student's toolchain. ChartLibre covers the everyday ground those packages are bought for — import a dataset, query it, test it, model it, fit it, plot it, export it at publication resolution — as a plain MIT-licensed desktop application you install and use for free, on Windows and macOS.¹

Under the dialogs is the scientific Python stack — NumPy, pandas, SciPy, **statsmodels**, scikit-learn and SymPy — and the charts are **Matplotlib** charts, with broad support for it: 75 chart types, multi-axis layouts, annotations, the full rcParams style editor and a library of ready-made `.mplstyle` styles. You get the same results a Python script would give you, reached through a GUI, and every analysis can be copied out as the Python call that makes it.

![Importing a file, violin, ridgeline, joint and 3D surface charts, two analyses answered in words, a fitted curve and the export menu](docs/images/demo.gif)

<table>
  <tr>
    <td><img src="docs/images/gallery_keeling.png" alt="The Keeling curve, CO2 at Mauna Loa since 1958"></td>
    <td><img src="docs/images/gallery_anscombe.png" alt="Anscombe's quartet on a 2x2 grid"></td>
    <td><img src="docs/images/gallery_ishikawa.png" alt="An Ishikawa (fishbone) diagram"></td>
  </tr>
  <tr>
    <td><img src="docs/images/gallery_spectrum.png" alt="The sunspot record's amplitude spectrum, peaking at 11 years"></td>
    <td><img src="docs/images/gallery_penguins.png" alt="Violin plots of penguin flipper length by species"></td>
    <td><img src="docs/images/gallery_surface.png" alt="A 3D surface on a regular grid"></td>
  </tr>
</table>

<sub>All six are demo projects that ship with the application, drawn by ChartLibre itself in its default style.</sub>

## Download

| [**⬇ Download for Mac**](https://github.com/ArtafasioPippoz/ChartLibre/releases/latest/download/ChartLibre-Mac.dmg) | [**⬇ Download for Windows**](https://github.com/ArtafasioPippoz/ChartLibre/releases/latest/download/ChartLibre-Windows-Setup.exe) |
|:---:|:---:|
| Macs with an Apple chip (M1, M2, M3, M4 ...) | Windows 10 and 11 |

Free, no account, nothing else to install. Then follow the [installation steps](#installation) below — two minutes, once.

---

## Why it exists

If you need to compare groups, fit a model, find peaks in a spectrum, build a control chart or plot the result, the usual options are a commercial package (JMP, Minitab, SPSS, Origin, SigmaPlot, Igor Pro, KaleidaGraph), a spreadsheet that was never meant for it, or writing Python by hand every time.

ChartLibre aims at the first of those without the price tag:

- **Free of charge, and free to modify** — MIT licence, no tiers, no seats, no activation, no account.
- **Real analysis, not just plots** — statistical tests, regression and generalized models, decision trees and forests, clustering, spectral analysis, control charts, design of experiments. [Guided analysis](#start-from-a-question--guided-analysis) picks the right test from the question you ask.
- **Open numerics** — the calculations run on NumPy, pandas, SciPy, statsmodels, scikit-learn and SymPy, not a black box: fits and statistics are [checked against the NIST certified values and against JMP](#checked-against-certified-values-and-against-jmp), and an analysis can be exported as a Python script and run again.
- **Broad Matplotlib support** — 75 chart types, several axes per figure, annotations and reference lines, a style editor for every rcParam with `.mplstyle` files you can save and share, the bundled SciencePlots styles, and export to PNG, JPEG, SVG and PDF.
- **No code required** — every chart, fit and transformation is a dialog. The data stays queryable in SQL when you want that power.
- **Your file stays yours** — a project is one `.dhub` file (a SQLite database) holding *both* the data and every chart definition built on it. Copy it, email it, commit it to git. No proprietary container, no cloud, no lock-in: any SQLite tool can read the data back out.
- **Publication output** — export to PNG, JPEG, **SVG** and **PDF** at a DPI you choose.

> **Status: work in progress, early and not thoroughly tested.** ChartLibre is at version 0.4.1 and under active development. The feature list below is what is implemented and covered by the automated test suite, not a roadmap — but it has had little testing by real users on real data yet. Expect rough edges, and check results that matter.
>
> **Collaborators wanted.** Testers, bug reports, fixes, translations, a Linux check, packaging: see [Contributing](#contributing).

<a id="how-it-was-made"></a>
> **How it was made.** ChartLibre was written mostly by [Claude](https://www.anthropic.com/claude), Anthropic's AI model, working in conversation with the author, who designed it, set its direction and tested it. The *Credits* window in the application says the same.

---

## What it does

### The analysis engine — the scientific Python stack, behind dialogs

| Library | What ChartLibre uses it for |
|---|---|
| **Matplotlib** | Every chart. 75 chart types, several axes per figure, annotations, a style editor for rcParams, `.mplstyle` files and bundled styles, SVG and PDF export. |
| **NumPy · pandas** | Tables, columns and every calculation on them. |
| **SciPy** | Curve fitting, interpolation, smoothing, filtering and spectral analysis, statistical tests. |
| **statsmodels** | ANOVA and linear models, time-series tests (ADF, KPSS, autocorrelation), smoothing and gauge studies. |
| **scikit-learn** | Clustering, outlier detection, decision trees, Bootstrap Forest and Boosted Tree, Lasso / Ridge / Elastic Net, Partial Least Squares, Gaussian-process regression, decomposition. |
| **SymPy** | Your own fit functions as expressions or small classes (the fit's Jacobian worked out symbolically), stored functions, symbolic calculus, and *Functions and scripts* (Tools; off on a new installation, switched on in Preferences > Advanced) for working with formulas next to the data. |

Every analysis the Tables menu offers is also a Python call — `Analysis("Are there differences?", "Birds", roles={...})` — in *Functions and scripts* or a script. *Project > History* lists each analysis you ran, with **Copy as Python**, **Save as function** and **Export script**, so a result can be run again on other data.

### Charts — 75 types

41 come with the application, 34 with the extension packs you switch on in *Preferences > Packages*.

| Family | Types |
|---|---|
| **Pairwise (x, y)** | Scatter, Bar, Horizontal Bar, Broken Bar (+ vertical), Time Series, Fill Between, Stack Plot, Stairs, Stem, Shapes, Lollipop, Dumbbell, Slope, Waterfall, Complex Path |
| **Statistical distributions** | Histogram, 2D Histogram, Box (also from statistics), Violin, Strip, Ridgeline, Joint, ECDF, Hexbin, Event Plot, Pie |
| **Gridded data** | Contour, Heatmap, Calendar Heatmap, Cell Plot, Image, Hillshade, Hinton, Spectrogram, Quiver, Stream Plot, Wind Barbs, Domain Colouring |
| **Irregularly gridded** | Contour (scattered), Triangular Mesh, Triangular Colour Mesh |
| **3D and volumetric** | Surface, Surface (scattered), 3D Scatter, 3D Line, 3D Bar, 3D Quiver, Riemann Surface |
| **Diagnostic** | Q-Q, P-P, Kaplan-Meier, Forest, Interaction, Pareto, Pair Plot, Parallel, Radar, Mosaic, Dendrogram, Fishbone (Ishikawa) |
| **Quality and process** | Wafer Map, Multi-Vari |
| **Specialized** | Sankey, Treemap, Ternary, Wind Rose, Timeline, Bullet, Table, Text |
| **Medicine and meteorology** | Left Ventricle Bullseye, Stacked Traces, Skew-T Log-P |

The first five families follow [Matplotlib's own plot types](https://matplotlib.org/stable/plot_types/). New chart opens on your recent charts and the families, and each chart type shows an example and when to use it.

**Chart builder** — select columns in the table and press a role (x, y, color…): the chart draws itself as you go, with several series per axis and more axes beside it, all one Undo.

![The Chart builder floating over the main window: columns selected, roles pressed, a scatter plot coloured by species and a violin plot beside it](docs/images/chart_builder.gif)

Much of [Matplotlib's gallery](https://matplotlib.org/stable/gallery/) can be made without code: the demos of *Matplotlib Examples* hold one figure per example, and the manual's appendix says which are covered.

Multiple axes per figure, multi-axis layout presets (shared scale, main + secondary, overlapping), annotations and reference lines, watermarks, and an interactive canvas for measuring, annotating and selecting points.

### Start from a question — Guided analysis

Not sure which function you need? **Guided analysis** starts from what you want to find out. It reads the table you have selected — how many numbers, categories and dates it holds — and:

- **asks it concrete questions** — *Does "weight" change between the groups of "line"?*, *What has the most impact on "yield"?*, *Has "temperature" changed over time?* — and answers them **in words**, the right test chosen for you;
- **suggests** the analyses and charts that fit a goal (compare groups, explain a response, predict, monitor a process, …), and opens them with your Y and X already in place — greying out what the table cannot support, and saying why;
- **searches** every function by what it does, in English or Italian, and by the names other programs give it ("anova", "crosstabs", "PivotTable") — also from anywhere with **Cmd/Ctrl+K**.

The three **quick answers** — *Are there differences?*, *What has the most impact?*, *Has it changed over time?* — each give the answer in a sentence, then what it rests on and what it does not mean.

![Guided analysis on the Palmer penguins table](docs/manual/screenshots/screenshot_guided_analysis.png)

### Ask the assistant — optional, your choice of model

**Under development and not tested; off by default** (turn it on in *Settings > Assistant*). An optional panel answers questions about your project and, if you allow it, runs analyses and draws charts. It reads your tables and runs the same analyses as the dialogs.

- **Your choice of model** — [Claude](https://www.anthropic.com/claude) or GitHub Models with your own key or token, or [Ollama](https://ollama.com) on your own computer, or Apple's on-device model on a recent Mac (questions about your data only, for now).
- **Reliability depends on the model** — analyses and charts are meant for Claude; small local models answer simple questions well and often get analyses wrong.
- **You set how far it goes** — read only, analyses and charts, or changes to the data. Each change is confirmed first and can be undone.
- **Nothing is sent before you agree** — and with a local Ollama nothing leaves the computer. The API key is kept in the system's keychain, not in your project or settings.

Everything else in ChartLibre works without it.

### Analysis of tables — JMP-style models

| | |
|---|---|
| **Fit Model** | Standard least squares, stepwise, generalized linear models, nominal and ordinal logistic, and **Generalized Regression** (Lasso, Ridge, Elastic Net with cross-validation). Effect tests, prediction profile, lack of fit; ROC curve, AUC and confusion matrix for logistic fits. Designs from the built-in **Design of Experiments** open with their model ready. |
| **Partition** | Decision trees split and pruned a step at a time or on validation rows, **Bootstrap Forest** and **Boosted Tree**; permutation importance and partial dependence for any of them, ROC for a categorical response. |
| **Discriminant** | Linear or quadratic discriminant analysis, Wilks' lambda, canonical plot. |
| **Partial Least Squares** | For spectra and other wide, collinear data: components chosen by cross-validation, VIP, loadings, scores. |

Each writes its predictions beside the data, its report as tables, and a figure with the report in its notes — and every step is undoable.

### Data operations — 19 operations on a chart's series

Peaks · Roots · Calculus · Statistics · Outliers · Clustering · Regression · GP Regression · Transform · Decomposition · Control Chart · Geometry · Smoothing · Spectral Analysis · Filtering · Baseline Correction · Fit · Interpolation · Function

Each previews its result on the chart before anything is committed, and a long calculation runs in the background with a *Stop* button.

![The Data operations page](docs/manual/screenshots/screenshot_data_operations.png)

Highlights:

- **Fit** — Gaussian, exponential, polynomial, your own functions; standard errors, t, p and 95 % intervals for every parameter, confidence and prediction bands on the chart, residual and measured-vs-fit charts; weights from an error-bar column, and **global fits** of several series with shared parameters. Validated against the NIST StRD certified values.
- **Statistics** — descriptive statistics, normality, one-sample and paired tests, independent samples (Welch, Student, Mann-Whitney, Cohen's d), one-way ANOVA with Welch, Kruskal-Wallis and Tukey HSD, correlation, distribution fitting.
- **Geometry** — rotate, translate, roto-translate, scale, mirror or shear a series in 2D or 3D; the result is a live query on the original data, not a copy.
- **Filtering / Spectral Analysis** — Butterworth, Chebyshev, Bessel, FIR; PSD, coherence, cross-correlation, Hilbert envelope.
- **Control Chart** — I-MR, X-bar-R, X-bar-S, p, np, c, u with rule violations flagged.
- **Outliers / Regression / Clustering** — classical criteria plus scikit-learn models (Isolation Forest, LOF, One-Class SVM, RANSAC, Huber, Random Forest, k-means, DBSCAN).
- **Surfaces** — Fit, Peaks, Roots and Calculus also work on `z = f(x, y)` series: surface models, 2D local extrema, traced level curves, gradient and volume.

### Data in and out

- **Import** — CSV/TSV/TXT, Excel (`.xlsx`, `.xlsm`, `.xls`), JSON, XML, clipboard paste, web URLs, and databases: SQLite, another `.dhub`, **PostgreSQL** and **MySQL** (a table or your own `SELECT`).
- **Re-read** — any imported table keeps its link and can be refreshed from the original source in one click. Passwords are never stored in the project file.
- **Export** — tables to CSV or Excel; charts to PNG, JPEG, SVG or PDF; a whole project as a report.
- **SQL Query Builder** — write, test and save queries that behave like tables anywhere a table is accepted.

### Make it yours

- **Matplotlib style editor** — edit rcParams and save `.mplstyle` files; styles that look like JMP, Minitab and SPSS ship ready to use.
- **Click to edit** — a click on a figure, an axis or a series opens its properties.
- **Linked selection** — select points on a chart with a box or a click: their rows are marked in the table and in every chart of it, drawn darker as JMP does, and *Show only the Selected rows* narrows every chart to them.
- **Extensible without forking** — drop a Python file into `user/charts/`, `user/data_operations/` or `user/functions/` and it appears in the application. GUI scaffolding tools generate a working skeleton for each.
- **Localisation** — English and Italian complete; French, German and Portuguese mostly done — with a built-in catalogue editor and machine translation for adding more.

### Checked against certified values and against JMP

Every number below is the count of **significant digits ChartLibre gets right** (15 = all of them, 0 = none), measured by the test suite and by two reports in `dev/tools/`.

**NIST Statistical Reference Datasets** — problems with certified answers, published by the US National Institute of Standards and Technology to test statistical software.

| | Datasets | Worst result | Verdict |
|---|---|---|---|
| Nonlinear fits — trust region and Levenberg-Marquardt, both NIST starting points | 27 (8 lower, 11 average, 8 higher difficulty) | 6.0 digits of 11 certified (typically 8–9) | ✅ all pass, 3 known exceptions ¹ |
| Polynomials up to degree 10 (Filip, Wampler1–5, Norris, Pontius) | 8 | 6.2 (Wampler5); Filip, which many packages fail, 7.8 | ✅ |
| Mean and standard deviation | 9 | mean 15, standard deviation 8.3 | ✅ |
| One-way ANOVA, F | 11 | 10.2; 4.2 on SmLs07–09 ² | ✅ |

¹ MGH17 from the far start needs more than the default 800 evaluations (8 digits with 5000); BoxBOD from the far start under Levenberg-Marquardt, which ignores bounds, goes to another valley (trust region gets it); Lanczos1 is noise-free, so its standard errors are rounding error — its parameters are right to 10.6 digits. The *dogbox* method, also offered, misses MGH17, MGH09, MGH10 and Rat43 from the far start.
² The data of SmLs07–09 cannot be stored in double precision to more than about four digits of F: no program does better.

**JMP 17** — the same analyses run in JMP on the Palmer penguins (one case on NIST's Misra1a), 9 platforms and 74 numbers, also checked against the Python reference (SciPy, statsmodels).

| JMP platform | Numbers | Worst agreement with JMP | Verdict |
|---|---|---|---|
| Distribution | 13 | 14.7 digits | ✅ one quartile differs by definition ³ |
| Bivariate (Fit Line) | 8 | 13.5 | ✅ |
| Oneway (ANOVA, Welch, Brown-Forsythe) | 6 | 13.2 | ✅ |
| Contingency | 4 | 13.4 | ✅ |
| Fit Model (standard least squares) | 16 | 11.5 | ✅ |
| Logistic | 8 | 7.8 | ✅ both iterate to convergence |
| Nonlinear | 6 | 8.5 | ✅ |
| Hierarchical Cluster (Ward) | 6 | 15 | ✅ |
| Partition | 7 | 15 | ✅ |

³ The 75 % quartile: ChartLibre interpolates between the (n−1)p-th values (NumPy's default), JMP takes the (n+1)p-th.

The full tables, every number with its verdict: [NIST report](docs/validation/nist_report.html) and [comparison with JMP](docs/validation/jmp_comparison.html) (HTML pages — download and open them in a browser), or run `python3 dev/tools/nist_report.py` and `python3 dev/tools/compare_results.py python jmp` yourself: they write these pages again.

---

## Installation

You do not need Python, a GitHub account or anything else: download one file, open it, done. Everything ChartLibre needs is inside it.

### On a Mac

1. **Download** [ChartLibre-Mac.dmg](https://github.com/ArtafasioPippoz/ChartLibre/releases/latest/download/ChartLibre-Mac.dmg) and double-click it in your *Downloads* folder. A window opens with a **ChartLibre** folder and an **Applications** folder.
2. **Drag** the ChartLibre folder onto the Applications folder, and wait for the copy to finish.
3. **Open** *Applications → ChartLibre → ChartLibre.app* with a double-click.
4. **The first time only**, the Mac says *Apple could not verify "ChartLibre.app" is free of malware*. This is because ChartLibre is free software and is not registered with Apple — it does not mean anything is wrong. To allow it:
   - click **Done**;
   - open **System Settings** (the grey gear in the Dock, or  menu → System Settings), then **Privacy & Security**;
   - scroll to the bottom: next to *"ChartLibre.app" was blocked*, click **Open Anyway**, and type your Mac password;
   - click **Open**.

   From then on ChartLibre opens with a double-click like any other application. To keep it in the Dock, right-click its icon while it runs and choose *Options → Keep in Dock*.

<details>
<summary>The "Open Anyway" button is not there</summary>

It appears only for about an hour after the warning. Double-click ChartLibre.app again, click **Done**, and look again in *Privacy & Security*. Or, if you are comfortable with the Terminal app, paste this line there and press Return — it lets the Mac open ChartLibre without asking:

```bash
xattr -dr com.apple.quarantine /Applications/ChartLibre
```
</details>

### On Windows

1. **Download** [ChartLibre-Windows-Setup.exe](https://github.com/ArtafasioPippoz/ChartLibre/releases/latest/download/ChartLibre-Windows-Setup.exe) and open it from your *Downloads* folder.
2. **The first time only**, Windows may show a blue box, *Windows protected your PC*, because ChartLibre is not registered with Microsoft. Click **More info**, then **Run anyway**.
3. **Follow the installer**: choose the language, accept the licence, tick *Create a desktop shortcut* if you want one, and click **Install**. No administrator password is needed.
4. **Open** ChartLibre from the Start menu (or the desktop icon).

To remove it: *Settings → Apps → Installed apps → ChartLibre → Uninstall*. Your own projects are kept.

<details>
<summary>Without installing: the portable version</summary>

[ChartLibre-Windows-Portable.zip](https://github.com/ArtafasioPippoz/ChartLibre/releases/latest/download/ChartLibre-Windows-Portable.zip) is the same application in a folder: unzip it anywhere (a USB stick works too) and double-click `ChartLibre.exe` inside. Delete the folder to remove it.
</details>

<details>
<summary>Developer tools (for people who write or translate ChartLibre)</summary>

ChartLibre Developer and the other tools are not part of ChartLibre; they are installed apart, from version 0.3.2:

- **Windows installer**: tick *Developer tools* in the list of components.
- **Mac, or the Windows portable version**: download `ChartLibre-Mac-Developer-Tools.zip` or `ChartLibre-Windows-Developer-Tools.zip` from the release, unzip it, and move the `dev` folder into the ChartLibre folder.

Then open *ChartLibre Developer* inside `dev`.
</details>

### Your first steps

The very first start asks which extension packs to enable (you can change that later in *Preferences > Packages*). When ChartLibre opens it asks whether to create a new project, open one, or **load a demo**. Start with one of the sixty-one demos: each opens a project with data and charts already made, which is the quickest way to see what ChartLibre does — *Quick answers* asks three questions of real data and answers them in words. The [user manual](docs/manual/user_manual.pdf) explains every window.

<details>
<summary>Mac with an Intel processor, Linux, or the source code</summary>

The ready-made downloads are for Apple-chip Macs and Windows. On an Intel Mac or on Linux, use the source folder instead — it downloads what it needs the first time it starts:

1. On this page, click the green **Code** button, then **Download ZIP**, and unzip it. The `ChartLibre` folder can live anywhere.
2. Start it:
   - **Intel Mac**: double-click `ChartLibre.app` (the first time, allow it as described for the Mac above);
   - **Linux**: open a terminal in the folder and run `./ChartLibre.sh`. It also adds ChartLibre to the applications menu.

The first launch asks, then downloads its own copy of Python (a standalone build from [python-build-standalone](https://github.com/astral-sh/python-build-standalone), checked against its SHA-256 before it runs) and the scientific libraries into the folder itself — about 400 MB to download and 1.7 GB on disk, a few minutes, an internet connection. Every launch after that opens the application straight away, offline. Nothing is installed anywhere else: deleting the folder removes ChartLibre.

On Linux, Qt needs a few system libraries a desktop usually has; if one is missing, the first launch names it and the command to install it (typically `sudo apt install libxcb-cursor0`).

**If ChartLibre stops starting**, delete the hidden `.python` folder inside the ChartLibre folder and start it again: it downloads Python and the libraries again.

With your own Python 3.14 or newer, from a terminal:

```bash
git clone https://github.com/ArtafasioPippoz/ChartLibre.git
cd ChartLibre
python3 install.py        # creates .venv and installs requirements.txt
.venv/bin/python3 ChartLibre.py # on Windows: .venv\Scripts\python.exe ChartLibre.py
```
</details>


---

## Documentation

| | |
|---|---|
| [**User manual**](docs/manual/user_manual.pdf) | The whole application, chapter by chapter (PDF). |
| [**Validation**](#checked-against-certified-values-and-against-jmp) | Correct digits against NIST's certified values and against JMP, as [NIST](docs/validation/nist_report.html) and [JMP](docs/validation/jmp_comparison.html) pages. |
| [**Developer guide**](dev/DEVELOPMENT.md) | Architecture, the render pipeline, and how to add a chart type or an operation. |
| [`todo.txt`](todo.txt) | The master plan: the open plans in `dev/plans/`, in the order to take them. |

## Built with

[PySide6](https://doc.qt.io/qtforpython/) (Qt 6) · [Matplotlib](https://matplotlib.org/) · [NumPy](https://numpy.org/) · [pandas](https://pandas.pydata.org/) · [SciPy](https://scipy.org/) · [scikit-learn](https://scikit-learn.org/) · [statsmodels](https://www.statsmodels.org/) · SQLite

## Credits

ChartLibre also ships, or draws on, other people's work:

- **[Comic Neue](https://comicneue.com/)** by Craig Rozynski — the font of the hand-drawn (XKCD) style, in `app/fonts` under the SIL Open Font License.
- **[SciencePlots](https://github.com/garrettj403/SciencePlots)** by John D. Garrett — the Matplotlib styles in `mplstyles/` (MIT, see [`mplstyles/LICENSE-SciencePlots`](mplstyles/LICENSE-SciencePlots)).
- **Icons**: [SF Symbols](https://developer.apple.com/sf-symbols/) on macOS and [Segoe Fluent Icons](https://learn.microsoft.com/windows/apps/design/style/segoe-fluent-icons-font) on Windows, both drawn from the system rather than shipped.
- **Demo data** in `dev/demo/sample data/`:
  [Palmer penguins](https://allisonhorst.github.io/palmerpenguins/) (Horst, Hill & Gorman; Palmer Station LTER, CC0) ·
  [Mauna Loa CO₂](https://gml.noaa.gov/ccgg/trends/) (NOAA GML and Scripps) ·
  [sunspot number](https://www.sidc.be/SILSO/) (WDC-SILSO, Royal Observatory of Belgium, Brussels, CC BY-NC 4.0) ·
  [GISTEMP v4](https://data.giss.nasa.gov/gistemp/) (NASA GISS) ·
  [earthquake catalogue](https://earthquake.usgs.gov/earthquakes/feed/) (USGS) ·
  [Yeast](https://archive.ics.uci.edu/dataset/110/yeast) (Kenta Nakai, UCI Machine Learning Repository, CC BY 4.0) ·
  [Anscombe's quartet](https://doi.org/10.1080/00031305.1973.10478966) (F. J. Anscombe, 1973) ·
  antibiotic effectiveness (Will Burtin, 1951).

The same list, with every library's installed version and licence, is in the application under *Credits*.

## Contributing

ChartLibre is looking for collaborators. The most useful help right now:

- **Use it on your own data** and [open an issue](https://github.com/ArtafasioPippoz/ChartLibre/issues) for anything wrong, confusing or missing.
- **Check results** against another tool you trust — a fit, a test, a filter.
- **Try it on Linux**, where it has never been launched.
- **Translate** it: the catalogue editor is built in (*Developer → Edit Localization*).
- **Sign the installers** for macOS and Windows, so they open without a warning.

Pull requests are welcome too. The test suite runs with:

```bash
python -m pytest dev/tests -q -n 6     # about 2 minutes; add QT_QPA_PLATFORM=offscreen when headless
```

Please read [`dev/DEVELOPMENT.md`](dev/DEVELOPMENT.md) first — it explains the conventions the codebase actually follows.

## Notes

¹ **Linux: ChartLibre is barely tested there.** `./ChartLibre.sh` downloads its own Python and libraries like the other launchers. Qt needs a few system libraries a desktop usually has; the first launch says which are missing (typically `sudo apt install libxcb-cursor0`). Reports either way are welcome.

## Licence

[MIT](LICENSE) © 2026 Artafasio Pippoz. Free to use, modify and redistribute.

*Product names mentioned above are trademarks of their respective owners and are named only to describe the kind of tool ChartLibre is an alternative to.*
