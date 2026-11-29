import pandas as pd

from modules.alpha_miner import discover_alpha
from modules.soundness import check_soundness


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


def test_check_soundness():
    dataframe = create_test_log()

    discovery = discover_alpha(dataframe)

    result = check_soundness(
        discovery["net"],
        discovery["initial_marking"],
        discovery["final_marking"],
    )

    assert result["status"] == "Sound"
    assert result["is_sound"] is True
    assert len(result["diagnostics"]) > 0


def test_check_soundness_missing_net():
    result = check_soundness(
        None,
        None,
        None,
    )

    assert result["status"] == "N/A"
    assert result["is_sound"] is None
    assert len(result["diagnostics"]) > 0