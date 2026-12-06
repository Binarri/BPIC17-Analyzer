"""
Modul Process Map (Directly-Follows Graph) untuk mode Frequency dan Performance.
"""

import tempfile
from pathlib import Path
import pm4py
from pm4py.visualization.dfg import visualizer as dfg_visualizer


def generate_dfg_image(dataframe, mode="frequency", max_edges=0):
    if dataframe is None or dataframe.empty:
        raise ValueError("Event log kosong, tidak dapat membuat Process Map.")

    if mode == "performance":
        dfg, start_activities, end_activities = pm4py.discover_performance_dfg(dataframe)
        variant = dfg_visualizer.Variants.PERFORMANCE
    else:
        dfg, start_activities, end_activities = pm4py.discover_dfg(dataframe)
        variant = dfg_visualizer.Variants.FREQUENCY

# 1. Pangkas jalur langka (kode sebelumnya)
    if max_edges and len(dfg) > max_edges:
        if mode == "performance":
            sorted_edges = sorted(
                dfg.items(),
                key=lambda x: x[1]["mean"] if isinstance(x[1], dict) else x[1],
                reverse=True,
            )
        else:
            sorted_edges = sorted(dfg.items(), key=lambda x: x[1], reverse=True)
        dfg = dict(sorted_edges[:max_edges])

    # 2. Ambil hanya aktivitas yang masih punya panah di dfg
    active_nodes = {act for edge in dfg.keys() for act in edge}
    filtered_log = dataframe[dataframe["concept:name"].isin(active_nodes)]

    # 3. Render menggunakan filtered_log agar tidak ada node yatim/tanpa panah
    parameters = {
        dfg_visualizer.Variants.FREQUENCY.value.Parameters.FORMAT: "png",
    }
    gviz = dfg_visualizer.apply(
        dfg,
        log=filtered_log,
        variant=variant,
        parameters=parameters,
    )

    # Atur kerapatan Graphviz agar garis lebih rapi
    gviz.graph_attr["rankdir"] = "TB"
    gviz.graph_attr["nodesep"] = "0.6"
    gviz.graph_attr["ranksep"] = "0.8"
    gviz.graph_attr["splines"] = "polyline"

    out_path = Path(tempfile.gettempdir()) / f"dfg_{mode}.png"
    dfg_visualizer.save(gviz, str(out_path))
    return str(out_path)