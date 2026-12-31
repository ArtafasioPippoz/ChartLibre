# ChartLibre

> **🚧 Work in progress.** ChartLibre works, but it is young and has had little testing on real data. Check results that matter. The code is written mostly by Claude, Anthropic's AI, directed and tested by the author. Collaborators are welcome: testers, bug reports, fixes, translations, packaging. See [Contributing](#contributing).

**A free, open-source desktop application for analysing data and making scientific charts — a free alternative to JMP, Minitab and Origin for everyday work, without writing code.**

Import a dataset, reshape it, test it, model it, fit it, plot it and export it at publication resolution. It runs on Windows and macOS, and it is MIT-licensed: no tiers, no account, no licence fee.

Under the dialogs is the scientific Python stack — NumPy, pandas, SciPy, statsmodels, scikit-learn and SymPy — and the charts are Matplotlib charts. Every analysis can be copied out as the Python call that makes it.

![Importing a file, violin, ridgeline, joint and 3D surface charts, two analyses answered in words, a fitted curve and the export menu](app/docs/images/demo.gif)

<table>
  <tr>
    <td><img src="app/docs/images/gallery_keeling.png" alt="The Keeling curve, CO2 at Mauna Loa since 1958"></td>
    <td><img src="app/docs/images/gallery_anscombe.png" alt="Anscombe's quartet on a 2x2 grid"></td>
    <td><img src="app/docs/images/gallery_ishikawa.png" alt="An Ishikawa (fishbone) diagram"></td>
  </tr>
  <tr>
    <td><img src="app/docs/images/gallery_spectrum.png" alt="The sunspot record's amplitude spectrum, peaking at 11 years"></td>
    <td><img src="app/docs/images/gallery_penguins.png" alt="Violin plots of penguin flipper length by species"></td>
    <td><img src="app/docs/images/gallery_surface.png" alt="A 3D surface on a regular grid"></td>
  </tr>
</table>

<sub>All six are demo projects that ship with the application, drawn by ChartLibre in its default style.</sub>

## Download

| [**⬇ Download for Mac**](https://github.com/ArtafasioPippoz/ChartLibre/releases/latest/download/ChartLibre-Mac.dmg) | [**⬇ Download for Windows**](https://github.com/ArtafasioPippoz/ChartLibre/releases/latest/download/ChartLibre-Windows-Setup.exe) |
|:---:|:---:|
| Macs with an Apple chip (M1 and later) | Windows 10 and 11 |

Free, no account, nothing else to install. Installation steps are [below](#installation).

## What it does

- **Guided analysis** — say what you want to find out (compare groups, explain a response, predict, monitor a process) and it suggests the right analyses, or answers simple questions in words — *Are there differences?*, *What has the most impact?*, *Has it changed over time?*
- **Charts** — dozens of Matplotlib chart types, from scatter plots and violins to surfaces, Kaplan-Meier curves and control charts. Several axes per figure, annotations, a style editor for every rcParam, and export to PNG, JPEG, SVG and PDF. The **Chart builder** draws as you select columns.
- **Analysis of tables** — Fit Model (least squares, logistic, generalized regression, mixed models, Cox proportional hazards), Partition with bootstrap forests and boosted trees, Discriminant, and Partial Least Squares. Results are written back beside the data.
- **Data operations** — curve fitting, statistics and hypothesis tests, smoothing and filtering, spectral analysis, peaks, control charts, clustering, outliers and more, each previewed on the chart before it is applied.
- **Planning and comparing studies** — sample size and power, equivalence tests and meta-analysis.
- **Extension packs** — tools for a field, in the same lists as the rest. *Semiconductor analysis* has wafer and bin maps, Part Average Testing and STDF and KLARF readers; *Materials science*, off until you switch it on, has XRD, tensile, Tauc, impedance, nanoindentation, Hall, Kissinger and BET analyses.
- **Table Operations** — join, stack, split, transpose, sort, filter, group, compare, recode, fill missing values, take dates apart and more: pick an icon, assign the columns, see the result. It writes the SQL for you and saves a query that stays up to date, or a new table.
- **Calculus and function study** — derivatives, antiderivatives, extrema and asymptotes of a function, worked out exactly and drawn.
- **Guided lessons** — statistics and calculus learnt by doing, a step at a time, on real charts.
- **Layouts and publication** — zoomed subplots linked to their rectangle, clone an axis or a figure, one legend or letters for the whole figure, a background behind the data, style templates, and a *Standard publication* size for a journal's column width.
- **Your file stays yours** — a project is one `.dhub` file (a SQLite database) holding the data and every chart built on it. Copy it, email it, commit it to git.
- **Import and export** — CSV, Excel, JSON, XML, clipboard, web URLs, SQLite, PostgreSQL and MySQL. Export tables, charts and whole projects.
- **No code required, but no black box** — every dialog has a *Copy as Python* equivalent, and *Project > History* can save an analysis as a function or script.

The optional **assistant** panel (off by default) can answer questions about your project with the model you choose. It is under development and not yet tested.

## Advanced SPC

**Advanced SPC** is in this version: a guided study of one parameter measured on one or several machines, with control limits, comparison between machines and signals of non-random variation. EWMA and CUSUM charts are among the choices, and a heatmap shows each weekday and hour.

## Validation

ChartLibre's numerical results are checked against the NIST Statistical Reference Datasets, whose answers are certified, and against JMP 17 on the Palmer penguins data. The worst results keep at least six correct significant digits for nonlinear fits, and the known exceptions are explained in the reports.

- [NIST report](app/docs/validation/nist_report.html)
- [Comparison with JMP](app/docs/validation/jmp_comparison.html)

Both are HTML pages: download them and open them in a browser.

---

## Installation

You do not need Python, a GitHub account or anything else.

### On a Mac

1. **Download** [ChartLibre-Mac.dmg](https://github.com/ArtafasioPippoz/ChartLibre/releases/latest/download/ChartLibre-Mac.dmg) and open it. Drag the **ChartLibre** folder onto **Applications**.
2. **Open** *Applications → ChartLibre → ChartLibre.app*.
3. **The first time only**, the Mac says it cannot verify the app. This happens because ChartLibre is not registered with Apple. Click **Done**, then open *System Settings → Privacy & Security*, scroll down to *"ChartLibre.app" was blocked*, click **Open Anyway** and confirm with your password.

<details>
<summary>The "Open Anyway" button is not there</summary>

It appears only for about an hour after the warning: open ChartLibre.app again, click **Done**, and look again. Or, in the Terminal:

```bash
xattr -dr com.apple.quarantine /Applications/ChartLibre
```
</details>

### On Windows

1. **Download** [ChartLibre-Windows-Setup.exe](https://github.com/ArtafasioPippoz/ChartLibre/releases/latest/download/ChartLibre-Windows-Setup.exe) and run it. No administrator password is needed.
2. **The first time only**, Windows may say it protected your PC. Click **More info**, then **Run anyway**.
3. **Open** ChartLibre from the Start menu.

To remove it: *Settings → Apps → Installed apps → ChartLibre → Uninstall*. Your projects are kept.

<details>
<summary>Without installing: the portable version</summary>

[ChartLibre-Windows-Portable.zip](https://github.com/ArtafasioPippoz/ChartLibre/releases/latest/download/ChartLibre-Windows-Portable.zip) is the same application in a folder. Unzip it anywhere, even on a USB stick, and open `ChartLibre.exe`.
</details>

<details>
<summary>Intel Mac, Linux, or the source code</summary>

Download the source (green **Code** button → **Download ZIP**) and unzip it. Then:

- **Intel Mac**: open `ChartLibre.app` (allow it as above the first time);
- **Linux**: run `./ChartLibre.sh` in a terminal.

The first launch downloads its own Python and the scientific libraries into the folder, about 400 MB. Later launches work offline. If ChartLibre stops starting, delete the hidden `.python` folder inside it and start again.

With your own Python 3.14 or newer:

```bash
git clone https://github.com/ArtafasioPippoz/ChartLibre.git
cd ChartLibre
python3 install.py
.venv/bin/python3 ChartLibre.py
```
</details>

### Your first steps

When ChartLibre opens, choose a new project, open one, or **load a demo**. The demos open projects with data and charts already made, which is the quickest way to see what it does. The [user manual](app/docs/manual/user_manual.pdf) explains every window.

## Documentation

| | |
|---|---|
| [**User manual**](app/docs/manual/user_manual.pdf) | The whole application, chapter by chapter (PDF). |
| [**Developer guide**](dev/DEVELOPMENT.md) | Architecture, and how to add a chart type or an operation. |

## Built with

[PySide6 (Qt 6)](https://doc.qt.io/qtforpython/) · [Matplotlib](https://matplotlib.org/) · [NumPy](https://numpy.org/) · [pandas](https://pandas.pydata.org/) · [SciPy](https://scipy.org/) · [scikit-learn](https://scikit-learn.org/) · [statsmodels](https://www.statsmodels.org/) · SQLite

## Credits

- **[Comic Neue](https://comicneue.com/)** by Craig Rozynski — SIL Open Font License.
- **[SciencePlots](https://github.com/garrettj403/SciencePlots)** by John D. Garrett — MIT, see [`app/mplstyles/LICENSE-SciencePlots`](app/mplstyles/LICENSE-SciencePlots).
- **Demo data**: Palmer penguins (Horst, Hill & Gorman, CC0), Mauna Loa CO₂ (NOAA and Scripps), sunspot number (WDC-SILSO, CC BY-NC 4.0), GISTEMP (NASA GISS), earthquakes (USGS), Yeast (UCI, CC BY 4.0), Anscombe's quartet (Anscombe, 1973), antibiotic effectiveness (Burtin, 1951).

The full list, with library versions and licences, is in the application under *Credits*.

## Contributing

ChartLibre is looking for collaborators. The most useful help right now:

- **Use it on your own data** and [open an issue](https://github.com/ArtafasioPippoz/ChartLibre/issues) for anything wrong, confusing or missing.
- **Check results** against another tool you trust.
- **Try it on Linux**, where it has been barely tested.
- **Translate** it with the built-in catalogue editor (*Developer → Edit Localization*).
- **Sign the installers** for macOS and Windows, so they open without a warning.

Pull requests are welcome. Read [`dev/DEVELOPMENT.md`](dev/DEVELOPMENT.md) first. The tests run with:

```bash
python -m pytest dev/tests -q -n 6
```

Linux note: ChartLibre has barely been run there. `./ChartLibre.sh` downloads its own Python and libraries; Qt may need a system library such as `libxcb-cursor0`, and the first launch says which one.

## Licence

[MIT](LICENSE) © 2026 Artafasio Pippoz. Free to use, modify and redistribute.

*Product names mentioned above are trademarks of their respective owners and are named only to describe the kind of tool ChartLibre is an alternative to.*
