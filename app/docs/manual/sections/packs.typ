#import "helpers.typ": *

= Extension packs <packs>

An *extension pack* adds a set of plugins to ChartLibre - analyses, chart types, file readers, assistant providers, lessons - for a field or a kind of file. A pack is one file, `.clpack`. What it adds appears among the application's own, in the same lists and under the same categories: there is no separate menu.

== The packs that come with ChartLibre

All of them but *Materials science* are on until you switch them off.

#defs(
  [*Complex numbers*], [Domain Colouring, Complex Path and Riemann Surface.],
  [*Data formats*], [Readers for Parquet, Feather/Arrow, NetCDF, MATLAB, WAV audio, GPS tracks (GPX) and GraphPad Prism.],
  [*Instrument files*], [Readers for Touchstone, SPICE raw, VCD, NI TDMS, LabVIEW `.lvm` and JCAMP-DX spectra.],
  [*Lessons*], [The lessons of the *Lessons* panel, on statistics and on calculus (see @lessons).],
  [*Materials science*], [XRD (crystallite size, strain, cell parameters), tensile tests, Tauc band gaps, impedance, nanoindentation, Hall, Kissinger and BET analyses, readers for diffraction patterns and fit models (see @packs-materials). Off at first.],
  [*Medicine*], [The left ventricle's 17-segment bullseye and multi-channel traces such as an EEG.],
  [*Meteorology*], [The Skew-T log-P diagram of an atmospheric sounding.],
  [*More assistant providers*], [The assistant through GitHub Copilot's models or Apple's on-device Foundation Models.],
  [*More chart types*], [Sankey, treemap, ternary, wind rose, radar, ridgeline, calendar heatmap, waterfall, timeline, event plot, lollipop, 3D bars, triangular meshes and others.],
  [*Multivariate methods*], [Principal components, factor analysis, clustering, discriminant, partial least squares and correlations, with dendrogram and parallel plot.],
  [*Predictive modelling*], [Gaussian process regression, partition trees and time series models.],
  [*Quality and process*], [Control charts, Gage R&R and method comparison, with the multi-vari and bullet charts.],
  [*Semiconductor analysis*], [Wafer maps and bin maps, Part Average Testing, and readers for STDF tester and KLARF inspection files (see @packs-wafer).],
  [*Signal analysis*], [Peaks, baseline correction, spectral analysis, decomposition and roots, with the spectrogram.],
  [*Statistics software files*], [Readers for SPSS, Stata, SAS and R files, and what to do with JMP, Minitab and Origin ones.],
  [*Vector fields and geometry*], [Vector fields, the Quiver and Quiver 3D charts, and Geometry: rotate, move and scale a series.],
)

=== Materials science <packs-materials>

Its analyses are under the category _Materials science_:

#defs(
  [*XRD*], [Crystallite size and microstrain from peak positions and widths (Scherrer, Williamson-Hall), conversion between 2θ, d and q, cell parameters of a cubic, tetragonal or hexagonal cell from indexed peaks, and Rachinger's K#sub[α2] stripping.],
  [*Tensile Test*], [From strain and stress, or displacement and force: Young's modulus, proof stress, tensile strength, elongation, toughness and the true curve. The modulus is read between 10 % and 40 % of the strength unless you give a range.],
  [*Tauc Plot*], [The optical band gap from absorbance, transmittance, reflectance or the absorption coefficient. Check the fitted stretch on the chart; the stated uncertainty is that of the line alone.],
  [*Impedance Fit*], [An equivalent circuit (R with RC or R-CPE, one or two arcs, or Randles) fitted to the spectrum, with its Nyquist plot.],
  [*Nanoindentation*], [Hardness and elastic modulus by Oliver-Pharr, with a diamond tip. Frame compliance, pile-up and drift are not corrected.],
  [*Van der Pauw and Hall*], [Carrier type and density from the Hall voltage; with the two van der Pauw resistances, resistivity and mobility.],
  [*Kissinger Analysis*], [The activation energy from peak temperatures at three or more heating rates.],
  [*BET Surface Area*], [Specific surface area, monolayer capacity and the C constant of an isotherm.],
)

It reads `.xrdml`, `.xy` and `.xye` files, and adds these fit models: Vogel-Fulcher-Tammann, Williams-Landel-Ferry, Avrami, Hall-Petch, Hollomon, Paris law, Debye and Einstein heat capacity, Bloch-Grüneisen, Cauchy, Sellmeier, Urbach tail, BET, Cole-Cole and Havriliak-Negami.

=== Semiconductor analysis <packs-wafer>

*Files.* _Import from file_ reads STDF V4 (`.stdf`, `.std`) as four tables, chosen as datasets: _Dies_ (one row per tested die with lot, wafer, die column and row, bins, pass, retest count and a column per test), _Tests_ (units and limits), _Bins_ and _Measurements_ (one row per die and test result). A table holds at most 2,000 columns: with more than 1,900 tests, _Dies_ has the first 1,900 by number and the import says so, while _Measurements_ has them all. It reads KLARF 1.2 (`.klarf`, `.klf`, `.001`) as one row per defect, its position in mm from the wafer's centre. KLARF 1.8 and multiple-result (MPR) records are not read.

*Wafer Map* takes x, y and a value in mm: a measurement (contour, die means, bins against limits, yield) or, without a value, defects (density and Poisson yield). With _Value is: A bin number_ the value is the tester's bin, and x and y may be die indices: give the die size and the die index at the centre. Each wafer gets its map, a retested die counts by its last result, and several wafers add the yield by wafer, a Pareto of the failing bins and the _stacked_ map: the share of wafers failing at each place, outlined where it is more than chance (binomial test, Holm's correction). With few wafers that test finds only the strongest patterns.

*Part Average Testing* screens passing dies, following AEC-Q001: limits are the median ± k robust sigmas (interquartile range / 1.35), per wafer, never wider than the specification table if one is named. _Bad neighbours_ also rejects a good die among failing ones (GDBN). The result is a copy of the table with a _PAT_ column, the yield before and after and a map of each wafer. With each wafer's own limits, OK also saves the median limits in the table _PAT limits_, which _Limits: saved (static)_ applies to later lots. A test whose dies mostly share one value has no robust sigma and is not screened.

== Switching packs on and off <packs-switch>

The very first start asks which packs to enable. Later, *Settings > Packages* lists them, each with a check box, its version, what it adds and, for the one selected, its description and example picture. *A change takes effect the next time ChartLibre starts.*

Some packs need Python libraries that the application does not include. The missing ones are installed when ChartLibre starts with the pack on, which needs an internet connection; if that fails, a message says which library and why, and *Install the libraries* on the same page tries again for the selected pack.

A pack may bring a manual page, opened by *Manual page*, and demo projects, listed with the others under *Demo* once the pack is on. *Open folder* shows where the selected pack's file is.

A project never loses anything when a pack is off. A chart type from that pack is not drawn, and the message says which pack to switch on; so does *Import from file* for a file whose format a switched-off pack reads.

== Adding a pack from a file <packs-add>

*Settings > Packages > Add from a file...* copies a `.clpack` file into `user/packages/`, inside the ChartLibre folder. Tick it to switch it on: ChartLibre asks whether you trust it.

#note[A pack is Python code that runs with your rights on this computer. Switch on only packs whose origin you know. The trust is given to that exact file: a new version is asked about again.]

*Remove* deletes a pack you added; what it brought is gone at the next start. The packs that come with ChartLibre can be switched off, not removed.

== Writing a pack <packs-write>

A pack is a folder with a manifest, `pack.json`, and one folder for each kind of plugin it adds, zipped:

#code[```
my_pack/
  pack.json
  preview.png               (optional: the picture shown in Settings)
  charts/                   chart types
  data_operations/          analyses
  importers/                file readers
  ai_providers/             assistant providers
  lib/<id>/                 the pack's own Python modules
  lessons/*.json            (optional: lessons for the Lessons panel)
  demo/*.dhub               (optional: demo projects)
  docs/pack.md              (optional: its manual page)
  locales/<lang>/pack.po    its translations
```]

#code[```json
{
  "id": "lab",
  "name": "My lab",
  "version": "1.0.0",
  "description": "Reads the files of our acquisition program.",
  "author": "Ada",
  "needs_app": "",
  "packages": []
}
```]

`id` is made of small letters, digits and underscores and starts with a letter; `name`, `version` and `description` are required; `needs_app` is the oldest ChartLibre it runs on; `packages` lists the libraries to install, by the names `pip` knows them by.

A lesson is a text file with the lesson's texts, its data and what each step asks for; `dev/DEVELOPMENT.md` explains it with an example, and nothing in it is Python.

Chart types and analyses are written as in @advanced-renderer and @advanced-operation. A file reader is a class deriving from `FileImporter`. This one, saved as `importers/lab_log.py`, reads lines of `time;value`:

#code[```python
from typing import ClassVar

import pandas as pd

from app.plugin_api.importers import FileImporter, ImportedData


class LabLogImporter(FileImporter):
    Name: str = "Lab log"
    Description: str = "Time and value pairs."
    Suffixes: ClassVar[list[str]] = [".lablog"]
    Category: str = "Instruments"

    def read(self, path: str, dataset: str | None = None) -> ImportedData:
        frame = pd.read_csv(path, sep=";", comment="#", names=["time", "value"])
        return ImportedData(frame, units={"time": "s"})
```]

The developer tools (see @advanced) build the file, after checking the manifest and every plugin. Run these from the ChartLibre folder, with the Python ChartLibre runs on:

#code[```
python dev/tools/make_pack.py --new my_pack/ --id lab --name "My lab"
python dev/tools/make_pack.py my_pack/ user/packages/
```]

The first command starts an empty pack to fill, the second builds `user/packages/lab.clpack`. A plugin may not take the name of one built into ChartLibre. Put code shared between plugins in `lib/<id>/` and import it as `from <id> import ...`. The developer guide, `dev/DEVELOPMENT.md`, has the details.
