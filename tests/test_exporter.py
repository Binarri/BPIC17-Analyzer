import pandas as pd
import pytest

from modules.exporter import export_filtered_csv, export_filtered_xes


def make_log():
    df = pd.DataFrame([
        ("C1", "A", "2026-01-01 10:00:00"),
        ("C1", "B", "2026-01-01 12:00:00"),
    ], columns=["case:concept:name", "concept:name", "time:timestamp"])
    df["time:timestamp"] = pd.to_datetime(df["time:timestamp"], utc=True)
    return df


def test_export_filtered_csv(tmp_path):
    out = tmp_path / "out.csv"
    export_filtered_csv(make_log(), str(out))
    assert out.exists()
    loaded = pd.read_csv(out)
    assert len(loaded) == 2


def test_export_filtered_xes(tmp_path):
    out = tmp_path / "out.xes"
    export_filtered_xes(make_log(), str(out))
    assert out.exists()
    assert out.stat().st_size > 0


def test_export_empty_raises(tmp_path):
    with pytest.raises(ValueError):
        export_filtered_csv(pd.DataFrame(), str(tmp_path / "empty.csv"))
    with pytest.raises(ValueError):
        export_filtered_xes(pd.DataFrame(), str(tmp_path / "empty.xes"))