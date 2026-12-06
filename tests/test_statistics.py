import pandas as pd
import pytest

from modules.statistics import (
    active_cases_over_time,
    activity_table,
    attribute_columns,
    attribute_table,
    case_table,
    events_over_time,
    overview_stats,
    resource_table,
)

CASE, ACT, TS, RES = "case:concept:name", "concept:name", "time:timestamp", "org:resource"


def make_log():
    rows = [
        ("1", "a", "2026-01-01", "u1", "gold"), ("1", "b", "2026-01-03", "u2", "gold"),
        ("2", "a", "2026-01-02", "u1", "silver"), ("2", "b", "2026-01-02", "u1", "silver"),
        ("2", "c", "2026-01-06", None, "silver"),
        ("3", "a", "2026-01-05", "u2", "gold"), ("3", "b", "2026-01-06", "u2", "gold"),
    ]
    df = pd.DataFrame(rows, columns=[CASE, ACT, TS, RES, "tier"])
    df[TS] = pd.to_datetime(df[TS], utc=True)
    return df


def test_case_table_durasi_dan_varian():
    table = case_table(make_log()).set_index("case")
    assert table.loc["1", "duration_days"] == pytest.approx(2.0)
    assert table.loc["2", "events"] == 3
    assert table.loc["1", "variant"] == 1 and table.loc["3", "variant"] == 1   # a → b paling sering
    assert table.loc["2", "variant"] == 2


def test_overview_stats():
    stats = overview_stats(make_log())
    assert stats["cases"] == 3 and stats["events"] == 7 and stats["activities"] == 3
    assert stats["variants"] == 2 and stats["resources"] == 2
    assert stats["max_duration_days"] == pytest.approx(4.0)
    assert stats["mean_events_per_case"] == pytest.approx(7 / 3)


def test_events_dan_case_aktif_per_hari():
    df = make_log()
    events = events_over_time(df, "D")
    assert int(events.sum()) == 7 and int(events.max()) == 2
    active = active_cases_over_time(df, "D")
    by_day = {str(k): v for k, v in active.items()}
    assert by_day["2026-01-02"] == 2       # case 1 dan 2 berjalan
    assert by_day["2026-01-05"] == 2       # case 2 dan 3
    assert by_day["2026-01-06"] == 2


def test_activity_table():
    table = activity_table(make_log()).set_index("activity")
    assert table.loc["a", "frequency"] == 3 and table.loc["a", "case_pct"] == pytest.approx(100.0)
    assert table.loc["c", "cases"] == 1
    assert table["relative_pct"].sum() == pytest.approx(100.0)


def test_resource_table_mengabaikan_resource_kosong():
    table = resource_table(make_log()).set_index("resource")
    assert set(table.index) == {"u1", "u2"}
    assert table.loc["u1", "frequency"] == 3 and table.loc["u1", "top_activity"] == "a"
    log_tanpa_resource = make_log().drop(columns=RES)
    assert resource_table(log_tanpa_resource).empty


def test_attribute_umum():
    df = make_log()
    assert "tier" in attribute_columns(df)
    table = attribute_table(df, "tier").set_index("value")
    assert table.loc["gold", "frequency"] == 4 and table.loc["gold", "cases"] == 2
    with pytest.raises(ValueError):
        attribute_table(df, "tidak_ada")
