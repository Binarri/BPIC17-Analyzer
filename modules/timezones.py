"""
Zona waktu asli event log.

Importer menyimpan semua timestamp dalam UTC agar bisa dibandingkan. Namun XES
mencatat offset aslinya (mis. 2011-11-01T08:00:00+01:00), dan analisis seperti
"case yang dimulai pada November 2011" harus memakai zona waktu asli tersebut.

detect_timezone() menebak zona asli dari pasangan (timestamp UTC, offset asli):
- semua offset sama            -> offset tetap, mis. "UTC+01:00"
- offset berubah (musim panas) -> zona IANA pertama di CANDIDATE_ZONES yang
                                  menghasilkan offset persis sama di setiap event
- tidak ada yang cocok          -> None (aplikasi memakai UTC)
"""

import re
from datetime import timedelta, timezone

import pandas as pd

UTC = "UTC"

CANDIDATE_ZONES = (
    "Europe/Amsterdam", "Europe/Berlin", "Europe/Brussels", "Europe/Paris",
    "Europe/Rome", "Europe/Madrid", "Europe/Vienna", "Europe/Zurich",
    "Europe/Stockholm", "Europe/Oslo", "Europe/Copenhagen", "Europe/Warsaw",
    "Europe/Prague", "Europe/Budapest", "Europe/London", "Europe/Dublin",
    "Europe/Lisbon", "Europe/Helsinki", "Europe/Athens", "Europe/Istanbul",
    "Europe/Moscow", "America/New_York", "America/Chicago", "America/Denver",
    "America/Los_Angeles", "America/Sao_Paulo", "America/Toronto",
    "Australia/Sydney", "Australia/Melbourne", "Pacific/Auckland",
)

_OFFSET = re.compile(r"([+-])(\d{2}):?(\d{2})$")


def offsets_from_strings(values):
    """
    Offset asli (menit) dari teks timestamp ISO 8601. 'Z' = 0.
    Mengembalikan Series int (NaN bila tidak ada offset) dengan indeks yang sama.
    """
    text = pd.Series(values, dtype="string").str.strip()
    tail = text.str[-6:]
    parts = tail.str.extract(_OFFSET)
    sign = parts[0].map({"+": 1, "-": -1})
    minutes = sign * (parts[1].astype("float") * 60 + parts[2].astype("float"))
    minutes = minutes.where(~text.str.upper().str.endswith("Z"), 0.0)
    return minutes


def _fixed_name(minutes):
    sign = "+" if minutes >= 0 else "-"
    minutes = abs(int(minutes))
    return f"UTC{sign}{minutes // 60:02d}:{minutes % 60:02d}"


def detect_timezone(utc_timestamps, offset_minutes):
    """Nama zona asli (str) atau None bila offset tidak tersedia."""
    ts = pd.Series(utc_timestamps)
    offsets = pd.Series(offset_minutes, index=ts.index)
    valid = ts.notna() & offsets.notna()
    if not valid.any():
        return None
    ts, offsets = ts[valid], offsets[valid].astype("int64")
    unique = offsets.unique()
    if len(unique) == 1:
        return UTC if unique[0] == 0 else _fixed_name(unique[0])

    naive_utc = ts.dt.tz_convert(UTC).dt.tz_localize(None)
    for zone in CANDIDATE_ZONES:
        local = ts.dt.tz_convert(zone).dt.tz_localize(None)
        zone_offsets = ((local - naive_utc).dt.total_seconds() // 60).astype("int64")
        if (zone_offsets.to_numpy() == offsets.to_numpy()).all():
            return zone
    return None


def tzinfo_for(name):
    """Objek zona untuk pandas: nama IANA, 'UTC', atau 'UTC+HH:MM'."""
    if not name or name == UTC:
        return UTC
    match = re.fullmatch(r"UTC([+-])(\d{2}):(\d{2})", name)
    if match:
        sign = 1 if match.group(1) == "+" else -1
        return timezone(sign * timedelta(hours=int(match.group(2)), minutes=int(match.group(3))))
    return name


def to_local(timestamps, name):
    """Konversi timestamp UTC (Series atau Timestamp) ke zona `name`."""
    zone = tzinfo_for(name)
    if isinstance(timestamps, pd.Series):
        return timestamps.dt.tz_convert(zone)
    return pd.Timestamp(timestamps).tz_convert(zone)


def local_wall_to_utc(naive, name):
    """
    Waktu dinding (tanpa zona) di zona `name` -> Timestamp UTC.
    Jam yang ambigu saat pergantian musim memakai kejadian pertama; jam yang
    tidak ada (dilompati) digeser maju.
    """
    stamp = pd.Timestamp(naive)
    if stamp.tzinfo is not None:
        stamp = stamp.tz_localize(None)
    local = stamp.tz_localize(tzinfo_for(name), ambiguous=True, nonexistent="shift_forward")
    return local.tz_convert(UTC)


def describe(name):
    """Label singkat untuk GUI."""
    if not name or name == UTC:
        return "UTC"
    if name.startswith("UTC"):
        return name
    return f"{name}"
