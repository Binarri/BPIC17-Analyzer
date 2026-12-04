import pandas as pd

from modules.filtering import apply_filters, get_filter_bounds


def make_log():
    df = pd.DataFrame([
        ("C1", "O_Create", "2026-01-01 10:00:00", "R1"),
        ("C1", "O_Cancelled", "2026-01-02 10:00:00", "R1"),
        ("C1", "O_Accepted", "2026-01-03 10:00:00", "R2"),
        ("C2", "O_Create", "2026-01-05 10:00:00", "R2"),
        ("C2", "O_Cancelled", "2026-01-06 10:00:00", "R2"),
        ("C3", "O_Create", "2026-01-10 10:00:00", "R1"),
        ("C3", "O_Refused", "2026-01-10 12:00:00", "R1"),
    ], columns=["case:concept:name", "concept:name", "time:timestamp", "org:resource"])
    df["time:timestamp"] = pd.to_datetime(df["time:timestamp"], utc=True)
    return df


def test_get_filter_bounds():
    df = make_log()
    bounds = get_filter_bounds(df)
    assert bounds["min_date"] == pd.Timestamp("2026-01-01 10:00:00", tz="UTC")
    assert bounds["max_date"] == pd.Timestamp("2026-01-10 12:00:00", tz="UTC")
    assert bounds["activities"] == ["O_Accepted", "O_Cancelled", "O_Create", "O_Refused"]
    assert bounds["resources"] == ["R1", "R2"]


def test_filter_timeframe():
    df = make_log()
    res = apply_filters(df, start_date="2026-01-05 00:00:00", end_date="2026-01-07 00:00:00")
    assert res["case:concept:name"].unique().tolist() == ["C2"]


def test_filter_contains_and_ends_with():
    df = make_log()
    contains = apply_filters(df, contains_activity="O_Accepted")
    assert contains["case:concept:name"].unique().tolist() == ["C1"]

    ends = apply_filters(df, ends_with_activity="O_Cancelled")
    assert ends["case:concept:name"].unique().tolist() == ["C2"]


def test_filter_eventually_follows():
    df = make_log()
    res = apply_filters(df, follows_from="O_Cancelled", follows_to="O_Accepted")
    assert res["case:concept:name"].unique().tolist() == ["C1"]


def test_filter_duration_days():
    df = make_log()
    # C1 = 2 hari, C2 = 1 hari, C3 = 0.08 hari
    res = apply_filters(df, min_duration_days=1.5)
    assert res["case:concept:name"].unique().tolist() == ["C1"]