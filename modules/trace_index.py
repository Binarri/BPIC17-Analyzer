"""
Operasi trace yang cepat untuk log besar.

Banyak modul butuh "urutkan event per case lalu gabungkan aktivitasnya"
(varian, filter variation, conformance). Cara langsung
`sort_values([case, timestamp]).groupby(case).agg(lambda s: '→'.join(s))`
memanggil fungsi Python sekali per case dan mengurutkan teks; pada BPIC17
(31.509 case, 1,2 juta event) itu ~5 detik. Di sini pengurutan memakai kode
integer (np.lexsort, stabil) dan penggabungan dilakukan per potongan list,
hasilnya identik dengan cara lama.
"""

import numpy as np
import pandas as pd

CASE = "case:concept:name"
ACTIVITY = "concept:name"
TIMESTAMP = "time:timestamp"


def case_order(df):
    """
    Posisi baris df terurut per case (case id naik) lalu timestamp, stabil.

    Mengembalikan (order, case_values, starts, ends): order = indeks posisi
    baris terurut; case_values = id case unik terurut; starts/ends = batas
    potongan setiap case di dalam order.
    """
    codes, uniques = pd.factorize(df[CASE], sort=True)
    ts = df[TIMESTAMP]
    if isinstance(ts.dtype, pd.DatetimeTZDtype) or pd.api.types.is_datetime64_any_dtype(ts):
        keys = ts.to_numpy(dtype="datetime64[ns]").view("int64").copy()
        keys[ts.isna().to_numpy()] = np.iinfo("int64").max   # NaT di akhir (na_position='last')
    else:
        keys = pd.to_datetime(ts, utc=True, errors="coerce")
        nat = keys.isna().to_numpy()
        keys = keys.to_numpy(dtype="datetime64[ns]").view("int64").copy()
        keys[nat] = np.iinfo("int64").max
    order = np.lexsort((keys, codes))
    sorted_codes = codes[order]
    boundaries = np.flatnonzero(np.diff(sorted_codes)) + 1
    starts = np.concatenate(([0], boundaries))
    ends = np.concatenate((boundaries, [len(order)]))
    case_values = uniques[sorted_codes[starts]] if len(order) else uniques[:0]
    return order, case_values, starts, ends


def case_traces(df, separator):
    """Series: case (terurut) -> string trace aktivitas yang digabung separator."""
    if df.empty:
        return pd.Series(dtype="object", name=ACTIVITY)
    order, case_values, starts, ends = case_order(df)
    activities = df[ACTIVITY].astype(str).to_numpy()[order].tolist()
    join = separator.join
    traces = [join(activities[s:e]) for s, e in zip(starts.tolist(), ends.tolist())]
    return pd.Series(traces, index=pd.Index(case_values, name=CASE), name=ACTIVITY)


def case_durations_days(df):
    """Series: case (terurut) -> durasi (hari) = timestamp maks - min."""
    ts = pd.to_datetime(df[TIMESTAMP], errors="coerce", utc=True)
    grouped = ts.groupby(df[CASE], sort=True)
    return (grouped.max() - grouped.min()).dt.total_seconds() / 86400.0
