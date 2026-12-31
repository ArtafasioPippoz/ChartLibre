> **🚧 Work in progress.** ChartLibre is an early, unfinished application: it is under active development and has had little testing by real users on real data. Expect rough edges and changes between versions, keep a copy of your data, and check any result that matters.

## 🤝 Collaborators wanted

ChartLibre is looking for people to join in, and much of the help needed takes no code: try it on your own data, report what breaks, compare a fit with another tool, proofread a translation, record a short demo, check it on Linux or an Intel Mac. If you do code: fixes, new features and packaging (winget, Homebrew, AppImage, Flatpak).

Start from [CONTRIBUTING](https://github.com/ArtafasioPippoz/ChartLibre/blob/main/CONTRIBUTING.md) or the [open issues](https://github.com/ArtafasioPippoz/ChartLibre/issues).

## New since 0.6.0

Version 0.7.0 was never published: what it added is listed here too.

- **Statistics**: mixed and repeated-measures models, counts, classifiers, equivalence tests, meta-analysis, missing values, VECM and Theta forecasts.
- **Fit Model**: proportional hazard (Cox) regression.
- **Regression**: Theil-Sen, support vector and nearest-neighbour regression.
- **Sample size and power**: a window for the t tests, ANOVA, proportions and correlation.
- **Materials science pack**: XRD, tensile, Tauc, impedance, nanoindentation, Hall, Kissinger and BET analyses, with demos from the literature.
- **Wafer test**: STDF and KLARF readers, bin maps, stacked wafers, Part Average Testing, reviewed limits and edge exclusion.
- **Sample Files**: one folder of files to try, for the demos, the tests and the importers.
- **Closing a project** checks and compacts it.
- **Interface**: one window, with the File, Project and Analysis pages redesigned; the controls come from the LibreUi package.
- **Zoom subplots**: Create subplot makes a zoom of the axis you drew on, as one more axis of the same figure, with its rectangle marked on the original. Drag its border to move it, or a corner to resize it.
- **Clone axis** to a new figure or to this figure, from the same menu as Clone figure; each lets you choose which axis when there is more than one.
- **Figure layout**: one legend for the whole figure (above, below or on the right), letters (a), (b), (c) on the panels, and a layout and spacing section in the figure properties.
- **Standard publication**: sets a figure's width to the one a journal asks for, with fonts kept at their printed size.
- **Style templates**: save a figure's look as a template and apply it to other figures.
- **Axis background**: a colour, a gradient or a picture behind the data, kept in the project.
- **Copy series**: copy a series with its query and style, and paste it into another chart.
- **Overlay properties** list the annotations, reference lines, measurements and paths of an axis as editable tables.
- **Series properties** show a preview of the series, its line and its markers together.
- **Analysis window**: the analyses are grouped in sections, as in JMP's Analyze menu.
- **Manual**: the chart, window, output and operations chapters are revised for the above.

## Download

Python and every library are inside: nothing to install first, and no internet needed.

- **macOS** (Apple Silicon): open `ChartLibre-Mac.dmg`, drag the ChartLibre folder to Applications, then open `ChartLibre.app` inside it. The first time, macOS may say it cannot check the app: *System Settings > Privacy & Security > Open Anyway*. On an Intel Mac use the source download.
- **Windows**: run `ChartLibre-Windows-Setup.exe` (no administrator rights needed), or unzip `ChartLibre-Windows-Portable.zip` anywhere and open `ChartLibre.exe`. If Windows says it protected your PC: *More info > Run anyway*.
- **Developer tools** (for people who write or translate ChartLibre): unzip `ChartLibre-Mac-Developer-Tools.zip` or `ChartLibre-Windows-Developer-Tools.zip` and move its `dev` folder into the ChartLibre folder, then open *ChartLibre Developer* inside it.
