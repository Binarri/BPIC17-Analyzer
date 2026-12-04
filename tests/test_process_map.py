from pathlib import Path
import pandas as pd
import pytest

from modules.process_map import generate_dfg_image


def make_log():
    df = pd.DataFrame([
        ("C1", "A", "2026-01-01 10:00:00"),
        ("C1", "B", "2026-01-01 12:00:00"),
        ("C2", "A", "2026-01-02 10:00:00"),
        ("C2", "B", "2026-01-02 11:00:00"),
    ], columns=["case:concept:name", "concept:name", "time:timestamp"])
    df["time:timestamp"] = pd.to_datetime(df["time:timestamp"], utc=True)
    return df


def test_generate_dfg_frequency_and_performance():
    df = make_log()
    freq_path = generate_dfg_image(df, mode="frequency")
    perf_path = generate_dfg_image(df, mode="performance")
    assert Path(freq_path).exists()
    assert Path(perf_path).exists()


def test_generate_dfg_empty_raises():
    with pytest.raises(ValueError):
        generate_dfg_image(pd.DataFrame())