#import "helpers.typ": *

= The main window <main-window>

#figure(
  image("../screenshots/screenshot_main_window.png", width: 100%),
  caption: [The main window: the navigation rail on the left, the page it
  selects beside it, and the chart panel on the right.],
)

#note[
  The figures in this manual are taken in the *macOS native* style. On Windows and Linux the window is the same - the same panels, pages and bars in the same places - and only the controls change: Fluent on Windows, where the window also draws its own title bar, and Ubuntu's on Linux.
]

The window has three parts: the *navigation rail* at the far left, the *page* it selects, and the *chart panel*, which takes the rest of the window. The page and the chart panel are separated by a splitter you can drag.

== Navigation rail

#defs(
  [*Workspace*], [Collapses the page to give the chart panel the whole window; click another item of the rail — Tables, Analysis… — to bring a page back.],
  [*File*], [Projects, demos, import, save and export (see below).],
  [*Tables*], [The project's tables and saved queries, one at a time, with the tools to import, edit, combine and chart them (see @data-chapter).],
  [*Chart properties*], [At the right of the chart, opened by the button at the end of its toolbar. The settings of the selected figure, axis and series (see @customizing). A click on the chart selects what it landed on: outside the axes the figure, on an axis that axis (on its ticks or label, that coordinate), on a line, points or bar that series; Shift-click adds a series to those edited together.],
  [*Analysis*], [*New chart* and *Function* at the top, then every analysis and data operation, a section per category as in JMP's Analyze menu, one open at a time: Distribution, Fit Y by X, Fit Model, the models, the multivariate methods, the control chart, the curve and signal operations, and the design of experiments (see @data-operations and @analysis-chapter).],
  [*Guided analysis*], [Search, quick answers and suggestions, starting from what you want to find out (see @guided-analysis).],
  [*Lessons*], [Short lessons that teach an idea of statistics or of calculus by doing it, a step at a time (see @lessons).],
  [*Project*], [The project's information, its history and its pictures (see below).],
  [*Assistant*], [Questions about the project in a conversation (see @assistant). Under development: off on a new installation.],
  [*Functions and scripts*], [Two pages: *Functions* writes a function and saves it for Fit Curve and Function. Its tabs, on top, are the two kinds: *Formula*, y = f(x) (z = f(x, y) when it uses y), started from the list - the project's formulas and the library's by category, searched and pictured as in Fit Curve; *Edit* (or a double click) fills the form with the chosen one, *New* empties it - and *Python code*, written in the editor that takes the list's place, a new one or one of the project's chosen above it: a class with `params`, `execute(x, p)` and, if you want, `initial_guess(x, y)` and `jacobian(x, p)` (NumPy, SciPy and SymPy may be imported); a *Description* and a *Reference* (a book, a paper, a web page) that Fit Curve shows. *Symbolic derivatives* shows SymPy's derivative of the function by x - dy/dx, or ∂z/∂x and ∂z/∂y for a surface - for a formula, and for a class when SymPy can follow its `execute`; Fit Curve differentiates by the parameters by itself - a formula, and a class without its own `jacobian` whose `execute` SymPy can follow. *Preview* draws it; *Import* and *Export* read and write a .py file, read without being run; *Calculate* runs formulas, symbolic calculus and analyses as Python calls, next to the data (see @scripting). Off on a new installation; *Settings > Advanced* shows it.],
)

On Windows and Linux the rail ends with *Help* and *Settings*; on macOS these live in the menu bar.

== The File page

#defs(
  [*New*, *Open…*], [At the top: a new project, or one chosen among your files.],
  [*Export…*], [The whole project as one HTML or PDF document, its tables as an Excel workbook, or a copy of the project (see @output).],
  [*Recent*], [The projects opened recently, first in the list. Click one to see its preview, author, dates, size and the start of its notes — read from the file without opening it — then *Open* it, under the list (or double-click). *Clear list* forgets them all.],
  [*Demo*], [Under the grey line, the sample projects by category (see @demos). They open the same way; a click on a category closes it.],
  [*Search*], [Looks in both: the names, the folders of the recent projects, the descriptions of the demos.],
)

=== Project info

*Project information* — on the *Project* page — holds what a project says about itself, kept inside the `.dhub` file so that it travels with it:

#defs(
  [*Author*], [Who made it. Remembered on the computer, and filled in for every new project.],
  [*Created*], [When the project was created (for a project older than this record, when its file was).],
  [*Notes*], [What the project is about, where the data came from, what is left to do.],
  [*References*], [The bibliographic sources of the data and methods: a citation, and optionally a DOI and a web link each. *+* adds one, a click opens one to be edited, *−* deletes the open one. Reports list them with working links.],
  [*Preview*], [A picture of the project's first figure, `<project>.preview.png` beside the project file, drawn again each time the project is saved. The Load demo window shows the demos' previews the same way.],
)

The window opens by itself when a project is created, and when a project is saved without an author or notes — once per session: close it to fill it in another time. Closing a project checks it and compacts it, as *Optimize…* does — the generated tables that nothing uses any more are removed then — so the `.dhub` file stays small.

== The Project page

#defs(
  [*At the top*], [The project's first figure, its name, when it was made and its folder, which a click opens.],
  [*Project information*, *References*], [Author, notes and sources (see above).],
  [*Database*], [The size of the file, its tables and rows, in orange the space that *Optimize…* could give back.],
  [*Project history*], [Lists every operation applied in the project, oldest first: what was run, on which series, with which settings (see @history).],
  [*Pictures*], [The project's pictures, the images that series can use as markers.],
)

The project file itself is checked and compacted by *Optimize…*: it offers to fix what it can — axes and series left from a deleted figure, series and import links of a table that is gone, the tables an analysis wrote that no chart or query reads, once the figure of the analysis is deleted too (while it is there they are kept: they are its results; a table you made or imported is never touched; Undo puts everything back) — then compacts the file, which can shrink a project noticeably after large tables were deleted. The log is in *Settings > Log* (see @log). The tools for extending ChartLibre are in *ChartLibre Developer*, installed apart (see @advanced).

== The chart panel

The chart panel shows one *figure* at a time. The strip above the chart names the current figure: click it for the list of every figure of the project, or use the ‹ and › arrows to step to the previous or next one. Creating a chart, or running an operation that adds a figure, shows the new figure. Above the chart, a toolbar offers Matplotlib's navigation tools and shows the pointer's coordinates:

#defs(
  [*Home*], [Back to the initial view.],
  [*Back / Forward*], [Step through the zoom and pan history.],
  [*Pan*], [Drag to move the view; right-drag to zoom each axis separately.],
  [*Zoom*], [Drag a rectangle to zoom in.],
  [*Zoom to fit*], [Bring the whole chart back within the panel.],
  [*Zoom slider*], [Shows the chart from 25 % to 500 % of its size, for a small figure - a journal's column - to fill the window. The range is in `config.json`, `chart_min_zoom_percent` and `chart_max_zoom_percent` in its `constants`.],
  [*Copy figure*], [Copy the chart as a picture to the clipboard.],
  [*Save as picture*], [A click saves the chart as PNG, JPEG, SVG or PDF, at the figure's own DPI (see @output). The arrow beside it opens the export menu: *Save figure…* (the same); *Export report…*, this chart alone, with its notes, as an HTML or PDF report (see @output); *Copy view data*, the rows actually on screen now — after zoom and downsampling — to the clipboard, to paste into a spreadsheet; *Export view as CSV or Excel…*, the same rows as a file. *Clone figure* makes a new chart just like this one - the same axes, series and settings - listed right after it; changing one leaves the other alone. Each row is tagged with its axis and series; dates and category names are written as such. A bar gives its category, or its middle, and its own length (a stacked bar its segment); points, lines and bars are exported, not areas, boxes or images. The names offered for the files come from the figure's title.],
  [*Delete this figure*], [Deletes the figure, after confirmation.],
)

Resting the pointer on a point shows a label with its series name and its x and y values. With *Fast* checked, on the bar above the chart, very large series are *downsampled* for drawing; the data itself is never changed. *Settings > Charts* sets the *Maximum points* drawn per series (scatter plots, grids and 3D charts keep more) and the *Decimation*: one every N, minimum and maximum of each interval, largest triangles (LTTB) or a random sample. Unchecked, every point is drawn.

=== The chart menu

Right-clicking the chart opens its menu:

#defs(
  [*Reload*], [Redraw the chart from the project, discarding zoom and pan.],
  [*Crosshair*], [A guide line under the pointer, shared by every axis of the figure.],
  [*Link zoom/pan across axes*], [Zooming or panning the x range of one axis applies it to every axis of the figure that reads x the same way — dates with dates, numbers with numbers: a lag axis (an ACF) does not follow a date axis. *Back*, *Forward* and *Home* put each axis back on its own view.],
  [*Select points*], [Turns the pointer into a rectangle selection tool (see below).],
  [*Deselect all*], [Shown while rows of the chart's tables are *Selected*: unmarks them all.],
  [*Live updates*], [Redraws the chart on a timer, for a table that an external process keeps filling.],
)

Reference lines, annotations and measurements are drawn with the tools of the *Draw* button in the toolbar. A figure's look is saved and applied as a template from the *Style template* row of the Figure properties (see @templates).

=== Measuring, annotating and selecting points

A measurement records — distance, Δx, Δy and slope — kept on the chart like a reference line. Annotations, reference lines and measurements each have a tab in *Overlay properties* (in Chart properties) where they can be edited by exact values or deleted. An annotation can also be dragged on the chart.

With *Select points* on, drag a rectangle over the chart: every point it covers, from every series of that axis, is selected. The rectangle stays on the axis it started in - past its edge it stops at the edge. A click selects the point under it, *Shift*-click adds or takes away one, a click on nothing clears the selection.

The selected points' rows are marked *Selected* in their table (the `Selected` column), so every chart of that table and the table preview show them too. They are drawn as *Settings > Charts > Selected points* says (bold like JMP, a ring, or the highlight colour, at the size chosen there); on a line without markers the selected stretch of the line itself is drawn darker and thicker. *Show only the Selected rows on the charts*, in the preview's menu, makes every chart of the table draw only those rows; nothing is deleted, and analyses still read every row. The menu then offers:

#defs(
  [*Hide N selected point(s)*], [Removes the points from the chart without touching the table: the series' query is narrowed to exclude them. Undo brings them back.],
  [*New series from selection*], [Adds a series holding only the selected points — to isolate a peak or a cluster for its own analysis.],
  [*Create subplot*], [A zoom of the axis you drew on: a copy of it, one more axis in the same chart, showing the rectangle. The rectangle stays marked on the original axis, in a colour of its own for each zoom. Drag its border to move it, or a corner to resize it, and the zoom's limits follow; zoom or pan the zoom, or type its limits, and the rectangle follows. The rectangle is drawn from the zoom's limits, so deleting the zoom axis takes it away. Its colours, line and width are in *Overlay properties > Subplots*: click its border to go there. Undo brings both back.],
)

*Clone axis to a new figure* and *Clone axis to this figure* are in the same toolbar menu as *Clone figure*, beside *Save as picture*. On a figure with more than one axis each opens the list of the axes, to choose which. They copy the axis, with its series, labels, limits and style, into a new chart listed after this one, or as one more axis of this chart (the layout grows by a row if it needs the room). What tied the axis to its neighbours - shared axes, a twin, a span over several cells - is not copied.

The rows behind the selected points are also marked `Selected` in their table: every other chart of that table rings the same points, and the Data preview tints those rows and scrolls to the first. Rows marked `Selected` in the preview are ringed on the charts the same way. This works for series that read a table directly, or through a saved query that keeps the table's rows, with numeric x and y; a grouped or joined query has no rows of one table to point at.

Every table has a hidden row id column, `_id`, numbered in row order when the table is created. It is what lets a point name its row: a series' query selects it, and your own queries can too (`SELECT "_id", ... FROM ...`). It is not shown in the table views or the column lists, and not exported.

== Window size

Every window of ChartLibre opens fully visible on the screen it appears on, shrinking if needed to fit a small laptop display. Each dialog remembers its size and position between sessions.
