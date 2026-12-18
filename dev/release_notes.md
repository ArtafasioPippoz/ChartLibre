> **🚧 Work in progress.** ChartLibre is an early, unfinished application: it is under active development and has had little testing by real users on real data. Expect rough edges and changes between versions, keep a copy of your data, and check any result that matters.

## 🤝 Collaborators wanted

ChartLibre is looking for people to join in, and much of the help needed takes no code: try it on your own data, report what breaks, compare a fit with another tool, proofread a translation, record a short demo, check it on Linux or an Intel Mac. If you do code: fixes, new features and packaging (winget, Homebrew, AppImage, Flatpak).

Start from [CONTRIBUTING](https://github.com/ArtafasioPippoz/ChartLibre/blob/main/CONTRIBUTING.md) or the [open issues](https://github.com/ArtafasioPippoz/ChartLibre/issues).

## New since 0.4.1

- **Advanced SPC** (Analysis menu): a guided study of one parameter on one or several machines - limits per machine, signals, data checks, and a report with the steps to follow at a signal. A demo shows it.
- **Functions and scripts**: Fit Curve's functions are real functions of the project - a fitted curve is the chosen function with its parameters, and Fit Model saves each response's model as a function. Symbolic derivatives come from SymPy.
- **Fit Curve** steers by SymPy's derivatives and tries a wider Monte Carlo search, so more starting points find the right valley.
- **Series properties** redesigned: Draw as (Default, Line, Markers, Line and markers, Nothing), and an option to edit all the series of an axis together.
- **Cycler editor** for the style's property cycle; a series on Default takes its line style and marker from the cycle.
- **Grid and tick colours** per axis.
- **Matplotlib gallery**: more examples covered, with new line styles and chart types; a SPC troubleshooting demo.
- **Validation** in the README and the manual: NIST and JMP reports as pages, with each number judged.
- Translations for the new strings in Italian, German, Spanish and French.

## Download

Python and every library are inside: nothing to install first, and no internet needed.

- **macOS** (Apple Silicon): open `ChartLibre-Mac.dmg`, drag the ChartLibre folder to Applications, then open `ChartLibre.app` inside it. The first time, macOS may say it cannot check the app: *System Settings > Privacy & Security > Open Anyway*. On an Intel Mac use the source download.
- **Windows**: run `ChartLibre-Windows-Setup.exe` (no administrator rights needed), or unzip `ChartLibre-Windows-Portable.zip` anywhere and open `ChartLibre.exe`. If Windows says it protected your PC: *More info > Run anyway*.
- **Developer tools** (for people who write or translate ChartLibre): unzip `ChartLibre-Mac-Developer-Tools.zip` or `ChartLibre-Windows-Developer-Tools.zip` and move its `dev` folder into the ChartLibre folder, then open *ChartLibre Developer* inside it.
