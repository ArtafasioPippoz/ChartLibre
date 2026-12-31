#import "helpers.typ": *

= Saving, reports and templates <output>

== Saving a figure

*Save figure* (the chart toolbar's *Save as picture* button) saves the active figure as an image: *PNG* or *JPEG* (pixels), or *SVG* or *PDF* (vector — sharp at any size, the format journals ask for). The dialog opens on the default format chosen in Settings. The resolution is the figure's own *DPI*, set in the *Size* section of the Figure tab — 200 unless set otherwise, sharp in print; 300 is common for journals — and the picture is trimmed to its content. The DPI is an export resolution only: on screen every chart is drawn at the screen's own density, whatever its DPI.

For a figure that must match a journal's column width, choose it in *Standard publication* (Figure tab, *Size*) before saving; fonts keep their point size, so the text in the saved file is the size it will be printed at.

*Copy* puts the figure on the clipboard, to paste into a slide or a document.

== Reports

A *report* is a document for people who read results rather than queries: each figure drawn again, with its notes (the reports of the operations applied to it), and optionally the project's tables and history. The SQL behind the charts is deliberately left out.

#defs(
  [*Project report*], [*File* page → *Export…*, with the format HTML or PDF: every figure of the project, then — if ticked — the tables with their size and notes, and the operation history.],
  [*Export report…*], [The arrow beside the chart toolbar's *Save as picture* button: the same report for *this figure alone*, titled after it.],
)

The options are the same for both:

#defs(
  [*Format*], [*HTML* — one self-contained file with the pictures inside it, which opens in any browser and can be e-mailed as it is. *PDF* — the same page laid out on A4.],
  [*Pictures*], [*PNG*, or *SVG* for pictures that stay sharp at any zoom (HTML only; the PDF always uses PNG).],
  [*Resolution*], [The DPI the figures are drawn at (72–600).],
  [*Contents*], [For the project report: include the tables, and the operation history.],
)

*Export…* asks where to save the file; the window shows its progress while the figures are drawn, and closes when the report is written. A figure that cannot be drawn is reported in the log and skipped, so one broken chart does not stop the report.

The same window also exports the project's data. *Excel* writes the tables alone, one sheet each, without charts: hidden rows too, and, if ticked, the results of the saved queries and the tables written by the analyses. A sheet's name has at most 31 characters, and a table with more rows than a sheet holds (1,048,576) goes on in the next. *ChartLibre project* writes a copy of the whole project as a `.dhub` file; *Go on working in the copy* switches to it.

== Templates <templates>

A *template* keeps the *look* of a figure and none of its content: the figure's style sheet and layout, each axis' options except its title, labels, limits and annotations, and each series' colour, marker and line style. Applied to another figure, it changes how that figure looks and nothing it says.

#defs(
  [*Save this style as a template…*], [Figure tab → *Style* → *Style template*. Give it a name.],
  [*Apply a template…*], [Gives the active figure the look of a saved template, axis by axis and series by series, in order. Undo takes it back.],
  [*Delete a template…*], [Forgets a template.],
)

Templates are kept in the `user/templates` folder of the ChartLibre installation, not in a project, so one template serves every project. A *figure template* is the other kind: it keeps the arrangement of a figure rather than its look, and is saved and applied from the *Layout* section (see @figure-layout).

#use[Making every figure of a paper or a thesis look the same — the same fonts, grid, tick style and marker for each series — without setting it by hand on each one.]

== History <history>

Every data operation applied with *OK* is recorded in the project: when it ran, which operation and model, on which series, with which parameters, which tables it wrote, and its report. The record lives in the `.dhub` file, so it travels with the project.

- *Project history…* (on the *Project* page) lists every operation in the project, oldest first.
- *History…* (in the *More* menu of the *Tables* page) lists the operations that read from or wrote to that table.

The history makes an analysis reproducible: anyone opening the project can see exactly how each result table and curve was obtained. It is also included in the project report.
