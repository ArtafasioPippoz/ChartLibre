> **🚧 Work in progress.** ChartLibre is an early, unfinished application: it is under active development and has had little testing by real users on real data. Expect rough edges and changes between versions, keep a copy of your data, and check any result that matters.

## 🤝 Collaborators wanted

ChartLibre is looking for people to join in, and much of the help needed takes no code: try it on your own data, report what breaks, compare a fit with another tool, proofread a translation, record a short demo, check it on Linux or an Intel Mac. If you do code: fixes, new features and packaging (winget, Homebrew, AppImage, Flatpak).

Start from [CONTRIBUTING](https://github.com/ArtafasioPippoz/ChartLibre/blob/main/CONTRIBUTING.md) or the [open issues](https://github.com/ArtafasioPippoz/ChartLibre/issues).

## New since 0.4.0

- **Check for Updates** (Help menu): finds a newer ChartLibre on GitHub and installs it, keeping your settings.
- **Windows portable on a USB stick**: the portable version keeps everything in its own folder - settings, cache, new projects in `projects` - and finds its projects again when the stick gets another drive letter.
- **Fit Y by X, logistic**: the log odds of the second level against the first, as JMP gives them; saved models predict the same.
- **Chart builder**: its charts look like the ones drawn in one step - grid on, each series named by its column, the axis titled.
- **Linux**: a "Linux" style in Settings, with Ubuntu's own controls.
- Fixes: a surface not drawn while its z column was still being read; markers with no fill (x, a tick) without a stray edge colour.

## Download

Python and every library are inside: nothing to install first, and no internet needed.

- **macOS** (Apple Silicon): open `ChartLibre-Mac.dmg`, drag the ChartLibre folder to Applications, then open `ChartLibre.app` inside it. The first time, macOS may say it cannot check the app: *System Settings > Privacy & Security > Open Anyway*. On an Intel Mac use the source download.
- **Windows**: run `ChartLibre-Windows-Setup.exe` (no administrator rights needed), or unzip `ChartLibre-Windows-Portable.zip` anywhere and open `ChartLibre.exe`. If Windows says it protected your PC: *More info > Run anyway*.
- **Developer tools** (for people who write or translate ChartLibre): unzip `ChartLibre-Mac-Developer-Tools.zip` or `ChartLibre-Windows-Developer-Tools.zip` and move its `dev` folder into the ChartLibre folder, then open *ChartLibre Developer* inside it.
