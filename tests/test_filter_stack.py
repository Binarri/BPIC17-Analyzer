import pandas as pd
import pytest

from modules.filter_stack import (
    apply_filter,
    apply_filter_stack,
    describe_filter,
    variant_table,
)

CASE, ACT, TS = "case:concept:name", "concept:name", "time:timestamp"


def make_log():
    rows = [
        # case, activity, day, resource
        ("1", "a", 1, "u1"), ("1", "b", 2, "u2"), ("1", "c", 3, "u1"),
        ("2", "a", 1, "u1"), ("2", "c", 2, "u3"), ("2", "b", 9, "u2"),
        ("3", "x", 5, "u3"), ("3", "a", 6, "u1"), ("3", "b", 7, "u2"), ("3", "c", 8, "u1"),
        ("4", "a", 1, "u1"), ("4", "b", 2, "u2"), ("4", "c", 3, "u1"),
    ]
    df = pd.DataFrame(rows, columns=[CASE, ACT, "day", "org:resource"])
    df[TS] = pd.Timestamp("2026-01-01", tz="UTC") + pd.to_timedelta(df["day"] - 1, unit="D")
    return df.drop(columns="day")


def cases(df):
    return sorted(df[CASE].unique())


@pytest.mark.parametrize("mode,expected", [
    ("contained", ["1", "4"]),          # seluruh case di 1–3 Jan
    ("intersecting", ["1", "2", "4"]),  # ada event di 1–3 Jan
    ("started", ["1", "2", "4"]),       # mulai di 1–3 Jan
    ("completed", ["1", "4"]),          # selesai di 1–3 Jan
])
def test_timeframe_mode_level_case(mode, expected):
    out = apply_filter(make_log(), {"type": "timeframe", "start": "2026-01-01", "end": "2026-01-03 23:59", "mode": mode})
    assert cases(out) == expected


def test_timeframe_trim_memotong_event():
    out = apply_filter(make_log(), {"type": "timeframe", "start": "2026-01-01", "end": "2026-01-02 23:59", "mode": "trim"})
    assert len(out) == 6 and cases(out) == ["1", "2", "4"]


def test_performance_durasi_dan_jumlah_event():
    df = make_log()
    assert cases(apply_filter(df, {"type": "performance", "metric": "duration_days", "min": 5})) == ["2"]
    assert cases(apply_filter(df, {"type": "performance", "metric": "events", "min": 4})) == ["3"]


def test_endpoints_discard_dan_trim():
    df = make_log()
    out = apply_filter(df, {"type": "endpoints", "start_activities": ["a"], "end_activities": ["c"], "mode": "discard"})
    assert cases(out) == ["1", "4"]
    trimmed = apply_filter(df, {"type": "endpoints", "start_activities": ["a"], "end_activities": ["c"], "mode": "trim"})
    case3 = trimmed[trimmed[CASE] == "3"][ACT].tolist()
    assert case3 == ["a", "b", "c"]                     # 'x' sebelum 'a' dipotong
    assert trimmed[trimmed[CASE] == "2"][ACT].tolist() == ["a", "c"]  # 'b' setelah 'c' terakhir dipotong


def test_attribute_empat_mode_dan_kolom_bebas():
    df = make_log()
    assert set(apply_filter(df, {"type": "attribute", "column": ACT, "values": ["a"], "mode": "keep_events"})[ACT]) == {"a"}
    assert "x" not in set(apply_filter(df, {"type": "attribute", "column": ACT, "values": ["x"], "mode": "remove_events"})[ACT])
    assert cases(apply_filter(df, {"type": "attribute", "column": "org:resource", "values": ["u3"], "mode": "mandatory"})) == ["2", "3"]
    assert cases(apply_filter(df, {"type": "attribute", "column": "org:resource", "values": ["u3"], "mode": "forbidden"})) == ["1", "4"]
    with pytest.raises(ValueError, match="tidak ada"):
        apply_filter(df, {"type": "attribute", "column": "tidak_ada", "values": ["1"]})


def test_variation_top_n_min_cases_selected():
    df = make_log()
    table = variant_table(df)
    assert table.iloc[0]["Trace"] == "a → b → c" and table.iloc[0]["Cases"] == 2
    assert cases(apply_filter(df, {"type": "variation", "mode": "top_n", "n": 1})) == ["1", "4"]
    assert cases(apply_filter(df, {"type": "variation", "mode": "min_cases", "min_cases": 2})) == ["1", "4"]
    assert cases(apply_filter(df, {"type": "variation", "mode": "selected", "selected": ["a → c → b"]})) == ["2"]


def test_follower_directly_eventually_dan_never():
    df = make_log()
    assert cases(apply_filter(df, {"type": "follower", "source": "a", "target": "c", "relation": "directly"})) == ["2"]
    assert cases(apply_filter(df, {"type": "follower", "source": "a", "target": "c", "relation": "eventually"})) == ["1", "2", "3", "4"]
    assert cases(apply_filter(df, {"type": "follower", "source": "c", "target": "b", "relation": "eventually"})) == ["2"]
    never = apply_filter(df, {"type": "follower", "source": "c", "target": "b", "relation": "eventually", "keep": False})
    assert cases(never) == ["1", "3", "4"]


def test_stack_mencatat_sisa_case_per_langkah():
    filters = [
        {"type": "attribute", "column": "org:resource", "values": ["u3"], "mode": "forbidden"},
        {"type": "performance", "metric": "events", "max": 3},
    ]
    out, steps = apply_filter_stack(make_log(), filters)
    assert cases(out) == ["1", "4"]
    assert [s["cases"] for s in steps] == [2, 2]
    assert steps[0]["case_pct"] == 50.0
    assert all(s["label"] for s in steps)


def test_describe_dan_jenis_tidak_dikenal():
    assert "Follower" in describe_filter({"type": "follower", "source": "a", "target": "b"})
    with pytest.raises(ValueError, match="tidak dikenal"):
        apply_filter(make_log(), {"type": "sihir"})
