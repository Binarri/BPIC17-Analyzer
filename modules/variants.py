"""
Modul Variant Analysis untuk mengekstrak jalur proses unik dari event log.
"""

import pandas as pd

from modules.trace_index import case_durations_days, case_traces

CASE_COLUMN = "case:concept:name"
ACTIVITY_COLUMN = "concept:name"
TIMESTAMP_COLUMN = "time:timestamp"


def analyze_variants(dataframe):
    """
    Mengembalikan DataFrame berisi:
    Variant, Cases, Percentage, Avg Duration (Days), Trace
    """
    if dataframe is None or dataframe.empty:
        return pd.DataFrame(columns=["Variant", "Cases", "Percentage (%)", "Avg Duration (Days)", "Trace"])

    # Urutan & penggabungan trace memakai kode integer (lihat modules.trace_index):
    # hasil sama dengan sort + groupby.apply(join), tetapi jauh lebih cepat.
    traces = case_traces(dataframe, " → ")
    durations = case_durations_days(dataframe)

    case_df = pd.DataFrame({"trace": traces, "duration": durations})
    total_cases = len(case_df)

    summary = (
        case_df.groupby("trace", sort=False)
        .agg(cases=("trace", "size"), avg_duration=("duration", "mean"))
        .sort_values("cases", ascending=False)
        .reset_index()
    )

    summary["Variant"] = [f"Variant {i + 1}" for i in range(len(summary))]
    summary["Percentage (%)"] = (summary["cases"] / total_cases * 100.0).round(2)
    summary["Avg Duration (Days)"] = summary["avg_duration"].round(2)
    summary = summary.rename(columns={"cases": "Cases", "trace": "Trace"})

    return summary[["Variant", "Cases", "Percentage (%)", "Avg Duration (Days)", "Trace"]]