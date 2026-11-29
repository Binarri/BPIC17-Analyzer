import pandas as pd

from modules.alpha_miner import discover_alpha
from modules.soundness import check_soundness


def create_test_log():
    return pd.DataFrame({
        "case:concept:name": ["1", "1", "2", "2"],
        "concept:name": ["A", "B", "A", "B"],
        "time:timestamp": pd.to_datetime([
            "2026-01-01",
            "2026-01-02",
            "2026-01-01",
            "2026-01-02",
        ]),
    })


def test_check_soundness():
    discovery = discover_alpha(create_test_log())

    result = check_soundness(
        discovery["net"],
        discovery["initial_marking"],
        discovery["final_marking"],
        timeout_seconds=30,
    )

    assert result["status"] in ("Sound", "Not Sound", "N/A")
    assert result["is_sound"] in (True, False, None)
    assert isinstance(result["diagnostics"], list)

    if result["status"] == "Sound":
        assert result["is_sound"] is True
    elif result["status"] == "Not Sound":
        assert result["is_sound"] is False
    else:
        assert result["is_sound"] is None
        assert result["diagnostics"]


def test_check_soundness_missing_net():
    result = check_soundness(None, None, None)

    assert result["status"] == "N/A"
    assert result["is_sound"] is None
    assert result["diagnostics"]


def test_check_soundness_invalid_timeout():
    result = check_soundness(
        object(),
        object(),
        object(),
        timeout_seconds=0,
    )

    assert result["status"] == "N/A"
    assert result["is_sound"] is None
