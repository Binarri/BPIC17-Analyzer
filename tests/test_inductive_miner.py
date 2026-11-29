import pandas as pd
import pytest

from modules.inductive_miner import discover_inductive


def create_test_log():
    return pd.DataFrame({
        "case:concept:name": ["1", "1", "2", "2"],
        "concept:name": ["A", "B", "A", "B"],
        "time:timestamp": pd.to_datetime([
            "2026-01-01", "2026-01-02",
            "2026-01-01", "2026-01-02",
        ]),
    })


def test_discover_inductive_returns_petri_net_and_metadata():
    result = discover_inductive(create_test_log())
    assert result["algorithm"] == "Inductive Miner"
    assert result["total_cases"] == 2
    assert result["total_events"] == 4
    assert result["parameters"]["noise_threshold"] == 0.0
    assert result["net"] is not None
    assert result["initial_marking"] is not None
    assert result["final_marking"] is not None
    assert result["discovery_time"] >= 0


def test_discover_inductive_rejects_empty_log():
    with pytest.raises(ValueError):
        discover_inductive(pd.DataFrame())


def test_discover_inductive_rejects_missing_required_columns():
    dataframe = pd.DataFrame({
        "case:concept:name": ["1"],
        "concept:name": ["A"],
    })
    with pytest.raises(ValueError):
        discover_inductive(dataframe)
