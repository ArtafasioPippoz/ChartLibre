#import "helpers.typ": *

= Creating a chart <creating-a-chart>

A chart in ChartLibre is never a picture of a spreadsheet range: it is a *query*. Every series on every chart is a SQL `SELECT` whose result columns are named after the *roles* the chart type reads — `x` and `y` for a scatter plot, `value` for a histogram, `time` and `event` for a survival curve. The chart is redrawn from that query every time it is shown, so it always reflects the data as it is now.

== The New plot window

*New Chart*, at the top of the *Analysis* page (see @data-operations) and on the toolbar of the *Tables* page, opens the chart-creation window. Building a chart takes three decisions:

+ *The chart type.* The first page shows your three most recent charts and the families, each with a small picture. Choosing a family lists its charts, and the arrow goes back. The search box matches a name or a whole family ("stat" brings up the statistical charts at once). Selecting a chart shows an example, its description, when to use it and a link to the corresponding Matplotlib documentation.
+ *The data.* Pick a data source — a table or a saved query — then pick which of its columns plays each role. The window writes the SQL for you (`SELECT pressure AS x, flow AS y FROM operating_points`) and shows it; you can edit it directly for a filter, a join or a computed column. Only reading queries (`SELECT`, `WITH`) are accepted. A stored function (made in Function, @function) is a data source too, marked *(function)*: choose it and a *Function* row appears with its *Parameters* and its *Range* (y too for a function of x and y), at the values kept with the function; its columns x and y (x, y and z) go to the roles of the same name, so the roles, *Group by* and *Separate axes by* are not shown - unless the chart needs a role the function has no column for. The chart draws the function from its formula each time it is drawn: each chart keeps its own parameters and range, and saving the function with a new formula redraws every chart of it.
+ *Group by* (optional). Pick a column the chart does not already use — a species, a batch, a site — and the series becomes one series per value of that column, each with its own colour and legend entry. Each one is the same query with `WHERE "column" = value` added, and rows marked hidden stay out. Up to 50 groups.
+ *Where it goes.* *Create new figure* adds a new figure to the project; *Use current figure* puts the chart in the figure on screen, either as a new axis (*Add new axis*) or as one more series on an axis it already has (*Use existing axis*). Figure, axis and series can be named here or later.

When the window closes, the chart panel shows the new figure, so what you just made is what you see.

== The chart builder <chart-builder>

The chart builder makes a new chart one role at a time, and the chart changes as you go. It opens from the first button of the *Tables* page's toolbar — a chart with yellow stars — and the new chart opens in a tab of its own at once, empty until the first role. The builder is a small toolbox that stays above the main one, with no close button of its own, so the chart and the Data page stay in sight and can still be clicked; drag it aside and it opens there next time.

+ *Chart type.* The chart types by family, as in New Chart but without pictures; the search box matches a name or a family.
+ *Roles.* Select columns in the Data page — click a column's header, Cmd/Ctrl-click for more — and press a role's button: the role takes the selected columns and lights up blue. Pressed again, it gives them back. A role given several columns shows how many (*y (3)*) and makes one series per column, the other roles shared by all. Hover a button to read what the chart does with that role and whether it needs it. The line over the buttons says which table and columns the next press will take.
+ *Group by.* Select one column, such as the species, and press *Group by*: the series is drawn once per value of the column, each with its own colour and legend entry, as New Chart's *Group by*. Pressed again, the series is one again. Chart types with a *group* role of their own have that button instead.
+ *Series.* The list under the table line holds the axis's series; the roles' buttons show the selected one. *Add series*, as in New Chart, adds a series that keeps the x of the one before, so pressing only y draws another line or set of points on the same axis; *Delete* takes the selected series away (the last one is only emptied). Charts of one series per axis, such as a pie, leave Add series off.
+ *Add axis.* Keeps the axis as it is and starts another in the same chart: the roles are empty again. *Position*, shown once the chart has an axis kept, says where the next one goes: *Below*, *Above*, *Left of* or *Right of* the chart's axis selected in Chart properties — its last axis when none is. When the cell there is taken, a row or a column is added.

Until the chosen chart type has all its required roles, the builder draws a *sketch*: the chart *Help me choose* would offer first for the columns held — a histogram for one measure, a scatter plot for two — and the line under the buttons names the roles still missing ("Sketch: Histogram. Scatter Plot needs y."). A sketch is never kept: *OK* waits until the chosen chart has its roles, and then that chart takes the sketch's place.

*OK* keeps the new chart, and *Undo* takes it all back in one step. *Cancel*, or Esc, takes the new chart away and closes its tab.

#note[
  Leave edits of other charts for after the builder: Cancel puts every chart back as it was when the builder opened.
]

== How a chart reads its data

A chart type never sees your raw table — it sees the rows the series' query returns, with columns named after its roles. A Scatter Plot needs `x` and `y`, so its series query is written:

#code[```
SELECT pressure AS x, flow AS y FROM operating_points
```]

*Optional* roles unlock extra behaviour when the query provides them: `color` and `size` on a Scatter Plot drive a colour map and marker sizing; `yerr` adds symmetric error bars and `yerr_low`/`yerr_high` asymmetric ones; a `group` column on a Box Plot splits one series into several boxes. A role the query does not return is simply not used.

Because the source is SQL, everything SQLite can compute is available without touching the data: `WHERE` to filter, `GROUP BY` to aggregate, `strftime` to bin dates, arithmetic to convert units (`SELECT t, v * 1000 AS y`), `CASE` to recode categories. *Table Operations* (@query-builder) is the place to write and test longer queries.

#note[
  Rows a chart cannot use are reported, not hidden. A value that is not a number where a number is needed, a missing grid cell for a chart that needs a complete grid, a negative value on a logarithmic axis: each is logged with the series it came from, and the chart draws what it can. Open the log (see @log) when a chart looks emptier than expected.
]

== Figures, axes and series

A *figure* is one page of the chart panel, listed under *Charts* in the rail. It holds one or more *axes* — individual charts — laid out in a grid, and each axis holds one or more *series*. Every axis has its own chart type, so a figure can put a histogram, its Q-Q plot and a box plot side by side.

Most chart types accept any number of series per axis and draw them together (several lines on one Time Series, several samples in one Histogram). A few accept only one — a Pie Chart, a Heatmap, a Surface Plot, a Mosaic Plot — because two of them on the same axis would hide each other; for these the application offers a new axis instead of a second series that would be silently dropped.

*Add series* in Chart properties adds a series to the selected axis. To add an axis to a figure, open *New Chart* with *Use current figure* and *Add new axis*.

== Customizing a chart <customizing>

*Chart properties* edits the selected figure, axis and series, each in its own tab - a click on the chart opens the tab of what it landed on:

/ Figure: its name (also the tab title) and *notes* (kept with it in the project and printed under it in reports; saved as you type), with the dates it was made and changed; its *Size*, its *Style* and its *Layout* (see @figure-layout); and *downsample* (draw at most N points per series, for very large tables).
/ Axis: a row of buttons stands over the two sections that each axis has of its own, *Scale and range* and *Ticks and grid*: click *X*, *Y* or, on a 3D chart, *Z*, or use the arrow keys, and they are that axis'. Chart type, title, axis labels, ranges (*Min* and *Max*, each with its *Auto*) and the major ticks' *Interval* (a tick every step, in the axis' units — days on a date axis; linear scales only), scales (linear, log with its base, symlog and asinh with their linear zone, logit, 1/x, or a *Formula*: two formulas of x, the scale and its inverse, separated by `;`, e.g. `sqrt(x); x^2`) and direction (invert), shared x/y/z with neighbouring axes, grid and ticks (under *Ticks and grid*, with a *Grid color* and a *Tick color* for the major and the minor ones; a colour turns no grid or tick on), *Axes and borders* (untick *Ticks, labels and borders* to leave the data alone, or one of the four borders), and the chart type's own *options* (number of bins, which distribution to compare with, whether to draw a colour bar, ...).
/ Series: the list shows each series as the chart draws it, with its colour and its line, points or bars. *Copy series* keeps the one shown, with its query and style; then right-click a chart and choose *Paste series* with its name to add it to that axis. It is off when the series' data are not in the project, or when it lacks a column that chart needs. Then: name, SQL query, legend label, visibility, sort by x, and how the series is drawn. *Drawing* holds the series' colour and *Draw as*: *Default* (as the style draws it), *Line*, *Markers*, *Line and markers* or *Nothing* - only the choices the chart type can draw. The *Line* and *Marker* blocks show for what is drawn: the line's style, width, ends and corners; the marker's shape, size, rotation, *Fill* (*Same as the series*, or a colour) and *Edge* (*Same as the fill*, or a colour), and *Mark every* to draw a marker on every n-th point only, the line still joining them all. A field left on *Default* takes the style's value - a line style or marker from the style's property cycle when it has one, at the series' place. The *plot arguments* passed to Matplotlib (transparency, hatch, ...) follow. A series that draws a stored function has a *Function* section too, closed until opened: the formula, its *Parameters* with their values (`a=1, b=2`) and its range. *Apply* saves the formula for the project - every chart of the function follows it, and the section says how many others there are - and this series' parameter values and range for this series only; one Undo takes both back. A function this computer does not trust is shown, not run, with *Trust...*.

A click on an axis' ticks or label chooses its *X*, *Y* or *Z*, on its title the axis' *Properties*, on the border of a zoom's rectangle its row in *Overlay properties > Subplots*; over these parts the pointer becomes a hand and a tooltip says what a click will edit. *Esc* on the chart goes back to the Figure tab. The other way round, an axis or series chosen in its list flashes on the chart for a moment - a frame round the axis, a halo under the series. *Shift*-click on more series of the same axis to edit them together: a colour, line style or marker set on the series shown applies to all of them (*Clear* under the list ends it). *All the series of this axis*, ticked, edits every series of the axis at once. On scatter and time-series charts, a series' colour, line style, marker and marker size change on the chart at once, without redrawing it.

Every setting has a description shown in its tooltip and beside it, so Matplotlib's own documentation is rarely needed. Settings are split into two families:

- *Options* are read by ChartLibre's own chart code: whether to draw a legend, how many bins, which reference line, how to colour tiles.
- *Plot arguments* are handed to the Matplotlib drawing call unchanged: colours, widths, markers, transparency, drawing order.

#figure(
  image("../screenshots/screenshot_chart_options.png", width: 100%),
  caption: [Chart properties: the figure, axis, series and overlay property
  panels, one collapsible section each, over the chart they apply to.],
)

=== The Figure tab: size, style and layout <figure-layout>

#defs(
  [*Size*], [*Dimensions* (width × height, in cm) and *DPI*. How the chart fits its panel is not the figure's: right-click the chart, *View*. *Standard publication* sets the width a journal asks for — Nature, Science, Cell, PNAS, IEEE, APS or an A4 page — and the height keeps the proportions; both stay locked until *Custom* is chosen.],
  [*Style*], [The figure's Matplotlib style (see @settings-chapter), with *Edit* and *Apply to all*; a saved *Style template* (see @templates); *Font size* and *Text effect* of every text; *Background* behind the whole figure and *Data area* behind the data, or *Transparent* for neither, for a picture to lay on a slide; *Smaller with more axes* (on by default), which makes text and markers smaller as the grid gets more rows or columns; *Hand-drawn* (Light, or XKCD — lines, bars and frames drawn as if by hand, the text in the Comic Neue font); a *Font file* (`.ttf` or `.otf`) whose font every text takes; and a *Border* round the figure, with its *Border color* and *Border style*.],
  [*Watermark*], [A text and/or a picture over the whole figure, or behind the charts: position, opacity, angle, size and colour. The picture is stored in the project.],
  [*Layout*], [Where the axes go: described below.],
  [*Spacing*], [The room between the axes and round them, by itself or by hand: described below.],
  [*Letters and legend*], [What the axes have in common. *Letters* writes a letter on each panel. *Legend* draws one legend for the whole figure — above, below or on the right — in place of one per axis. *Colour bar: One for the figure* puts every chart coloured by value on one scale, with a single bar.],
)

*Layout* shows the figure as it is arranged and lets you change it there. Nothing needs typing, and every change is one step for *Undo*.

#figure(
  image("../screenshots/screenshot_figure_layout.png", width: 62%),
  caption: [The *Layout* section: the presets, the map of the figure, its rows,
  columns and sharing.],
) <figure-layout-picture>

*Presets.* Each small drawing is a layout, shown as it would arrange this figure's axes; a click applies it, and the one the figure already has is outlined. They are: a grid; a grid sharing its scales; a main chart over smaller ones; a main chart on the left of the others; a main chart with its marginals to the right and underneath, sharing their scales; axes overlapping in pairs, each with its own right-hand y axis; panels stacked on one x; and panels side by side on one y. They need two axes or more.

*Saved templates* (closed until opened) lists the figure templates with their drawing. *Save this layout as a template…* adds the figure's own. A figure template carries more than the arrangement — chart types, titles, labels, scales, the figure's size — but no data and no style; applied to a figure, it is matched to the axes in order. When the template's panels and the figure's axes differ in number, ChartLibre says so and asks what to do. With fewer axes than panels: *Arrange only my axes*, or *Add empty panels*. With more: *Keep all axes* (the extra ones take the free cells and rows below, one cell each) or *Delete the extra axes*, with their series — the window names them and says how many have data. *Cancel* changes nothing, and *Undo* takes an applied template back. The files are in the `Templates` folder of the ChartLibre installation.

*The map.* One block is one axis, lettered in grid order; `x` or `y` under the letter says the axis shares that scale, and an axis drawn over another is the small label *Y2* on it. A dashed block is an empty axis, one without series.

#defs(
  [*Click*], [Selects the axis, on the *Axis* tab too, and flashes it on the chart. A double click opens the *Axis* tab on it.],
  [*Drag a block*], [Onto another axis, the two swap places and sizes; onto an empty cell, it moves there.],
  [*Drag its corner*], [The selected axis covers the cells you drag over; the axes in the way move to free cells, and a row is added when there is none.],
  [*Keyboard*], [*Tab* reaches the map and *Space* goes to the next axis; the arrows move it, *Shift* with the arrows changes the cells it covers, *Return* opens it. *Esc* gives up a drag.],
  [*Delete an empty axis*], [Select its dashed block and press the *Delete* key, or choose *Delete* in its right-click menu. *Undo* brings it back. An axis with data is deleted on the *Axis* tab.],
  [*Rows*, *Columns*], [*+* adds one at the end, up to 12; *−* takes the last one away, unless there would be fewer cells than axes — its tooltip then says why.],
  [*Share*], [Whether the selected axis shares its *x* or its *y* scale with the others that share it. The same boxes are on the *Axis* tab.],
)

*Letters* writes (a), (b), (c) … on the panels, and *Letter position* says where.

*Spacing* is *Automatic* or *Manual*. Under *Automatic* an *Engine* leaves room for titles and labels: *Tight* (the default), *Constrained* (more thorough, for dense grids, figure legends and colour bars) or *Compressed* (for axes of fixed proportions). *Manual* starts from the spacing the chart has at that moment, then lets you drag the four margins and the gaps between columns and rows on the map — Matplotlib keeps one column gap and one row gap for the whole grid. Axes that share a scale and touch are drawn attached; the handle between them opens a gap, under either choice. *Exact values* (closed until opened) has the same numbers to type, as fractions of the figure or of one axes' size.

*Overlay properties*, also in Chart properties, lists the annotations, reference lines, measurements and paths of an axis — one tab each — as editable tables of their values, so they can be positioned by exact value rather than only by dragging. An annotation's *Type* is an arrow, a text, a boxed text or an *angle*: an arc at (x, y) from `start` to `end` degrees, `radius` points wide. In the other keyword arguments a text also takes `slope` (written along a line of that slope), `colors` (a colour for each word, e.g. `red, blue`) and, on a 3D axis, `z` and `zdir`. A reference line is vertical, horizontal or *sloped* (through _At X_, _Value_ with _Slope_). An annotation whose text is `{image:name}` is that picture of the project. The *Title* section of the Axis tab places the title left, centre or right, at a distance from the axis. A series' line can be joined by *Steps*, or its points *closed and filled* into a shape, in the order of the rows. A path whose *Closed* is `hole` is cut out of the path above it. An axis with zooms made by *Create subplot* has a *Subplots* tab too: the rectangle of each, with a *Name* of your choice (for this list only; empty, it is the zoom's title), its *Position* - the x and y ranges it covers - and its look: *Edge*, *Fill* (_(none)_ leaves only the border), *Style* and *Width*. Where it is stays the zoom's own limits. On the Axis tab, *Draw over* lays an axis on another one — an image with contours over it, two images, a rug of events on a series — on the same scales, or with its *own Y scale*. A legend can list entries of your own: *Legend > Extra entries* on the Axis tab, as `name, colour, line style or marker; …`.

Under the table, *Style* shows how the selected row looks (colour, font, size, line style, fill, effect) and, closed in *Advanced*, its other keyword arguments as JSON; with several rows selected, a change there applies to all of them.

=== Features shared by several chart types

Some settings appear on many charts and work the same way everywhere:

#defs(
  [*Error bars*], [The roles `xerr`/`yerr` draw symmetric error bars; `xerr_low`/`xerr_high` and `yerr_low`/`yerr_high` draw asymmetric ones. *Cap size*, *cap thickness*, *error line width*, *error colour* and *error every N* (draw a bar on every Nth point only, to keep a dense series readable) style them.],
  [*Trend line*], [*Trend degree* fits a least-squares polynomial through the points (1 is a straight line, 0 draws none). *Trend band* shades either the *confidence* band — the uncertainty of the fitted line itself, narrow — or the *prediction* band — where the next observation would fall, much wider. *Trend sigma* sets the band's half-width in standard deviations.],
  [*Confidence ellipse*], [The covariance ellipse of the point cloud, *N* standard deviations across (2 covers about 95% of a bivariate normal sample). It shows correlation as a tilt, which a cloud of points alone does not make obvious.],
  [*Distribution fit*], [On Histogram and ECDF: fit continuous distributions to each sample and draw their curves over the data. *best* draws the top-ranked candidate, *top3* or *top5* that many, or name one (`norm`, `lognorm`, `gamma`, `weibull_min`, ...).],
  [*Colour mapping*], [When a `color` role holds numbers, *colormap*, *norm* (linear, log, symlog, logit), *vmin* and *vmax* control how values become colours. Integer colour columns are treated as category ids rather than a continuous scale.],
  [*Colour bar*], [On contour, heatmap, hexbin and mesh charts: add a colour bar with an optional label. It takes space from its own axis, so the *Constrained* or *Compressed* spacing engine (see @figure-layout) places it best.],
  [*3D view*], [On 3D charts: *elevation*, *azimuth* and *roll* fix the camera angle in degrees; leave them empty to use the angle you set by dragging. *Projection type* is `persp` (the far is smaller) or `ortho`.],
  [*Error limits*], [The roles `uplims`, `lolims`, `xuplims` and `xlolims` (true or false per point) draw a bar as a limit, with an arrow; *errorbox* shades a box of the error around each point.],
  [*Colour scale*], [On Image Plot, Heatmap and Contour Plot, *colour scale* maps values to colours linearly, by logarithm, symmetric logarithm, a power (*gamma*) or two slopes about a *centre*. On a linear scale, *colour levels* cuts it into bands of one colour each, at round values.],
  [*Rasterized*], [Draw a dense series as pixels inside an otherwise vector export (SVG, PDF), so a million points do not make the file unopenable.],
)

= Chart types <renderers>

ChartLibre ships many *chart types* - most in the application and more in the extension packs (*Settings > Packages*; this chapter describes the application's own and some of the packs') -, grouped into eight families in the New plot window. The first five follow the taxonomy of Matplotlib's own documentation; *Diagnostic plots* gathers the charts statisticians use to check assumptions and report models, and *Quality and process* and *Specialized charts* hold those Matplotlib has no family for. This chapter is being brought up to date with those families, so a chart may be described under its earlier one. For each one below: what it shows, when to use it, the roles it reads, the Matplotlib functions that draw it — each linked to its page in Matplotlib's documentation, where every keyword the chart's *Kwargs* accept is explained — and the settings that matter most.

Role names are written as the query must return them. Where a role is shown in capitals (`Y`, `X`, `YError`), that is its exact spelling.

// ======================================================================
== Pairwise data

Charts of one quantity against another: the everyday x/y family.

=== Scatter Plot
One mark per row at (x, y). Optional columns colour each point (`color`: numbers through a colormap, integers as categories) and size it (`size`). The basic chart for two measured quantities, and the one most data operations add their results to. A `group` column splits one series into a line for each of its values, on this chart and on Time Series.
#roles[`x`, `y`][`group`, `color`, `size`, `label`, `picture`, `xerr`, `yerr`, `xerr_low`, `xerr_high`, `yerr_low`, `yerr_high`]
#mpl("Axes.scatter", "Axes.errorbar")
#example("chart_scatter_plot")
#use[Looking for a relationship between two measurements, spotting clusters and outliers, comparing data with a fitted curve.]
A `picture` column names, for each point, a picture of the project (see *Pictures*) to draw it as - a flag per country, an icon per species; a point whose name the project does not have keeps the ordinary marker. The marker size sets their size; *Marker > Picture* draws all the points with one picture.
A `label` column writes a text at each point: a name, a sample id. The *Point labels* settings place it: *label position* (above, below, right, left, center, or *x axis*: at the point's x along the axis), *rotation*, *font size*, *color*, *avoid overlap* (moved apart, joined to their points by a thin line; needs _adjustText_) and *label max*. Time Series, Stem, Strip, Joint, Ternary, Quiver, Wind Barbs and the 3D scatter, line and quiver take the same role; on a bar or a lollipop the label is written in the place of the value.
Key settings: marker shape and size, the shared *trend line*, *confidence ellipse* and *error bar* settings described above.

=== Time Series
A line through (x, y) in x order, where x is a number or a timestamp. A real date/time column gets date ticks automatically. A *rolling average* line (window *N* samples) can be drawn over the raw line, and *gap threshold* breaks the line wherever two samples are further apart than a given time (`30min`, `2h`, `1D`), so an outage reads as a gap instead of a straight line across it.
#roles[`x`, `y`][`group`, `color`, `label`, error-bar roles as Scatter Plot]
#mpl("Axes.plot", "Axes.errorbar")
#example("chart_time_series")
#use[Measurements over time: sensor logs, prices, monitoring data.]
Key settings: *rolling window*, *show raw* / *show rolling*, *rolling line style*, *gap threshold*.

=== Bar Chart and Horizontal Bar Chart
One bar per row, of height `Y`, at category `X` (or at the row number when there is no `X`). Several series are drawn as groups of bars side by side within each category. `YError`/`XError` add error bars, and `Bottom`/`Left` let bars start somewhere other than zero (for floating or stacked bars). The horizontal version is the same chart turned on its side, better when category names are long.
#roles[`Y`][`X`, `color`, `YError`, `XError`, `Bottom`, `Left`, `label`]
#mpl("Axes.bar", "Axes.barh")
#example("chart_bar_chart", "chart_horizontal_bar_chart")
#use[Comparing a quantity across categories: sales per region, counts per class, means per group.]
*The preview.* *Series properties* shows one picture of the series, its line and its markers together, as they are set now and slightly enlarged. In charts where they are something else they are called what they are: in a box plot *Box lines* (outline, whiskers, caps, median) and *Outliers*; in a bar chart *Bar border*. Only the settings that chart draws are shown.

*Background of an axis.* *Axis > Background* fills the area behind the data with a colour, a gradient of two (down, across, diagonal or from the centre) or a picture, kept in the project, with its opacity; *Hatch* lays lines or dots over it. It prevails on the figure's *Data area*; *Default* leaves that one. An axis drawn over another has none, as it would hide the one below.

*Pictures as bars.* In *Series properties > Bar picture*, choose a picture of the project (see *Pictures*): it is stretched over each bar. *One picture =* N makes a pictogram instead - one picture stands for N, as many as the value holds, the last one cut to the fraction (2,500 people at 1,000 a picture: two and a half), and the legend says what one picture stands for. A single-colour icon takes the series' colour; a multicolour one keeps its own. A name the project does not have leaves the plain bars.

Key settings: *width* (or *height*) of each group, *align*, *hatch*, *log* value axis, and three settings for crowded category axes: *max tick labels*, *tick label rotation*, *tick label font size* (each with an automatic mode).
*Values and decorations.* *Value labels* writes each bar's value at its end or in its middle (*format*, *font size*). *Stacked* piles the series. *Gradient* fades each bar from its base to its end; *Hat* draws a hat graph, where each series shows its difference from the first.

=== Broken Bar and Broken Bar (Vertical)
Gantt-style interval bars: each row is an interval from `start` lasting `duration`, drawn on the band of its `category`. Several intervals in the same category share one band. The vertical version stacks the bands in columns.
#roles[`category`, `start`, `duration`][`color`]
#mpl("Axes.broken_barh", "patches.Rectangle")
#example("chart_broken_bar", "chart_broken_bar_vertical")
#use[Schedules, machine states over time, shifts, any set of intervals grouped by resource.]
Key setting: *band height* (thickness of each band, as a fraction of the space between categories).

=== Fill Between
Shades the region between two curves sharing an x: `y` and `y2`, or `y` and a fixed *baseline* when there is no `y2`. The upper curve is drawn as a line over the fill (*edge line*), so a band reads as an estimate with its uncertainty.
#roles[`x`, `y`][`y2`]
#mpl("Axes.fill_between")
#example("chart_fill_between")
#use[Confidence or tolerance bands, min–max envelopes, the area between two scenarios.]
Key settings: *fill where* (everywhere, only above, only below, both in two colours, or in spans where the `condition` column is true), *colour below*, and *direction* (along x or along y).

=== Stack Plot
Every series on the axis is stacked into filled bands over a shared x, each band starting where the one below ends, so the top edge is the total.
#roles[`x`, `y`]
#mpl("Axes.stackplot")
#example("chart_stack_plot")
#use[How a total divides between its parts over time: energy mix, market shares, traffic by source.]
Key setting: *baseline* — `zero` (usual), `sym` (centred on zero) or the two `wiggle` forms that make a streamgraph.

=== Stem Plot
A vertical stem from a baseline to each value, topped by a marker. With a `base` column each stem starts at its row's value instead.
#roles[`x`, `y`][`base`, `label`]
#mpl("Axes.stem")
#example("chart_stem_plot")
#use[Values defined only at discrete x: impulse responses, discrete spectra, sampled signals, probability mass functions.]
Key settings: *line*, *marker* and *base format* strings (`C0-`, `C0o`), *bottom* (the baseline value), *orientation*.

=== Table
Draws a table of text on the axis instead of a plot: up to eight columns, chosen with the roles `column_1` … `column_8`, in that order.
#roles[none][`column_1` … `column_8`]
#mpl("Axes.table")
#example("chart_table")
#use[Putting a few key numbers beside a chart in the same figure, for a report or a slide.]
Key settings: *max rows* (default 200 — a large table is unreadable long before it is slow), *font size*, *row labels from index*, cell and header alignment, placement in the axis.

=== Text
Writes the text in `text` at each (x, y). When the optional *adjustText* library is installed, overlapping labels are pushed apart and joined to their point by a thin leader line.
#roles[`x`, `y`, `text`][`color`]
#mpl("Axes.text")
#example("chart_text")
#use[Labelling points by name: countries on a scatter, sample ids, landmarks on a map-like plot.]
Key settings: *font size*, horizontal and vertical alignment, *show markers* at the original point, *leader colour*.

=== Timeline
Dated events along a horizontal baseline, each on its own vertical stem with its label at the top. Stems alternate between several heights so neighbouring labels do not collide. `y` overrides the automatic stem height, `color` and `size` work as on a scatter.
#roles[`x` (the date)][`label`, `y`, `color`, `size`]
#mpl("Axes.vlines", "Axes.annotate")
#example("chart_timeline")
#use[Release histories, project milestones, incident lists — anything that is a list of moments.]
Key settings: *levels* (how many stem heights to cycle through), *annotate*, *annotation font size*, *stem colour*.
=== Shapes
An ellipse, circle, box or wedge for each row, centred on (x, y) and sized by `width` and `height`, turned by `angle`; `color` is a number read through a colormap or a colour's name, `label` a text at the centre. Key settings: *shape*, *box style*, *arrow*, *equal aspect*. On a 3D axis (*Projection* `3d`) the shapes lie on a *plane*, at *plane at*.
#roles[`x`, `y`, `width`][`height`, `angle`, `sweep`, `color`, `label`]
#mpl("patches.Ellipse")
#example("chart_shapes")
#use[Regions, footprints and confidence ellipses whose size and place are data.]

=== Complex Path
A path $z(t)$ in the complex plane — `x` its real part, `y` its imaginary part — coloured by its parameter `t`, with arrows for its direction, a dot where it starts and a square where it ends. With a *Function* set (written as in Domain Colouring), the image $f(z(t))$ is drawn instead; a pole on the way breaks the path rather than joining it across infinity. The same series on two axes, one without a function and one with it, shows a curve and its image coloured alike, so each point can be followed to where it goes. From the *Complex numbers* pack.
#roles[`x`, `y`][`t`]
#mpl("Axes.add_collection", "Axes.annotate")
#example("chart_complex_path", width: 100%)
#use[The argument principle (a circle around a zero of order $n$ winds $n$ times around 0 in the image), conformal maps (a grid of lines and its image under $e^z$, still at right angles), the trajectory of a pole or a root as a parameter changes.]
Key settings: *Function*, *colormap* of `t`, number of *arrows*, *mark ends*, *equal scale*, *colour bar*. Without `t`, the rows are taken in order.

// ======================================================================
== Statistical distributions

Charts of how values are distributed, rather than of one value against another.

=== Histogram
Counts values into equal-width bins, a number you choose or one a binning rule works out from the data. Several series — or one series split by a `dataset` column — share the same bins, so they can be compared directly; `weight` counts each row that many times.
#roles[`value`][`dataset`, `weight`, `color`]
#mpl("Axes.hist")
#example("chart_histogram")
#use[The first look at the shape of a sample: centre, spread, skew, several peaks.]
Key settings: *bin method* (*count*: the number in *bins*; or worked out from the data — *auto*, *Freedman-Diaconis* for data with outliers, *Scott* or *Sturges* for near-normal data, *Rice*, *square root*, *Doane* for skewed data, *Stone* — once over every series together, so they still share their bins), *bins*, *range min/max*, *histogram type* (side-by-side bars, stacked bars, step outline, filled step), *density* (normalise to compare samples of different sizes), *cumulative*, *log* count axis, and *distribution fit* to overlay fitted densities.
With several series, *arrangement* sets them grouped, side by side in panels of bars, or mirrored (two series back to back).

=== Box Plot
The five-number summary of each sample: a box from the first to the third quartile, a line at the median, whiskers reaching 1.5 × IQR (adjustable) and individual points beyond them. A `group` column turns one series into one box per group; without it, each series is a box.
#roles[`value`][`group`, `color`]
#mpl("Axes.bxp")
#example("chart_box_plot")
#use[Comparing the distribution of several groups at a glance; spotting outliers.]
Key settings: *whisker reach*, *notch* (a confidence interval around the median: notches that do not overlap suggest different medians), *show means*, *show fliers*, *direction*, and *statistical annotations* (median, mean, n, or a custom format string, placed outside or on the box). The box's outline, whiskers, caps and median each take a line of their own, as `colour, style, width`.
=== Box Plot from Statistics
Boxes drawn from quartiles already computed, one row per box, as from a published table.
#roles[`q1`, `median`, `q3`][`group`, `whislo`, `whishi`, `mean`]
#mpl("Axes.bxp")
#example("chart_box_plot_from_statistics")
#use[When the data are not at hand, only their summaries.]

=== Violin Plot
Like a box plot, but each sample is drawn as its estimated density (a kernel density estimate), mirrored — so two peaks show as two bulges where a box would hide them. Same roles and grouping as Box Plot, so an axis can be switched between the two.
#roles[`value`][`group`, `color`]
#mpl("Axes.violinplot")
#example("chart_violin_plot")
#use[Comparing distributions that may be skewed or have more than one peak.]
Key settings: *bandwidth* (smaller follows the data more closely), *show medians/means/extrema*, *quantiles* to mark (e.g. `0.25, 0.5, 0.75`).

=== ECDF
The empirical cumulative distribution function: for every value, the fraction of the sample at or below it. No bins to choose, every point is drawn, and samples of different sizes compare directly.
#roles[`value`][`weight`]
#mpl("Axes.plot")
#example("chart_ecdf")
#use[Comparing distributions honestly, reading percentiles directly ("90% of parts are below 4.2 mm"), judging a distribution fit.]
Key settings: *complementary* (draw 1 − F, the fraction above each value — better for upper tails), *as percent*, *distribution fit* (the gap between the steps and the fitted curve is what the Kolmogorov–Smirnov test measures).
=== Strip Plot
Every value of each group as a point, jittered or packed as a beeswarm. Key settings: *layout*, *summary*, *horizontal*.
#roles[`y`][`x`, `label`]
#mpl("Axes.scatter")
#example("chart_strip_plot")
#use[Seeing every observation when there are few or moderately many.]

=== Stairs
A step outline: each value is held constant between two edges. With an `x` column, x holds the *edges*, so it has one more row than the values.
#roles[`y`][`x` (bin edges)]
#mpl("Axes.stairs")
#example("chart_stairs")
#use[Data that is already binned (a histogram computed elsewhere) or a rate that holds constant between readings, where a line would suggest a slope that is not there.]
Key settings: *fill*, *orientation*.

=== Pareto Chart
A bar chart with categories sorted from largest to smallest, plus a line of the cumulative percentage on a second axis and a reference line (80% by default).
#roles[`Y`][`X`, `color`, error and offset roles as Bar Chart]
#mpl("Axes.bar", "Axes.twinx", "Axes.plot")
#example("chart_pareto_chart")
#use[Quality and root-cause work — "which few causes account for most of the defects?" Read how far along the axis the cumulative line crosses 80%.]
Key settings: *cumulative line*, *reference percent*, *max categories* (lump the rest into "Other"), *ascending*.

=== Pie Chart
Wedges proportional to `value`, labelled by `label`, with the percentage inside each. `explode` pushes chosen wedges outward. A pie draws only one series.
#roles[`value`][`label`, `explode`]
#mpl("Axes.pie")
#example("chart_pie_chart")
#use[Showing parts of a whole when there are few parts (up to five or six). For comparisons between parts, a bar chart reads better.]
Key settings: *wedge width* (below 1 makes a donut), *colormap*, *start angle*, *percentage format*, *leader lines* (the labels beside the pie, each joined to its wedge), *show legend* instead of labels.
*Two levels.* With a `group` column (the whole each row belongs to) the pie has a ring of groups with their rows around it. *Bar of* naming one group draws a pie of the groups and breaks that one down in a bar beside it.

=== Hexbin
Bins the (x, y) plane into hexagons and colours each by how many points fell into it — or, with a `value` column, by the mean, sum, max, min or count of those values.
#roles[`x`, `y`][`value`]
#mpl("Axes.hexbin")
#example("chart_hexbin")
#use[Scatter plots with thousands to millions of points, where markers pile on top of each other and hide where the data really is.]
Key settings: *grid size*, *minimum count* (blank out sparse hexagons), *count scale* linear or log, *reduce function*, *colour bar*.
=== 2D Histogram
(x, y) pairs counted in rectangular bins and shown as colours. Key settings: *bins*, *count scale*, *density*, *colour bar*.
#roles[`x`, `y`][`weight`]
#mpl("Axes.hist2d")
#example("chart_2d_histogram")
#use[Where two variables concentrate when points would overlap.]

=== Event Plot
One row of short tick marks per series, one tick at each x where an event happened.
#roles[`x`]
#mpl("Axes.eventplot")
#example("chart_event_plot")
#use[Discrete events with no value attached: a digital signal's edges, error log lines, neuron spikes, door openings.]
Key settings: *orientation*, row spacing (*line offsets*), tick length (*line lengths*), *row labels*.

=== Fishbone Diagram
An Ishikawa cause-and-effect diagram: a spine leading to the problem (the head) with one bone per `category` (Method, Machine, Material, ...), each listing its `cause` rows and, optionally, a finer `subcause` under each.
#roles[`category`, `cause`][`subcause`]
#mpl("Axes.plot", "Axes.annotate")
#example("chart_fishbone_diagram")
#use[Structuring a root-cause analysis in a quality or engineering review.]
Key settings: *problem* text (defaults to the series name), *font size*, bone, head and category colours.

// ======================================================================
== Diagnostic plots

Charts that check a statistical assumption or report a model. Several are drawn for you by *Statistics* (see @statistics) when *Add a chart* is ticked.

=== Q-Q Plot
Quantile–quantile plot: the sample's sorted values against the quantiles the chosen distribution predicts, after fitting that distribution to the sample. If the distribution fits, the points lie on a straight line. A shaded band shows where a sample truly drawn from that distribution would stay with 95% probability, so points outside it are real departures, not noise. A Q-Q plot is most sensitive in the *tails*.
#roles[`value`]
#mpl("Axes.plot", "Axes.fill_between")
#example("chart_q_q_plot")
#use[Checking normality (or any other distribution) before a t-test, an ANOVA or a control chart; seeing *how* a sample departs — an S-shape means heavy or light tails, a curve means skew.]
Key settings: *distribution* (normal, lognormal, exponential, gamma, Weibull, logistic, Laplace, Gumbel, Student's t, uniform), *standardized* (theoretical quantiles as z-scores, like the classic normal plot, or in data units where a perfect fit lies on y = x), *reference line* (through the quartiles — not pulled by outliers — least squares, the fitted distribution, or none), *confidence* of the band.

=== P-P Plot
Probability–probability plot: the sample's cumulative probabilities against those of the fitted distribution. A perfect fit lies on the diagonal. Where the Q-Q plot is sharpest in the tails, the P-P plot is sharpest in the *middle* of the distribution.
#roles[`value`]
#mpl("Axes.plot", "Axes.fill_betweenx")
#example("chart_p_p_plot")
#use[Together with the Q-Q plot, when the centre of the distribution matters most.]
Key settings: *distribution* and *confidence* band, as for the Q-Q plot.

=== Pair Plot
A grid with one row and one column per numeric variable (`column_1` … `column_6`): a scatter for each pair below the diagonal, each variable's own histogram or density on the diagonal, and Pearson's correlation coefficient (or the mirrored scatter) above it. A `group` column colours points by group and reports the correlation within each group as well.
#roles[at least two of `column_1` … `column_6`][`group`]
#mpl("Axes.scatter", "Axes.hist")
#example("chart_pair_plot")
#use[The first look at a table with several measurements: which variables move together, which are skewed, which group separates where — before deciding what to model.]
Key settings: *diagonal* (histogram, density, none), *upper* (correlation, scatter, none), *bins*, *max points* (scatters use a random sample of this many rows; histograms and correlations always use every row).
=== Joint Plot
A scatter of x against y with each one's distribution along the top and right margins. Key settings: *margin kind*, *bins*, *margin size*.
#roles[`x`, `y`][`group`, `label`]
#mpl("Axes.scatter", "Axes.hist")
#example("chart_joint_plot")
#use[The relation of two variables and each one's distribution together.]

=== Interaction Plot
The mean of `y` at each level of a factor `x`, with one line per level of a second factor `trace`, and an error bar on every mean. Parallel lines mean the two factors act independently; lines that converge, diverge or cross are an *interaction* — the effect of one factor depends on the other. This is exactly what a two-way ANOVA tests.
#roles[`x`, `y`][`trace`]
#mpl("Axes.errorbar")
#example("chart_interaction_plot")
#use[Designed experiments and any two-factor comparison: dose × sex, temperature × material, treatment × site.]
Key settings: *error bars* (standard error, confidence interval, standard deviation, or none), *confidence*, *dodge* (shift the lines sideways so error bars do not overlap).

=== Mosaic Plot
Two categorical variables as one square cut into tiles. Each column is as wide as its `x` category's share of the rows, and is split into tiles as tall as each `y` category's share within it — so each tile's *area* is the share of rows in that pair. If the variables are independent, every column is split the same way; uneven splits are the association. `weight` counts each row that many times (for a table already counted).
#roles[`x`, `y`][`weight`]
#mpl("patches.Rectangle", "Axes.text")
#example("chart_mosaic_plot")
#use[Showing a contingency table; seeing *which* cells drive a significant chi-squared test.]
Key settings: *colour by* — the `y` category, or the *Pearson residual* (blue where there are more rows than independence predicts, red where fewer) — *labels* (percent, count, none), *gap* between tiles.

=== Forest Plot
One row per study, subgroup or coefficient: a square at the `estimate` and a horizontal line from `lower` to `upper` (its confidence interval), against a vertical line of no effect. `weight` scales each square's area so precise studies stand out; rows with a non-zero `summary` are drawn as diamonds (the pooled estimate).
#roles[`label`, `estimate`, `lower`, `upper`][`weight`, `summary`]
#mpl("Axes.plot", "Axes.text")
#example("chart_forest_plot")
#use[Meta-analyses, subgroup analyses, tables of regression coefficients or odds ratios.]
Key settings: *null value* (0 for differences, 1 for ratios), *log scale* (for ratios, so 0.5 and 2 are symmetric about 1), *marker size*, *show values* and their *format*.

=== Kaplan-Meier
Survival curves for time-to-event data: the estimated probability that the event (failure, relapse, churn) has *not* happened yet, as a step function of time. Rows whose event has not happened by the end of observation (*censored*, `event` = 0) are used for exactly as long as they were observed, which a plain average cannot do. A `group` column draws one curve per group and the log-rank test compares them.
#roles[`time`, `event` (1 = event happened, 0 = censored)][`group`]
#mpl("Axes.step", "Axes.fill_between")
#example("chart_kaplan_meier")
#use[Reliability (time to failure), clinical follow-up, customer retention — any "how long until" question where some cases have not reached the event yet.]
Key settings: *confidence* band (Greenwood, log-log scale), *censor marks* (a tick at each censored time), *median line* (dotted guides where each curve crosses 50%: the median survival time), *log-rank* p-value on the chart, *number at risk*, *as percent*.

With *number at risk* (`at_risk`, off by default) a table under the axis gives, at every x tick, the rows of each curve still at risk: those whose time is at least that of the tick. It follows the limits of the axis. With the figure's layout set to none, leave a bottom margin large enough for it.

// ======================================================================
== Gridded data

Values sampled on a complete x/y grid: every combination of a set of x values and a set of y values has one row. The grid need not be evenly spaced, but it must be complete.

#note[
  A chart that needs a complete grid draws nothing when the rows are not one, and says so in the log. It never fills missing cells by interpolation and presents the result as data. Use the *scattered* counterpart (Contour Plot (Scattered), Triangular Color Mesh, Surface Plot (Scattered)) for data measured wherever it could be measured.
]

=== Contour Plot
Lines of equal `z` (contours) over the x/y plane, or filled bands between them — a topographic map of a function of two variables.
#roles[`x`, `y`, `z`]
#mpl("Axes.contour", "Axes.contourf", "Axes.clabel")
#example("chart_contour_plot")
#use[Fields and response surfaces: temperature maps, design-of-experiments responses, potential energy surfaces.]
Key settings: *levels* (a number of levels, or an explicit list like `0, 5, 10, 20`), *filled*, *line overlay* on top of the bands, *label lines* with their values (with *format*, *font size*, *inline*), *extend* (colour values beyond the outer levels), *colour bar*, *show points* (mark where the samples are).
*Hatches* fills the bands with patterns, and the shared *colour scale* applies.

=== Heatmap
Each grid cell painted with the colour of its own value, with no smoothing between cells.
#roles[`x`, `y`, `z`]
#mpl("Axes.pcolormesh")
#example("chart_heatmap")
#use[Reading the exact value in each cell: correlation matrices, plate readers, confusion matrices, calendars.]
Key settings: *shading* (`flat`/`nearest` keep each cell one colour — the honest reading of measured data; `gouraud` interpolates), *annotate* each cell with its value (with *format*, *font size*, *colour*; skipped automatically on very large grids), *colour bar*.
=== Image Plot
A table of numbers as an image (each row a row, each numeric column a column), or an image file. Key settings: *colour scale*, *annotate*, *interpolation*, *fade weak*; *under*, *over* and *bad colour* for the values off the colour scale and the missing ones; *extent* (`x0, x1, y0, y1`) places the picture at those values; *spy* (squares or dots) shows only the values that are not zero, above a *precision*; *rotate*, *shear* and *clip* (circle, ellipse, rounded) shape the picture. On a 3D axis (*Projection* `3d`) the picture is painted on a *plane*, at *plane at*.
#roles[][`label`]
#mpl("Axes.imshow")
#example("chart_image_plot")
#use[Matrices, plate readers, camera frames stored as a grid.]

=== Hinton Diagram
A matrix drawn as squares: the *area* of each square is the size of its value and its colour is the sign, white for positive and black for negative, on a grey ground. The biggest value fills its cell.
#roles[`x`, `y`, `z`]
#mpl("Axes.add_patch")
#example("chart_hinton_diagram")
#use[Reading which entries of a matrix weigh most and which way: the weights of a neural layer, a correlation or covariance matrix, a transition table.]
Key settings: the *positive*, *negative* and *background* colours, *max value* (the value that fills a whole cell; by default the biggest size rounded up to a power of two, as in the Matplotlib example), *top row first* (the lowest `y` at the top, the way a matrix is written).

=== Hillshade
A grid of heights lit from one direction, drawn from above as a relief map. Each cell is shaded by how it faces the light and tinted by its own height with a colormap, so ridges and hollows stand out at once.
#roles[`x`, `y`, `z`]
#mpl("LightSource.shade", "Axes.imshow")
#example("chart_hillshade")
#use[Terrain and any surface read as a relief: a digital elevation model, a wafer's topography, the height of a film measured by a profilometer.]
Key settings: *azimuth* (where the light comes from, in degrees clockwise from north: 315 is the north-west, the way maps are lit), *altitude* (how high the light is), *vertical exaggeration* (more makes the relief steeper), *blend mode* (`overlay`, `soft`, `hsv`), *colormap* and *colour bar*.

=== Quiver
An arrow at each (x, y) pointing in the direction of the vector (`u`, `v`), with length proportional to its magnitude. Works on scattered samples too.
#roles[`x`, `y`, `u`, `v`][`color`, `width`, `label`]
#mpl("Axes.quiver")
#example("chart_quiver")
#use[Vector fields: wind, currents, gradients, displacement measurements.]
Key settings: *scale* (data units per arrow length — fix it when comparing two axes), shaft *width*, *head width/length*, *pivot* (which part of the arrow sits on the point), *key length* and *key label* (a sample arrow above the axes). With a `width` column each arrow is as wide as its value, in data units.

=== Stream Plot
Streamlines traced through the vector field (`u`, `v`): where a particle released in the flow would travel.
#roles[`x`, `y`, `u`, `v`] (on an evenly spaced grid)
#mpl("Axes.streamplot")
#example("chart_stream_plot")
#use[Seeing the overall pattern of a flow — vortices, sources, separation — rather than the vector at each sample.]
Key settings: *density* of the lines, *arrow size*, *broken streamlines*.

=== Wind Barbs
The meteorological symbol for a vector: a shaft pointing along (`u`, `v`) with flags and half-flags counting the speed.
#roles[`x`, `y`, `u`, `v`][`label`]
#mpl("Axes.barbs")
#example("chart_wind_barbs")
#use[Wind data, where meteorologists read speed from the flags more precisely than from arrow length.]
Key settings: *length*, *barb colour*, *flip barb* (the flags' side, which depends on the hemisphere).

=== Domain Colouring
A complex function $f(z)$ drawn over the complex plane: every point $z = x + i y$ is painted with the value $f(z)$, the hue for its argument (red at 0, then yellow, green, cyan, blue and back to red at $2 pi$) and the lightness for its modulus (dark towards 0, white towards infinity). A zero is a point where all the colours meet going round one way, a pole is where they meet going round the other way, and the number of times the colours go round is the order. From the *Complex numbers* pack.
#roles[`x`, `y`][`re`, `im`]
#mpl("Axes.imshow")
#example("chart_domain_colouring")
#use[Seeing at a glance where a complex function vanishes, blows up or jumps: zeros and poles of a transfer function, branch cuts, essential singularities.]
The function comes from one of two places. With only `x` and `y` mapped, it is the *Function* setting, written in `z` — for example `(z - 1) * (z + 1i)^2 / (z^3 + 2)` — with `i`, `pi`, `e`, `+ - * / ^` and `exp`, `log`, `sqrt`, `sin`, `cos`, `tan`, their hyperbolic and inverse versions, `abs`, `conj`, `real`, `imag` and `angle`; the rows only say which region to show, and the function is evaluated again at each zoom or pan, so detail never runs out. With `re` and `im` mapped too, the values are read from the table instead, on a complete x/y grid.
Key settings: *Function*, *resolution* (points across the width), *modulus* (`smooth`; `rings`, a ring at each doubling of $|f|$; `none`, the phase alone), *phase lines* (rays of constant argument: 12 marks every 30°), *equal scale* (the same scale on Re and Im, on by default).

// ======================================================================
== Irregularly gridded data

The same quantities as the gridded family, measured at arbitrary points. The points are joined into triangles (a Delaunay triangulation) and the chart is drawn over the triangles.

=== Contour Plot (Scattered)
Contours of `z` over scattered (x, y) samples, computed on their triangulation. Same settings as the gridded Contour Plot.
#roles[`x`, `y`, `z`]
#mpl("Axes.tricontour", "Axes.tricontourf")
#example("chart_contour_plot_scattered")
#use[Field measurements at irregular positions: boreholes, weather stations, probe points on a part.]
*Smoothing:* *refine* splits the triangles and interpolates (*cubic* or *linear*), *flat ratio* leaves out the thin triangles at the edge, and *gradient* draws arrows down the slope.

=== Triangular Color Mesh
The triangulated samples, each triangle filled by value — the scattered counterpart of a heatmap.
#roles[`x`, `y`, `z`]
#mpl("Axes.tripcolor")
#example("chart_triangular_color_mesh")
#use[Showing a scattered field without the smoothing that contour levels add.]
Key settings: *shading* (`flat` gives each triangle the mean of its corners and shows the triangles; `gouraud` interpolates into a smooth field), *colour bar*.

=== Triangular Mesh
The triangulation itself, drawn as edges and vertices.
#roles[`x`, `y`]
#mpl("Axes.triplot")
#example("chart_triangular_mesh")
#use[Checking where the samples are, and what an interpolating chart will assume between them, before trusting a scattered contour or surface.]

// ======================================================================
== 3D and volumetric data

Charts drawn in a three-dimensional box. Drag on the chart to rotate it; the *3D view* settings fix the angle exactly.

=== Surface Plot
A surface over a complete x/y grid, coloured by height.
#roles[`x`, `y`, `z`] (complete grid)
#mpl("Axes3D.plot_surface")
#example("chart_surface_plot")
#use[Response surfaces and functions of two variables, when the shape in depth matters more than exact values (for exact values, use a Contour Plot or Heatmap).]
Key settings: *circular mask* and *mask radius* (blank the grid outside a circle — a wafer-shaped surface), *row/column stride* (draw every Nth row or column of a large grid), *antialiased*.
*Draw* shows the surface, a wireframe (a stride of 0 leaves out its lines in that direction), contours or filled contours, with *levels* and *extend 3D*; *walls* projects contours on the floor and the back walls. *Checker* takes two colours for a chequerboard, *hillshade* lights the surface from one side.

=== Surface Plot (Scattered)
A surface over scattered x/y/z points, built from their triangulation.
#roles[`x`, `y`, `z`]
#mpl("Axes3D.plot_trisurf")
#example("chart_surface_plot_scattered")
#use[As Surface Plot, for measurements not on a grid.]
*Draw* also shows contours or filled contours over the triangulation, and *walls* projects them.

=== Scatter Plot (3D)
Points in three dimensions, optionally coloured and sized by further columns. Distant points fade (*depth shade*), the main depth cue a still image has.
#roles[`x`, `y`, `z`][`color`, `size`, `label`]
#mpl("Axes3D.scatter")
#example("chart_scatter_plot_3d")
#use[Point clouds whose shape is the message: clusters, a plane, an outlier in three variables.]
The roles `xerr`, `yerr` and `zerr` draw error bars; *stem* draws a line from each point to a base plane (*stem bottom*).

=== 3D Line Plot
Points connected in row order through three dimensions.
#roles[`x`, `y`, `z`][`label`]
#mpl("Axes3D.plot")
#example("chart_3d_line_plot")
#use[Trajectories and parametric curves: a particle path, a robot's motion, a phase portrait.]
Key settings: line style and width, optional *marker* at each sample, *fill* (under each curve down to *fill to*, or between each curve and the one before it). Two-dimensional data on a face of the box is a column that does not change (all `z` zero, say).

=== 3D Bar Chart
A bar at each (x, y) rising to height `z`. Without a `z` column the rows are counted: a histogram of `x` and `y`, in *bins* classes each.
#roles[`x`, `y`][`z`]
#mpl("Axes3D.bar3d")
#example("chart_3d_bar_chart")
#use[A small table of values read both ways at once — a value per pair of categories — where a heatmap's colour alone is not enough to compare heights.]
Key settings: bar *width* and *depth*, *bottom*, *shade*, *flat* (two-dimensional bars in the plane of each `y`).

=== Volume Slices
A value over a grid of `x`, `y` and `z`, read on planes cut through the volume or on the faces of its box.
#roles[`x`, `y`, `z`, `value`]
#mpl("Axes3D.plot_surface")
#example("chart_volume_slices")
#use[A field measured or computed on a three-dimensional grid: a temperature in a room, a density in a scan.]
Every `x` must appear with every `y` and every `z`. Key settings: *show* (`slices` or `faces`), *x at*, *y at*, *z at* (where each plane is cut), *levels*, *colormap*.

=== Voxels
A block for each row of a three-dimensional grid.
#roles[`x`, `y`, `z`; optional `color`]
#mpl("Axes3D.voxels")
#example("chart_voxels")
#use[Which cells of a volume are filled, and with what: a segmented scan, a packing, a solid made of cubes.]
The `color` column holds colour names, `#rrggbb` or numbers. Key settings: *coordinates* (`cylindrical` reads `x`, `y`, `z` as radius, angle in radians and height), *gap*, *edge colour*.

=== Riemann Surface
All the values of a many-valued function drawn as one surface over the complex plane: $z^(p\/q)$, which has $q$ values at each $z$, or $log z$, which has infinitely many. One part of $w$ is the height and the other the colour. Going once around 0 climbs from one sheet to the next: after $q$ turns $z^(p\/q)$ is back where it started, while $log z$ climbs for ever, as a helicoid. The sheets are drawn joined along the branch cut, as they really are. From the *Complex numbers* pack.
#roles[`x`, `y`]
#mpl("Axes3D.plot_surface")
#example("chart_riemann_surface")
#use[Teaching and seeing branch points and branch cuts: why $sqrt(z)$ changes sign after one turn around 0, and why $log z$ grows by $2 pi i$.]
The surface is drawn out to the largest $|z|$ among the rows. Key settings: *function* (`power` or `log`), *numerator* $p$ and *denominator* $q$, *sheets* (turns of $log z$), *height* (`imag` or `real`: the other part is the colour), *colormap*, *radial* and *angular* resolution.

// ======================================================================
== Medicine

Two charts for the clinic, from the *Medicine* pack (Preferences > Packages turns it on or off). Their figures in the demo project _Medicine_ are invented and are not for diagnosis.

=== Left Ventricle Bullseye
The American Heart Association's 17-segment polar map of the left ventricle: the heart muscle seen from its apex as four rings, six basal segments, six mid, four apical and the apex itself, each coloured by a value. Segments are numbered as the AHA numbers them: 1 to 6 basal from the anterior wall going anticlockwise, 7 to 12 mid, 13 to 16 apical, 17 the apex.
#roles[`value`][`segment` (1 to 17; without it the rows are the segments in order)]
#mpl("patches.Wedge")
#example("chart_left_ventricle_bullseye")
#use[Perfusion, wall motion, strain or a score for each region of the left ventricle: a stress-test result, a follow-up compared with a baseline.]
Key settings: *colormap*, *vmin* and *vmax* (the colour scale; fix them to compare two hearts), *value labels* (the value in each segment) or *segment numbers*, *colour bar*.

=== Stacked Traces
Several recorded channels one above the other on a shared time axis, as an EEG or an ECG is read. Each series is a channel, drawn around its own baseline, the baselines evenly spaced and the channel's name at its baseline; one scale for all, so their sizes compare.
#roles[`x`, `y`] (one series per channel)
#mpl("Axes.plot")
#example("chart_stacked_traces")
#use[Multi-channel recordings: EEG, ECG, EMG, vibration on several sensors.]
Key settings: *spacing* (the distance between two baselines; by default a little more than the biggest channel's range), *first on top*, *centre* (each channel's mean as its baseline), *line width*.

// ======================================================================
== Meteorology

=== Skew-T Log-P
An atmospheric sounding, the climb of a radiosonde: temperature and dew point against pressure. Pressure falls upwards on a logarithmic scale and the temperature axis is skewed, so the isotherms run from the lower left to the upper right and the two curves spread where they differ. Behind them are the isotherms, the dry adiabats (how a parcel of dry air cools as it rises) and the lines of constant saturation mixing ratio. From the *Meteorology* pack (Preferences > Packages).
#roles[`pressure` (hPa), `temperature` (°C)][`dewpoint` (°C)]
#mpl("Axes.plot")
#example("chart_skew_t_log_p")
#use[Reading a sounding: how humid and how stable the air is, where a parcel would saturate, where the temperature inverts.]
Key settings: *skew* (how far the isotherms lean), *top pressure*, the *min* and *max temperature* at the bottom edge, the curves' colours, and a switch for each background family (*isotherms*, *adiabats*, *mixing ratios*).

== Charts from the extension packs
These charts come with the packs that are on when ChartLibre is installed (see @packs); switching a pack off takes its charts out of New Chart.

=== Calendar Heatmap
A daily value as one coloured square a day, laid out as a calendar: weekdays down, weeks across, a block a year.
#roles[`date`, `value`]
#mpl("Axes.pcolormesh")
#example("chart_calendar_heatmap")
#use[Weekly rhythms, seasons and odd days in daily values.]
Key settings: *colormap*, *aggregate* (rows of the same day), *colour bar*. From the *More chart types* pack.

=== Wind Rose
How often each direction occurs, as bars round a circle, stacked by bands of a second value. Also for any angle, or the hour of the day.
#roles[`x`][`y`]
#mpl("PolarAxes.bar")
#example("chart_wind_rose")
#use[Wind directions with their speeds; events by hour.]
Key settings: *sectors*, *angle unit*, *bands*, *percent*. From the *More chart types* pack.

=== Radar Chart
One spoke per column and a polygon per group.
#roles[][`group`; every numeric column is a spoke]
#mpl("PolarAxes.plot", "PolarAxes.fill")
#example("chart_radar_chart")
#use[Comparing the profiles of a few items over several measures.]
Key settings: *summary* (mean, median or every row), *scale* (each spoke its own, or one for all). From the *More chart types* pack.

=== Treemap
Parts of a whole as tiles whose areas are their values, grouped by colour.
#roles[`value`][`label`, `group`]
#mpl("Axes.add_patch")
#example("chart_treemap")
#use[A breakdown with too many parts for a pie.]
Key settings: *show values*, *show percent*, the smallest tile that gets a label. From the *More chart types* pack.

=== Waterfall Chart
A running total as floating bars: what each step added or took away.
#roles[`x`, `y`][`total`]
#mpl("Axes.bar")
#example("chart_waterfall_chart")
#use[From a starting figure to a final one: a budget, a profit bridge.]
Key settings: the colours of rises, falls and subtotals, *final total*, *connectors*, *value labels*. From the *More chart types* pack.

=== Sankey Diagram
Flows between stages as ribbons as wide as the quantity.
#roles[`source`, `target`, `value`]
#mpl("Axes.add_patch")
#example("chart_sankey_diagram")
#use[Where something came from, where it went and how it divided on the way.]
Key settings: *colour by* source or target, *value labels*, width and gap of the nodes. From the *More chart types* pack.

=== Ridgeline Plot
Each group's distribution as a smooth density curve, stacked and overlapping.
#roles[`y`][`group`]
#mpl("Axes.fill_between")
#example("chart_ridgeline_plot")
#use[Comparing the shapes of many groups: shifts, spreads, second peaks.]
Key settings: *overlap*, *bandwidth*, *median*. From the *More chart types* pack.

=== Slope Chart
Each category's value at two moments, joined by a line.
#roles[`label`, `start`, `end`]
#mpl("Axes.plot", "Axes.annotate")
#example("chart_slope_chart")
#use[Which rose, which fell, which overtook which.]
Key settings: the names of the two moments, *colour by* direction or category, *value labels*. From the *More chart types* pack.

=== Lollipop Chart
A thin stem with a dot at its end for each category.
#roles[`x`, `y`][`label`]
#mpl("Axes.hlines", "Axes.plot")
#example("chart_lollipop_chart")
#use[Instead of bars with many categories; a ranking when sorted.]
Key settings: *horizontal*, *sort*, *baseline*, *value labels*. From the *More chart types* pack.

=== Dumbbell Plot
Two values per category as two dots joined by a line.
#roles[`label`, `start`, `end`]
#mpl("Axes.hlines", "Axes.plot")
#example("chart_dumbbell_plot")
#use[Before and after, two methods, two years: how far each one moved.]
Key settings: the names and colours of the two ends, *sort*, *difference labels*. From the *More chart types* pack.

=== Cell Plot
The table as coloured cells, a column per variable, each on its own colour scale.
#roles[][`label`; every numeric column is a column of cells]
#mpl("Axes.pcolormesh")
#example("chart_cell_plot")
#use[Runs, clusters and missing values across a table.]
Key settings: *colormap*, *scale*, the most rows shown. From the *More chart types* pack.

=== Ternary Plot
Three parts of a whole as points in a triangle, each corner one pure component.
#roles[`a`, `b`, `c`][`group`, `label`]
#mpl("Axes.scatter")
#example("chart_ternary_plot")
#use[Mixtures of three components: soils, alloys, formulations.]
Key settings: point size, *grid step*. From the *More chart types* pack.

=== Bullet Chart
A measure against its target over bands for poor, fair and good.
#roles[`value`][`label`, `target`, `poor`, `fair`, `good`]
#mpl("Axes.barh", "Axes.vlines")
#example("chart_bullet_chart")
#use[A compact dashboard of measures and targets, one row each.]
Key settings: *relative* (each row as a percentage of its own range), *value labels*, colours. From the *Quality* pack.

=== Multi-Vari Chart
Each value by an outer factor and an inner one, the cell means joined.
#roles[`y`, `x`][`group`]
#mpl("Axes.plot")
#example("chart_multi_vari_chart")
#use[Seeing where the variation is: within, between cells or between groups.]
Key settings: *cell means*, *group means*, *separators*. From the *Quality* pack.

=== Parallel Plot
Each row a line across one vertical axis per column.
#roles[][`group`; every numeric column is an axis]
#mpl("Axes.plot")
#example("chart_parallel_plot")
#use[Patterns, groups and outliers across many measurements at once.]
Key settings: *scale* (each axis its own, standardized, or common), the most rows drawn. From the *Multivariate* pack.

=== Dendrogram
The tree of a hierarchical clustering: which rows join first and at what distance.
#roles[][`label`; the numeric columns are clustered]
#mpl("Axes.plot")
#example("chart_dendrogram")
#use[Choosing a sensible number of groups.]
Key settings: *method*, *metric*, *standardize*, *cut height*, *orientation*. From the *Multivariate* pack.

=== Quiver 3D
An arrow at each point of space, showing a vector field.
#roles[`x`, `y`, `z`, `u`, `v`, `w`][`color`, `label`]
#mpl("Axes3D.quiver")
#example("chart_quiver_3d")
#use[Direction and strength of a field in three dimensions.]
Key settings: *length*, *normalize*, *colormap*. From the *Vector fields* pack.

=== Spectrogram
The frequencies of a signal over time, as colour.
#roles[`y`][`x`]
#mpl("Axes.specgram")
#example("chart_spectrogram")
#use[Seeing when a frequency appears, not only whether it does.]
Key settings: *NFFT*, *overlap*, *sampling rate*, *scale*. From the *Signal* pack.

=== Wafer Map
A wafer to scale, with its notch, edge exclusion and die grid, and points, a contour or dies coloured by a value.
#roles[`x`, `y`][`value`]
#mpl("Axes.scatter", "Axes.contourf")
#example("chart_wafer_map")
#use[Thickness maps, die bins and defect maps.]
Key settings: *display*, *diameter*, *mark*, *edge exclusion*, die size and offset, *bins*. From the *Semiconductors* pack.

= Pictures in charts <pictures>

A chart can draw its marks as pictures: a flag per country, an icon per species, a person standing for a thousand people. The pictures are kept *in the project* (a table of its own), so it travels whole and exports the same everywhere. *Project > Pictures* lists them, with the source and the licence of each, which you can edit, and a chart that uses one can credit it.

#defs(
  [*Add from file…*, *Paste*], [An SVG, PNG or JPEG from a file or the clipboard (larger bitmaps are scaled to 1024 pixels a side). SVG stays sharp at any size.],
  [*Library…*], [The icons that come with ChartLibre: *Lucide* (about 2,400 line icons: people, buildings, weather, transport, data) and the *flags of the world* (270). Search by name or by what it is about — "factory", "Europe", "Rome" finds Italy — select one or more and *Add*: each goes into the project named `lucide-heart` or `flag-it`, with its set, version, source and licence (ISC for Lucide, MIT for the flags). The SF Symbols of macOS are not offered: Apple's licence does not allow them in charts you share.],
  [*Rename…*, *Remove*], [Series that use a renamed picture follow it. Undo takes back an addition or a removal.],
)

Where a picture is used: *Marker > Picture* in the Series properties draws all the points with one picture; the `picture` column of a Scatter Plot, a Time Series or a Pie Chart names one per point or per wedge (on a bubble chart each picture takes the size of its point; on a pie it sits on its wedge); a title can carry pictures too: type `{image:flag-it}` in it and the picture appears left of the text; *Bar picture* in the Series properties of a bar chart stretches a picture over the bars or makes a pictogram (see *Bar Chart*). A single-colour icon — Lucide's — takes the series' colour; a flag or a photograph keeps its own. Drawing thousands of pictures is slow: past 2,000 points an even sample is drawn, and the log says so.
