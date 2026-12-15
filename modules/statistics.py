"""
Statistik event log ala Disco (Statistics view).

Semua fungsi menerima DataFrame event log aktif (setelah filter) dengan
atribut standar XES dan tidak mengubahnya. Atribut di luar case/activity/
timestamp ditangani secara umum sehingga dapat dipakai untuk log apa pun.
"""

import pandas as pd

from modules.trace_index import case_traces

CASE = "case:concept:name"
ACTIVITY = "concept:name"
TIMESTAMP = "time:timestamp"
RESOURCE = "org:resource"
DAY = 86400.0


def _ordered(df):
    return df.sort_values([CASE, TIMESTAMP], kind="stable")


def case_table(df):
    """Per case: jumlah event, mulai, selesai, durasi (hari), varian (urutan aktivitas)."""
    # Urutan trace dihitung dengan kode integer (modules.trace_index) — hasil sama
    # dengan sort_values + groupby.agg(lambda join), tetapi ~10x lebih cepat.
    grouped = df.groupby(CASE, sort=True)
    table = pd.DataFrame({
        "events": grouped.size(),
        "start": grouped[TIMESTAMP].min(),
        "end": grouped[TIMESTAMP].max(),
    })
    table["trace"] = case_traces(df, " → ").reindex(table.index)
    table.index.name = CASE
    table["duration_days"] = (table["end"] - table["start"]).dt.total_seconds() / DAY
    variant_rank = table["trace"].value_counts()
    variant_ids = {trace: i + 1 for i, trace in enumerate(variant_rank.index)}
    table["variant"] = table["trace"].map(variant_ids)
    return table.reset_index().rename(columns={CASE: "case"})


def overview_stats(df, cases=None):
    """Ringkasan angka utama log aktif (cases: hasil case_table bila sudah ada)."""
    cases = case_table(df) if cases is None else cases
    durations = cases["duration_days"].dropna()
    return {
        "cases": int(len(cases)),
        "events": int(len(df)),
        "activities": int(df[ACTIVITY].nunique()),
        "variants": int(cases["variant"].nunique()),
        "resources": int(df[RESOURCE].nunique()) if RESOURCE in df.columns else None,
        "start": df[TIMESTAMP].min(),
        "end": df[TIMESTAMP].max(),
        "mean_duration_days": float(durations.mean()) if not durations.empty else None,
        "median_duration_days": float(durations.median()) if not durations.empty else None,
        "min_duration_days": float(durations.min()) if not durations.empty else None,
        "max_duration_days": float(durations.max()) if not durations.empty else None,
        "mean_events_per_case": float(cases["events"].mean()) if len(cases) else None,
    }


def events_over_time(df, freq="D"):
    """Jumlah event per periode (D = hari, W = minggu, M = bulan)."""
    ts = df[TIMESTAMP].dropna()
    period = ts.dt.tz_convert(None).dt.to_period(freq) if getattr(ts.dt, "tz", None) else ts.dt.to_period(freq)
    return period.value_counts().sort_index().rename("events")


def active_cases_over_time(df, freq="D", cases=None):
    """Jumlah case yang sedang berjalan pada tiap periode (mulai ≤ periode ≤ selesai)."""
    cases = case_table(df) if cases is None else cases
    if cases.empty:
        return pd.Series(dtype="int64", name="active_cases")
    start = cases["start"].dt.tz_convert(None) if cases["start"].dt.tz is not None else cases["start"]
    end = cases["end"].dt.tz_convert(None) if cases["end"].dt.tz is not None else cases["end"]
    s_per, e_per = start.dt.to_period(freq), end.dt.to_period(freq)
    index = pd.period_range(s_per.min(), e_per.max(), freq=freq)
    delta = pd.Series(0, index=index)
    delta = delta.add(s_per.value_counts(), fill_value=0)
    after_end = (e_per + 1)
    delta = delta.sub(after_end.value_counts().reindex(index, fill_value=0), fill_value=0)
    return delta.cumsum().astype(int).rename("active_cases")


def activity_table(df):
    """Per aktivitas: frekuensi, frekuensi relatif, jumlah case, % case, pertama & terakhir muncul."""
    total_events = len(df) or 1
    total_cases = df[CASE].nunique() or 1
    acts = df[ACTIVITY].astype(str)
    table = df.assign(_a=acts).groupby("_a").agg(
        frequency=(CASE, "size"),
        cases=(CASE, "nunique"),
        first_seen=(TIMESTAMP, "min"),
        last_seen=(TIMESTAMP, "max"),
    )
    table["relative_pct"] = table["frequency"] / total_events * 100
    table["case_pct"] = table["cases"] / total_cases * 100
    table = table.sort_values("frequency", ascending=False).reset_index().rename(columns={"_a": "activity"})
    return table[["activity", "frequency", "relative_pct", "cases", "case_pct", "first_seen", "last_seen"]]


def resource_table(df):
    """Per resource: frekuensi, %, jumlah case, jumlah aktivitas berbeda, aktivitas tersering."""
    if RESOURCE not in df.columns:
        return pd.DataFrame(columns=["resource", "frequency", "relative_pct", "cases", "activities", "top_activity"])
    data = df[df[RESOURCE].notna()].assign(_r=lambda d: d[RESOURCE].astype(str), _a=lambda d: d[ACTIVITY].astype(str))
    total = len(data) or 1
    table = data.groupby("_r").agg(
        frequency=(CASE, "size"), cases=(CASE, "nunique"), activities=("_a", "nunique"),
        top_activity=("_a", lambda s: s.value_counts().index[0]),
    )
    table["relative_pct"] = table["frequency"] / total * 100
    table = table.sort_values("frequency", ascending=False).reset_index().rename(columns={"_r": "resource"})
    return table[["resource", "frequency", "relative_pct", "cases", "activities", "top_activity"]]


def attribute_columns(df, max_unique=5000):
    """Atribut event/case selain kolom inti yang cocok untuk tabel frekuensi."""
    skip = {CASE, TIMESTAMP}
    return [
        c for c in df.columns
        if c not in skip and not str(c).startswith("_") and df[c].nunique(dropna=True) <= max_unique
    ]


def attribute_table(df, column):
    """Frekuensi nilai suatu atribut: jumlah event, %, jumlah case, % case."""
    if column not in df.columns:
        raise ValueError(f"Atribut '{column}' tidak ada di event log.")
    data = df[df[column].notna()]
    values = data[column].astype(str)
    total_events = len(data) or 1
    total_cases = df[CASE].nunique() or 1
    table = data.assign(_v=values).groupby("_v").agg(frequency=(CASE, "size"), cases=(CASE, "nunique"))
    table["relative_pct"] = table["frequency"] / total_events * 100
    table["case_pct"] = table["cases"] / total_cases * 100
    table = table.sort_values("frequency", ascending=False).reset_index().rename(columns={"_v": "value"})
    return table[["value", "frequency", "relative_pct", "cases", "case_pct"]]
