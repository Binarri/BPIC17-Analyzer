"""
Heuristics Miner (seperti plugin "Mine for a Heuristics Net" di ProM).

Heuristics Miner menghitung dependency measure antar aktivitas dari relasi
directly-follows, lalu hanya mempertahankan relasi yang nilainya di atas
ambang batas. Karena itu algoritma ini tahan terhadap noise: relasi yang
jarang muncul dibuang. Hasil akhirnya dikonversi PM4Py menjadi Petri net
agar dapat divisualisasikan, diperiksa soundness-nya, dan dipakai untuk
conformance checking seperti model lain.

Parameter (nilai default sama dengan PM4Py dan ProM):
- dependency_threshold (0.5): ambang dependency measure a => b.
- and_threshold (0.65): ambang untuk menganggap dua cabang paralel (AND).
- loop_two_threshold (0.5): ambang untuk mendeteksi loop panjang 2 (a b a).
"""

import importlib.metadata
from time import perf_counter

import pm4py

CASE_KEY = "case:concept:name"
ACTIVITY_KEY = "concept:name"
TIMESTAMP_KEY = "time:timestamp"

DEFAULT_PARAMETERS = {
    "dependency_threshold": 0.5,
    "and_threshold": 0.65,
    "loop_two_threshold": 0.5,
}


def _validate_threshold(name, value):
    value = float(value)
    if not 0.0 <= value <= 1.0:
        raise ValueError(f"{name} harus di antara 0 dan 1 (diberikan {value}).")
    return value


def discover_heuristics(dataframe, dependency_threshold=0.5, and_threshold=0.65,
                        loop_two_threshold=0.5):
    """Menjalankan Heuristics Miner dan mengembalikan Petri net beserta metadatanya."""
    if dataframe is None or dataframe.empty:
        raise ValueError("Event log kosong atau belum tersedia.")
    missing = [c for c in (CASE_KEY, ACTIVITY_KEY, TIMESTAMP_KEY) if c not in dataframe.columns]
    if missing:
        raise ValueError("Atribut wajib tidak ditemukan: " + ", ".join(missing))

    parameters = {
        "dependency_threshold": _validate_threshold("dependency_threshold", dependency_threshold),
        "and_threshold": _validate_threshold("and_threshold", and_threshold),
        "loop_two_threshold": _validate_threshold("loop_two_threshold", loop_two_threshold),
    }

    started = perf_counter()
    # Salinan dangkal: PM4Py menambahkan kolom 'start_timestamp' ke input.
    net, initial_marking, final_marking = pm4py.discover_petri_net_heuristics(
        dataframe.copy(deep=False), **parameters
    )
    discovery_time = perf_counter() - started

    return {
        "algorithm": "Heuristics Miner",
        "net": net,
        "initial_marking": initial_marking,
        "final_marking": final_marking,
        "total_cases": int(dataframe[CASE_KEY].nunique()),
        "total_events": int(len(dataframe)),
        "parameters": parameters,
        "pm4py_version": importlib.metadata.version("pm4py"),
        "discovery_time": discovery_time,
    }


def describe_parameters(parameters):
    return ", ".join(f"{k} = {v:g}" for k, v in parameters.items())
