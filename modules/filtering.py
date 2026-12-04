"""
Modul Dynamic Filtering (ala Disco) untuk Process Mining Studio.
Mendukung filter: Timeframe, Duration, Activity, Resource, Contains,
Ends With, dan Eventually Follows (A -> B).
"""

import pandas as pd

CASE_COLUMN = "case:concept:name"
ACTIVITY_COLUMN = "concept:name"
TIMESTAMP_COLUMN = "time:timestamp"
RESOURCE_COLUMN = "org:resource"


def get_filter_bounds(dataframe):
    """Mengambil batas tanggal, daftar aktivitas, dan daftar resource dari log."""
    if dataframe is None or dataframe.empty:
        return {
            "min_date": None,
            "max_date": None,
            "activities": [],
            "resources": [],
        }

    timestamps = pd.to_datetime(dataframe[TIMESTAMP_COLUMN], errors="coerce", utc=True).dropna()
    min_date = timestamps.min() if not timestamps.empty else None
    max_date = timestamps.max() if not timestamps.empty else None

    activities = sorted(dataframe[ACTIVITY_COLUMN].dropna().astype(str).unique().tolist())

    resources = []
    if RESOURCE_COLUMN in dataframe.columns:
        resources = sorted(dataframe[RESOURCE_COLUMN].dropna().astype(str).unique().tolist())

    return {
        "min_date": min_date,
        "max_date": max_date,
        "activities": activities,
        "resources": resources,
    }


def apply_filters(
    dataframe,
    start_date=None,
    end_date=None,
    selected_activities=None,
    selected_resources=None,
    min_duration_days=None,
    max_duration_days=None,
    contains_activity=None,
    ends_with_activity=None,
    follows_from=None,
    follows_to=None,
):
    """
    Menerapkan kombinasi filter secara dinamis.
    Mengembalikan DataFrame hasil filter.
    """
    if dataframe is None or dataframe.empty:
        return dataframe

    df = dataframe.copy()

    # 1. Filter Rentang Tanggal (Timeframe Filter ala Disco)
    if start_date is not None or end_date is not None:
        ts = pd.to_datetime(df[TIMESTAMP_COLUMN], errors="coerce", utc=True)
        mask = pd.Series(True, index=df.index)
        if start_date is not None:
            s_ts = pd.Timestamp(start_date)
            s_ts = s_ts.tz_convert("UTC") if s_ts.tzinfo else s_ts.tz_localize("UTC")
            mask &= ts >= s_ts
        if end_date is not None:
            e_ts = pd.Timestamp(end_date)
            e_ts = e_ts.tz_convert("UTC") if e_ts.tzinfo else e_ts.tz_localize("UTC")
            mask &= ts <= e_ts
        df = df[mask]

    # 2. Filter Aktivitas (Event-level)
    if selected_activities:
        df = df[df[ACTIVITY_COLUMN].astype(str).isin(set(selected_activities))]

    # 3. Filter Resource (Event-level)
    if selected_resources and RESOURCE_COLUMN in df.columns:
        df = df[df[RESOURCE_COLUMN].astype(str).isin(set(selected_resources))]

    # 4. Filter Durasi Case (hari)
    if (min_duration_days is not None or max_duration_days is not None) and not df.empty:
        grouped = df.groupby(CASE_COLUMN, sort=False)[TIMESTAMP_COLUMN].agg(["min", "max"])
        durations = (grouped["max"] - grouped["min"]).dt.total_seconds() / 86400.0
        valid_cases = pd.Series(True, index=durations.index)
        if min_duration_days is not None:
            valid_cases &= durations >= float(min_duration_days)
        if max_duration_days is not None:
            valid_cases &= durations <= float(max_duration_days)
        keep_ids = set(durations[valid_cases].index)
        df = df[df[CASE_COLUMN].isin(keep_ids)]

    # 5. Filter Contains Activity (Case-level)
    if contains_activity and not df.empty:
        keep_ids = set(df.loc[df[ACTIVITY_COLUMN].astype(str) == contains_activity, CASE_COLUMN].unique())
        df = df[df[CASE_COLUMN].isin(keep_ids)]

    # 6. Filter Ends With Activity (Case-level endpoint)
    if ends_with_activity and not df.empty:
        ordered = df.sort_values([CASE_COLUMN, TIMESTAMP_COLUMN], kind="stable", na_position="last")
        last_events = ordered.groupby(CASE_COLUMN, sort=False).tail(1)
        keep_ids = set(last_events.loc[last_events[ACTIVITY_COLUMN].astype(str) == ends_with_activity, CASE_COLUMN].unique())
        df = df[df[CASE_COLUMN].isin(keep_ids)]

    # 7. Filter Eventually Follows (A -> B dalam trace yang sama)
    if follows_from and follows_to and not df.empty:
        ordered = df.sort_values([CASE_COLUMN, TIMESTAMP_COLUMN], kind="stable", na_position="last")
        matched_ids = []
        for cid, group in ordered.groupby(CASE_COLUMN, sort=False):
            seen_from = False
            for act in group[ACTIVITY_COLUMN].astype(str):
                if act == follows_from:
                    seen_from = True
                elif act == follows_to and seen_from:
                    matched_ids.append(cid)
                    break
        df = df[df[CASE_COLUMN].isin(set(matched_ids))]

    return df.reset_index(drop=True)