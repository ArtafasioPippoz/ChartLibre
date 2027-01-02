> **🚧 Work in progress.** ChartLibre is an early, unfinished application: it is under active development and has had little testing by real users on real data. Expect rough edges and changes between versions, keep a copy of your data, and check any result that matters.

## 🤝 Collaborators wanted

ChartLibre is looking for people to join in, and much of the help needed takes no code: try it on your own data, report what breaks, compare a fit with another tool, proofread a translation, record a short demo, check it on Linux or an Intel Mac. If you do code: fixes, new features and packaging (winget, Homebrew, AppImage, Flatpak).

Start from [CONTRIBUTING](https://github.com/ArtafasioPippoz/ChartLibre/blob/main/CONTRIBUTING.md) or the [open issues](https://github.com/ArtafasioPippoz/ChartLibre/issues).

## New since 0.8.1

- **Autofit**: a new analysis that tries the common models on a curve and ranks them by how well they fit and how many parameters they use. Choose the groups to try, among them special functions, physical laws and scikit-learn models; optionally each model is also combined with a straight line. The model picked is drawn in the figure, and *Fine Fit* opens it in Fit Curve. It can run in the background, with its window minimised.
- **80 more functions in the library**: 36 special functions from NIST's Digital Library of Mathematical Functions and 44 laws of physics, to fit or to plot.
- **Control Chart, I-MR-R/S**: the between/within chart, for subgroups that differ by nature, such as wafers, lots or set-ups.
- **STDF files with thousands of tests** now import: a Measurements dataset holds every test, and the dies keep the first 1,900 as columns.
- **Semiconductor SPC and wafer test**: a [guide from the file to the report](https://github.com/ArtafasioPippoz/ChartLibre/blob/main/app/docs/guides/spc-semiconductor.md), a demo on NIST's lithography data, and a manual that opens with process control.
- **Clinical trials pack**: baseline table, randomisation, time to event, sample size, means over visits, CONSORT diagram, subgroups, adverse events, liver safety, patient-level charts and interim looks.
- **Try a change**: two links in a report compute the same analysis without its most extreme value, or on half the rows, and show both side by side. The table is never changed.
- **Fast**: a switch above the charts draws large series with fewer points; the number of points and the method are in Settings > Charts. It takes the place of the downsample option of each figure and axis.
- **Report**: figures with three or more rows of charts are drawn taller, and in the PDF a wide table wraps its words instead of being cut.
- **Corrected, control limits**: with "Exclude flagged points", the limits of X-bar charts came out far too wide and those of moving range charts used the wrong formula. If you used that option, compute those charts again.
- **Corrected, median survival time**: where the curve is exactly 0.5 for a step, the median is now the middle of the step, as in R and JMP.
- **Recent** lists every analysis, also those opened from the Analysis page or the search.
- **No empty "Chart" tab** is left by an analysis without a chart after a Preview.
- **Mac disk image**: it holds the ChartLibre folder alone, without the developer tools beside it.
- German, Spanish, French and Italian are updated; Autofit, the new functions and part of the Clinical trials pack are still in English.

## New in 0.8.1

- **Table Operations** takes the place of the Query Builder: nineteen operations, each with its icon — select, sort, top N, random sample, duplicates, missing values, join, union, compare, stack, split, transpose, new column, recode, bin, split text, date parts, group, and a query of your own. Choose the operation, assign the columns, see the result; it is saved as a query that stays up to date, or as a new table.
- **Select** joins several conditions with AND, OR and XOR.
- **Date parts** splits a date into year, quarter, month, week, hour and more. It reads the usual ways of writing a date, follows the computer's own order when day and month cannot be told apart, and takes a format of your own.
- **Create query from selection** uses the rows marked Selected.
- **First start**: a small window says what is happening while ChartLibre loads, instead of a screen that seems stuck.
- **Windows**: the Figure, Axis and Series pages have their new symbols, menus of choices are no longer transparent, and the windows fit a laptop's screen.
- **Generated tables** that nothing uses any more are removed by Optimize and when a project is closed.
- **Import**: a date format with the month's name is read on computers in any language.
- **Manual**: the Tables page and Table Operations are described as they are now. German, Spanish, French and Italian are updated.

## New in 0.8.0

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
