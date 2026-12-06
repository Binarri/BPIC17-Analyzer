import pandas as pd

from modules.alpha_miner import discover_alpha


def create_test_log():
    return pd.DataFrame(
        {
            "case:concept:name": ["1", "1", "2", "2"],
            "concept:name": ["A", "B", "A", "B"],
            "time:timestamp": pd.to_datetime(
                [
                    "2026-01-01",
                    "2026-01-02",
                    "2026-01-01",
                    "2026-01-02",
                ]
            ),
        }
    )


def test_discover_alpha():
    dataframe = create_test_log()

    result = discover_alpha(dataframe)

    assert result["algorithm"] == "Alpha Miner"
    assert result["total_cases"] == 2
    assert result["total_events"] == 4
    assert result["parameters"] == "Default"
    assert result["net"] is not None
    assert result["initial_marking"] is not None
    assert result["final_marking"] is not None
    assert result["pm4py_version"] is not None
    assert result["discovery_time"] >= 0


def test_discover_alpha_empty_log():
    dataframe = pd.DataFrame()

    try:
        discover_alpha(dataframe)
        assert False
    except ValueError:
        assert True

def test_discover_alpha_tidak_mengubah_dataframe_input():
    dataframe = create_test_log()
    before = list(dataframe.columns)
    discover_alpha(dataframe)
    assert list(dataframe.columns) == before
