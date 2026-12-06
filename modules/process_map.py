"""
Modul Process Map (Directly-Follows Graph) ala Disco.

- generate_dfg_image: gambar DFG statis bawaan PM4Py (dipertahankan).
- build_process_map / render_process_map_svg: peta proses interaktif dengan
  slider % aktivitas dan % path (penyederhanaan memakai fungsi PM4Py
  filter_dfg_on_activities_percentage dan filter_dfg_on_paths_percentage yang
  menjaga setiap node tetap terhubung dari awal ke akhir), serta metrik:
    * frekuensi absolut  : jumlah kemunculan aktivitas / perpindahan
    * frekuensi case     : jumlah case yang memuat aktivitas / perpindahan
    * performa mean / median / total / max : waktu antar aktivitas (DFG performa PM4Py)
"""

from pathlib import Path
import tempfile

import graphviz
import pandas as pd
import pm4py
from pm4py.algo.filtering.dfg import dfg_filtering

from modules.petri_net_viz import ensure_graphviz

CASE = "case:concept:name"
ACTIVITY = "concept:name"
TIMESTAMP = "time:timestamp"
START_NODE = "▶ Start"
END_NODE = "■ End"

METRICS = {
    "absolute": "Frekuensi absolut",
    "case": "Frekuensi case",
    "mean": "Performa: rata-rata waktu",
    "median": "Performa: median waktu",
    "sum": "Performa: total waktu",
    "max": "Performa: waktu maksimum",
}
PERFORMANCE_METRICS = ("mean", "median", "sum", "max")


def generate_dfg_image(dataframe, mode="frequency"):
    """
    Menghasilkan gambar DFG (PNG) dari DataFrame event log.
    mode: 'frequency' atau 'performance'
    Mengembalikan path file gambar PNG sementara.
    """
    if dataframe is None or dataframe.empty:
        raise ValueError("DataFrame kosong.")

    tmp_dir = Path(tempfile.gettempdir())
    out_path = tmp_dir / f"pm_dfg_{mode}.png"
    dataframe = dataframe.copy(deep=False)  # PM4Py menambah kolom ke DataFrame input

    if mode == "performance":
        perf_dfg, start_acts, end_acts = pm4py.discover_performance_dfg(dataframe)
        pm4py.save_vis_performance_dfg(perf_dfg, start_acts, end_acts, str(out_path))
    else:
        dfg, start_acts, end_acts = pm4py.discover_dfg(dataframe)
        pm4py.save_vis_dfg(dfg, start_acts, end_acts, str(out_path))

    return str(out_path)


# ----------------------------------------------------------------------
# Peta proses interaktif
# ----------------------------------------------------------------------
def format_duration(seconds):
    """Durasi ringkas ala Disco: 2,3 d / 5,1 h / 12 m / 30 s."""
    if seconds is None or pd.isna(seconds):
        return "-"
    seconds = float(seconds)
    for unit, size in (("d", 86400), ("h", 3600), ("m", 60)):
        if abs(seconds) >= size:
            return f"{seconds / size:.1f} {unit}"
    return f"{seconds:.0f} s"


def _case_frequencies(df):
    """Jumlah case per aktivitas dan per pasangan directly-follows."""
    ordered = df.sort_values([CASE, TIMESTAMP], kind="stable")
    acts = ordered[ACTIVITY].astype(str)
    node_cases = ordered.assign(_a=acts).groupby("_a")[CASE].nunique().to_dict()
    nxt = acts.groupby(ordered[CASE], sort=False).shift(-1)
    pairs = pd.DataFrame({"case": ordered[CASE].values, "a": acts.values, "b": nxt.values}).dropna()
    edge_cases = pairs.drop_duplicates().groupby(["a", "b"]).size().to_dict()
    first = ordered.groupby(CASE, sort=False)[ACTIVITY].first().astype(str).value_counts().to_dict()
    last = ordered.groupby(CASE, sort=False)[ACTIVITY].last().astype(str).value_counts().to_dict()
    return node_cases, edge_cases, first, last


def build_process_map(df, activities_pct=100, paths_pct=100, metric="absolute"):
    """
    Hitung peta proses yang sudah disederhanakan.

    activities_pct, paths_pct: 0–100 (100 = tampilkan semua).
    Mengembalikan dict nodes {aktivitas: nilai}, edges {(a, b): nilai},
    start {aktivitas: nilai}, end {aktivitas: nilai}, serta jumlah total
    sebelum penyederhanaan untuk informasi di GUI.
    """
    if df is None or df.empty:
        raise ValueError("Event log kosong.")
    if metric not in METRICS:
        raise ValueError(f"Metrik tidak dikenal: {metric}")

    # Salinan kolom inti: pm4py.discover_dfg menambahkan kolom 'start_timestamp'
    # ke DataFrame input, jadi log aktif aplikasi tidak boleh diberikan langsung.
    df = df[[CASE, ACTIVITY, TIMESTAMP]].copy()
    dfg, start, end = pm4py.discover_dfg(df)
    act_count = df[ACTIVITY].astype(str).value_counts().to_dict()
    total_activities, total_paths = len(act_count), len(dfg)

    f_dfg, f_start, f_end, f_acts = dict(dfg), dict(start), dict(end), dict(act_count)
    if activities_pct < 100:
        f_dfg, f_start, f_end, f_acts = dfg_filtering.filter_dfg_on_activities_percentage(
            f_dfg, f_start, f_end, f_acts, max(0.0, activities_pct / 100.0)
        )
    if paths_pct < 100:
        # Seperti Disco: slider path hanya mengurangi panah, aktivitas yang tampil tetap ada
        f_dfg, f_start, f_end, f_acts = dfg_filtering.filter_dfg_on_paths_percentage(
            f_dfg, f_start, f_end, f_acts, max(0.0, paths_pct / 100.0), keep_all_activities=True
        )

    if metric == "absolute":
        nodes = {a: f_acts[a] for a in f_acts}
        edges = {e: f_dfg[e] for e in f_dfg}
        starts, ends = dict(f_start), dict(f_end)
    elif metric == "case":
        node_cases, edge_cases, first, last = _case_frequencies(df)
        nodes = {a: node_cases.get(a, 0) for a in f_acts}
        edges = {e: edge_cases.get(e, 0) for e in f_dfg}
        starts = {a: first.get(a, 0) for a in f_start}
        ends = {a: last.get(a, 0) for a in f_end}
    else:
        perf, _, _ = pm4py.discover_performance_dfg(df)
        nodes = {a: f_acts[a] for a in f_acts}  # node: frekuensi (event tidak berdurasi)
        edges = {e: float(perf[e][metric]) if e in perf else None for e in f_dfg}
        starts, ends = dict(f_start), dict(f_end)

    return {
        "metric": metric,
        "nodes": nodes,
        "edges": edges,
        "start": starts,
        "end": ends,
        "node_frequency": {a: f_acts[a] for a in f_acts},
        "edge_frequency": {e: f_dfg[e] for e in f_dfg},
        "shown_activities": len(f_acts),
        "total_activities": total_activities,
        "shown_paths": len(f_dfg),
        "total_paths": total_paths,
        "activities_pct": activities_pct,
        "paths_pct": paths_pct,
    }


def _blend(low, high, t):
    t = max(0.0, min(1.0, t))
    return "#" + "".join(f"{round(a + (b - a) * t):02X}" for a, b in zip(low, high))


def to_graphviz(process_map, rankdir="TB"):
    """Bangun graphviz.Digraph bergaya Disco dari hasil build_process_map."""
    metric = process_map["metric"]
    is_perf = metric in PERFORMANCE_METRICS
    node_vals, edge_vals = process_map["nodes"], process_map["edges"]
    max_node = max(node_vals.values(), default=1) or 1
    edge_numbers = [v for v in edge_vals.values() if v is not None]
    max_edge = max(edge_numbers, default=1) or 1

    g = graphviz.Digraph("process_map")
    g.attr(rankdir=rankdir, bgcolor="white", nodesep="0.35", ranksep="0.45")
    g.attr("node", shape="box", style="rounded,filled", fontname="Segoe UI", fontsize="11", color="#1E3A8A")
    g.attr("edge", fontname="Segoe UI", fontsize="9", arrowsize="0.7")

    ids = {}
    for i, (act, value) in enumerate(sorted(node_vals.items(), key=lambda kv: -kv[1])):
        ids[act] = f"n{i}"
        t = value / max_node
        fill = _blend((0xEF, 0xF6, 0xFF), (0x1E, 0x3A, 0x8A), t)
        font = "white" if t > 0.55 else "#0F172A"
        g.node(ids[act], f"{act}\n{int(value):,}", fillcolor=fill, fontcolor=font)

    g.node("start", START_NODE, shape="ellipse", fillcolor="#DCFCE7", color="#15803D", fontcolor="#14532D")
    g.node("end", END_NODE, shape="ellipse", fillcolor="#FEE2E2", color="#B91C1C", fontcolor="#7F1D1D")

    def width(value, top):
        return f"{1.0 + 5.0 * (value / top if top else 0):.2f}"

    for act, value in process_map["start"].items():
        if act in ids:
            g.edge("start", ids[act], label=f"{int(value):,}", style="dashed", color="#15803D",
                   penwidth=width(value, max_node))
    for act, value in process_map["end"].items():
        if act in ids:
            g.edge(ids[act], "end", label=f"{int(value):,}", style="dashed", color="#B91C1C",
                   penwidth=width(value, max_node))

    for (a, b), value in edge_vals.items():
        if a not in ids or b not in ids:
            continue
        if is_perf:
            label = format_duration(value)
            color = _blend((0xF8, 0xB4, 0xB4), (0xB9, 0x1C, 0x1C), (value or 0) / max_edge)
            pen = width(value or 0, max_edge)
        else:
            label = f"{int(value):,}"
            color = _blend((0x94, 0xA3, 0xB8), (0x1E, 0x29, 0x3B), value / max_edge)
            pen = width(value, max_edge)
        g.edge(ids[a], ids[b], label=label, color=color, penwidth=pen)
    return g


def render_process_map_svg(process_map, fmt="svg", rankdir="TB"):
    """Render peta proses ke bytes (svg/png) dengan Graphviz."""
    ensure_graphviz()
    return to_graphviz(process_map, rankdir=rankdir).pipe(format=fmt)
