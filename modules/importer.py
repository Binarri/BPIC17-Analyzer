from pathlib import Path
from time import perf_counter

import pandas as pd
import pm4py


REQUIRED_COLUMNS = [
    "case:concept:name",
    "concept:name",
    "time:timestamp",
]

OPTIONAL_COLUMNS = [
    "lifecycle:transition",
    "org:resource",
]


def _read_xes(path):
    try:
        from modules.xes_fast import read_xes_dataframe

        df = read_xes_dataframe(path)
        if not df.empty:
            return df
    except Exception:
        pass
    return pm4py.read_xes(str(path), return_legacy_log_object=False)


def import_xes(file_path):
    path = Path(file_path)

    if not path.is_file():
        raise FileNotFoundError(f"File tidak ditemukan: {path}")

    if not path.name.lower().endswith((".xes", ".xes.gz")):
        raise ValueError("File harus berformat .xes atau .xes.gz.")

    started = perf_counter()

    df = _read_xes(path)
    source_timezone = df.attrs.get("source_timezone")

    print(
        f"[PERFORMANCE] XES reading: "
        f"{perf_counter() - started:.2f} detik"
    )

    if df.empty:
        raise ValueError("Event log tidak memiliki event.")

    missing = [
        col for col in REQUIRED_COLUMNS
        if col not in df.columns
    ]

    if missing:
        raise ValueError(
            "Atribut wajib tidak ditemukan: "
            + ", ".join(missing)
        )

    for col in ["case:concept:name", "concept:name"]:
        empty_values = (
            df[col].isna()
            | df[col].astype("string").str.strip().eq("")
        )

        if empty_values.any():
            raise ValueError(
                f"Atribut {col} memiliki "
                f"{int(empty_values.sum()):,} nilai kosong."
            )

    t0 = perf_counter()

    df["time:timestamp"] = pd.to_datetime(
        df["time:timestamp"],
        errors="coerce",
        utc=True,
    )

    invalid_timestamps = int(
        df["time:timestamp"].isna().sum()
    )

    if invalid_timestamps == len(df):
        raise ValueError(
            "Semua timestamp tidak valid atau kosong."
        )

    if invalid_timestamps:
        df = df[df["time:timestamp"].notna()].reset_index(drop=True)

    if not pd.api.types.is_string_dtype(df["case:concept:name"]):
        df["case:concept:name"] = df["case:concept:name"].astype(str)

    print(
        f"[PERFORMANCE] Validation: "
        f"{perf_counter() - t0:.2f} detik"
    )

    optional = [
        col for col in OPTIONAL_COLUMNS
        if col in df.columns
    ]

    result = {
        "event_log": None,
        "dataframe": df,
        "file_name": path.name,
        "file_path": str(path.resolve()),
        "total_cases": int(
            df["case:concept:name"].nunique()
        ),
        "total_events": len(df),
        "available_columns": list(df.columns),
        "available_optional": optional,
        "invalid_timestamp_events": invalid_timestamps,
        "source_timezone": source_timezone,
    }

    print(
        f"[PERFORMANCE] Total import: "
        f"{perf_counter() - started:.2f} detik"
    )

    return result
