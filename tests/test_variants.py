import pandas as pd

from modules.variants import analyze_variants


def make_log():
    df = pd.DataFrame([
        ("C1", "A", "2026-01-01"),
        ("C1", "B", "2026-01-03"),
        ("C2", "A", "2026-01-01"),
        ("C2", "B", "2026-01-02"),
        ("C3", "A", "2026-01-01"),
        ("C3", "C", "2026-01-02"),
    ], columns=["case:concept:name", "concept:name", "time:timestamp"])
    df["time:timestamp"] = pd.to_datetime(df["time:timestamp"], utc=True)
    return df


def test_analyze_variants_counts_and_order():
    res = analyze_variants(make_log())
    assert len(res) == 2
    assert res.iloc[0]["Variant"] == "Variant 1"
    assert res.iloc[0]["Cases"] == 2
    assert res.iloc[0]["Trace"] == "A → B"
    assert res.iloc[0]["Avg Duration (Days)"] == 1.5
    assert res.iloc[1]["Cases"] == 1
    assert res.iloc[1]["Trace"] == "A → C"


def test_analyze_variants_empty():
    res = analyze_variants(pd.DataFrame())
    assert res.empty