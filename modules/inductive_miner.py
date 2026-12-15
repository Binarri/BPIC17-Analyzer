
"""
Inductive Miner module untuk BPIC17 Analyzer.

Discovery menggunakan PM4Py Inductive Miner.
Noise threshold default (baseline) dipertahankan pada 0.0; nilai lain dapat
diberikan lewat parameter noise_threshold (Inductive Miner - infrequent).

Soundness diperiksa dengan pm4py.check_soundness (WOFLAN) melalui
modules.soundness; jika melewati batas waktu, status ditampilkan N/A.
"""

from time import perf_counter
import importlib.metadata

import pandas as pd
import pm4py

from PySide6.QtCore import QThread, Signal


NOISE_THRESHOLD = 0.0
SOUNDNESS_TIMEOUT_SECONDS = 60


def discover_inductive(dataframe, noise_threshold=NOISE_THRESHOLD):
    """
    Menjalankan Inductive Miner pada event log aktif.

    noise_threshold = 0.0 adalah Inductive Miner standar (baseline);
    nilai > 0 menjalankan varian infrequent (IMf) yang membuang perilaku
    jarang sebelum membangun process tree.
    """

    noise_threshold = float(noise_threshold)
    if not 0.0 <= noise_threshold <= 1.0:
        raise ValueError("noise_threshold harus di antara 0 dan 1.")

    if dataframe is None or dataframe.empty:
        raise ValueError("Event log kosong atau belum tersedia.")

    required_columns = [
        "case:concept:name",
        "concept:name",
        "time:timestamp",
    ]

    missing_columns = [
        column
        for column in required_columns
        if column not in dataframe.columns
    ]

    if missing_columns:
        raise ValueError(
            "Atribut wajib tidak ditemukan: "
            + ", ".join(missing_columns)
        )

    total_cases = int(
        dataframe["case:concept:name"].nunique()
    )

    total_events = int(len(dataframe))

    started = perf_counter()

    net, initial_marking, final_marking = (
        pm4py.discover_petri_net_inductive(
            dataframe.copy(deep=False),
            noise_threshold=noise_threshold,
        )
    )

    discovery_time = perf_counter() - started

    if net is None:
        raise RuntimeError(
            "Inductive Miner gagal menghasilkan Petri net."
        )

    if initial_marking is None or final_marking is None:
        raise RuntimeError(
            "Initial marking atau final marking tidak tersedia."
        )

    return {
        "algorithm": (
            "Inductive Miner" if noise_threshold == 0.0
            else "Inductive Miner - infrequent"
        ),
        "net": net,
        "initial_marking": initial_marking,
        "final_marking": final_marking,
        "total_cases": total_cases,
        "total_events": total_events,
        "parameters": {
            "noise_threshold": noise_threshold
        },
        "pm4py_version": importlib.metadata.version("pm4py"),
        "discovery_time": discovery_time,
    }


class InductiveSoundnessWorker(QThread):
    """
    Worker untuk menjalankan Inductive Miner
    tanpa memblokir GUI.
    """

    succeeded = Signal(object)
    failed = Signal(str)
    progress = Signal(str)

    def __init__(self, dataframe):
        super().__init__()

        if dataframe is None:
            raise ValueError("Dataframe belum tersedia.")

        self.dataframe = dataframe.copy(deep=False)

    def run(self):

        try:
            self.progress.emit(
                "Tahap 1/2: Menjalankan Inductive Miner..."
            )

            print(
                "\n[INDUCTIVE] Starting discovery...",
                flush=True,
            )

            discovery_started = perf_counter()

            discovery = discover_inductive(
                self.dataframe
            )

            discovery_elapsed = (
                perf_counter() - discovery_started
            )

            print(
                f"[INDUCTIVE] Discovery completed in "
                f"{discovery_elapsed:.4f} seconds",
                flush=True,
            )

            print(
                f"[INDUCTIVE] Cases="
                f"{discovery['total_cases']:,}; "
                f"Events={discovery['total_events']:,}; "
                f"Places={len(discovery['net'].places)}; "
                f"Transitions={len(discovery['net'].transitions)}",
                flush=True,
            )

            # Soundness diperiksa dengan pm4py.check_soundness (WOFLAN)
            # melalui modules.soundness; timeout -> status N/A.
            from modules.soundness import check_soundness

            soundness_started = perf_counter()

            soundness = check_soundness(
                discovery["net"],
                discovery["initial_marking"],
                discovery["final_marking"],
                timeout_seconds=SOUNDNESS_TIMEOUT_SECONDS,
            )

            soundness_elapsed = (
                perf_counter() - soundness_started
            )

            total_elapsed = (
                discovery_elapsed + soundness_elapsed
            )

            print(
                f"[INDUCTIVE] Soundness (PM4Py): {soundness['status']}",
                flush=True,
            )

            print(
                f"[INDUCTIVE] Total processing time: "
                f"{total_elapsed:.4f} seconds",
                flush=True,
            )

            discovery["soundness"] = soundness

            discovery["performance"] = {
                "discovery_time": discovery_elapsed,
                "soundness_time": soundness_elapsed,
                "total_time": total_elapsed,
            }

            self.progress.emit(
                "Inductive Miner selesai. "
                f"Soundness (PM4Py): {soundness['status']}."
            )

            self.succeeded.emit(discovery)

        except Exception as error:

            message = (
                f"{type(error).__name__}: {error}"
            )

            print(
                f"[INDUCTIVE ERROR] {message}",
                flush=True,
            )

            self.failed.emit(message)
