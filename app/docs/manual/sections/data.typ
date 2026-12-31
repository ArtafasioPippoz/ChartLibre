#import "helpers.typ": *

= Data <data-chapter>

== The Tables page

The *Tables* page shows one table at a time: its name on top, the toolbar, what is known of it, and its rows.

*The name* is a menu of everything the project holds, in groups — tables, saved queries, functions, and the *generated tables* that data operations and analyses wrote, whose names start with `_` (`_penguins_pls_vip`). Type in its search field to find one; the arrows at its sides step to the previous and the next.

*The information* under the toolbar opens and closes with its arrow:

#defs(
  [*Source*], [Where the data comes from: a file name for a file or web import, "connection → table" for a database import, the SQL itself for a saved query.],
  [*Charts*], [The charts that draw the table.],
  [*Notes*], [Free text: what the table is, where it came from, what was done to it. Notes are kept in the project and appear in reports.],
)

=== The toolbar

From left to right:

#defs(
  [*Chart builder*], [The chart with yellow stars: a new chart made by pressing a role for the selected columns (see @chart-builder).],
  [*New Chart*], [The chart with a green plus: opens New Chart on this table (see @creating-a-chart).],
  [*Chart of the selected columns*], [With exactly one column selected, a new figure with its histogram, and its statistics — mean with its 95% confidence interval, standard deviation, quartiles, skewness, kurtosis — in the figure's notes; with more, New Chart with those columns. Hidden rows are left out.],
  [*Import from file*, *Import from clipboard*], [See @importing.],
  [*New table*], [A blank table; *Import Transposed*, the clipboard with its rows and columns exchanged, for data copied one series per row; an import from a database or from the web.],
  [*Edit*], [The table's columns, types and cells (see @table-editor); a function's formula; a saved query, in Table Operations.],
  [*Table Operations*], [Select, join, stack, split, group... (see @query-builder).],
  [*Column Info*], [The current column's name, types and description, beside its values.],
  [*More*], [The three dots: *Copy*, the *Rows* and *Column* menus described below, then the whole table — *Rename*, *Duplicate table*, *History…* (see @history), *Predict with a saved model…* when the project has one, *Update link* (read the table again from its source, replacing its contents), *Export…* as CSV or Excel, and *Delete…*, last.],
)

=== The rows

Each column header carries the column's type in brackets: (S) text, (I) whole numbers, (F) decimal numbers. Double-click a cell to edit the table there. Right-click for:

#defs(
  [*Copy*], [Copy the selected cells.],
  [*Statistics of a column*], [Opens Analysis > Statistics on the column.],
  [*Create query from selection*], [Opens Table Operations with a query of the selected columns and of the rows marked *Selected* (`WHERE "Selected" = 1`): mark others later and the query follows. When no row is marked, it takes the rows highlighted in the table.],
  [*Hide* / *Selected*], [Mark the rows equal to the current cell, different from it, higher, lower, or where the column is empty — in the `Hide` column, which every chart skips, or in the `Selected` column, which only marks them. The rows stay in the table.],
  [*Hide selected rows* / *Show selected rows*], [Leave the highlighted rows out of every chart and analysis, or bring them back. They stay in the table, greyed.],
  [*Mark as Selected* / *Unselect*], [Set the `Selected` column to 1, or 0, on the highlighted rows; the other rows keep theirs. The charts of the table show the change at once.],
  [*Show only the Selected rows on the charts*], [Every chart of the table draws only its rows marked *Selected*; switch it off to see every row again. Nothing is hidden and analyses read every row.],
  [*Show service columns*], [Shows the columns ChartLibre adds to a table: `Hide`, `Selected` and `ClusterId`.],
)

== Importing data <importing>

The toolbar of the *Tables* page and its *New table* menu open the import window from four sources:

#defs(
  [*Import from file*], [*Browse…* for a local file: `.csv`, `.tsv`, `.txt`, `.xlsx`, `.xlsm`, `.xls`, `.json`, `.xml`. For a workbook with several sheets, you choose the sheet. Files to try are in the `Sample Files` folder of ChartLibre.],
  [*Paste*], [Whatever table is on the clipboard — for example cells copied from a spreadsheet.],
  [*Database*], [A table, or the result of a query, from another database: SQLite, another ChartLibre project, PostgreSQL or MySQL.],
  [*Web*], [Whatever an http(s) address returns — a CSV download, a JSON API, a spreadsheet.],
)

Whatever the source, the window shows a preview before anything is written, and the left panel sets how it is read:

#defs(
  [*Source*], [Where the data comes from.],
  [*Read options*], [Closed until you open it from its title: the header row, rows to skip, the delimiter and the text encoding — the delimiter and the encoding are found by themselves. These describe how to read *text*, so they are disabled for a database source, which has its own column types.],
  [*New table*], [Its *Name*, the type of each column (number, text, date, ...) — change it when a column was guessed wrong; a column clicked in the preview is selected here — and how many rows and columns were read.],
)

*Database* opens its own window: pick an engine, give a file path or a host, port, user and password (*Connect* then lists the server's databases, and picking one lists its tables), choose a table — or tick *Use a query* and write a `SELECT` for a join, a filter or an aggregate — and confirm. The last connection is remembered, except its password.

*Web* has a menu of ready-made public datasets grouped by subject. The menu is the file `web_sources.json` in the ChartLibre folder, beside `config.json`: a list of entries with a `name`, a `url`, and optionally a `category` and a `description`. Open it in any text editor to add, change or remove datasets — the menu reads it again each time it opens. A mistake in the file (a missing comma, say) leaves its entries out and is named in the log; it never stops the import window. Picking one fills in the address without downloading, so it can be checked first; *Fetch* downloads it. *Add source* saves an address of your own to the menu, and *Delete source* removes one you added.

#note[
  Importing is a one-time read: the table does not change when the original file, database or web page changes. To refresh it, choose *Update link* in the *More* menu (the three dots). Every source except a paste can be refreshed this way.
]

#note[
  A PostgreSQL or MySQL password is never saved — not in the project, not anywhere on disk — because a `.dhub` file is easily copied or shared. *Update link* asks for it again. *Web* only fetches `http://` and `https://` addresses, never a local file.
]

== Editing a table by hand <table-editor>

Double-click a cell, or press *Edit* on the toolbar: the table becomes writable where it is, and the editor's bar takes the toolbar's place, with the *Rows*, *Columns* and *Data* menus. Right-click the cells for the same menus.

#defs(
  [*Cells*], [Double-click and type. An emptied cell becomes NULL (not measured) rather than an empty text, which would turn a numeric column into text.],
  [*Rows*], [*Add row* at the end, *Insert row above* the selected one, *Delete rows* with a selected cell. The new row is chosen, ready to be typed in. On the Mac, *Show row numbers* numbers the rows at their left, here and in the table on view.],
  [*Columns*], [Type a name and pick a type, then *Add column* (at the end) or *Insert before selected*; *Rename selected*; *Delete selected*.],
  [*Fill missing values*], [Fill the selected column's empty cells — NULL, and empty or blank text — with a value, the column's mean or median, the previous value, or a linear interpolation; or leave them empty. *Also missing* lists the codes that stand for no value and are filled the same way: it starts with the import's own (NA, N/A, NaN, null, n/d, \#N/A…), and `-999` or any other can be added. Text is matched whatever its case (`na` is `NA`), a number by its value (`-999` is `-999.0`), and the codes are left out of the mean and the median. *Nothing: leave them empty* turns the codes into real empty cells, which every analysis then reads as missing.],
  [*Managed columns*], [`Hide` marks rows every chart skips; `Selected` marks rows for your own queries and operations (`WHERE "Selected" = 1`, or *Group by* `Selected` in New plot) - the charts of the table ring them, and a box selection on a chart sets it (see @main-window); `ClusterId` is written by Clustering. Mark rows by a comparison on the selected column, or create, reset or invert the columns, from the editor's *Hide or select rows* button; on the Mac, from *Rows* in the panel's own bar. There the red arrow at the bar's end puts the table back as it was and leaves the editing open.],
)

Every change is written as it is made, yet *Cancel* still puts the table back: the editor takes a snapshot before the first change. *Done* keeps the changes (and the snapshot stays in the undo history), *Cancel* restores the snapshot.

#note[
  Inserting a row *above* another renumbers the rows below, and inserting a column *before* another rebuilds the table. Neither is offered when the table's row id is one of its own columns (an `INTEGER PRIMARY KEY`); add at the end instead.
]

== Table Operations <query-builder>

*Table Operations* — its icon is on the toolbar of the *Tables* page, after *Edit* — selects, joins, stacks, splits, groups... the columns of your tables, as JMP's Tables menu does, and writes the SQL that does it. The result is a saved query, or a new table. A query appears among the tables and can feed any chart exactly like a table — its rows are computed each time it is read, so it never goes out of date and takes no space.

The window is laid out as every analysis: the settings on the left, on three pages in the order of the work, and the result on the right.

#defs(
  [*Operation*], [An icon for each operation. Click one to go on to its data.],
  [*Data*], [The table and its columns, cast into the operation's roles: select columns, press a role's button; double-click a column in a role to take it out. Its options are below.],
  [*Query*], [The SQL the first two pages make, to read or to change by hand; *Clear* empties it. *Preview* runs whichever page you changed last, and Undo in the editor brings back a statement written over.],
)

The operations:

#defs(
  [*Select*], [Some columns of a table (none in the role: all), the rows that pass a test — a column, a comparison (`=`, `<>`, `<`, `>`, `LIKE`, `IS NULL`, ...) and a value — in the order of a column, ascending or descending. *Add condition* joins another test to those above it: `AND` (both hold), `OR` (at least one), `XOR` (one and not both). They are read from the top down: A `OR` B `AND` C means (A or B) and C. An empty cell passes no test but `IS NULL`.],
  [*Sort*], [The rows in the order of one or more columns: the first orders them, the next ones its ties. Tick a column under *Descending* to go from the highest to the lowest. Empty cells go last.],
  [*Top N*], [The rows with the highest, or the lowest, values of a column, best first; with *Group by*, as many from each group.],
  [*Random sample*], [The number of rows you ask for drawn at random, from the whole table or from each group. A saved query draws again each time it is read, and so does *Preview*: save as a table to keep the same rows.],
  [*Duplicates*], [One of each set of rows that repeat stays, the first or the last. Rows are equal on the columns under *Same*; with none, on every column.],
  [*Missing values*], [Leaves out the rows with any empty cell, or with all of them empty, or fills the empty cells: with the column's mean or median, with the value before or after in the table's order, or with a value you give. An empty text counts as an empty cell.],
  [*Join*], [Rows of two tables matched on one or more pairs of columns: pick one on each side and press *Match*. The four icons say which rows are kept: inner (matched rows only), left, right or full outer (every row, empty where there is no match). A column both tables have gets the suffix `_2`; *Add a Match column* says where each row came from (Both, Left only, Right only).],
  [*Union*], [Two or more tables one under the other (concatenate), columns matched by name — empty where a table lacks one — with a *Source* column naming each row's table. UNION ALL keeps repeated rows; *Drop repeated rows* writes UNION.],
  [*Compare*], [The rows one table has and another has not: both ways, with a *Source* column naming each row's table, or one way only; or the rows both have. Rows are the same when equal on the columns under *Same*; with none, on every column both tables have.],
  [*Stack*], [Wide to long: each chosen column becomes a row of two, *Label* (the column's name) and *Data* (its value); the other columns are repeated. Optionally without the empty values.],
  [*Split*], [Long to wide, the opposite of Stack: the values of *Split by* become columns, filled from *Values*. With *Group by* columns, one row per combination of them; with none, the n-th value of every label goes in row n. *Combine* says how two values for the same row and label are combined.],
  [*Transpose*], [Columns become rows and rows columns; the new columns are named by a label column, or Row 1, Row 2...],
  [*New column*], [A formula of the other columns (names in double quotes, `"weight" / ("height" * "height")`, with SQLite's functions), or a value worked out along the rows: the difference from the row before, a running total, a moving average of the last rows (empty until there are enough). *Order by* gives the rows' order, *Group by* starts again in each group. In a formula, a value of the whole table needs `OVER ()`: `"y" - AVG("y") OVER ()`.],
  [*Recode*], [A column's values replaced by new ones, typed against each distinct value; the ones left empty stay as they are. Into a new column, or the column itself.],
  [*Bin*], [A numeric column cut into intervals: equal width, equal counts (quantiles) or your edges, labelled `[a, b)`, 1, 2, 3... or by midpoint. A new column.],
  [*Split text*], [A text column cut at a separator into columns, as `lot-wafer-die` into three. The separator is proposed from the column's first values. A part becomes a number when all its values are numbers; codes such as `007` stay text.],
  [*Date parts*], [A date and time split into columns, those you tick: year, quarter, month (number or name), ISO week, day, weekday, day of the year, hour, minute, second, year and month, year and quarter, the date or the time alone. Dates written year-month-day, day/month/year or month/day/year are read; *Written as* is found from the column. When no day is over 12 the last two are written alike, and this computer's own date order decides. For any other way choose *Format...* and type it: `DD.MM.YYYY HH:mm`, `D MMMM YYYY` (a month's name, in English or in this computer's language) or strftime codes. *Read as* shows the first date as it is understood. A saved query with a format of your own runs only in ChartLibre. The new cell is empty where there is no date.],
  [*Group*], [One row per combination of the grouping columns, with the row count and a statistic (sum, average, minimum, maximum, count, distinct count) of the chosen columns.],
)

*User query* is for a statement of your own. It opens on the *Query* page, with the statement of the operation chosen before to start from. It must be a single statement that starts with `SELECT` and only reads: anything that would change the data or the project is refused, by ChartLibre and again by the database itself.

*Preview* shows the first 500 rows of the result and saves nothing. Under it, *Save as* says what *OK* will make:

#defs(
  [*Name*], [The new table's or the query's. One is suggested from the table and the operation until you type yours.],
  [*Description*], [Optional: it becomes the table's notes.],
  [*Save as table*], [Off, as the window opens: a saved query. On: a new table, with fixed rows, which Undo removes.],
)

*OK* makes it and closes the window, or stays open showing why it could not; *Cancel* makes nothing. To change, rename or delete a saved query, show it on the *Tables* page: *Edit* opens it here, on its *Query* page; the other two are in the *More* menu.

#note[
  By default ChartLibre refuses any SQL that would change the database — `UPDATE`, `DELETE`, `DROP` and the like — when a query is saved or typed. The data is changed only through the import window, the table editor and the operations, which all keep the undo history. The guard can be switched off in Settings (see @settings-chapter).
]

=== Useful SQL

#code[```
-- Filter and convert units
SELECT time AS x, temperature - 273.15 AS y FROM log WHERE sensor = 'A'

-- Monthly means from a dated table
SELECT strftime('%Y-%m', date) AS x, AVG(value) AS y FROM readings GROUP BY x

-- Recode a number into categories for a Box Plot
SELECT value, CASE WHEN dose < 10 THEN 'low' ELSE 'high' END AS "group" FROM trial
```]

Names that are SQL keywords, such as `group`, must be quoted with double quotes.
