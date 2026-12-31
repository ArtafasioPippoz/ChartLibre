"""Unused generated tables: kept while their analysis is in the project, fixed by Optimize and on closing after."""
import pandas as pd


def _operation(repo, table: str, **where: int) -> None:
    repo.record_operation(operation="Fit", dialog="d", parameters={}, entries={}, sources=[],
                          results=[{"table": table}, dict(where)] if where else [{"table": table}], app_version="0")


def test_a_generated_table_goes_with_the_figure_of_its_analysis(repo):
    for name in ("_charted", "_coefficients", "_on_axis", "_alone", "_stray", "data"):
        repo.import_dataframe(pd.DataFrame({"a": [1, 2]}), table_name=name, normalize_columns=False)
    figure = int(repo.create_figure_descriptor(name="F"))
    other = int(repo.create_figure_descriptor(name="Other"))
    axis = {"axis_index": 0, "chart_type": "Scatter Plot", "title": "t", "x_label": "x", "y_label": "y", "options": {}}
    first = int(repo.create_axis_descriptor(figure_id=figure, **axis))
    second = int(repo.create_axis_descriptor(figure_id=other, **axis))
    repo.create_series_descriptor(axis_id=second, series_index=0, name="s", sql_query='SELECT a AS x FROM "_charted"',
                                  roles={"x": "x"}, style={})
    _operation(repo, "_charted", figure=figure)
    _operation(repo, "_coefficients", figure=figure)
    _operation(repo, "_on_axis", axis_id=first)
    _operation(repo, "_alone")
    # No operation wrote _stray: a Preview's. The rest are results, charted or not.
    assert repo.check_database().leftover_tables == ["table '_stray' is no longer used"]

    repo._con.execute("DELETE FROM __axis_descriptors__ WHERE id = ?", (first,))
    repo._con.execute("DELETE FROM __figure_descriptors__ WHERE id = ?", (figure,))
    repo._con.commit()
    assert repo.check_database().leftover_tables == [
        f"table '{name}' is no longer used" for name in ("_coefficients", "_on_axis", "_stray")]
    repo.repair_database()
    assert set(repo.list_table_names()) == {"_charted", "_alone", "data"}
    repo.undo_last()
    assert "_coefficients" in repo.list_table_names()
