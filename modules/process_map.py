"""
Modul Process Map (Directly-Follows Graph) untuk mode Frequency dan Performance.
"""

from pathlib import Path
import tempfile
import pm4py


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

    if mode == "performance":
        perf_dfg, start_acts, end_acts = pm4py.discover_performance_dfg(dataframe)
        pm4py.save_vis_performance_dfg(perf_dfg, start_acts, end_acts, str(out_path))
    else:
        dfg, start_acts, end_acts = pm4py.discover_dfg(dataframe)
        pm4py.save_vis_dfg(dfg, start_acts, end_acts, str(out_path))

    return str(out_path)