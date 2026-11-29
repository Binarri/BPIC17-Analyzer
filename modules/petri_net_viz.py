"""
Modul render visualisasi Petri net (F10) — Annis.

Menggambar Petri net hasil discovery (Alpha Miner / Inductive Miner) memakai
visualizer bawaan PM4Py (variant tanpa dekorasi) yang dirender oleh Graphviz.
Modul ini hanya menerima net, initial marking, dan final marking dari modul
discovery; discovery TIDAK dijalankan ulang di sini.

Notasi pada gambar (konvensi PM4Py):
- place      : lingkaran
- transition : kotak berlabel nama aktivitas
- transisi τ : kotak hitam tanpa label (silent / invisible transition)
- arc        : panah
- initial marking : token ● di dalam place
- final marking   : tanda ■ di dalam place (lingkaran ganda)

Graphviz (program `dot`) wajib terpasang. Jika `dot` belum ada di PATH, modul
mencoba folder instalasi standar Windows sebelum menampilkan pesan kesalahan.
"""

import os
import shutil
from pathlib import Path
from time import perf_counter

from pm4py.visualization.petri_net import visualizer as pn_visualizer

SUPPORTED_FORMATS = ("svg", "png")
DEFAULT_RANKDIR = "LR"

GRAPHVIZ_INSTALL_HINT = (
    "Graphviz (program 'dot') tidak ditemukan. Visualisasi Petri net PM4Py "
    "membutuhkan Graphviz.\n"
    "Windows: winget install --id Graphviz.Graphviz -e, lalu tambahkan "
    "'C:\\Program Files\\Graphviz\\bin' ke PATH dan buka ulang aplikasi.\n"
    "Unduhan lain: https://graphviz.org/download/"
)


class GraphvizNotFoundError(RuntimeError):
    """Graphviz belum terpasang atau tidak dapat ditemukan."""


def _candidate_graphviz_dirs():
    dirs = []
    for env_name in ("ProgramFiles", "ProgramFiles(x86)", "LOCALAPPDATA"):
        base = os.environ.get(env_name)
        if base:
            dirs.append(Path(base) / "Graphviz" / "bin")
            dirs.append(Path(base) / "Programs" / "Graphviz" / "bin")
    return dirs


def ensure_graphviz():
    """
    Pastikan program `dot` dapat dipanggil. Bila tidak ada di PATH, folder
    instalasi standar ditambahkan ke PATH proses ini. Mengembalikan path `dot`.
    """
    found = shutil.which("dot")
    if found:
        return found

    for folder in _candidate_graphviz_dirs():
        exe = folder / ("dot.exe" if os.name == "nt" else "dot")
        if exe.is_file():
            os.environ["PATH"] = str(folder) + os.pathsep + os.environ.get("PATH", "")
            return str(exe)

    raise GraphvizNotFoundError(GRAPHVIZ_INSTALL_HINT)


def _validate_model(net, initial_marking, final_marking):
    if net is None:
        raise ValueError("Petri net belum tersedia. Jalankan discovery terlebih dahulu.")
    if initial_marking is None or final_marking is None:
        raise ValueError("Initial marking atau final marking belum tersedia.")


def describe_marking(marking):
    """Marking sebagai teks, misalnya 'source (1 token)'. Kosong -> '(kosong)'."""
    if not marking:
        return "(kosong)"
    parts = []
    for place, tokens in sorted(marking.items(), key=lambda item: str(item[0].name)):
        parts.append(f"{place.name} ({tokens} token)")
    return ", ".join(parts)


def model_summary(net, initial_marking, final_marking):
    """Jumlah elemen model yang digambar, untuk ditampilkan di GUI dan laporan."""
    _validate_model(net, initial_marking, final_marking)
    silent = sum(1 for t in net.transitions if t.label is None)
    return {
        "places": len(net.places),
        "transitions": len(net.transitions),
        "visible_transitions": len(net.transitions) - silent,
        "silent_transitions": silent,
        "arcs": len(net.arcs),
        "initial_marking": describe_marking(initial_marking),
        "final_marking": describe_marking(final_marking),
    }


def _build_gviz(net, initial_marking, final_marking, fmt, rankdir):
    # Kunci parameter sesuai pm4py.visualization.petri_net.variants.wo_decoration.Parameters
    parameters = {"format": fmt, "set_rankdir": rankdir}
    return pn_visualizer.apply(
        net,
        initial_marking,
        final_marking,
        variant=pn_visualizer.Variants.WO_DECORATION,
        parameters=parameters,
    )


def render_petri_net(net, initial_marking, final_marking, fmt="svg", rankdir=DEFAULT_RANKDIR):
    """
    Render Petri net ke bytes (SVG atau PNG) memakai visualizer PM4Py + Graphviz.

    Returns
    -------
    dict: content (bytes), format, render_time (detik), summary (dict)
    """
    _validate_model(net, initial_marking, final_marking)
    fmt = fmt.lower()
    if fmt not in SUPPORTED_FORMATS:
        raise ValueError(f"Format '{fmt}' tidak didukung. Gunakan: {', '.join(SUPPORTED_FORMATS)}.")

    ensure_graphviz()
    started = perf_counter()
    gviz = _build_gviz(net, initial_marking, final_marking, fmt, rankdir)
    try:
        content = gviz.pipe(format=fmt)
    except Exception as error:  # graphviz.ExecutableNotFound / CalledProcessError
        if "ExecutableNotFound" in type(error).__name__:
            raise GraphvizNotFoundError(GRAPHVIZ_INSTALL_HINT) from error
        raise RuntimeError(f"Graphviz gagal merender Petri net: {error}") from error

    if not content:
        raise RuntimeError("Graphviz tidak menghasilkan gambar.")

    return {
        "content": content,
        "format": fmt,
        "render_time": perf_counter() - started,
        "summary": model_summary(net, initial_marking, final_marking),
    }


def export_petri_net(net, initial_marking, final_marking, file_path, rankdir=DEFAULT_RANKDIR):
    """Simpan visualisasi ke file .svg atau .png (format dari ekstensi file)."""
    path = Path(file_path)
    fmt = path.suffix.lower().lstrip(".")
    if fmt not in SUPPORTED_FORMATS:
        raise ValueError("Ekstensi file harus .svg atau .png.")
    rendered = render_petri_net(net, initial_marking, final_marking, fmt=fmt, rankdir=rankdir)
    path.write_bytes(rendered["content"])
    return str(path)
