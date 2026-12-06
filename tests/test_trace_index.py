"""
modules.trace_index harus identik dengan cara lama (sort_values stabil +
groupby + join), termasuk timestamp kembar, NaT, dan case yang tidak urut.
"""

import numpy as np
import pandas as pd

from modules import trace_index
from modules.conformance import case_variants as conformance_case_variants
from modules.statistics import case_table
from modules.variants import analyze_variants

CASE, ACT, TS = "case:concept:name", "concept:name", "time:timestamp"


def random_log(seed=7, cases=300):
    rng = np.random.default_rng(seed)
    rows = []
    for c in rng.permutation(cases):
        for _ in range(rng.integers(1, 8)):
            # jam dibulatkan agar banyak timestamp kembar dalam satu case
            ts = pd.Timestamp("2026-01-01", tz="UTC") + pd.Timedelta(hours=int(rng.integers(0, 6)))
            rows.append((f"c{c}", "abcde"[rng.integers(0, 5)], ts))
    df = pd.DataFrame(rows, columns=[CASE, ACT, TS]).sample(frac=1, random_state=seed)
    df.loc[df.index[:5], TS] = pd.NaT
    return df.reset_index(drop=True)


def naive_traces(df, sep):
    ordered = df.sort_values([CASE, TS], kind="stable", na_position="last")
    return ordered.groupby(CASE, sort=False)[ACT].agg(lambda s: sep.join(s.astype(str)))


def test_case_traces_identik_dengan_cara_lama():
    df = random_log()
    new = trace_index.case_traces(df, " → ")
    old = naive_traces(df, " → ")
    assert new.index.tolist() == old.index.tolist()
    assert new.tolist() == old.tolist()


def test_case_order_mengikuti_sort_values_stabil():
    df = random_log(seed=3)
    order, cases, starts, ends = trace_index.case_order(df)
    expected = df.sort_values([CASE, TS], kind="stable", na_position="last").index.to_numpy()
    assert (order == expected).all()
    assert len(cases) == df[CASE].nunique() and (ends - starts).sum() == len(df)


def test_case_table_dan_varian_tetap_konsisten():
    df = random_log(seed=11).dropna(subset=[TS])
    table = case_table(df)
    assert table["case"].tolist() == sorted(df[CASE].unique())
    assert table["events"].sum() == len(df)
    variants = analyze_variants(df)
    assert variants["Cases"].sum() == df[CASE].nunique()
    assert len(variants) == table["trace"].nunique()


def test_conformance_case_variants_mempertahankan_urutan_baris():
    df = random_log(seed=5)
    variants, cases = conformance_case_variants(df)
    old = df.groupby(CASE, sort=False)[ACT].agg(lambda s: tuple(str(a) for a in s))
    assert cases["case"].tolist() == old.index.astype(str).tolist()
    lookup = dict(zip(variants["variant_id"], variants["trace"]))
    assert [lookup[v] for v in cases["variant_id"]] == old.tolist()


def test_log_kosong():
    empty = pd.DataFrame(columns=[CASE, ACT, TS])
    empty[TS] = pd.to_datetime(empty[TS], utc=True)
    assert trace_index.case_traces(empty, "-").empty
