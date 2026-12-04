"""
Modul Variant Analysis untuk mengekstrak jalur proses unik dari event log.
"""

import pandas as pd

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

    df = dataframe.sort_values([CASE_COLUMN, TIMESTAMP_COLUMN], kind="stable").copy()
    ts = pd.to_datetime(df[TIMESTAMP_COLUMN], errors="coerce", utc=True)
    df["_ts"] = ts

    grouped = df.groupby(CASE_COLUMN, sort=False)
    traces = grouped[ACTIVITY_COLUMN].apply(lambda s: " → ".join(s.astype(str)))
    durations = (grouped["_ts"].max() - grouped["_ts"].min()).dt.total_seconds() / 86400.0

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