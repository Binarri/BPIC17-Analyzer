import pandas as pd
import pytest
from pm4py.objects.petri_net.obj import Marking, PetriNet
from pm4py.objects.petri_net.utils import petri_utils

from modules.inductive_miner import discover_inductive
from modules.soundness_report import soundness_report_html, workflow_net_report


def build_net(with_dangling=False, with_second_sink=False):
    """source -> a -> p1 -> b -> sink, opsional transisi 'x' tanpa input / sink kedua."""
    net = PetriNet("uji")
    source, p1, sink = PetriNet.Place("source"), PetriNet.Place("p1"), PetriNet.Place("sink")
    a, b = PetriNet.Transition("ta", "a"), PetriNet.Transition("tb", "b")
    for node in (source, p1, sink):
        net.places.add(node)
    for node in (a, b):
        net.transitions.add(node)
    petri_utils.add_arc_from_to(source, a, net)
    petri_utils.add_arc_from_to(a, p1, net)
    petri_utils.add_arc_from_to(p1, b, net)
    petri_utils.add_arc_from_to(b, sink, net)
    if with_dangling:  # seperti transisi Alpha tanpa place input (mis. 'Admission IC')
        x = PetriNet.Transition("tx", "x")
        net.transitions.add(x)
        petri_utils.add_arc_from_to(x, sink, net)
    if with_second_sink:
        extra = PetriNet.Place("sink2")
        net.places.add(extra)
        petri_utils.add_arc_from_to(a, extra, net)
    return net, Marking({source: 1}), Marking({sink: 1})


def test_workflow_net_lengkap():
    net, _, _ = build_net()
    report = workflow_net_report(net)
    assert report["is_workflow_net"] is True
    assert report["sources"] == ["source"] and report["sinks"] == ["sink"]
    assert report["unconnected"] == []


def test_transisi_tanpa_input_dilaporkan_tidak_terhubung():
    net, _, _ = build_net(with_dangling=True)
    report = workflow_net_report(net)
    assert report["is_workflow_net"] is False
    assert report["source_ok"] and report["sink_ok"]
    assert report["unconnected"] == ["x"]


def test_dua_sink_place_bukan_workflow_net():
    net, _, _ = build_net(with_second_sink=True)
    report = workflow_net_report(net)
    assert report["sink_ok"] is False
    assert report["connected_checked"] is False
    assert sorted(report["sinks"]) == ["sink", "sink2"]


def test_transisi_tau_diberi_nama_jelas():
    df = pd.DataFrame(
        [("1", "a", "2026-01-01"), ("1", "b", "2026-01-02"), ("2", "a", "2026-01-01")],
        columns=["case:concept:name", "concept:name", "time:timestamp"],
    )
    df["time:timestamp"] = pd.to_datetime(df["time:timestamp"], utc=True)
    result = discover_inductive(df)          # b dapat dilewati -> ada transisi τ
    report = workflow_net_report(result["net"])
    assert report["is_workflow_net"] is True


def test_html_memuat_status_pm4py_dan_daftar_node():
    net, _, _ = build_net(with_dangling=True)
    html = soundness_report_html(
        net, {"status": "Not Sound", "diagnostics": ["Petri Net is a not a worflow net."]}, "Alpha Miner"
    )
    assert "Not Sound" in html
    assert "bukan workflow net" in html
    assert "<li>x</li>" in html
    assert "Petri Net is a not a worflow net." in html


def test_html_na_menjelaskan_timeout_pada_workflow_net():
    net, _, _ = build_net()
    html = soundness_report_html(net, {"status": "N/A", "diagnostics": ["Timeout: ..."]}, "Inductive Miner")
    assert "adalah workflow net" in html
    assert "tidak selesai" in html


def test_net_kosong_error():
    with pytest.raises(ValueError):
        workflow_net_report(None)
