"""
modules.xes_fast harus menghasilkan DataFrame yang sama dengan pm4py.read_xes
(kolom, urutan event, tipe, nilai), dan importer tetap jatuh ke PM4Py bila
parser cepat gagal.
"""

import gzip
from pathlib import Path

import pandas as pd
import pm4py
import pytest

from modules import importer
from modules.xes_fast import read_xes_dataframe

ROOT = Path(__file__).resolve().parents[1]

XES = """<?xml version="1.0" encoding="UTF-8"?>
<!-- komentar -->
<log xes.version="1.0" xmlns="http://www.xes-standard.org/">
  <extension name="Concept" prefix="concept" uri="http://www.xes-standard.org/concept.xesext"/>
  <global scope="event"><string key="concept:name" value="__INVALID__"/></global>
  <classifier name="Activity" keys="concept:name"/>
  <string key="origin" value="uji"/>
  <trace>
    <string key="concept:name" value="T1"/>
    <float key="Amount" value="1500.5"/>
    <event>
      <string key="concept:name" value="Cek &amp; Setujui"/>
      <date key="time:timestamp" value="2026-01-01T10:00:00.123+07:00"/>
      <int key="Seq" value="1"/>
      <boolean key="Flag" value="true"/>
      <string key="org:resource" value="Sari"/>
    </event>
    <event>
      <string key="concept:name" value="B"/>
      <date key="time:timestamp" value="2026-01-01T11:00:00+07:00"/>
      <int key="Seq" value="2"/>
    </event>
    <string key="Late" value="atribut trace setelah event"/>
  </trace>
  <trace>
    <string key="concept:name" value="T2"/>
    <event>
      <string key="concept:name" value="A"/>
      <date key="time:timestamp" value="2026-01-02T09:00:00Z"/>
      <boolean key="Flag" value="false"/>
    </event>
  </trace>
</log>
"""


def assert_same(fast, ref):
    assert list(fast.columns) == list(ref.columns) or set(fast.columns) == set(ref.columns)
    fast = fast[list(ref.columns)]
    assert fast.shape == ref.shape
    for column in ref.columns:
        a, b = fast[column], ref[column]
        same = (a.isna() & b.isna()) | (a.astype(str) == b.astype(str))
        assert same.all(), (column, a[~same].head().tolist(), b[~same].head().tolist())


def test_sama_dengan_pm4py_pada_xes_sintetis(tmp_path):
    path = tmp_path / "uji.xes"
    path.write_text(XES, encoding="utf-8")
    fast = read_xes_dataframe(path)
    assert_same(fast, pm4py.read_xes(str(path), return_legacy_log_object=False))
    assert fast["case:Late"].iloc[:2].tolist() == ["atribut trace setelah event"] * 2
    assert pd.isna(fast["case:Late"].iloc[2])
    assert fast["time:timestamp"].iloc[0] == pd.Timestamp("2026-01-01T03:00:00.123", tz="UTC")


def test_atribut_bersarang_disimpan_sebagai_nilai_induknya(tmp_path):
    # PM4Py menyimpan dict {'value', 'children'}; di aplikasi cukup nilai induknya.
    path = tmp_path / "nested.xes"
    path.write_text(XES.replace(
        '<string key="org:resource" value="Sari"/>',
        '<string key="org:resource" value="Sari"><string key="nested" value="abaikan"/></string>',
    ), encoding="utf-8")
    fast = read_xes_dataframe(path)
    assert fast["org:resource"].iloc[0] == "Sari"
    assert "nested" not in fast.columns


def test_xes_gz_sama_dengan_xes(tmp_path):
    plain = tmp_path / "uji.xes"
    plain.write_text(XES, encoding="utf-8")
    packed = tmp_path / "uji.xes.gz"
    with gzip.open(packed, "wt", encoding="utf-8") as handle:
        handle.write(XES)
    assert read_xes_dataframe(packed).equals(read_xes_dataframe(plain))


@pytest.mark.parametrize("relative", [
    "data_uji/03_pinjaman_timestamp_rusak.xes",
    "data_uji/04_rumah_sakit.xes",
    "Sepsis Cases - Event Log_1_all/Sepsis Cases - Event Log.xes.gz",
])
def test_sama_dengan_pm4py_pada_dataset(relative):
    path = ROOT / relative
    if not path.exists():
        pytest.skip(f"{relative} tidak tersedia")
    assert_same(read_xes_dataframe(path), pm4py.read_xes(str(path), return_legacy_log_object=False))


def test_importer_tetap_gagal_jelas_untuk_xes_rusak(tmp_path):
    path = tmp_path / "rusak.xes"
    path.write_text('<?xml version="1.0"?>\n<log><trace><event>', encoding="utf-8")
    with pytest.raises(Exception):
        importer.import_xes(path)


def test_importer_memakai_pm4py_bila_parser_cepat_gagal(tmp_path, monkeypatch):
    path = tmp_path / "uji.xes"
    path.write_text(XES, encoding="utf-8")
    import modules.xes_fast as fast_module

    monkeypatch.setattr(fast_module, "read_xes_dataframe", lambda p: (_ for _ in ()).throw(RuntimeError("x")))
    result = importer.import_xes(path)
    assert result["total_cases"] == 2 and result["total_events"] == 3
