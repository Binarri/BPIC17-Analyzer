"""
Impor event log dari CSV dengan pemetaan kolom (ala Disco).

Pengguna memilih kolom mana yang berperan sebagai Case ID, Activity,
Timestamp, serta (opsional) Resource dan Lifecycle. Kolom lain dipertahankan
sebagai atribut event. Setelah dipetakan, data diformat dengan
pm4py.format_dataframe sehingga memakai nama atribut standar XES
(case:concept:name, concept:name, time:timestamp) dan dapat dipakai oleh
semua fitur aplikasi tanpa perubahan.

Hasil build_event_log memiliki struktur yang sama dengan
modules.importer.import_xes.
"""

import csv
from pathlib import Path
from time import perf_counter

import pandas as pd
import pm4py

CASE_KEY = "case:concept:name"
ACTIVITY_KEY = "concept:name"
TIMESTAMP_KEY = "time:timestamp"
RESOURCE_KEY = "org:resource"
LIFECYCLE_KEY = "lifecycle:transition"

ROLES = ("case", "activity", "timestamp", "resource", "lifecycle")
REQUIRED_ROLES = ("case", "activity", "timestamp")
ROLE_TARGET = {
    "case": CASE_KEY,
    "activity": ACTIVITY_KEY,
    "timestamp": TIMESTAMP_KEY,
    "resource": RESOURCE_KEY,
    "lifecycle": LIFECYCLE_KEY,
}

# Kata kunci untuk menebak peran kolom dari namanya (urut prioritas).
ROLE_HINTS = {
    "case": ("case:concept:name", "case id", "caseid", "case_id", "case", "kasus", "trace", "id"),
    "activity": ("concept:name", "activity", "aktivitas", "kegiatan", "event", "task", "tugas",
                 "action", "step", "langkah"),
    "timestamp": ("time:timestamp", "timestamp", "complete time", "end time", "waktu", "time",
                  "tanggal", "date", "start time"),
    "resource": ("org:resource", "resource", "user", "employee", "performer", "staff", "agent",
                 "petugas", "pelaksana", "pegawai"),
    "lifecycle": ("lifecycle:transition", "lifecycle", "transition", "status"),
}


def detect_separator(file_path, sample_size=20000):
    """Tebak pemisah kolom (koma, titik koma, tab, pipa) dari awal berkas."""
    with open(file_path, "r", encoding="utf-8-sig", errors="replace") as handle:
        sample = handle.read(sample_size)
    try:
        return csv.Sniffer().sniff(sample, delimiters=",;\t|").delimiter
    except csv.Error:
        return ","


def read_csv_file(file_path, separator=None, nrows=None):
    """Baca CSV sebagai teks (semua kolom str) agar tidak ada konversi tak sengaja."""
    path = Path(file_path)
    if not path.is_file():
        raise FileNotFoundError(f"File tidak ditemukan: {path}")
    if path.suffix.lower() != ".csv":
        raise ValueError("File harus berformat .csv.")
    sep = separator or detect_separator(path)
    df = pd.read_csv(
        path, sep=sep, dtype=str, nrows=nrows, encoding="utf-8-sig",
        keep_default_na=False, na_values=[""],
    )
    df.columns = [str(c).strip() for c in df.columns]
    return df, sep


def guess_mapping(columns):
    """
    Tebak peran kolom dari nama kolom. Mengembalikan dict role -> nama kolom
    (None bila tidak ada yang cocok). Satu kolom hanya dipakai satu peran.
    """
    normalized = {c: str(c).strip().lower().replace("_", " ") for c in columns}
    mapping, used = {}, set()
    for role in ROLES:
        chosen = None
        for hint in ROLE_HINTS[role]:
            hint_norm = hint.replace("_", " ")
            exact = [c for c, n in normalized.items() if n == hint_norm and c not in used]
            partial = [c for c, n in normalized.items() if hint_norm in n and c not in used]
            if exact or partial:
                chosen = (exact or partial)[0]
                break
        mapping[role] = chosen
        if chosen is not None:
            used.add(chosen)
    return mapping


def _validate_mapping(df, mapping):
    missing = [r for r in REQUIRED_ROLES if not mapping.get(r)]
    if missing:
        raise ValueError("Kolom wajib belum dipilih: " + ", ".join(missing))
    chosen = [mapping[r] for r in ROLES if mapping.get(r)]
    duplicates = sorted({c for c in chosen if chosen.count(c) > 1})
    if duplicates:
        raise ValueError("Satu kolom dipakai untuk lebih dari satu peran: " + ", ".join(duplicates))
    unknown = [c for c in chosen if c not in df.columns]
    if unknown:
        raise ValueError("Kolom tidak ditemukan di CSV: " + ", ".join(unknown))


def build_event_log(df, mapping, timestamp_format=None, dayfirst=False, file_name="csv"):
    """
    Ubah DataFrame CSV mentah menjadi event log standar.

    mapping: dict role -> nama kolom CSV (case, activity, timestamp wajib).
    timestamp_format: format strftime opsional (mis. '%d-%m-%Y %H:%M');
        kosong = dideteksi otomatis oleh pandas.
    """
    started = perf_counter()
    if df is None or df.empty:
        raise ValueError("CSV tidak memiliki baris data.")
    _validate_mapping(df, mapping)

    data = df.copy()
    rename = {}
    for role in ROLES:
        column = mapping.get(role)
        if column:
            target = ROLE_TARGET[role]
            # Kolom lain yang kebetulan bernama sama dengan target diberi akhiran.
            if target in data.columns and target != column:
                data = data.rename(columns={target: f"{target} (asli)"})
            rename[column] = target
    data = data.rename(columns=rename)

    for key in (CASE_KEY, ACTIVITY_KEY):
        data[key] = data[key].astype("string").str.strip()
        empty = data[key].isna() | data[key].eq("")
        if empty.any():
            raise ValueError(f"Kolom {key} memiliki {int(empty.sum()):,} nilai kosong.")

    raw_ts = data[TIMESTAMP_KEY]
    data[TIMESTAMP_KEY] = pd.to_datetime(
        raw_ts, format=timestamp_format or None, errors="coerce", utc=True,
        dayfirst=dayfirst if not timestamp_format else False,
    )
    invalid = int(data[TIMESTAMP_KEY].isna().sum())
    if invalid == len(data):
        sample = raw_ts.dropna().astype(str).head(3).tolist()
        raise ValueError(
            "Semua timestamp gagal dibaca. Periksa kolom timestamp atau isi format, "
            f"contoh nilai: {sample}"
        )

    # PM4Py memformat DataFrame menjadi event log (sorting stabil per case).
    data = pm4py.format_dataframe(
        data, case_id=CASE_KEY, activity_key=ACTIVITY_KEY, timestamp_key=TIMESTAMP_KEY,
    )
    helper_columns = [c for c in ("@@index", "@@case_index") if c in data.columns]
    data = data.drop(columns=helper_columns).reset_index(drop=True)

    optional = [k for k in (LIFECYCLE_KEY, RESOURCE_KEY) if k in data.columns]
    return {
        "event_log": None,
        "dataframe": data,
        "file_name": file_name,
        "file_path": file_name,
        "total_cases": int(data[CASE_KEY].nunique()),
        "total_events": len(data),
        "available_columns": list(data.columns),
        "available_optional": optional,
        "invalid_timestamp_events": invalid,
        "source_format": "CSV",
        "column_mapping": {r: mapping.get(r) for r in ROLES},
        "load_time": perf_counter() - started,
    }


def import_csv(file_path, mapping, separator=None, timestamp_format=None, dayfirst=False):
    """Baca CSV dari disk lalu bangun event log sesuai pemetaan kolom."""
    df, _ = read_csv_file(file_path, separator=separator)
    result = build_event_log(
        df, mapping, timestamp_format=timestamp_format, dayfirst=dayfirst,
        file_name=Path(file_path).name,
    )
    result["file_path"] = str(Path(file_path).resolve())
    return result
