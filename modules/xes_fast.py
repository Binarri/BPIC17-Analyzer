"""
Pembaca XES cepat: XES / XES.gz langsung ke pandas DataFrame.

pm4py.read_xes membangun objek EventLog (Trace/Event per event) lalu
mengonversinya ke DataFrame; pada BPI Challenge 2017 (1,2 juta event)
langkah itu memakan ~100 detik. Modul ini mem-parsing XML secara streaming
dengan lxml (parser C) dan langsung mengisi kolom-kolom DataFrame,
sehingga hasilnya sama dengan pm4py.read_xes (kolom, urutan event, tipe)
tetapi jauh lebih cepat.

Aturan yang diikuti sama dengan PM4Py:
  * atribut event -> kolom bernama sama;
  * atribut trace -> kolom berawalan 'case:' (diulang di setiap event);
  * date -> datetime UTC, int -> int64 (float bila ada yang kosong),
    float -> float, boolean -> bool;
  * atribut bersarang: disimpan nilai induknya saja (PM4Py menyimpan dict
    {'value', 'children'} yang tidak bisa dipakai filter/statistik); list diabaikan.

Bila parsing gagal, modules.importer memakai pm4py.read_xes seperti semula.
"""

import gzip
from pathlib import Path

import pandas as pd
from lxml import etree

from modules.timezones import detect_timezone, offsets_from_strings

_TYPED = {"string", "date", "int", "float", "boolean", "id"}


def _local(tag):
    """Nama tag tanpa namespace."""
    return tag.rsplit("}", 1)[-1] if tag[0] == "{" else tag


def read_xes_dataframe(file_path):
    """Baca berkas .xes / .xes.gz menjadi DataFrame bergaya PM4Py."""
    path = Path(file_path)
    rows = []
    types = {}

    if path.name.lower().endswith(".gz"):
        with gzip.open(path, "rb") as handle:
            return _parse(handle, rows, types)
    with open(path, "rb") as handle:
        return _parse(handle, rows, types)


def _parse(handle, rows, types):
    trace_start = 0
    context = etree.iterparse(handle, events=("end",), tag=("{*}event", "{*}trace"),
                              huge_tree=True, remove_comments=True)
    for _, element in context:
        if _local(element.tag) == "event":
            if _local(element.getparent().tag) != "trace":
                continue
            attrs = {}
            for child in element:
                key = child.get("key")
                if key is not None:
                    attrs[key] = child.get("value")
                    if key not in types:
                        tag = child.tag
                        types[key] = _local(tag) if tag.__class__ is str else "string"
            rows.append(attrs)
            element.clear(keep_tail=True)
            continue

        case_attrs = {}
        for child in element:
            tag = child.tag
            if tag.__class__ is not str:
                continue
            kind = _local(tag)
            if kind in _TYPED:
                key = child.get("key")
                if key is not None:
                    case_key = "case:" + key
                    case_attrs[case_key] = child.get("value")
                    types.setdefault(case_key, kind)
        if case_attrs:
            for index in range(trace_start, len(rows)):
                rows[index].update(case_attrs)
        trace_start = len(rows)
        element.clear(keep_tail=True)
        parent = element.getparent()
        if parent is not None:
            while element.getprevious() is not None:
                del parent[0]

    if not rows:
        return pd.DataFrame()
    frame = pd.DataFrame.from_records(rows)
    return _convert_types(frame, types)


def _convert_types(frame, types):
    for key in frame.columns:
        kind = types.get(key, "string")
        series = frame[key]
        if kind == "date":
            converted = pd.to_datetime(series, utc=True, errors="coerce", format="ISO8601")
            if key == "time:timestamp":
                try:
                    frame.attrs["source_timezone"] = detect_timezone(
                        converted, offsets_from_strings(series)
                    )
                except Exception:
                    frame.attrs["source_timezone"] = None
            frame[key] = converted
        elif kind == "int":
            numeric = pd.to_numeric(series, errors="coerce")
            frame[key] = numeric.astype("int64") if numeric.notna().all() else numeric.astype("float64")
        elif kind == "float":
            frame[key] = pd.to_numeric(series, errors="coerce").astype("float64")
        elif kind == "boolean":
            frame[key] = series.map({"true": True, "false": False, "True": True, "False": False})
    return frame
