#import "helpers.typ": *

= Extension packs <packs>

An *extension pack* adds a set of plugins to ChartLibre - analyses, chart types, file readers, assistant providers, lessons - for a field or a kind of file. A pack is one file, `.clpack`. What it adds appears among the application's own, in the same lists and under the same categories: there is no separate menu.

== The packs that come with ChartLibre

All of them but *Clinical trials* and *Materials science* are on until you switch them off.

#defs(
  [*Clinical trials*], [Baseline table, randomisation list, time to event, trial sample size, subgroup analysis, adverse events and interim looks, with the charts of a trial report: Means over Visits, CONSORT Diagram, Adverse Event Dot Plot, eDISH, Swimmer Plot, Spider Plot and Tumour Response (see @packs-clinical). Off at first.],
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

=== Clinical trials <packs-clinical>

For the planning, the analysis and the figures of a trial. It is off at first: switch it on in _Settings > Packages_ and restart.

#note[The pack is not validated software for a regulatory submission. Check the results before relying on them.]

Its analyses are under the category _Clinical trials_:

#defs(
  [*Baseline characteristics*], [By arm and overall: mean (SD) or median [quartiles], counts and percentages, missing values and the standardised difference between the arms. A number with ten or fewer different values is summarised as a category. With three or more arms it is the largest of the pairs.],
  [*Randomisation list*], [Simple, or permuted blocks of fixed or random size, within each stratum, with equal or unequal allocation (`Control, Treatment:2`). The same seed and settings give the same list.],
  [*Time to event*], [The status column is 0 for censored, 1 for the event, 2 or more for competing events. Median survival with limits, survival at chosen times, restricted mean survival time and its difference between groups, the log-rank test and, with competing events, the cumulative incidence of each cause. Draws the Kaplan-Meier curves with the numbers at risk, or the incidence curves.],
  [*Trial sample size*], [Non-inferiority and equivalence of means or proportions, and survival by Schoenfeld's formula, with dropout and unequal allocation. Normal approximations. For superiority use _Sample size and power_.],
  [*Subgroup analysis*], [Two arms: hazard ratio (Cox's model, Efron's ties), odds ratio or difference of means, in all subjects and in each level of each subgroup variable, drawn as a Forest Plot. The table and the report give the p-value of the treatment by subgroup interaction (likelihood-ratio test; F test for means). In a hazard ratio a competing event counts as censored.],
  [*Adverse events*], [Subjects and percentages by arm, by system organ class and preferred term, each subject counted once; the risk difference in percentage points with Newcombe's or Agresti-Caffo's interval, and Fisher's p, as it is or adjusted by Holm or Benjamini-Hochberg. Draws the dot plot and a Forest Plot of the differences.],
  [*Interim looks*], [The boundaries at which a trial looked at before its end may stop for efficacy: O'Brien-Fleming, Pocock, and Lan-DeMets spending functions of both types, one- or two-sided. For each look the z, the nominal p, the alpha spent and the power reached; the largest and the expected size against the trial without looks.],
)

Read a subgroup analysis by the interaction's p-value, not by which intervals cross the line of no effect. Subgroups that were not planned are exploratory.

The table of *Adverse events* has one row for each event, and a row with an empty term for each subject who had none: without those rows the percentages would be of the wrong number of subjects. If your table holds the events alone, type the subjects of each arm instead.

For *Interim looks*, give how many looks there are, or their _Information fractions_ (the share of the subjects or of the events at each one, the last being 1) when they are not equally spaced. With _Size without looks_, from a sample size calculation at the same α and power, the table gives the size at each look. During the trial, type the _Observed z_ of the looks done: the report says whether the boundary was crossed, and the chart shows them beside it. O'Brien-Fleming and Pocock want the looks where they were planned; if they may move, choose a Lan-DeMets function before the trial starts. There is no boundary for futility, and the estimate after an early stop is not adjusted: it tends to be too large.

*Means over Visits* takes the visit (x), the measure (y) and the arm (group): one line per arm, with the confidence interval, standard error or standard deviation at each visit and the number of subjects under the axis.

*CONSORT Diagram* takes a table with one row for each box, and one for each reason of leaving after it: _stage_, _count_, _arm_ (empty before the allocation) and _reason_ (empty on the box's own row). Numbers that do not add up from one box to the next are written on the chart.

*Adverse Event Dot Plot* takes the term (label), the percentage (value) and the arm (group): one row per term, one point per arm.

*eDISH* plots each subject's highest ALT against their highest total bilirubin, both as multiples of the upper limit of normal, with lines at 3 and 2 times it. The points in the upper right quadrant are possible cases of Hy's law, to be reviewed one by one. Give _subject_ when there is a row per visit; with _ALP_, a subject whose ALP is twice the limit or more is not counted - a convention, as the FDA's guidance gives no number.

*Swimmer Plot* has a bar for each subject along time: _subject_ and _end_, and optionally _start_, _group_ (the colour), _event_ (the row is then a marker at _end_) and _ongoing_ (an arrow at the end of the bar). A subject may have several bars, one for each stretch of treatment.

*Spider Plot* follows each subject's change from baseline, in percent: _subject_, _time_, _change_ and optionally _group_. The line is broken at an empty value, and at a visit the subject missed: a time at which at least half of the subjects then followed have a row.

*Tumour Response* shows each subject's best change as a bar, from the largest growth to the largest fall. Give _time_ too, so that the baseline is left out; without it every row counts. The lines at +20% and -30% of these two charts are the limits of RECIST 1.1, for reference: its progression is counted from the smallest size reached, not from baseline, so the charts do not classify the responses.

The demo, _File > Load demo > Clinical trial - a synthetic two-arm study_, has one figure for each of these but the randomisation list and the sample size, which need no data. No patient in it is real.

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
