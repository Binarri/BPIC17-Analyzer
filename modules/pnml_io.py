"""
Impor dan ekspor Petri net dalam format PNML (seperti ProM).

PNML (Petri Net Markup Language, ISO/IEC 15909-2) adalah format standar
yang dipakai ProM, WoPeD, dan tool process mining lain. Dengan modul ini
model dari aplikasi dapat dibuka di ProM, dan model dari ProM (atau tool
lain) dapat dimuat ke aplikasi untuk divisualisasikan, diperiksa
soundness-nya, dan dipakai pada conformance checking.

Hasil import_pnml memiliki struktur yang sama dengan hasil discovery
(net, initial_marking, final_marking, algorithm, ...), sehingga dapat
langsung dipakai PetriNetViewer dan modul lain.
"""

from pathlib import Path
from time import perf_counter

import pm4py
from pm4py.objects.petri_net.obj import Marking


def guess_final_marking(net):
    """Final marking tebakan: satu token pada setiap place tanpa arc keluar (sink)."""
    marking = Marking()
    for place in net.places:
        if not place.out_arcs:
            marking[place] = 1
    return marking


def guess_initial_marking(net):
    """Initial marking tebakan: satu token pada setiap place tanpa arc masuk (source)."""
    marking = Marking()
    for place in net.places:
        if not place.in_arcs:
            marking[place] = 1
    return marking


def import_pnml(file_path):
    """
    Membaca Petri net dari berkas .pnml.

    Jika berkas tidak menyimpan initial/final marking, marking ditebak dari
    place source/sink dan hal itu dicatat pada 'notes'.
    """
    path = Path(file_path)
    if not path.is_file():
        raise FileNotFoundError(f"File tidak ditemukan: {path}")
    if path.suffix.lower() != ".pnml":
        raise ValueError("File harus berformat .pnml.")

    started = perf_counter()
    net, initial_marking, final_marking = pm4py.read_pnml(str(path))
    if net is None or not net.places:
        raise ValueError("PNML tidak berisi Petri net yang valid (tidak ada place).")

    notes = []
    if not initial_marking:
        initial_marking = guess_initial_marking(net)
        notes.append("Initial marking tidak ada di berkas; ditebak dari place tanpa arc masuk.")
    if not final_marking:
        final_marking = guess_final_marking(net)
        notes.append("Final marking tidak ada di berkas; ditebak dari place tanpa arc keluar.")
    if not initial_marking or not final_marking:
        raise ValueError("Initial atau final marking tidak dapat ditentukan dari PNML.")

    return {
        "algorithm": f"PNML: {path.name}",
        "net": net,
        "initial_marking": initial_marking,
        "final_marking": final_marking,
        "parameters": {"file": path.name},
        "file_path": str(path.resolve()),
        "pm4py_version": pm4py.__version__ if hasattr(pm4py, "__version__") else "-",
        "discovery_time": perf_counter() - started,
        "notes": notes,
        "source": "pnml",
    }


def export_pnml(net, initial_marking, final_marking, file_path):
    """Menyimpan Petri net beserta initial/final marking ke berkas .pnml."""
    if net is None:
        raise ValueError("Petri net belum tersedia.")
    if initial_marking is None or final_marking is None:
        raise ValueError("Initial marking atau final marking belum tersedia.")
    path = Path(file_path)
    if path.suffix.lower() != ".pnml":
        path = path.with_suffix(".pnml")
    path.parent.mkdir(parents=True, exist_ok=True)
    pm4py.write_pnml(net, initial_marking, final_marking, str(path))
    return path
