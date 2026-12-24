> **🚧 Work in progress.** ChartLibre is an early, unfinished application: it is under active development and has had little testing by real users on real data. Expect rough edges and changes between versions, keep a copy of your data, and check any result that matters.

## 🤝 Collaborators wanted

ChartLibre is looking for people to join in, and much of the help needed takes no code: try it on your own data, report what breaks, compare a fit with another tool, proofread a translation, record a short demo, check it on Linux or an Intel Mac. If you do code: fixes, new features and packaging (winget, Homebrew, AppImage, Flatpak).

Start from [CONTRIBUTING](https://github.com/ArtafasioPippoz/ChartLibre/blob/main/CONTRIBUTING.md) or the [open issues](https://github.com/ArtafasioPippoz/ChartLibre/issues).

## New since 0.5.0

- **Guided lessons** (Lessons, in the navigation rail): fourteen short lessons done on real charts, a step at a time - nine of statistics, from centre and spread to control charts, and five of calculus, from the derivative to Taylor's series. They come in a pack of their own, and any pack can bring more.
- **Help in reading a report**: the statistics' words (p, R², Cpk...) are links to a short explanation with its pitfalls.
- **Calculus and function study**: exact derivatives and antiderivatives of a stored function, limits, extrema, inflections, zeros and asymptotes, operators on surfaces, and functions of a complex variable drawn over the plane.
- **Function list** with search and pictures, and 56 more library functions: 142 in all.
- **Neural analysis**: a small neural network on a table's columns, with validation, importance and profiles, saved as a model.
- **Filters**: a threshold and a strength say how much a filter does, and the analytic signal takes out the offset or the trend first and can keep one band.
- **Advanced SPC**: EWMA and CUSUM charts, a weekday-by-hour heatmap, and saved limits that Control Chart can use.
- **Charts**: clone a figure or an axis, make a zoomed subplot linked to its rectangle, one legend or colour bar for the whole figure, volume slices and voxels, shapes and images on 3D planes, and many more of the Matplotlib gallery's examples.
- **Point labels**: a scatter plot can write the text of a column next to each point, with its own position, angle, size and colour. So can the time series, bar, strip and joint charts.
- **Chart panel**: the crosshair, Reload and a "Zoom to fit" switch are on the toolbar, and a bar opens and closes the chart's analysis.
- **Extension packs**: remove a pack, install its libraries, open its manual page; the packs' demos are in Load demo.
- **Select points**: a click on a point always selects it; now and then it was taken for a drag and selected nothing.
- **Accessibility**: buttons with only an icon and fields without a label have a name for screen readers.

The lessons and the other new texts are translated into Italian, German, French and Spanish. Corrections from native speakers are welcome.

**Results that change from 0.5.0**: at the cutoff, Bessel and FIR filters now halve the amplitude as Butterworth does, and a Chebyshev or elliptic filter has the ripple and attenuation you type, not twice as much. The instantaneous phase and frequency are measured around the signal's mean or trend. Run one of these again and its curve can differ from the one saved by 0.5.0.

## Download

Python and every library are inside: nothing to install first, and no internet needed.

- **macOS** (Apple Silicon): open `ChartLibre-Mac.dmg`, drag the ChartLibre folder to Applications, then open `ChartLibre.app` inside it. The first time, macOS may say it cannot check the app: *System Settings > Privacy & Security > Open Anyway*. On an Intel Mac use the source download.
- **Windows**: run `ChartLibre-Windows-Setup.exe` (no administrator rights needed), or unzip `ChartLibre-Windows-Portable.zip` anywhere and open `ChartLibre.exe`. If Windows says it protected your PC: *More info > Run anyway*.
- **Developer tools** (for people who write or translate ChartLibre): unzip `ChartLibre-Mac-Developer-Tools.zip` or `ChartLibre-Windows-Developer-Tools.zip` and move its `dev` folder into the ChartLibre folder, then open *ChartLibre Developer* inside it.
