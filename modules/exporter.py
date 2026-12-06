"""
Modul Export untuk menyimpan event log terfilter (XES/CSV) dan laporan ringkasan.

export_filtered_xes memakai penulis XES sendiri (write_xes_dataframe):
pm4py.write_xes membangun objek EventLog per event lebih dulu sehingga pada
BPI Challenge 2017 (1,2 juta event) butuh ±3 menit, dan menulis nilai kosong
sebagai value="nan". Di sini setiap kolom diformat sekaligus (vektor) lalu
digabung per case, dan atribut kosong tidak ditulis (sesuai standar XES).
Hasilnya dapat dibaca kembali oleh pm4py.read_xes / ProM / Disco.
"""

from pathlib import Path

import numpy as np
import pandas as pd

from modules.trace_index import case_order

CASE = "case:concept:name"
CASE_PREFIX = "case:"

_EXTENSIONS = (
    ("Concept", "concept", "http://www.xes-standard.org/concept.xesext"),
    ("Time", "time", "http://www.xes-standard.org/time.xesext"),
    ("Organizational", "org", "http://www.xes-standard.org/org.xesext"),
    ("Lifecycle", "lifecycle", "http://www.xes-standard.org/lifecycle.xesext"),
)


def _escape(values):
    """Escape karakter khusus XML pada Series teks (hanya bila ada)."""
    for char, entity in (("&", "&amp;"), ("<", "&lt;"), (">", "&gt;"), ('"', "&quot;")):
        if values.str.contains(char, regex=False).any():
            values = values.str.replace(char, entity, regex=False)
    return values


def _is_bool_column(series):
    non_null = series.dropna()
    return len(non_null) > 0 and non_null.map(type).isin([bool, np.bool_]).all()


def _xes_values(series):
    """(tag XES, Series teks nilai, mask null) untuk satu kolom."""
    null = series.isna().to_numpy()
    if pd.api.types.is_datetime64_any_dtype(series):
        ts = series.dt.tz_convert("UTC") if series.dt.tz is not None else series
        text = np.datetime_as_string(ts.to_numpy(dtype="datetime64[ms]"), unit="ms")
        return "date", pd.Series(text, index=series.index, dtype="object") + "+00:00", null
    if pd.api.types.is_bool_dtype(series) or (series.dtype == object and _is_bool_column(series)):
        text = series.map({True: "true", False: "false"})
        return "boolean", text.astype("object"), null
    if pd.api.types.is_integer_dtype(series):
        return "int", series.astype("Int64").astype(str).astype("object"), null
    if pd.api.types.is_float_dtype(series):
        return "float", series.astype(str).astype("object"), null
    return "string", _escape(series.astype(str)).astype("object"), null


def _attribute_lines(frame, indent):
    """Series: per baris, gabungan elemen atribut XES (atribut kosong dilewati)."""
    lines = pd.Series("", index=frame.index, dtype="object")
    for column in frame.columns:
        tag, text, null = _xes_values(frame[column])
        key = _escape(pd.Series([str(column)])).iloc[0]
        element = f'{indent}<{tag} key="{key}" value="' + text + '" />\n'
        element[null] = ""
        lines = lines + element
    return lines


def write_xes_dataframe(dataframe, file_path, chunk_events=100_000):
    """Tulis DataFrame event log (gaya PM4Py) ke berkas .xes."""
    if CASE not in dataframe.columns:
        raise ValueError(f"Atribut wajib tidak ditemukan: {CASE}")
    order, _, starts, ends = case_order(dataframe)

    usable = [c for c in dataframe.columns if not str(c).startswith(("@@", "_"))]
    case_columns = [c for c in usable if str(c).startswith(CASE_PREFIX)]
    event_columns = [c for c in usable if c not in case_columns]

    path = Path(file_path)
    with open(path, "w", encoding="utf-8", newline="\n") as handle:
        handle.write('<?xml version="1.0" encoding="utf-8" ?>\n')
        handle.write('<log xes.version="1.0" xes.features="" xmlns="http://www.xes-standard.org/">\n')
        for name, prefix, uri in _EXTENSIONS:
            handle.write(f'\t<extension name="{name}" prefix="{prefix}" uri="{uri}" />\n')
        handle.write('\t<classifier name="Activity" keys="concept:name" />\n')

        # Diproses per potongan case (±chunk_events event) agar memori tetap kecil.
        first_case = 0
        while first_case < len(starts):
            last_case = int(np.searchsorted(ends, ends[first_case] - 1 + chunk_events, side="right"))
            last_case = max(last_case, first_case + 1)
            row_from, row_to = int(starts[first_case]), int(ends[last_case - 1])
            chunk = dataframe.iloc[order[row_from:row_to]].reset_index(drop=True)
            events = ("\t\t<event>\n" + _attribute_lines(chunk[event_columns], "\t\t\t")
                      + "\t\t</event>\n").tolist()
            local_starts = (starts[first_case:last_case] - row_from).tolist()
            local_ends = (ends[first_case:last_case] - row_from).tolist()
            firsts = chunk.iloc[local_starts][case_columns]
            firsts.columns = [str(c)[len(CASE_PREFIX):] for c in case_columns]
            heads = _attribute_lines(firsts.reset_index(drop=True), "\t\t").tolist()
            handle.write("".join(
                "\t<trace>\n" + head + "".join(events[a:b]) + "\t</trace>\n"
                for head, a, b in zip(heads, local_starts, local_ends)
            ))
            first_case = last_case
        handle.write("</log>\n")
    return path


def export_filtered_xes(dataframe, file_path):
    if dataframe is None or dataframe.empty:
        raise ValueError("Tidak ada data untuk diekspor.")
    return write_xes_dataframe(dataframe, file_path)


def export_filtered_csv(dataframe, file_path):
    if dataframe is None or dataframe.empty:
        raise ValueError("Tidak ada data untuk diekspor.")
    dataframe.to_csv(file_path, index=False, encoding="utf-8-sig")
