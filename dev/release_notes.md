> **🚧 Work in progress.** ChartLibre is an early, unfinished application: it is under active development and has had little testing by real users on real data. Expect rough edges and changes between versions, keep a copy of your data, and check any result that matters.

## 🤝 Collaborators wanted

ChartLibre is looking for people to join in, and much of the help needed takes no code: try it on your own data, report what breaks, compare a fit with another tool, proofread a translation, record a short demo, check it on Linux or an Intel Mac. If you do code: fixes, new features and packaging (winget, Homebrew, AppImage, Flatpak).

Start from [CONTRIBUTING](https://github.com/ArtafasioPippoz/ChartLibre/blob/main/CONTRIBUTING.md) or the [open issues](https://github.com/ArtafasioPippoz/ChartLibre/issues).

## New since 0.3.1

- **First start**: asks which extension packs to enable; *Preferences > Packages* changes it later.
- **A quieter first window**: the SymPy workpad and the Assistant (under development, not tested) are off on a new installation, and switched on in Preferences.
- **Fit Curve**: run again, and the copied Python code, make the same fit — the model and its setup are recorded; least squares on every row, repeated x no longer averaged; scripts fit before OK.
- **Run again** keeps a series' filter or limit.
- **Developer tools installed apart**: a component of the Windows installer, or the `ChartLibre-*-Developer-Tools.zip` below.
- **The manual** brought up to date: installation, settings, the window, with new screenshots.
- On macOS the window can be dragged by the empty top of the panels; faster demo search and combo boxes, and fixes.

## Download

Python and every library are inside: nothing to install first, and no internet needed.

- **macOS** (Apple Silicon): open `ChartLibre-Mac.dmg`, drag the ChartLibre folder to Applications, then open `ChartLibre.app` inside it. The first time, macOS may say it cannot check the app: *System Settings > Privacy & Security > Open Anyway*. On an Intel Mac use the source download.
- **Windows**: run `ChartLibre-Windows-Setup.exe` (no administrator rights needed), or unzip `ChartLibre-Windows-Portable.zip` anywhere and open `ChartLibre.exe`. If Windows says it protected your PC: *More info > Run anyway*.
- **Developer tools** (for people who write or translate ChartLibre): unzip `ChartLibre-Mac-Developer-Tools.zip` or `ChartLibre-Windows-Developer-Tools.zip` and move its `dev` folder into the ChartLibre folder, then open *ChartLibre Developer* inside it.
