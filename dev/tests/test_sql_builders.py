"""AN-11: the Tables operations' SQL, run on SQLite and checked against hand-worked and pandas answers."""
from __future__ import annotations

import sqlite3

import numpy as np
import pandas as pd
import pytest

from app.data import sql_builders as sb


@pytest.fixture
def con() -> sqlite3.Connection:
    con = sqlite3.connect(":memory:")
    pd.DataFrame({"id": [1, 2, 3, 4], "name": ["a", "b", "c", "d"], "x": [1.0, 2.0, None, 4.0]}).to_sql(
        "left_t", con, index=False)
    pd.DataFrame({"id": [2, 3, 5], "name": ["B", "C", "E"], "score": [20, 30, 50]}).to_sql(
        "right_t", con, index=False)
    pd.DataFrame({"subject": ["s1", "s1", "s2", "s2"], "time": ["t1", "t2", "t1", "t2"],
                  "y": [1.0, 2.0, 3.0, 4.0]}).to_sql("long_t", con, index=False)
    return con


def _run(con: sqlite3.Connection, sql: str) -> pd.DataFrame:
    return pd.read_sql_query(sql, con)


@pytest.mark.parametrize("kind,ids", [("INNER", [2, 3]), ("LEFT", [1, 2, 3, 4]), ("RIGHT", [2, 3, 5]),
                                      ("FULL OUTER", [1, 2, 3, 4, 5])])
def test_join_keeps_the_rows_each_kind_promises(con, kind, ids) -> None:
    sql = sb.join("left_t", ["id", "name", "x"], "right_t", ["id", "name", "score"], [("id", "id")], kind=kind,
                  match_column=True)
    frame = _run(con, sql)
    assert sorted(frame["id"].astype(int)) == ids
    assert list(frame.columns) == ["id", "name", "x", "name_2", "score", "Match"]
    match = dict(zip(frame["id"].astype(int), frame["Match"]))
    assert match.get(2) == "Both" and match.get(1, "Left only") == "Left only" and match.get(5, "Right only") == "Right only"


def test_union_matches_columns_by_name_and_says_where_rows_came_from(con) -> None:
    frame = _run(con, sb.union({"left_t": ["id", "name", "x"], "right_t": ["id", "name", "score"]}))
    assert list(frame.columns) == ["Source", "id", "name", "x", "score"]
    assert len(frame) == 7 and frame["Source"].tolist().count("right_t") == 3
    assert frame.loc[frame["Source"] == "right_t", "x"].isna().all()


def test_stack_is_pandas_melt_in_row_order(con) -> None:
    frame = _run(con, sb.stack("left_t", ["x", "name"], ["id"], label="Column", value="Value"))
    assert len(frame) == 8
    assert frame["id"].tolist() == [1, 1, 2, 2, 3, 3, 4, 4]
    assert frame["Column"].tolist()[:2] == ["x", "name"]
    dropped = _run(con, sb.stack("left_t", ["x"], ["id"], drop_missing=True))
    assert dropped["id"].tolist() == [1, 2, 4]


def test_split_undoes_a_stack(con) -> None:
    frame = _run(con, sb.split("long_t", "time", "y", ["t1", "t2"], ["subject"]))
    expected = pd.DataFrame({"subject": ["s1", "s2"], "t1": [1.0, 3.0], "t2": [2.0, 4.0]})
    pd.testing.assert_frame_equal(frame, expected)


def test_transpose_by_a_label_column_and_by_row_number(con) -> None:
    frame = _run(con, sb.transpose("left_t", ["x", "id"], label_column="name", labels=["a", "b", "c", "d"]))
    assert list(frame.columns) == ["Label", "a", "b", "c", "d"]
    assert frame.iloc[1, 1:].tolist() == [1, 2, 3, 4]
    numbered = _run(con, sb.transpose("left_t", ["id"], rows=4))
    assert list(numbered.columns) == ["Label", "Row 1", "Row 2", "Row 3", "Row 4"]
    with pytest.raises(ValueError):
        sb.transpose("t", ["x"], label_column="g", labels=["a", "a"])


def test_recode_maps_the_values_given_and_keeps_the_rest(con) -> None:
    frame = _run(con, sb.recode("left_t", ["id", "name", "x"], "name", {"a": "first", "b": "2"},
                                new_column="name_recoded"))
    assert frame["name_recoded"].tolist() == ["first", 2, "c", "d"]
    in_place = _run(con, sb.recode("left_t", ["id", "name", "x"], "id", {"1": "10"}))
    assert in_place["id"].tolist() == [10, 2, 3, 4]


def test_bins_close_on_the_left_and_keep_the_maximum(con) -> None:
    cuts = sb.bin_edges(np.array([1.0, 2.0, 4.0]), "equal width", 3)
    np.testing.assert_allclose(cuts, [1, 2, 3, 4])
    frame = _run(con, sb.bin_column("left_t", ["id", "x"], "x", cuts, new_column="x_bin"))
    assert [v if isinstance(v, str) else None for v in frame["x_bin"]] == ["[1, 2)", "[2, 3)", None, "[3, 4]"]
    numbered = _run(con, sb.bin_column("left_t", ["x"], "x", cuts, new_column="b", style="numbers"))
    assert numbered["b"].tolist()[:2] == [1, 2]
    assert len(sb.bin_edges(np.arange(100.0), "quantiles", 4)) == 5


def test_names_and_text_are_quoted(con) -> None:
    pd.DataFrame({"a b": ["it's"]}).to_sql('odd "t"', con, index=False)
    frame = _run(con, sb.recode('odd "t"', ["a b"], "a b", {"it's": "ok"}))
    assert frame["a b"].tolist() == ["ok"]


def test_split_without_groups_lines_the_values_up_by_order(con) -> None:
    frame = _run(con, sb.split("long_t", "time", "y", ["t1", "t2"], []))
    pd.testing.assert_frame_equal(frame, pd.DataFrame({"t1": [1.0, 3.0], "t2": [2.0, 4.0]}))


def test_every_table_operation_writes_sql_that_runs(qapp, repo) -> None:
    from app.dialogs.query_builder_dialog import QueryBuilderDialog

    repo.import_dataframe(pd.DataFrame({"g": ["a", "b", "a", "b"], "t": ["x", "x", "y", "y"], "v": [1.0, 2.0, 3.0, 4.0]}),
                          table_name="facts", normalize_columns=False)
    repo.import_dataframe(pd.DataFrame({"g": ["a", "b"], "label": ["first", "second"]}), table_name="names",
                          normalize_columns=False)
    dialog = QueryBuilderDialog(repo)
    try:
        for key, roles in {"select": {}, "join": {}, "union": {}, "stack": None,
                           "split": {"label": ["t"], "value": ["v"], "groups": ["g"]}, "transpose": None,
                           "recode": {"column": ["g"]}, "bin": {"column": ["v"]}, "group": None, "sample": {"groups": ["g"]}}.items():
            dialog.set_operation(key)
            form = dialog.form(key)
            form.set_table("facts")
            if roles:
                form.roles.set_casting(roles)
            if key == "recode":
                form.mapping.item(0, 1).setText("A")
            assert dialog.preview(), (key, dialog._status.text())
            assert dialog._result_view.model().rowCount() > 0, key
            if key == "group":
                grouped = dialog.sql
        assert repo.create_table_from_query("grouped", grouped) == "grouped"
        assert len(repo.query_df('SELECT * FROM "grouped"')) == 1
        with pytest.raises(ValueError):
            repo.create_table_from_query("grouped", grouped)
    finally:
        dialog.close()


def test_select_writes_columns_a_test_and_an_order() -> None:
    assert sb.select("t") == 'SELECT *\nFROM "t"'
    sql = sb.select("t", ["a", "b"], where=[("", "a", ">=", "2.5")], order=("b", True))
    assert sql == 'SELECT "a", "b"\nFROM "t"\nWHERE "a" >= 2.5\nORDER BY "b" DESC'
    assert sb.select("t", where=[("", "name", "=", "O'Hara")]).endswith("WHERE \"name\" = 'O''Hara'")
    assert sb.select("t", where=[("", "a", "IS NULL", "ignored")]).endswith('WHERE "a" IS NULL')


def test_a_random_sample_draws_that_many_rows_of_each_group(con) -> None:
    whole = _run(con, 'SELECT * FROM "long_t"')
    drawn = _run(con, sb.sample("long_t", ["time", "y"], 2))
    assert len(drawn) == 2 and set(drawn["y"]) <= set(whole["y"])
    each = _run(con, sb.sample("long_t", ["time", "y"], 1, ["time"]))
    assert sorted(each["time"]) == sorted(whole["time"].unique())


@pytest.fixture
def rows(con) -> pd.DataFrame:
    frame = pd.DataFrame({"g": ["a", "b", "a", "b", "a", "a"], "x": [3.0, 1.0, None, 1.0, 5.0, 2.0],
                          "s": ["p", "", "q", "", None, "p"]})
    frame.to_sql("t", con, index=False)
    return frame


COLUMNS = ["g", "x", "s"]


def test_sort_and_top_are_pandas_with_empty_values_last(con, rows) -> None:
    frame = _run(con, sb.sort("t", COLUMNS, [("g", True), ("x", False)]))
    expected = rows.sort_values(["g", "x"], ascending=[False, True], kind="stable", na_position="last")
    assert frame["x"].fillna(-1).tolist() == expected["x"].fillna(-1).tolist()
    assert _run(con, sb.top("t", COLUMNS, "x", 2))["x"].tolist() == [5, 3]
    assert _run(con, sb.top("t", COLUMNS, "x", 2, groups=["g"]))["x"].tolist() == [5, 3, 1, 1]
    assert _run(con, sb.top("t", COLUMNS, "x", 1, lowest=True, groups=["g"]))["x"].tolist() == [2, 1]


def test_duplicates_leave_the_first_or_the_last(con, rows) -> None:
    assert len(_run(con, sb.unique("t", COLUMNS))) == len(rows.drop_duplicates()) == 5
    assert _run(con, sb.unique("t", COLUMNS, ["g"]))["x"].tolist() == [3, 1]
    assert _run(con, sb.unique("t", COLUMNS, ["g"], last=True))["x"].tolist() == [1, 2]


def test_missing_values_are_left_out_or_filled_as_pandas_does(con, rows) -> None:
    def x(way: str, **options: str) -> list[float]:
        return _run(con, sb.missing("t", COLUMNS, ["x"], way, **options))["x"].tolist()

    assert len(_run(con, sb.missing("t", COLUMNS, COLUMNS, "any"))) == 2  # an empty text is an empty cell
    assert len(_run(con, sb.missing("t", COLUMNS, ["x", "s"], "all"))) == 6
    assert len(x("any")) == 5
    np.testing.assert_allclose(x("mean"), rows["x"].fillna(rows["x"].mean()))
    np.testing.assert_allclose(x("median"), rows["x"].fillna(rows["x"].median()))
    assert x("previous") == rows["x"].ffill().tolist() and x("next") == rows["x"].bfill().tolist()
    assert x("value", value="9")[2] == 9
    assert _run(con, sb.missing("t", COLUMNS, ["s"], "previous"))["s"].tolist() == ["p", "p", "q", "q", "q", "p"]


def test_a_new_column_runs_along_the_rows_as_pandas_does(con, rows) -> None:
    def made(way: str, **options) -> pd.Series:
        return _run(con, sb.new_column("t", COLUMNS, "new", way, **options))["new"].astype(float)

    same = lambda a, b: np.testing.assert_allclose(a, b.astype(float))  # noqa: E731
    same(made("formula", formula='"x" * 2'), rows["x"] * 2)
    same(made("difference", column="x"), rows["x"].diff())
    same(made("difference", column="x", groups=["g"]), rows.groupby("g")["x"].diff())
    same(made("moving", column="x", span=2), rows["x"].rolling(2).mean())
    same(made("cumulative", column="x", groups=["g"]), rows["x"].fillna(0).groupby(rows["g"]).cumsum())
    ordered = rows.dropna(subset="x").sort_values("x", kind="stable")["x"].cumsum().reindex(rows.index)
    same(made("cumulative", column="x", order="x").drop(2), ordered.drop(2))
    with pytest.raises(ValueError):
        sb.new_column("t", COLUMNS, "X", "formula", formula="1")


def test_compare_finds_the_rows_of_one_table_only(con) -> None:
    pd.DataFrame({"k": [1, 2, None, 4], "v": ["a", "b", "c", "d"]}).to_sql("one", con, index=False)
    pd.DataFrame({"k": [2, None, 1, 6], "v": ["b", "c", "z", "f"], "w": [1, 2, 3, 4]}).to_sql("two", con, index=False)
    a, b = ("one", ["k", "v"]), ("two", ["k", "v", "w"])
    assert _run(con, sb.compare(*a, *b, kind="first"))["v"].tolist() == ["a", "d"]
    assert _run(con, sb.compare(*a, *b, kind="second"))["w"].tolist() == [3, 4]
    assert _run(con, sb.compare(*a, *b, kind="both"))["v"].tolist() == ["b", "c"]
    both = _run(con, sb.compare(*a, *b))
    assert both["Source"].tolist() == ["one", "one", "two", "two"] and list(both.columns) == ["Source", "k", "v", "w"]
    assert _run(con, sb.compare(*a, *b, ["k"], kind="first"))["v"].tolist() == ["d"]
    with pytest.raises(ValueError):
        sb.compare("one", ["k"], "one", ["k"])


@pytest.mark.parametrize("separator", ["-", "--", "n", '"', "\\", "'", ",", "%"])
def test_split_text_cuts_at_any_separator(con, separator: str) -> None:
    texts = [separator.join(["L1", "3", ' say "x"\\y\n '.replace(separator, "")]), "L2", None, ""]
    pd.DataFrame({"c": texts}).to_sql("texts", con, index=False)
    count = con.execute(f'SELECT {sb.text_parts("c", separator)} FROM "texts"').fetchone()[0]
    assert count == 3
    frame = _run(con, sb.split_text("texts", ["c"], "c", separator, ["lot", "wafer", "die"], ["wafer"]))
    assert frame["lot"].fillna("none").tolist() == ["L1", "L2", "none", ""]
    assert frame["wafer"].tolist()[0] == 3 and frame["wafer"].isna().sum() == 3
    assert frame["die"][0].strip() == texts[0].split(separator)[2].strip()


@pytest.mark.parametrize("order,pattern", [("ymd", "%Y-%m-%d %H:%M:%S"), ("ymd", "%Y-%m-%dT%H:%M:%S+02:00"),
                                           ("dmy", "%d/%m/%Y %H:%M"), ("dmy", "%d.%m.%Y"), ("mdy", "%m-%d-%Y %H:%M:%S")])
def test_date_parts_are_pandas(con, order: str, pattern: str) -> None:
    when = pd.Series(pd.date_range("2019-12-25 23:05", "2027-01-08", freq="37h13min"))
    texts = when.dt.strftime(pattern)
    pd.DataFrame({"d": [*texts, None, "soon", "12", ""]}).to_sql("dates", con, index=False)
    count = _run(con, sb.dates_read("dates", "d", order)).iloc[0]
    assert (count["read"], count["cells"]) == (len(when), len(when) + 2)
    frame = _run(con, sb.date_parts("dates", ["d"], "d", list(sb.DATE_PARTS), order=order))
    assert frame.iloc[len(when):, 1:].isna().all(axis=None)
    frame = frame.iloc[:len(when)]
    read = pd.to_datetime(texts.str.replace("+02:00", ""), format=pattern.replace("+02:00", ""))
    expected = {"year": read.dt.year, "quarter": read.dt.quarter, "month": read.dt.month, "month_name": read.dt.month_name(),
                "week": read.dt.isocalendar().week, "day": read.dt.day, "weekday": read.dt.day_name(),
                "day_of_year": read.dt.dayofyear, "hour": read.dt.hour, "minute": read.dt.minute, "second": read.dt.second,
                "year_month": read.dt.strftime("%Y-%m"), "year_quarter": read.dt.year.astype(str) + "-Q" + read.dt.quarter.astype(str),
                "date": read.dt.strftime("%Y-%m-%d"), "time": read.dt.strftime("%H:%M:%S")}
    assert set(expected) == set(sb.DATE_PARTS)
    for part, values in expected.items():
        assert frame[f"d_{part}"].tolist() == values.tolist(), part


def test_a_date_with_one_digit_days_and_hours_is_read(con) -> None:
    pd.DataFrame({"d": ["1/2/2026 9:05", "31/12/2026 23:59", "31/13/2026"]}).to_sql("dates", con, index=False)
    frame = _run(con, sb.date_parts("dates", ["d"], "d", ["date", "hour"], order="dmy"))
    assert frame["d_date"].tolist()[:2] == ["2026-02-01", "2026-12-31"] and frame["d_hour"].tolist()[:2] == [9, 23]
    assert pd.isna(frame["d_date"][2])


@pytest.mark.parametrize("written,date_format,read", [
    ("31.12.26 14:05", "DD.MM.YY HH:mm", "2026-12-31 14:05:00"), ("20261231", "YYYYMMDD", "2026-12-31 00:00:00"),
    ("5 March 2026", "D MMMM YYYY", "2026-03-05 00:00:00"), ("Thu 31-Dec-2026", "ddd DD-MMM-YYYY", "2026-12-31 00:00:00"),
    ("12/31/2026 02:05 PM", "MM/DD/YYYY hh:mm A", "2026-12-31 14:05:00"), ("12/31/2026 12:05 am", "%m/%d/%Y %I:%M %p", "2026-12-31 00:05:00"),
    ("31.02.2026", "DD.MM.YYYY", None), ("31.12.2026 x", "DD.MM.YYYY", None), (None, "DD.MM.YYYY", None)])
def test_a_date_in_a_format_of_ones_own(con, written, date_format: str, read) -> None:
    con.create_function(sb.DATE_FUNCTION, 2, sb.sql_date, deterministic=True)
    con.execute('CREATE TABLE "dates" ("d" TEXT)')
    con.execute('INSERT INTO "dates" VALUES (?)', (written,))
    first = _run(con, sb.first_date("dates", "d", sb.DATE_FORMAT, date_format=date_format))
    assert first["__when"].tolist() == ([read] if read else [])
    year = _run(con, sb.date_parts("dates", ["d"], "d", ["year"], order=sb.DATE_FORMAT, date_format=date_format))["d_year"][0]
    assert year == 2026 if read else pd.isna(year)


@pytest.mark.parametrize("date_format", ["", "DD/MM", "%Y %Q", "YYYY YYYY"])
def test_a_format_that_cannot_be_read_says_so(date_format: str) -> None:
    with pytest.raises(ValueError, match="format"):
        sb.dates_read("dates", "d", sb.DATE_FORMAT, date_format=date_format)


def test_month_names_are_read_in_this_computers_language_and_in_english(monkeypatch) -> None:
    import locale

    from PySide6.QtCore import QLocale

    from app.utils import import_cleaning as ic

    monkeypatch.setattr(QLocale, "system", staticmethod(lambda: QLocale("it_IT")))
    ic.date_reader.cache_clear()
    before = locale.setlocale(locale.LC_TIME)
    try:
        try:
            locale.setlocale(locale.LC_TIME, "it_IT.UTF-8")  # as Qt leaves it on an Italian computer
        except locale.Error:
            pass
        texts = pd.Series(["31 dicembre 2026", "31 December 2026", "31 dic 2026", None, "31 smarch 2026"])
        assert ic.parse_dates(texts, ic.FORMAT, "DD MMMM YYYY").notna().tolist() == [True, True, True, False, False]
        assert ic.date_reader("dddd D MMM YYYY")("mar 3 mar 2026").isoformat() == "2026-03-03T00:00:00"
        assert ic.local_date_order() == ic.DAY_FIRST
    finally:
        locale.setlocale(locale.LC_TIME, before)
        ic.date_reader.cache_clear()


@pytest.mark.parametrize("joins", [a + b for a in (("AND",), ("OR",), ("XOR",)) for b in ((), ("AND",), ("OR",), ("XOR",))])
def test_conditions_are_joined_from_the_top_down(con, joins: tuple[str, ...]) -> None:
    import operator

    cells = [(a, b, c) for a in (0, 1, None) for b in (0, 1, None) for c in (0, 1, None)]
    pd.DataFrame(cells, columns=["a", "b", "c"], dtype=object).to_sql("logic", con, index=False,
                                                                      dtype=dict.fromkeys("abc", "INTEGER"))
    tests = [(join, column, "=", "1") for join, column in zip(("AND", *joins), "abc")]
    kept = _run(con, sb.select("logic", ["a", "b", "c"], where=tests))
    how = {"AND": operator.and_, "OR": operator.or_, "XOR": operator.xor}
    expected = 0
    for row in cells:
        held = row[0] == 1
        for join, cell in zip(joins, row[1:]):
            held = how[join](held, cell == 1)
        expected += held
    assert len(kept) == expected


def test_conditions_take_only_the_known_joins() -> None:
    with pytest.raises(ValueError):
        sb.select("t", where=[("", "a", "=", "1"), ("; DROP", "b", "=", "1")])
