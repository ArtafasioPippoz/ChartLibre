"""SQL for the Tables operations of JMP and the like: join, union, stack, split, transpose, recode, bin, sort...

Table Operations writes these statements into its editor, where they can
be read, changed, run and saved as a query (read live) or as a table - so
each operation is plain SQLite, not a hidden calculation. Every function
takes names and values and returns the statement; nothing here reads the
project. Split, transpose and the bins need values from the data (the
labels, the edges): the dialog reads those and passes them in, so the
statement holds them literally, as one written by hand would.

* join - rows of two tables matched on one or more pairs of columns:
  inner, left, right or full outer; a column both tables have gets the
  second table's name as a suffix; optionally a Match column (Both, Left
  only, Right only).
* union - tables one under the other, columns matched by name (NULL where
  a table lacks one), optionally with a Source column; UNION ALL keeps
  repeated rows, UNION drops them.
* stack - wide to long: each chosen column becomes a row of (Label, Data),
  the other columns repeated, in the source's row order.
* split - long to wide: a column's values become columns filled from
  another, one row per combination of the grouping columns.
* transpose - columns become rows, the rows columns (named by a label
  column, or Row 1, Row 2...).
* recode - a column's values mapped to new ones (a new column, or in place).
* bin - a numeric column cut at the given edges into labelled intervals.
* sort - the rows in the order of one or more columns, each up or down.
* top - the N rows with the highest or the lowest values, of each group.
* unique - one row of those that repeat, on all or some of the columns.
* missing - rows with empty cells left out, or the cells filled.
* new_column - a formula, or a difference, a running total, a moving average
  along the rows.
* compare - the rows one table has and another has not, or that both have.
* split_text - a text column cut at a separator into columns.
* date_parts - a date's year, quarter, month, hour... each in a column.
"""
from __future__ import annotations

from collections.abc import Mapping, Sequence

import numpy as np

from app.utils.config import get_constant

JOIN_KINDS: tuple[str, ...] = ("INNER", "LEFT", "RIGHT", "FULL OUTER")
SPLIT_AGGREGATES: tuple[str, ...] = ("MAX", "MIN", "SUM", "AVG", "COUNT")
#: The most columns a split or a transpose writes: a wide table past this is a mistake, not a result.
MAX_NEW_COLUMNS = get_constant("query_max_new_columns", 500)
#: Between the items of a long SELECT list: one per line, aligned under the first.
_LIST_SEPARATOR = ",\n       "


def q(name: str) -> str:
    """A quoted identifier."""
    return '"' + str(name).replace('"', '""') + '"'


def literal(value: object) -> str:
    """A SQL literal: a number as it is, anything else as quoted text, None as NULL."""
    if value is None:
        return "NULL"
    if isinstance(value, (int, float, np.integer, np.floating)) and not isinstance(value, bool):
        return repr(float(value)) if isinstance(value, (float, np.floating)) else str(int(value))
    return "'" + str(value).replace("'", "''") + "'"


def _typed(text: str) -> str:
    """A value typed by a person: a number literal when it reads as one, else text."""
    try:
        float(text)
    except ValueError:
        return literal(text)
    return text.strip()


def join(left: str, left_columns: Sequence[str], right: str, right_columns: Sequence[str],
         pairs: Sequence[tuple[str, str]], *, kind: str = "INNER", suffix: str = "_2",
         match_column: bool = False) -> str:
    kind = kind.upper()
    if kind not in JOIN_KINDS:
        raise ValueError(f"Unknown join '{kind}'.")
    if not pairs:
        raise ValueError("Choose at least one pair of columns to match on.")
    # A right key with the same name as its left key is the same value: listed once,
    # and from whichever side has it (a full or right join leaves the left one empty).
    shared_keys = {b for a, b in pairs if a == b}
    taken = {c.lower() for c in left_columns}
    select = []
    for column in left_columns:
        if column in shared_keys and kind in ("RIGHT", "FULL OUTER"):
            select.append(f"COALESCE(a.{q(column)}, b.{q(column)}) AS {q(column)}")
        else:
            select.append(f"a.{q(column)}")
    for column in right_columns:
        if column in shared_keys:
            continue
        name = column if column.lower() not in taken else f"{column}{suffix}"
        taken.add(name.lower())
        select.append(f"b.{q(column)}" + (f" AS {q(name)}" if name != column else ""))
    if match_column:
        a_key, b_key = pairs[0]
        select.append(f"CASE WHEN a.{q(a_key)} IS NULL THEN 'Right only' WHEN b.{q(b_key)} IS NULL "
                      f"THEN 'Left only' ELSE 'Both' END AS {q('Match')}")
    on = " AND ".join(f"a.{q(a)} = b.{q(b)}" for a, b in pairs)
    return (f"SELECT {', '.join(select)}\nFROM {q(left)} AS a\n{kind} JOIN {q(right)} AS b\n  ON {on}")


def union(tables: Mapping[str, Sequence[str]], *, source_column: str | None = "Source",
          distinct: bool = False) -> str:
    """*tables*: name -> its columns. Every column of any table, matched by name."""
    if len(tables) < 2:
        raise ValueError("Choose at least two tables.")
    columns: list[str] = []
    for table_columns in tables.values():
        columns += [c for c in table_columns if c not in columns]
    parts = []
    for name, table_columns in tables.items():
        present = set(table_columns)
        select = [f"{literal(name)} AS {q(source_column)}"] if source_column else []
        select += [q(c) if c in present else f"NULL AS {q(c)}" for c in columns]
        parts.append(f"SELECT {', '.join(select)} FROM {q(name)}")
    return f"\n{'UNION' if distinct else 'UNION ALL'}\n".join(parts)


def stack(table: str, columns: Sequence[str], keep: Sequence[str], *, label: str = "Label",
          value: str = "Data", drop_missing: bool = False) -> str:
    if not columns:
        raise ValueError("Choose the columns to stack.")
    if label == value or {label, value} & set(keep):
        raise ValueError("The Label and Data names must be new and different.")
    kept = "".join(f"{q(c)}, " for c in keep)
    parts = [f"SELECT rowid AS __row, {index} AS __col, {kept}{literal(column)} AS {q(label)}, "
             f"{q(column)} AS {q(value)} FROM {q(table)}" for index, column in enumerate(columns)]
    where = f"\nWHERE {q(value)} IS NOT NULL" if drop_missing else ""
    return (f"SELECT {kept}{q(label)}, {q(value)} FROM (\n  " + "\n  UNION ALL\n  ".join(parts)
            + f"\n){where}\nORDER BY __row, __col")


def split(table: str, label: str, value: str, labels: Sequence[object], group_by: Sequence[str], *,
          aggregate: str = "MAX") -> str:
    aggregate = aggregate.upper()
    if aggregate not in SPLIT_AGGREGATES:
        raise ValueError(f"Unknown aggregate '{aggregate}'.")
    if label == value:
        raise ValueError("The split column and the values must be two different columns.")
    if not labels:
        raise ValueError(f"'{label}' has no values to make columns of.")
    if len(labels) > MAX_NEW_COLUMNS:
        raise ValueError(f"'{label}' has {len(labels)} values: too many columns.")
    groups = [g for g in group_by if g not in (label, value)]
    source = q(table)
    if not groups:
        # As JMP's Split with no group: the n-th value of every label in row n.
        source = (f"(SELECT rowid AS __rowid, *, ROW_NUMBER() OVER (PARTITION BY {q(label)} ORDER BY rowid) "
                  f"AS __n FROM {q(table)})")
    select = [q(g) for g in groups]
    taken = {g.lower() for g in groups}
    for level in labels:
        name = str(level)
        while name.lower() in taken:
            name += "_2"
        taken.add(name.lower())
        select.append(f"{aggregate}(CASE WHEN {q(label)} = {literal(level)} THEN {q(value)} END) AS {q(name)}")
    sql = f"SELECT {', '.join(select)}\nFROM {source}"
    if groups:
        group_sql = ", ".join(q(g) for g in groups)
        return sql + f"\nGROUP BY {group_sql}\nORDER BY MIN(rowid)"
    return sql + "\nGROUP BY __n\nORDER BY __n"


def transpose(table: str, columns: Sequence[str], *, label_column: str | None = None,
              labels: Sequence[object] = (), rows: int = 0) -> str:
    """With *label_column*, its *labels* name the new columns; without, *rows* numbered columns."""
    if not columns:
        raise ValueError("Choose the columns to transpose.")
    if label_column:
        names = [str(level) for level in labels]
        if len(set(names)) != len(names):
            raise ValueError(f"'{label_column}' repeats values: every new column needs its own name.")
        tests = [f"{q(label_column)} = {literal(level)}" for level in labels]
    else:
        names = [f"Row {i + 1}" for i in range(rows)]
        tests = [f"rowid = (SELECT rowid FROM {q(table)} ORDER BY rowid LIMIT 1 OFFSET {i})" for i in range(rows)]
    if not names:
        raise ValueError("The table has no rows to make columns of.")
    if len(names) > MAX_NEW_COLUMNS:
        raise ValueError(f"{len(names)} rows: too many columns for a transpose.")
    parts = []
    for column in columns:
        cells = ", ".join(f"MAX(CASE WHEN {test} THEN {q(column)} END) AS {q(name)}"
                          for test, name in zip(tests, names))
        parts.append(f"SELECT {literal(column)} AS {q('Label')}, {cells} FROM {q(table)}")
    return "\nUNION ALL\n".join(parts)


def recode(table: str, columns: Sequence[str], column: str, mapping: Mapping[str, str], *,
           new_column: str | None = None) -> str:
    """*mapping*: value (as text) -> new value. In place when *new_column* is None."""
    if not mapping:
        raise ValueError("Give at least one new value.")
    cases = "\n".join(f"    WHEN {literal(old)} THEN {_typed(new)}" for old, new in mapping.items())
    expression = f"CASE CAST({q(column)} AS TEXT)\n{cases}\n    ELSE {q(column)} END"
    if new_column:
        if new_column in columns:
            raise ValueError(f"'{new_column}' is already a column.")
        select = [q(c) for c in columns] + [f"{expression} AS {q(new_column)}"]
    else:
        select = [f"{expression} AS {q(c)}" if c == column else q(c) for c in columns]
    return "SELECT " + _LIST_SEPARATOR.join(select) + f"\nFROM {q(table)}"


def bin_edges(values: np.ndarray, method: str, count: int = 5, edges: Sequence[float] = ()) -> np.ndarray:
    """The cut points: *count* equal widths, *count* quantiles (equal counts), or the *edges* given."""
    finite = np.asarray(values, dtype=float)
    finite = finite[np.isfinite(finite)]
    if method == "edges":
        cuts = np.unique(np.asarray(list(edges), dtype=float))
    else:
        if finite.size == 0:
            raise ValueError("The column has no numbers to bin.")
        if count < 1:
            raise ValueError("At least one bin.")
        if method == "equal width":
            low, high = float(finite.min()), float(finite.max())
            cuts = np.linspace(low, high if high > low else low + 1.0, count + 1)
        elif method == "quantiles":
            cuts = np.unique(np.quantile(finite, np.linspace(0, 1, count + 1)))
        else:
            raise ValueError(f"Unknown binning '{method}'.")
    if cuts.size < 2:
        raise ValueError("At least two edges are needed.")
    return cuts


def bin_labels(cuts: Sequence[float], style: str = "intervals") -> list[str]:
    pairs = list(zip(cuts[:-1], cuts[1:]))
    if style == "numbers":
        return [str(i + 1) for i in range(len(pairs))]
    if style == "midpoints":
        return [f"{(a + b) / 2:g}" for a, b in pairs]
    return [f"[{a:g}, {b:g}" + ("]" if i == len(pairs) - 1 else ")") for i, (a, b) in enumerate(pairs)]


def bin_column(table: str, columns: Sequence[str], column: str, cuts: Sequence[float], *, new_column: str,
               style: str = "intervals") -> str:
    """A new column with each value's interval: [a, b), the last one closed - so the maximum is in it."""
    if new_column in columns:
        raise ValueError(f"'{new_column}' is already a column.")
    labels = bin_labels(cuts, style)
    value = f"CAST({q(column)} AS REAL)"
    cases = []
    for i, (a, b, name) in enumerate(zip(cuts[:-1], cuts[1:], labels)):
        upper = "<=" if i == len(labels) - 1 else "<"
        label_sql = name if style in ("numbers", "midpoints") else literal(name)
        cases.append(f"    WHEN {value} >= {literal(float(a))} AND {value} {upper} {literal(float(b))} THEN {label_sql}")
    expression = "CASE\n" + "\n".join(cases) + "\n  END"
    select = [q(c) for c in columns] + [f"{expression} AS {q(new_column)}"]
    return "SELECT " + _LIST_SEPARATOR.join(select) + f"\nFROM {q(table)}"


#: The comparisons Select offers: those after the first two take a value.
SELECT_OPERATORS: tuple[str, ...] = ("IS NULL", "IS NOT NULL", "=", "<>", "<", "<=", ">", ">=", "LIKE")


#: How Select joins a condition to those before it; XOR: one of the two and not both.
SELECT_JOINS: tuple[str, ...] = ("AND", "OR", "XOR")


def _condition(column: str, operator: str, value: str) -> str:
    if operator not in SELECT_OPERATORS:
        raise ValueError(f"'{operator}' is not one of {', '.join(SELECT_OPERATORS)}")
    return f"{q(column)} {operator}" + ("" if operator.startswith("IS") else f" {_typed(value)}")


def conditions(tests: Sequence[tuple[str, str, str, str]]) -> str:
    """The (join, column, operator, value) of *tests* as one, each joined to all those before it: A OR B AND C is
    (A OR B) AND C, as it is read from the top, not as SQL would. The first one's join is not used."""
    text, last = "", ""
    for join, *test in tests:
        condition = _condition(*test)
        if not text:
            text = condition
            continue
        if join not in SELECT_JOINS:
            raise ValueError(f"'{join}' is not one of {', '.join(SELECT_JOINS)}")
        if join == "XOR":  # SQLite has none; an empty cell passes no test, so it counts as a no
            text = f"(IFNULL({text}, 0) <> IFNULL({condition}, 0))"
        else:
            text = f"{f'({text})' if last not in ('', join, 'XOR') else text}\n  {join} {condition}"
        last = join
    return text


def select(table: str, columns: Sequence[str] | None = None, *, where: Sequence[tuple[str, str, str, str]] = (),
           order: tuple[str, bool] | None = None) -> str:
    """*columns* of *table* (None: all), the rows where the *conditions* hold, ordered by (column, descending).

    A value is typed by a person: a number stays one, anything else is
    quoted text; LIKE takes % and _ as they are.
    """
    sql = f"SELECT {'*' if not columns else ', '.join(q(c) for c in columns)}\nFROM {q(table)}"
    if where:
        sql += f"\nWHERE {conditions(where)}"
    if order is not None:
        sql += f"\nORDER BY {q(order[0])} {'DESC' if order[1] else 'ASC'}"
    return sql


def sample(table: str, columns: Sequence[str], rows: int, groups: Sequence[str] = ()) -> str:
    """*rows* rows of *table* drawn at random, in the table's order; with *groups*, that many of each combination."""
    if rows < 1:
        raise ValueError("Choose at least one row.")
    if groups:
        drawn = (f"SELECT id FROM (SELECT rowid AS id, ROW_NUMBER() OVER (PARTITION BY {', '.join(q(g) for g in groups)} "
                 f"ORDER BY RANDOM()) AS place FROM {q(table)}) WHERE place <= {int(rows)}")
    else:
        drawn = f"SELECT rowid FROM {q(table)} ORDER BY RANDOM() LIMIT {int(rows)}"
    return f"SELECT {', '.join(q(c) for c in columns)}\nFROM {q(table)}\nWHERE rowid IN ({drawn})"


def _listed(columns: Sequence[str]) -> str:
    return ", ".join(q(c) for c in columns)


def _new_name(name: str, columns: Sequence[str]) -> str:
    """*name* for a new column; ValueError when there is none, or *columns* has it (SQLite ignores case)."""
    if not name.strip():
        raise ValueError("Give the new column a name.")
    if name.strip().lower() in {c.lower() for c in columns}:
        raise ValueError(f"'{name.strip()}' is already a column.")
    return name.strip()


def sort(table: str, columns: Sequence[str], by: Sequence[tuple[str, bool]]) -> str:
    """The rows in the order of each (column, descending) of *by*; empty values last, ties in the table's order."""
    if not by:
        raise ValueError("Choose the columns to sort by.")
    order = ", ".join(f"{q(column)} {'DESC' if down else 'ASC'} NULLS LAST" for column, down in by)
    return f"SELECT {_listed(columns)}\nFROM {q(table)}\nORDER BY {order}, rowid"


def top(table: str, columns: Sequence[str], by: str, rows: int, *, lowest: bool = False,
        groups: Sequence[str] = ()) -> str:
    """The *rows* rows with the highest (or *lowest*) *by*, best first; with *groups*, that many of each."""
    if rows < 1:
        raise ValueError("Choose at least one row.")
    partition = f"PARTITION BY {_listed(groups)} " if groups else ""
    return (f"SELECT {_listed(columns)}\nFROM (SELECT *, ROW_NUMBER() OVER ({partition}ORDER BY {q(by)} "
            f"{'ASC' if lowest else 'DESC'}, rowid) AS __place\n      FROM {q(table)} WHERE {q(by)} IS NOT NULL)\n"
            f"WHERE __place <= {int(rows)}\nORDER BY {''.join(q(g) + ', ' for g in groups)}__place")


def unique(table: str, columns: Sequence[str], keys: Sequence[str] = (), *, last: bool = False) -> str:
    """One row - the first, or the *last* - of those equal on *keys* (none: on every column)."""
    return (f"SELECT {_listed(columns)}\nFROM {q(table)}\nWHERE rowid IN (SELECT {'MAX' if last else 'MIN'}(rowid) "
            f"FROM {q(table)} GROUP BY {_listed(keys or columns)})")


#: What to do with empty cells: leave rows out (the first two), or fill the cells.
MISSING_WAYS: tuple[str, ...] = ("any", "all", "mean", "median", "previous", "next", "value")


def _blank(cell: str) -> str:
    return f"({cell} IS NULL OR {cell} = '')"


def missing(table: str, columns: Sequence[str], chosen: Sequence[str], way: str, *, value: str = "") -> str:
    """The rows without empty cells in *chosen* ("any": not one, "all": not all of them), or with those cells filled.

    Previous and next are in the table's order; a cell with none before (or
    after) it stays empty. An empty text counts as an empty cell.
    """
    if way not in MISSING_WAYS:
        raise ValueError(f"Unknown way '{way}'.")
    if not chosen:
        raise ValueError("Choose at least one column.")
    if way in ("any", "all"):
        tests = (" OR " if way == "any" else " AND ").join(_blank(q(c)) for c in chosen)
        return f"SELECT {_listed(columns)}\nFROM {q(table)}\nWHERE NOT ({tests})"
    if way == "value" and not value.strip():
        raise ValueError("Give the value to put in the empty cells.")

    def filled(column: str) -> str:
        cell = f"t.{q(column)}"
        if way == "value":
            fill = _typed(value)
        elif way == "mean":
            fill = f"(SELECT AVG(NULLIF({q(column)}, '')) FROM {q(table)})"
        elif way == "median":
            fill = (f"(SELECT AVG(v) FROM (SELECT {q(column)} AS v, ROW_NUMBER() OVER (ORDER BY {q(column)}) AS n, "
                    f"COUNT(*) OVER () AS total FROM {q(table)} WHERE NOT {_blank(q(column))}) "
                    f"WHERE n IN ((total + 1) / 2, (total + 2) / 2))")
        else:
            side, order = ("<", "DESC") if way == "previous" else (">", "ASC")
            other = f"o.{q(column)}"
            fill = (f"(SELECT {other} FROM {q(table)} AS o WHERE o.rowid {side} t.rowid AND NOT {_blank(other)} "
                    f"ORDER BY o.rowid {order} LIMIT 1)")
        done = f"CASE WHEN {_blank(cell)} THEN {fill} ELSE {cell} END"
        # The new table's column is then declared as numbers.
        return f"CAST({done} AS REAL)" if way in ("mean", "median") else done

    select = [f"{filled(c)} AS {q(c)}" if c in chosen else f"t.{q(c)}" for c in columns]
    return "SELECT " + _LIST_SEPARATOR.join(select) + f"\nFROM {q(table)} AS t\nORDER BY t.rowid"


#: What a new column holds: a formula, or a value worked out along the rows.
NEW_COLUMN_WAYS: tuple[str, ...] = ("formula", "difference", "cumulative", "moving")


def new_column(table: str, columns: Sequence[str], name: str, way: str, *, formula: str = "", column: str = "",
               groups: Sequence[str] = (), order: str = "", span: int = 3) -> str:
    """Every row with one column more: *formula*, or *column*'s difference, running total or mean of the last *span* rows.

    Along the rows in the order of *order* (none: the table's), starting
    again in each of *groups*. The moving average is empty until *span*
    values are there.
    """
    name = _new_name(name, columns)
    if way not in NEW_COLUMN_WAYS:
        raise ValueError(f"Unknown way '{way}'.")
    if way == "formula":
        if not formula.strip():
            raise ValueError("Type the formula.")
        expression = f"({formula.strip()})"
    else:
        rows = ((f"PARTITION BY {_listed(groups)} " if groups else "")
                + f"ORDER BY {q(order) + ', ' if order else ''}rowid")
        if way == "difference":
            worked = f"{q(column)} - LAG({q(column)}) OVER ({rows})"
        elif way == "cumulative":
            worked = f"SUM({q(column)}) OVER ({rows} ROWS UNBOUNDED PRECEDING)"
        else:
            if span < 2:
                raise ValueError("A moving average needs at least two rows.")
            window = f"({rows} ROWS BETWEEN {int(span) - 1} PRECEDING AND CURRENT ROW)"
            worked = f"CASE WHEN COUNT({q(column)}) OVER {window} = {int(span)} THEN AVG({q(column)}) OVER {window} END"
        expression = f"CAST({worked} AS REAL)"
    return ("SELECT " + _LIST_SEPARATOR.join([q(c) for c in columns] + [f"{expression} AS {q(name)}"])
            + f"\nFROM {q(table)}\nORDER BY rowid")


#: The rows Compare shows, of a first and a second table.
COMPARE_KINDS: tuple[str, ...] = ("first", "second", "differences", "both")


def compare(first: str, first_columns: Sequence[str], second: str, second_columns: Sequence[str],
            keys: Sequence[str] = (), *, kind: str = "differences") -> str:
    """The rows of one table with no equal row in the other, or with one ("both": the first table's).

    Equal on *keys* (none: every column both have); two empty cells are
    equal. The differences have a Source column with each row's table.
    """
    if kind not in COMPARE_KINDS:
        raise ValueError(f"Unknown comparison '{kind}'.")
    if first == second:
        raise ValueError("Choose two different tables.")
    absent = [k for k in keys if k not in second_columns]
    if absent:
        raise ValueError(f"'{second}' has no column {', '.join(absent)}.")
    keys = list(keys) or [c for c in first_columns if c in second_columns]
    if not keys:
        raise ValueError("The two tables have no column in common.")
    every = [*first_columns, *(c for c in second_columns if c not in first_columns)]
    parts = []
    for side, (table, present) in enumerate(((first, set(first_columns)), (second, set(second_columns)))):
        cells = ", ".join(q(c) if c in present else f"NULL AS {q(c)}" for c in every)
        parts.append(f"SELECT {side} AS __side, rowid AS __row, {cells} FROM {q(table)}")
    shown = {"first": list(first_columns), "second": list(second_columns), "both": list(first_columns)}.get(kind, every)
    source = ""
    if kind == "differences":
        name = "Source"
        while name.lower() in {c.lower() for c in every}:
            name += "_2"
        source = f"CASE __side WHEN 0 THEN {literal(first)} ELSE {literal(second)} END AS {q(name)}, "
    test = {"first": "__side = 0 AND __last = 0", "second": "__side = 1 AND __first = 1",
            "both": "__side = 0 AND __last = 1", "differences": "__first = __last"}[kind]
    return (f"SELECT {source}{_listed(shown)}\nFROM (SELECT *, MIN(__side) OVER same AS __first, MAX(__side) OVER same AS __last\n"
            f"      FROM ({parts[0]}\n            UNION ALL\n            {parts[1]})\n"
            f"      WINDOW same AS (PARTITION BY {_listed(keys)}))\nWHERE {test}\nORDER BY __side, __row")


def text_parts(column: str, separator: str) -> str:
    """How many parts *separator* cuts *column* into, at most, over the rows it is read on."""
    cell = f"CAST({q(column)} AS TEXT)"
    return (f"MAX((LENGTH({cell}) - LENGTH(REPLACE({cell}, {literal(separator)}, ''))) "
            f"/ LENGTH({literal(separator)})) + 1")


def split_text(table: str, columns: Sequence[str], column: str, separator: str, names: Sequence[str],
               numbers: Sequence[str] = ()) -> str:
    """*column* cut at *separator* into the columns *names*, spaces around each part left out; those in *numbers* as numbers."""
    if not separator:
        raise ValueError("Give the separator.")
    if not names:
        raise ValueError("The column has no text to split.")
    if len(names) > MAX_NEW_COLUMNS:
        raise ValueError(f"{len(names)} parts: too many columns.")
    taken = list(columns)
    for name in names:
        taken.append(_new_name(name, taken))
    # A JSON list of the parts. The separator is first made a character no text has, which JSON then
    # writes in one way: quotes and backslashes in the text stay what they are.
    parts = (f"'[' || REPLACE(json_quote(REPLACE(CAST({q(column)} AS TEXT), {literal(separator)}, char(31))), "
             f"'\\u001f', '\",\"') || ']'")
    select = [q(c) for c in columns]
    for place, name in enumerate(names):
        part = f"TRIM(json_extract(__parts, '$[{place}]'))"
        select.append((f"CAST(NULLIF({part}, '') AS NUMERIC)" if name in numbers else part) + f" AS {q(name)}")
    return ("SELECT " + _LIST_SEPARATOR.join(select)
            + f"\nFROM (SELECT *, rowid AS __row, {parts} AS __parts FROM {q(table)})\nORDER BY __row")


#: How the dates of a column are written: 2026-12-31, 31/12/2026 or 12/31/2026, with or without the time.
DATE_ORDERS: tuple[str, ...] = ("ymd", "dmy", "mdy")
#: The order of dates written in a format of the user's own, read by DATE_FUNCTION (on every project connection).
DATE_FORMAT = "format"
DATE_FUNCTION = "chartlibre_date"
MONTHS: tuple[str, ...] = ("January", "February", "March", "April", "May", "June", "July", "August", "September",
                           "October", "November", "December")
WEEKDAYS: tuple[str, ...] = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")


def _numbered(code: str) -> str:
    return f"CAST(strftime('{code}', __when) AS INTEGER)"


def _named(number: str, names: Sequence[str], first: int) -> str:
    cases = " ".join(f"WHEN {place} THEN {literal(name)}" for place, name in enumerate(names, first))
    return f"CASE {number} {cases} END"


_QUARTER = f"(({_numbered('%m')} + 2) / 3)"
#: What a date gives, by name; the names of months and days are put in by date_parts.
DATE_PARTS: dict[str, str] = {
    "year": _numbered("%Y"),
    "quarter": _QUARTER,
    "month": _numbered("%m"),
    "month_name": "",
    # ISO: the week of the year its Thursday is in.
    "week": "(CAST(strftime('%j', __when, '-3 days', 'weekday 4') AS INTEGER) - 1) / 7 + 1",
    "day": _numbered("%d"),
    "weekday": "",
    "day_of_year": _numbered("%j"),
    "hour": _numbered("%H"),
    "minute": _numbered("%M"),
    "second": _numbered("%S"),
    "year_month": "strftime('%Y-%m', __when)",
    "year_quarter": f"strftime('%Y-Q', __when) || {_QUARTER}",
    "date": "strftime('%Y-%m-%d', __when)",
    "time": "strftime('%H:%M:%S', __when)",
}


def sql_date(text: object, date_format: object) -> str | None:
    """DATE_FUNCTION: *text*, written in *date_format*, as the text SQLite reads; None when it is not written so."""
    from app.utils.import_cleaning import date_reader

    when = date_reader(str(date_format))(text)
    return None if when is None else when.isoformat(" ", "seconds")


def _dated(table: str, column: str, order: str, first: int = 0, date_format: str = "") -> str:
    """*table* with each row's date as text SQLite reads (__when: empty when the cell is no date) and its __row.

    The first 19 characters: the hour is the one written, not moved to
    Greenwich by a time zone after it. Of the *first* rows only, when given.
    """
    if order not in (*DATE_ORDERS, DATE_FORMAT):
        raise ValueError(f"Unknown date order '{order}'.")
    text = f"TRIM(CAST({q(column)} AS TEXT))"
    # The OFFSET keeps SQLite from working the date out again for every part of it.
    once = " LIMIT -1 OFFSET 0"
    source = q(table) + (f" LIMIT {int(first)} OFFSET 0" if first else once)
    if order == DATE_FORMAT:
        from app.utils.import_cleaning import date_reader

        if not date_format.strip():
            raise ValueError("Type the format of the dates, such as DD.MM.YYYY HH:mm.")
        date_reader(date_format)  # says what is wrong with it
        return (f"(SELECT *, rowid AS __row, {DATE_FUNCTION}({text}, {literal(date_format)}) AS __when FROM {source})")
    if order == "ymd":
        return (f"(SELECT *, rowid AS __row, CASE WHEN {text} GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]*' "
                f"THEN datetime(substr({text}, 1, 19)) END AS __when FROM {source})")
    # The numbers before the first two marks, the year after them and the time after it.
    day, month = ("__a", "__b") if order == "dmy" else ("__b", "__a")
    marked = f"REPLACE(REPLACE({text}, '.', '/'), '-', '/')"
    return (f"(SELECT *, CASE WHEN __text GLOB '[0-9]*/[0-9]*/[0-9][0-9][0-9][0-9]*' "
            f"AND {month} BETWEEN 1 AND 12 AND {day} BETWEEN 1 AND 31\n"
            f"        THEN datetime(printf('%s-%02d-%02d', substr(__c, 1, 4), {month}, {day}) || CASE WHEN __time = '' THEN '' "
            f"WHEN __time LIKE '_:%' THEN ' 0' || __time ELSE ' ' || __time END) END AS __when\n"
            f"  FROM (SELECT *, CAST(__c2 AS INTEGER) AS __b, substr(__c2, instr(__c2, '/') + 1) AS __c,\n"
            f"               TRIM(REPLACE(substr(__c2, instr(__c2, '/') + 5, 9), 'T', ' ')) AS __time\n"
            f"        FROM (SELECT *, CAST(__text AS INTEGER) AS __a, substr(__text, instr(__text, '/') + 1) AS __c2\n"
            f"              FROM (SELECT *, rowid AS __row, {marked} AS __text FROM {source})\n             {once}){once}){once})")


def dates_read(table: str, column: str, order: str, *, first: int = 0, date_format: str = "") -> str:
    """How many cells of *column* (of the *first* rows) are dates written in *order* (read), of how many not empty (cells)."""
    return (f"SELECT COUNT(__when) AS read, COUNT(NULLIF({q(column)}, '')) AS cells FROM "
            f"{_dated(table, column, order, first, date_format)}")


def first_date(table: str, column: str, order: str, *, date_format: str = "") -> str:
    """The first cell of *column* that is a date written in *order*, and the date and time it is read as."""
    return (f"SELECT {q(column)}, __when FROM {_dated(table, column, order, 10_000, date_format)}\n"
            "WHERE __when IS NOT NULL ORDER BY __row LIMIT 1")


def date_parts(table: str, columns: Sequence[str], column: str, parts: Sequence[str], *, order: str = "ymd",
               date_format: str = "", months: Sequence[str] = MONTHS, weekdays: Sequence[str] = WEEKDAYS) -> str:
    """Every row with a column for each of *parts* (DATE_PARTS) of the date in *column*; empty where it is no date."""
    if not parts:
        raise ValueError("Choose at least one part of the date.")
    unknown = [part for part in parts if part not in DATE_PARTS]
    if unknown:
        raise ValueError(f"Unknown part '{unknown[0]}'.")
    # SQLite's week starts on Sunday, day 0.
    named = {"month_name": _named(_numbered("%m"), months, 1),
             "weekday": _named(f"({_numbered('%w')} + 6) % 7", weekdays, 0)}
    select = [q(c) for c in columns]
    select += [f"{named.get(part) or DATE_PARTS[part]} AS {q(_new_name(f'{column}_{part}', columns))}" for part in parts]
    return "SELECT " + _LIST_SEPARATOR.join(select) + f"\nFROM {_dated(table, column, order, date_format=date_format)}\nORDER BY __row"


def select_rows(table: str, columns: Sequence[str] | None = None, rowids: Sequence[int] | None = None, *,
                marked: bool = False) -> str:
    """The rows and columns picked in a table's preview: *columns* (None: all) of the rows *rowids* (None: all), or
    with *marked* of those marked Selected, whichever they are when the query runs."""
    select = "*" if not columns else ", ".join(q(c) for c in columns)
    sql = f"SELECT {select}\nFROM {q(table)}"
    if marked:
        sql += f"\nWHERE {q('Selected')} = 1"
    elif rowids:
        sql += f"\nWHERE rowid IN ({', '.join(str(int(r)) for r in sorted(set(rowids)))})"
    return sql
