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

# ----------------------------------------------------------------------
# Peta proses interaktif (slider & metrik ala Disco)
# ----------------------------------------------------------------------
from modules.petri_net_viz import GraphvizNotFoundError, ensure_graphviz
from modules.process_map import build_process_map, format_duration, render_process_map_svg


def make_rich_log():
    rows = []
    traces = {"1": "abcd", "2": "abcd", "3": "acbd", "4": "abd", "5": "aed"}
    for case, trace in traces.items():
        for i, act in enumerate(trace):
            rows.append((case, act, pd.Timestamp("2026-01-01", tz="UTC") + pd.Timedelta(hours=i * (1 + int(case)))))
    return pd.DataFrame(rows, columns=["case:concept:name", "concept:name", "time:timestamp"])


def test_frekuensi_absolut_dan_case():
    df = make_rich_log()
    absolute = build_process_map(df, metric="absolute")
    assert absolute["nodes"]["a"] == 5 and absolute["edges"][("a", "b")] == 3
    assert absolute["start"] == {"a": 5} and absolute["end"] == {"d": 5}
    assert absolute["shown_activities"] == absolute["total_activities"] == 5

    looped = pd.concat([df, pd.DataFrame([("1", "b", pd.Timestamp("2026-01-02", tz="UTC"))], columns=df.columns)])
    case_map = build_process_map(looped, metric="case")
    abs_map = build_process_map(looped, metric="absolute")
    assert abs_map["nodes"]["b"] == 5 and case_map["nodes"]["b"] == 4   # b dua kali di case 1


def test_slider_menyederhanakan_tanpa_menghapus_aktivitas_tampil():
    df = make_rich_log()
    full = build_process_map(df, 100, 100)
    fewer_paths = build_process_map(df, 100, 0)
    assert fewer_paths["shown_activities"] == full["shown_activities"]
    assert fewer_paths["shown_paths"] < full["shown_paths"]
    fewer_acts = build_process_map(df, 0, 100)
    assert fewer_acts["shown_activities"] < full["shown_activities"]
    assert "e" not in fewer_acts["nodes"]           # aktivitas paling jarang hilang lebih dulu


def test_metrik_performa_dalam_detik_dan_format():
    df = make_rich_log()
    perf = build_process_map(df, metric="mean")
    assert perf["edges"][("a", "e")] == pytest.approx(6 * 3600)   # case 5: jeda 6 jam
    assert format_duration(90) == "1.5 m" and format_duration(2 * 86400) == "2.0 d"
    with pytest.raises(ValueError):
        build_process_map(df, metric="tidak_ada")


def test_input_tidak_diubah_oleh_pm4py():
    df = make_rich_log()
    before = list(df.columns)
    build_process_map(df, metric="mean")
    assert list(df.columns) == before


def test_render_svg_memuat_aktivitas_dan_start_end():
    try:
        ensure_graphviz()
    except GraphvizNotFoundError:
        pytest.skip("Graphviz belum terpasang")
    svg = render_process_map_svg(build_process_map(make_rich_log()), "svg").decode("utf-8")
    for label in ("a", "b", "c", "d", "e", "Start", "End"):
        assert label in svg
