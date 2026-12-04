import pytest
import pandas as pd
import pm4py

from modules.model_quality import calculate_fitness, calculate_precision
from modules.model_quality import (
    calculate_generalization,
    calculate_simplicity,
    calculate_model_quality,
)


def create_test_log():
    """
    Membuat event log sederhana untuk pengujian.
    
    Trace:
    A -> B -> C
    A -> B -> C
    """

    data = [
        {
            "case:concept:name": "1",
            "concept:name": "A",
            "time:timestamp": "2024-01-01 10:00:00",
        },
        {
            "case:concept:name": "1",
            "concept:name": "B",
            "time:timestamp": "2024-01-01 11:00:00",
        },
        {
            "case:concept:name": "1",
            "concept:name": "C",
            "time:timestamp": "2024-01-01 12:00:00",
        },
        {
            "case:concept:name": "2",
            "concept:name": "A",
            "time:timestamp": "2024-01-02 10:00:00",
        },
        {
            "case:concept:name": "2",
            "concept:name": "B",
            "time:timestamp": "2024-01-02 11:00:00",
        },
        {
            "case:concept:name": "2",
            "concept:name": "C",
            "time:timestamp": "2024-01-02 12:00:00",
        },
    ]

    return pd.DataFrame(data)


def create_test_model(log):
    """
    Membuat Petri net menggunakan Alpha Miner
    dari event log sintetis.
    """

    event_log = pm4py.format_dataframe(
        log,
        case_id="case:concept:name",
        activity_key="concept:name",
        timestamp_key="time:timestamp",
    )

    net, initial_marking, final_marking = pm4py.discover_petri_net_alpha(
        event_log
    )

    return event_log, net, initial_marking, final_marking


def test_calculate_fitness():
    """
    Fitness harus menghasilkan nilai numerik
    antara 0 dan 1.
    """

    log = create_test_log()

    event_log, net, im, fm = create_test_model(log)

    result = calculate_fitness(
        event_log,
        net,
        im,
        fm,
    )

    assert isinstance(result, dict)
    assert "value" in result
    assert "pm4py_version" in result

    assert 0.0 <= result["value"] <= 1.0
    assert result["value"] == pytest.approx(1.0, abs=1e-6)


def test_calculate_precision():
    """
    Precision harus menghasilkan nilai numerik
    antara 0 dan 1.
    """

    log = create_test_log()

    event_log, net, im, fm = create_test_model(log)

    result = calculate_precision(
        event_log,
        net,
        im,
        fm,
    )

    assert isinstance(result, dict)
    assert "value" in result
    assert "pm4py_version" in result

    assert 0.0 <= result["value"] <= 1.0


def test_fitness_empty_log():
    """
    Fitness harus gagal dengan jelas
    apabila event log kosong.
    """

    empty_log = pd.DataFrame()

    with pytest.raises(ValueError, match="Event log belum tersedia atau kosong"):
        calculate_fitness(
            empty_log,
            None,
            None,
            None,
        )


def test_precision_empty_log():
    """
    Precision harus gagal dengan jelas
    apabila event log kosong.
    """

    empty_log = pd.DataFrame()

    with pytest.raises(ValueError, match="Event log belum tersedia atau kosong"):
        calculate_precision(
            empty_log,
            None,
            None,
            None,
        )


def test_fitness_without_net():
    """
    Fitness harus gagal jika Petri net belum tersedia.
    """

    log = pd.DataFrame(
        {
            "case:concept:name": ["1"],
            "concept:name": ["A"],
            "time:timestamp": ["2024-01-01 10:00:00"],
        }
    )

    with pytest.raises(ValueError, match="Petri net belum tersedia"):
        calculate_fitness(
            log,
            None,
            None,
            None,
        )


def test_precision_without_net():
    """
    Precision harus gagal jika Petri net belum tersedia.
    """

    log = pd.DataFrame(
        {
            "case:concept:name": ["1"],
            "concept:name": ["A"],
            "time:timestamp": ["2024-01-01 10:00:00"],
        }
    )

    with pytest.raises(ValueError, match="Petri net belum tersedia"):
        calculate_precision(
            log,
            None,
            None,
            None,
        )


def test_fitness_without_marking():
    """
    Fitness harus gagal jika initial marking
    atau final marking belum tersedia.
    """

    log = pd.DataFrame(
        {
            "case:concept:name": ["1"],
            "concept:name": ["A"],
            "time:timestamp": ["2024-01-01 10:00:00"],
        }
    )

    with pytest.raises(
        ValueError,
        match="Initial marking atau final marking belum tersedia",
    ):
        calculate_fitness(
            log,
            object(),
            None,
            None,
        )


def test_precision_without_marking():
    """
    Precision harus gagal jika initial marking
    atau final marking belum tersedia.
    """

    log = pd.DataFrame(
        {
            "case:concept:name": ["1"],
            "concept:name": ["A"],
            "time:timestamp": ["2024-01-01 10:00:00"],
        }
    )

    with pytest.raises(
        ValueError,
        match="Initial marking atau final marking belum tersedia",
    ):
        calculate_precision(
            log,
            object(),
            None,
            None,
        )

# ----------------------------------------------------------------------
# Pengujian tambahan Binar: Generalization, Simplicity, dan integrasi F12
# ----------------------------------------------------------------------
def test_calculate_generalization():
    log = create_test_log()
    event_log, net, im, fm = create_test_model(log)

    result = calculate_generalization(event_log, net, im, fm)

    assert isinstance(result, dict)
    assert isinstance(result["value"], float)
    assert "pm4py_version" in result


def test_calculate_simplicity():
    log = create_test_log()
    event_log, net, im, fm = create_test_model(log)

    result = calculate_simplicity(net, im, fm)

    assert isinstance(result, dict)
    assert isinstance(result["value"], float)
    assert "pm4py_version" in result


def test_calculate_model_quality_returns_all_four_metrics():
    log = create_test_log()
    event_log, net, im, fm = create_test_model(log)

    result = calculate_model_quality(event_log, net, im, fm)

    assert set(result) == {"fitness", "precision", "generalization", "simplicity"}
    for metric in result.values():
        assert set(metric) == {"value", "error"}
        assert metric["error"] is None
        assert isinstance(metric["value"], float)


def test_calculate_model_quality_keeps_other_metrics_when_one_fails(monkeypatch):
    from modules import model_quality

    log = create_test_log()
    event_log, net, im, fm = create_test_model(log)

    def fail_generalization(*args):
        raise RuntimeError("generalization test failure")

    monkeypatch.setattr(
        model_quality, "calculate_generalization", fail_generalization
    )
    result = calculate_model_quality(event_log, net, im, fm)

    assert result["generalization"]["value"] is None
    assert "generalization test failure" in result["generalization"]["error"]
    assert result["fitness"]["value"] is not None
    assert result["precision"]["value"] is not None
    assert result["simplicity"]["value"] is not None


def test_fast_precision_equals_pm4py_function():
    """Jalur cepat harus identik dengan pm4py.precision_token_based_replay."""
    import random

    random.seed(3)
    rows = []
    for case in range(60):
        trace = ["A"] + random.choice(
            [["B", "C"], ["C", "B"], ["B", "B", "C"], ["B"]]
        ) + random.choice([["D"], ["D", "E"]])
        for index, activity in enumerate(trace):
            rows.append({
                "case:concept:name": str(case),
                "concept:name": activity,
                "time:timestamp": f"2024-01-01 10:{index:02d}:00",
            })
    log = pm4py.format_dataframe(
        pd.DataFrame(rows),
        case_id="case:concept:name",
        activity_key="concept:name",
        timestamp_key="time:timestamp",
    )
    for discover in (
        pm4py.discover_petri_net_alpha,
        pm4py.discover_petri_net_inductive,
    ):
        net, im, fm = discover(log)
        expected = pm4py.precision_token_based_replay(log, net, im, fm)
        fast = calculate_precision(log, net, im, fm)
        exact = calculate_precision(log, net, im, fm, exact=True)
        assert fast["value"] == pytest.approx(expected, abs=1e-12)
        assert exact["value"] == pytest.approx(expected, abs=1e-12)