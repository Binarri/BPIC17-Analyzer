"""
Tumpukan filter ala Disco.

Setiap filter adalah dict {"type": ..., parameter...}. Filter diterapkan
berurutan; setiap langkah mencatat sisa case dan event sehingga pengguna dapat
melihat dampak tiap filter (seperti filter stack di Disco).

Jenis filter (nama mengikuti Disco):
- timeframe  : rentang waktu; mode contained / intersecting / started /
               completed (level case) atau trim (memotong event).
- performance: durasi case (hari) atau jumlah event per case dalam rentang.
- endpoints  : aktivitas awal/akhir; mode discard (buang case yang tidak sesuai)
               atau trim (potong event sebelum awal / sesudah akhir).
- attribute  : atribut apa pun (activity, resource, kolom lain); mode
               keep_events / remove_events (level event), mandatory /
               forbidden (level case), atau range (level case: nilai angka
               min–maks inklusif, cocok untuk atribut case seperti AMOUNT_REQ
               yang di XES tersimpan sebagai teks).
- variation  : varian (urutan aktivitas); mode top_n, min_cases, atau selected.
- follower   : A diikuti B secara directly / eventually; keep (case yang cocok)
               atau remove (never followed).

Urutan event per case: timestamp, stabil terhadap urutan baris asal.
"""

import numpy as np
import pandas as pd

from modules.timezones import describe as describe_timezone, to_local
from modules.trace_index import case_order, case_traces

CASE = "case:concept:name"
ACTIVITY = "concept:name"
TIMESTAMP = "time:timestamp"
VARIANT_SEPARATOR = " → "

TIMEFRAME_MODES = ("contained", "intersecting", "started", "completed", "trim")
ENDPOINT_MODES = ("discard", "trim")
ATTRIBUTE_MODES = ("keep_events", "remove_events", "mandatory", "forbidden", "range")
VARIATION_MODES = ("top_n", "min_cases", "selected")
FOLLOWER_RELATIONS = ("directly", "eventually")


def _ordered(df):
    """Event terurut per case lalu timestamp (stabil) + posisi dalam case (_pos)."""
    order, _, starts, ends = case_order(df)
    out = df.iloc[order]
    lengths = ends - starts
    positions = np.arange(len(order)) - np.repeat(starts, lengths)
    return out.assign(_pos=positions)


def _keep_cases(df, case_ids):
    return df[df[CASE].isin(set(case_ids))]


def _to_utc(value):
    if value is None:
        return None
    ts = pd.Timestamp(value)
    return ts.tz_convert("UTC") if ts.tzinfo else ts.tz_localize("UTC")


def case_variants(df):
    """Series case -> string varian (aktivitas berurutan)."""
    return case_traces(df, VARIANT_SEPARATOR)


def variant_table(df):
    """Tabel varian: Variant, Trace, Cases, Percentage, urut dari yang terbanyak."""
    variants = case_variants(df)
    counts = variants.value_counts()
    total = int(counts.sum()) or 1
    table = pd.DataFrame({"Trace": counts.index, "Cases": counts.values})
    table.insert(0, "Variant", [f"Variant {i + 1}" for i in range(len(table))])
    table["Percentage"] = (table["Cases"] / total * 100).round(2)
    return table


def filter_timeframe(df, start=None, end=None, mode="intersecting"):
    if mode not in TIMEFRAME_MODES:
        raise ValueError(f"Mode timeframe tidak dikenal: {mode}")
    start, end = _to_utc(start), _to_utc(end)
    ts = df[TIMESTAMP]
    inside = pd.Series(True, index=df.index)
    if start is not None:
        inside &= ts >= start
    if end is not None:
        inside &= ts <= end
    if mode == "trim":
        return df[inside]

    bounds = df.groupby(CASE, sort=False)[TIMESTAMP].agg(["min", "max"])
    lo, hi = bounds["min"], bounds["max"]
    ok_start = (lo >= start) if start is not None else pd.Series(True, index=bounds.index)
    ok_end = (hi <= end) if end is not None else pd.Series(True, index=bounds.index)
    if mode == "contained":
        keep = ok_start & ok_end
    elif mode == "started":
        keep = ok_start & ((lo <= end) if end is not None else True)
    elif mode == "completed":
        keep = ok_end & ((hi >= start) if start is not None else True)
    else:
        keep = df.loc[inside, CASE].drop_duplicates()
        return _keep_cases(df, keep)
    return _keep_cases(df, bounds.index[keep])


def filter_performance(df, metric="duration_days", minimum=None, maximum=None):
    grouped = df.groupby(CASE, sort=False)
    if metric == "duration_days":
        b = grouped[TIMESTAMP].agg(["min", "max"])
        value = (b["max"] - b["min"]).dt.total_seconds() / 86400.0
    elif metric == "events":
        value = grouped.size()
    else:
        raise ValueError(f"Metrik performance tidak dikenal: {metric}")
    keep = pd.Series(True, index=value.index)
    if minimum is not None:
        keep &= value >= float(minimum)
    if maximum is not None:
        keep &= value <= float(maximum)
    return _keep_cases(df, value.index[keep])


def filter_endpoints(df, start_activities=None, end_activities=None, mode="discard"):
    if mode not in ENDPOINT_MODES:
        raise ValueError(f"Mode endpoints tidak dikenal: {mode}")
    starts = set(start_activities or [])
    ends = set(end_activities or [])
    ordered = _ordered(df)
    acts = ordered[ACTIVITY].astype(str)

    if mode == "discard":
        first = ordered.groupby(CASE, sort=False)[ACTIVITY].first().astype(str)
        last = ordered.groupby(CASE, sort=False)[ACTIVITY].last().astype(str)
        keep = pd.Series(True, index=first.index)
        if starts:
            keep &= first.isin(starts)
        if ends:
            keep &= last.isin(ends)
        return _keep_cases(df, first.index[keep])

    pos = ordered["_pos"]
    first_start = (pos.where(acts.isin(starts)) if starts else pos).groupby(ordered[CASE], sort=False).min()
    last_end = (pos.where(acts.isin(ends)) if ends else pos).groupby(ordered[CASE], sort=False).max()
    lo = ordered[CASE].map(first_start)
    hi = ordered[CASE].map(last_end)
    mask = lo.notna() & hi.notna() & (pos >= lo) & (pos <= hi)
    return ordered[mask].drop(columns="_pos")


def numeric_values(series):
    """Nilai angka dari kolom (teks angka ikut dikonversi); None bila bukan kolom angka."""
    if pd.api.types.is_bool_dtype(series) or pd.api.types.is_datetime64_any_dtype(series):
        return None
    numeric = pd.to_numeric(series, errors="coerce")
    present = series.notna()
    if not present.any() or numeric[present].isna().any():
        return None
    return numeric


def filter_attribute(df, column, values, mode="keep_events", minimum=None, maximum=None):
    if mode not in ATTRIBUTE_MODES:
        raise ValueError(f"Mode attribute tidak dikenal: {mode}")
    if column not in df.columns:
        raise ValueError(f"Atribut '{column}' tidak ada di event log.")
    if mode == "range":
        numeric = numeric_values(df[column])
        if numeric is None:
            raise ValueError(f"Atribut '{column}' bukan angka sehingga tidak bisa difilter dengan rentang.")
        hit = numeric.notna()
        if minimum is not None:
            hit &= numeric >= float(minimum)
        if maximum is not None:
            hit &= numeric <= float(maximum)
        return _keep_cases(df, set(df.loc[hit, CASE]))
    chosen = set(str(v) for v in (values or []))
    hit = df[column].astype(str).isin(chosen) & df[column].notna()
    if mode == "keep_events":
        return df[hit]
    if mode == "remove_events":
        return df[~hit]
    cases_hit = set(df.loc[hit, CASE])
    if mode == "mandatory":
        return _keep_cases(df, cases_hit)
    return df[~df[CASE].isin(cases_hit)]


def filter_variation(df, mode="top_n", n=None, min_cases=None, selected=None):
    if mode not in VARIATION_MODES:
        raise ValueError(f"Mode variation tidak dikenal: {mode}")
    variants = case_variants(df)
    counts = variants.value_counts()
    if mode == "top_n":
        allowed = set(counts.index[: int(n or 0)])
    elif mode == "min_cases":
        allowed = set(counts.index[counts >= int(min_cases or 1)])
    else:
        allowed = set(selected or [])
    return _keep_cases(df, variants.index[variants.isin(allowed)])


def filter_follower(df, source, target, relation="eventually", keep=True):
    if relation not in FOLLOWER_RELATIONS:
        raise ValueError(f"Relasi follower tidak dikenal: {relation}")
    ordered = _ordered(df)
    acts = ordered[ACTIVITY].astype(str)
    if relation == "directly":
        nxt = acts.groupby(ordered[CASE], sort=False).shift(-1)
        matched = set(ordered.loc[(acts == source) & (nxt == target), CASE])
    else:
        pos = ordered["_pos"]
        first_a = pos.where(acts == source).groupby(ordered[CASE], sort=False).min()
        last_b = pos.where(acts == target).groupby(ordered[CASE], sort=False).max()
        both = pd.concat([first_a, last_b], axis=1, keys=["a", "b"]).dropna()
        matched = set(both.index[both["a"] < both["b"]])
    if keep:
        return _keep_cases(df, matched)
    return df[~df[CASE].isin(matched)]


_DISPATCH = {
    "timeframe": lambda df, f: filter_timeframe(df, f.get("start"), f.get("end"), f.get("mode", "intersecting")),
    "performance": lambda df, f: filter_performance(df, f.get("metric", "duration_days"), f.get("min"), f.get("max")),
    "endpoints": lambda df, f: filter_endpoints(df, f.get("start_activities"), f.get("end_activities"), f.get("mode", "discard")),
    "attribute": lambda df, f: filter_attribute(df, f["column"], f.get("values"), f.get("mode", "keep_events"), f.get("min"), f.get("max")),
    "variation": lambda df, f: filter_variation(df, f.get("mode", "top_n"), f.get("n"), f.get("min_cases"), f.get("selected")),
    "follower": lambda df, f: filter_follower(df, f["source"], f["target"], f.get("relation", "eventually"), f.get("keep", True)),
}
FILTER_TYPES = tuple(_DISPATCH)


def apply_filter(df, spec):
    kind = spec.get("type")
    if kind not in _DISPATCH:
        raise ValueError(f"Jenis filter tidak dikenal: {kind}")
    return _DISPATCH[kind](df, spec).reset_index(drop=True)


def apply_filter_stack(df, filters):
    """
    Terapkan filter berurutan. Mengembalikan (df_hasil, langkah), langkah berisi
    label, sisa cases, sisa events, dan persen case terhadap log awal.
    """
    total_cases = int(df[CASE].nunique()) or 1
    steps = []
    current = df
    for spec in filters:
        current = apply_filter(current, spec)
        cases = int(current[CASE].nunique())
        steps.append({
            "label": describe_filter(spec),
            "cases": cases,
            "events": int(len(current)),
            "case_pct": round(cases / total_cases * 100, 2),
        })
    return current, steps


def _short(values, limit=3):
    values = [str(v) for v in (values or [])]
    if len(values) <= limit:
        return ", ".join(values)
    return ", ".join(values[:limit]) + f", … (+{len(values) - limit})"


def describe_filter(spec):
    kind = spec.get("type")
    if kind == "timeframe":
        zone = spec.get("timezone")
        if zone:
            fmt = lambda v: to_local(v, zone).strftime("%Y-%m-%d %H:%M:%S") if v is not None else "…"
            return (f"Timeframe [{spec.get('mode')}] {fmt(spec.get('start'))} s/d {fmt(spec.get('end'))}"
                    f" ({describe_timezone(zone)})")
        fmt = lambda v: pd.Timestamp(v).strftime("%Y-%m-%d") if v is not None else "…"
        return f"Timeframe [{spec.get('mode')}] {fmt(spec.get('start'))} s/d {fmt(spec.get('end'))}"
    if kind == "performance":
        label = "Durasi case (hari)" if spec.get("metric") == "duration_days" else "Jumlah event/case"
        return f"Performance: {label} {spec.get('min', '…')} – {spec.get('max', '…')}"
    if kind == "endpoints":
        return (f"Endpoints [{spec.get('mode')}] awal: {_short(spec.get('start_activities')) or 'semua'}; "
                f"akhir: {_short(spec.get('end_activities')) or 'semua'}")
    if kind == "attribute":
        if spec.get("mode") == "range":
            bound = lambda v: f"{float(v):,.2f}".rstrip("0").rstrip(".") if v is not None else "…"
            return (f"Attribute {spec.get('column')} [rentang angka, inklusif]: "
                    f"{bound(spec.get('min'))} – {bound(spec.get('max'))}")
        return f"Attribute {spec.get('column')} [{spec.get('mode')}]: {_short(spec.get('values'))}"
    if kind == "variation":
        mode = spec.get("mode")
        if mode == "top_n":
            return f"Variation: {spec.get('n')} varian teratas"
        if mode == "min_cases":
            return f"Variation: varian dengan ≥ {spec.get('min_cases')} case"
        return f"Variation: {len(spec.get('selected') or [])} varian terpilih"
    if kind == "follower":
        verb = "langsung diikuti" if spec.get("relation") == "directly" else "akhirnya diikuti"
        action = "Simpan" if spec.get("keep", True) else "Buang"
        return f"Follower: {action} case '{spec.get('source')}' {verb} '{spec.get('target')}'"
    return str(spec)
