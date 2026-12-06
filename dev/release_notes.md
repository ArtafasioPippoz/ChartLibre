> **🚧 Work in progress.** ChartLibre is an early, unfinished application: it is under active development and has had little testing by real users on real data. Expect rough edges and changes between versions, keep a copy of your data, and check any result that matters.

## 🤝 Collaborators wanted

ChartLibre is looking for people to join in, and much of the help needed takes no code: try it on your own data, report what breaks, compare a fit with another tool, proofread a translation, record a short demo, check it on Linux or an Intel Mac. If you do code: fixes, new features and packaging (winget, Homebrew, AppImage, Flatpak).

Start from [CONTRIBUTING](https://github.com/ArtafasioPippoz/ChartLibre/blob/main/CONTRIBUTING.md) or the [open issues](https://github.com/ArtafasioPippoz/ChartLibre/issues).

## New since 0.3.2

- **Chart builder**: a new chart made one role at a time - select columns in the Data page and press a role's button; the chart is drawn as you go, with a sketch until the roles are complete. Several series per axis, Add axis to put the next one below, above or beside, OK as one Undo step. Opened by the chart-and-wand button over the Tables list.
- **Tables title buttons** in groups: Chart builder and New Chart, New table and Edit, then More, which now holds Delete.
- **Reports**: sharp figures - SVG in the HTML; in the PDF a choice of vector or PNG figures, with a warning for figures with very many points.
- **SQL workpad**: a Stop button, a CSV export of the result, the project's indexes and views kept by Apply.
- **Saved models**: a manual chapter on keeping a model and predicting with it.
- Path effects in pair plots, picture markers listed with their licence in the project report, animations left playing by live updates, and fixes.

## Download

Python and every library are inside: nothing to install first, and no internet needed.

- **macOS** (Apple Silicon): open `ChartLibre-Mac.dmg`, drag the ChartLibre folder to Applications, then open `ChartLibre.app` inside it. The first time, macOS may say it cannot check the app: *System Settings > Privacy & Security > Open Anyway*. On an Intel Mac use the source download.
- **Windows**: run `ChartLibre-Windows-Setup.exe` (no administrator rights needed), or unzip `ChartLibre-Windows-Portable.zip` anywhere and open `ChartLibre.exe`. If Windows says it protected your PC: *More info > Run anyway*.
- **Developer tools** (for people who write or translate ChartLibre): unzip `ChartLibre-Mac-Developer-Tools.zip` or `ChartLibre-Windows-Developer-Tools.zip` and move its `dev` folder into the ChartLibre folder, then open *ChartLibre Developer* inside it.
