import pandas as pd
import pytest

from modules import petri_net_viz
from modules.alpha_miner import discover_alpha
from modules.inductive_miner import discover_inductive
from modules.petri_net_viz import (
    GraphvizNotFoundError,
    describe_marking,
    ensure_graphviz,
    export_petri_net,
    model_summary,
    render_petri_net,
)


def graphviz_available():
    try:
        ensure_graphviz()
        return True
    except GraphvizNotFoundError:
        return False


needs_graphviz = pytest.mark.skipif(
    not graphviz_available(), reason="Graphviz (dot) belum terpasang"
)


def make_log():
    # a -> (b || c) -> d, plus satu trace a -> e -> d (pilihan)
    rows = [
        ("1", "a", "2026-01-01"), ("1", "b", "2026-01-02"), ("1", "c", "2026-01-03"), ("1", "d", "2026-01-04"),
        ("2", "a", "2026-01-01"), ("2", "c", "2026-01-02"), ("2", "b", "2026-01-03"), ("2", "d", "2026-01-04"),
        ("3", "a", "2026-01-01"), ("3", "e", "2026-01-02"), ("3", "d", "2026-01-03"),
    ]
    df = pd.DataFrame(rows, columns=["case:concept:name", "concept:name", "time:timestamp"])
    df["time:timestamp"] = pd.to_datetime(df["time:timestamp"], utc=True)
    return df


@pytest.fixture(scope="module")
def models():
    df = make_log()
    return {"alpha": discover_alpha(df), "inductive": discover_inductive(df)}


def test_summary_alpha_tanpa_tau_dan_marking_terbaca(models):
    m = models["alpha"]
    summary = model_summary(m["net"], m["initial_marking"], m["final_marking"])
    assert summary["visible_transitions"] == 5          # a, b, c, d, e
    assert summary["silent_transitions"] == 0           # Alpha tidak membuat transisi τ
    assert summary["places"] == len(m["net"].places)
    assert summary["arcs"] == len(m["net"].arcs)
    assert "1 token" in summary["initial_marking"]
    assert "1 token" in summary["final_marking"]


def test_summary_inductive_menghitung_tau(models):
    m = models["inductive"]
    summary = model_summary(m["net"], m["initial_marking"], m["final_marking"])
    assert summary["visible_transitions"] == 5
    assert summary["silent_transitions"] == summary["transitions"] - 5
    assert summary["silent_transitions"] >= 1           # paralel b || c butuh τ split/join


def test_describe_marking_kosong():
    assert describe_marking({}) == "(kosong)"


@needs_graphviz
@pytest.mark.parametrize("algorithm", ["alpha", "inductive"])
def test_render_svg_memuat_label_aktivitas(models, algorithm):
    m = models[algorithm]
    rendered = render_petri_net(m["net"], m["initial_marking"], m["final_marking"], fmt="svg")
    svg = rendered["content"].decode("utf-8")
    assert svg.lstrip().startswith("<?xml") or "<svg" in svg
    for label in ("a", "b", "c", "d", "e"):
        assert f">{label}<" in svg                      # setiap transisi berlabel tergambar
    assert "●" in svg or "&#9679;" in svg          # token ● initial marking
    assert "■" in svg or "&#9632;" in svg          # tanda ■ final marking
    assert rendered["render_time"] >= 0


@needs_graphviz
def test_render_png_dan_export(models, tmp_path):
    m = models["inductive"]
    png = render_petri_net(m["net"], m["initial_marking"], m["final_marking"], fmt="png")
    assert png["content"].startswith(b"\x89PNG")

    svg_path = export_petri_net(m["net"], m["initial_marking"], m["final_marking"], tmp_path / "model.svg")
    png_path = export_petri_net(m["net"], m["initial_marking"], m["final_marking"], tmp_path / "model.png")
    assert (tmp_path / "model.svg").read_text(encoding="utf-8").count("<svg") == 1
    assert (tmp_path / "model.png").read_bytes().startswith(b"\x89PNG")
    assert svg_path.endswith("model.svg") and png_path.endswith("model.png")


def test_input_tidak_valid(models):
    m = models["alpha"]
    with pytest.raises(ValueError, match="Petri net belum tersedia"):
        render_petri_net(None, m["initial_marking"], m["final_marking"])
    with pytest.raises(ValueError, match="marking"):
        render_petri_net(m["net"], None, m["final_marking"])
    with pytest.raises(ValueError, match="tidak didukung"):
        render_petri_net(m["net"], m["initial_marking"], m["final_marking"], fmt="jpg")
    with pytest.raises(ValueError, match=".svg atau .png"):
        export_petri_net(m["net"], m["initial_marking"], m["final_marking"], "model.pdf")


def test_graphviz_tidak_ada_memberi_pesan_jelas(models, monkeypatch):
    m = models["alpha"]
    monkeypatch.setattr(petri_net_viz.shutil, "which", lambda name: None)
    monkeypatch.setattr(petri_net_viz, "_candidate_graphviz_dirs", lambda: [])
    with pytest.raises(GraphvizNotFoundError, match="Graphviz"):
        render_petri_net(m["net"], m["initial_marking"], m["final_marking"])
