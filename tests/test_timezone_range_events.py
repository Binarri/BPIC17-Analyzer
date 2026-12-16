"""
Fitur untuk analisis berbasis zona waktu asli, rentang angka atribut, dan tabel event:
- modules.timezones: deteksi zona asli dari offset XES, konversi jam dinding <-> UTC
- filter timeframe memakai zona asli (batas bulan tidak bergeser seperti di UTC)
- filter attribute mode 'range' (inklusif, atribut teks berisi angka)
- tab Events di Statistics menampilkan event log aktif dengan timestamp zona asli
"""

import os

import pandas as pd
import pytest

from modules import filter_stack as fs
from modules.event_table import EventTableModel, event_columns, format_value
from modules.importer import import_xes
from modules.timezones import (
    detect_timezone,
    local_wall_to_utc,
    offsets_from_strings,
    to_local,
    tzinfo_for,
)

CASE, ACT, TS = "case:concept:name", "concept:name", "time:timestamp"


def test_offset_dari_teks_iso():
    offsets = offsets_from_strings(["2011-10-01T00:38:44.546+02:00", "2011-11-01T08:00:00+01:00",
                                    "2020-01-01T00:00:00Z", "2020-01-01T00:00:00-05:30", "tanpa offset"])
    assert offsets.iloc[:4].tolist() == [120, 60, 0, -330]
    assert pd.isna(offsets.iloc[4])


def test_deteksi_zona_musim_panas_dan_offset_tetap():
    texts = pd.Series(["2011-10-29T10:00:00+02:00", "2011-10-31T10:00:00+01:00", "2012-03-26T10:00:00+02:00"])
    utc = pd.to_datetime(texts, utc=True, format="ISO8601")
    assert detect_timezone(utc, offsets_from_strings(texts)) == "Europe/Amsterdam"

    fixed = pd.Series(["2026-01-01T08:00:00+07:00", "2026-07-01T08:00:00+07:00"])
    assert detect_timezone(pd.to_datetime(fixed, utc=True), offsets_from_strings(fixed)) == "UTC+07:00"
    utc_only = pd.Series(["2026-01-01T08:00:00Z"])
    assert detect_timezone(pd.to_datetime(utc_only, utc=True), offsets_from_strings(utc_only)) == "UTC"
    assert detect_timezone(pd.to_datetime(utc_only, utc=True), [float("nan")]) is None


def test_konversi_jam_dinding_ke_utc_dan_balik():
    start = local_wall_to_utc(pd.Timestamp("2011-11-01 00:00:00"), "Europe/Amsterdam")
    assert start == pd.Timestamp("2011-10-31 23:00:00", tz="UTC")
    assert local_wall_to_utc(pd.Timestamp("2026-01-01 07:00"), "UTC+07:00") == pd.Timestamp("2026-01-01 00:00", tz="UTC")
    assert to_local(start, "Europe/Amsterdam").strftime("%Y-%m-%d %H:%M") == "2011-11-01 00:00"
    assert tzinfo_for(None) == "UTC"


XES = """<?xml version="1.0" encoding="UTF-8"?>
<log xes.version="1.0" xmlns="http://www.xes-standard.org/">
  <trace><string key="concept:name" value="Okt"/><string key="AMOUNT_REQ" value="5000"/>
    <event><string key="concept:name" value="A"/><date key="time:timestamp" value="2011-10-31T23:30:00.000+01:00"/></event>
    <event><string key="concept:name" value="B"/><date key="time:timestamp" value="2011-11-02T10:00:00.000+01:00"/></event>
  </trace>
  <trace><string key="concept:name" value="NovAwal"/><string key="AMOUNT_REQ" value="10000"/>
    <event><string key="concept:name" value="A"/><date key="time:timestamp" value="2011-11-01T00:30:00.000+01:00"/></event>
    <event><string key="concept:name" value="B"/><date key="time:timestamp" value="2011-11-05T10:00:00.000+01:00"/></event>
  </trace>
  <trace><string key="concept:name" value="NovAkhir"/><string key="AMOUNT_REQ" value="20000"/>
    <event><string key="concept:name" value="A"/><date key="time:timestamp" value="2011-11-30T23:30:00.000+01:00"/></event>
    <event><string key="concept:name" value="B"/><date key="time:timestamp" value="2011-12-01T09:00:00.000+01:00"/></event>
  </trace>
  <trace><string key="concept:name" value="Musim"/><string key="AMOUNT_REQ" value="20001"/>
    <event><string key="concept:name" value="A"/><date key="time:timestamp" value="2011-10-20T10:00:00.000+02:00"/></event>
  </trace>
</log>
"""


@pytest.fixture
def imported(tmp_path):
    path = tmp_path / "zona.xes"
    path.write_text(XES, encoding="utf-8")
    return import_xes(path)


def test_importer_mencatat_zona_asli(imported):
    assert imported["source_timezone"] == "Europe/Amsterdam"


def test_filter_waktu_zona_asli_vs_utc(imported):
    df = imported["dataframe"]
    zone = imported["source_timezone"]
    start = local_wall_to_utc(pd.Timestamp("2011-11-01 00:00:00.000"), zone)
    end = local_wall_to_utc(pd.Timestamp("2011-11-30 23:59:59.999"), zone)
    started = fs.filter_timeframe(df, start, end, "started")
    assert sorted(started[CASE].unique()) == ["NovAkhir", "NovAwal"]

    # Di UTC batas bulan bergeser 1 jam: 'NovAwal' (00:30 lokal = 23:30 UTC, 31 Okt) hilang.
    utc = fs.filter_timeframe(df, pd.Timestamp("2011-11-01", tz="UTC"),
                              pd.Timestamp("2011-11-30 23:59:59.999", tz="UTC"), "started")
    assert sorted(utc[CASE].unique()) == ["NovAkhir"]

    after = fs.filter_timeframe(started, local_wall_to_utc(pd.Timestamp("2011-12-01"), zone), None, "intersecting")
    assert after[CASE].unique().tolist() == ["NovAkhir"]

    label = fs.describe_filter({"type": "timeframe", "start": start, "end": end, "mode": "started", "timezone": zone})
    assert "2011-11-01 00:00:00" in label and "Europe/Amsterdam" in label


def test_filter_rentang_angka_inklusif_pada_atribut_teks(imported):
    df = imported["dataframe"]
    assert df["case:AMOUNT_REQ"].dtype == object or pd.api.types.is_string_dtype(df["case:AMOUNT_REQ"])
    result = fs.apply_filter(df, {"type": "attribute", "column": "case:AMOUNT_REQ", "values": [],
                                  "mode": "range", "min": 10000, "max": 20000})
    assert sorted(result[CASE].unique()) == ["NovAkhir", "NovAwal"]
    assert len(result) == 4  # seluruh event case tetap utuh
    label = fs.describe_filter({"type": "attribute", "column": "case:AMOUNT_REQ", "mode": "range", "min": 10000.0, "max": 20000.0})
    assert "10,000" in label and "20,000" in label and "inklusif" in label


def test_rentang_ditolak_untuk_atribut_bukan_angka(imported):
    with pytest.raises(ValueError, match="bukan angka"):
        fs.filter_attribute(imported["dataframe"], ACT, [], "range", 0, 1)
    assert fs.numeric_values(imported["dataframe"][ACT]) is None
    assert fs.numeric_values(imported["dataframe"][TS]) is None


def test_tabel_event_zona_asli(imported):
    df = imported["dataframe"]
    assert event_columns(df)[:3] == [CASE, ACT, TS]
    model = EventTableModel()
    model.set_frame(df, imported["source_timezone"])
    assert model.rowCount() == len(df) == 7
    ts_col = event_columns(df).index(TS)
    texts = {model.data(model.index(r, ts_col)) for r in range(model.rowCount())}
    assert "2011-10-31 23:30:00.000+01:00" in texts
    assert "2011-10-20 10:00:00.000+02:00" in texts
    assert "Europe/Amsterdam" in model.headerData(ts_col, __import__("PySide6.QtCore", fromlist=["Qt"]).Qt.Orientation.Horizontal)
    assert format_value(float("nan")) == "" and format_value(20000.0) == "20000"


@pytest.fixture(scope="module")
def qapp():
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    QtWidgets = pytest.importorskip("PySide6.QtWidgets")
    return QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


def test_panel_filter_memakai_zona_asli_dan_rentang(qapp, imported):
    from modules.filter_panel import FilterPanel
    from PySide6.QtCore import QDateTime, QTimeZone

    panel = FilterPanel()
    panel.set_log(imported["dataframe"], imported["source_timezone"])
    assert panel.tf_zone.currentData() == "Europe/Amsterdam"
    assert panel.tf_start.dateTime().toString("yyyy-MM-dd HH:mm:ss.zzz") == "2011-10-20 10:00:00.000"

    panel.type_combo.setCurrentIndex([panel.type_combo.itemData(i) for i in range(panel.type_combo.count())].index("timeframe"))
    def wall(text):
        parsed = QDateTime.fromString(text, "yyyy-MM-dd HH:mm:ss.zzz")
        return QDateTime(parsed.date(), parsed.time(), QTimeZone.utc())

    panel.tf_start.setDateTime(wall("2011-11-01 00:00:00.000"))
    panel.tf_end.setDateTime(wall("2011-11-30 23:59:59.999"))
    panel.tf_mode.setCurrentIndex([panel.tf_mode.itemData(i) for i in range(panel.tf_mode.count())].index("started"))
    spec = panel.current_spec()
    assert spec["start"] == pd.Timestamp("2011-10-31 23:00:00", tz="UTC")
    assert spec["end"] == pd.Timestamp("2011-11-30 22:59:59.999", tz="UTC")
    assert sorted(fs.apply_filter(imported["dataframe"], spec)[CASE].unique()) == ["NovAkhir", "NovAwal"]

    panel.type_combo.setCurrentIndex([panel.type_combo.itemData(i) for i in range(panel.type_combo.count())].index("attribute"))
    panel.at_column.setCurrentText("case:AMOUNT_REQ")
    panel.at_mode.setCurrentIndex([panel.at_mode.itemData(i) for i in range(panel.at_mode.count())].index("range"))
    assert panel.at_range_box.isVisibleTo(panel) and not panel.at_values.isVisibleTo(panel)
    assert (panel.at_min.value(), panel.at_max.value()) == (5000, 20001)
    panel.at_min.setValue(10000)
    panel.at_max.setValue(20000)
    spec = panel.current_spec()
    assert spec == {"type": "attribute", "column": "case:AMOUNT_REQ", "values": [], "mode": "range",
                    "min": 10000.0, "max": 20000.0}

    panel.at_column.setCurrentText(ACT)
    with pytest.raises(ValueError, match="bukan angka"):
        panel.current_spec()
