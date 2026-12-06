"""
Regresi: menimpa referensi worker yang masih berjalan dulu membuat aplikasi
tertutup tanpa pesan (QThread dihapus saat masih running). Test ini
menjalankan setiap panel dengan permintaan beruntun di proses terpisah
agar crash native terdeteksi sebagai exit code != 0.
"""

import os
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]

SCRIPT = textwrap.dedent(
    """
    import os, sys, time
    os.environ["QT_QPA_PLATFORM"] = "offscreen"
    sys.path.insert(0, {root!r})
    import pandas as pd
    from PySide6.QtWidgets import QApplication

    def make_log():
        rows = []
        for case in range(400):
            for i, act in enumerate("abcdefgh"[: 3 + case % 6]):
                rows.append({{"case:concept:name": str(case), "concept:name": act,
                             "time:timestamp": pd.Timestamp("2026-01-01", tz="UTC")
                             + pd.Timedelta(hours=case + i)}})
        return pd.DataFrame(rows)

    def main():
        app = QApplication([])
        df = make_log()
        which = sys.argv[1]
        if which == "statistics":
            from modules.statistics_panel import StatisticsPanel
            panel = StatisticsPanel()
            for _ in range(6):
                panel.set_log(df); app.processEvents()
        elif which == "process_map":
            from modules.process_map_panel import ProcessMapPanel
            panel = ProcessMapPanel(); panel.set_log(df)
            for _ in range(6):
                panel.render(); app.processEvents()
        elif which == "petri":
            from modules.inductive_miner import discover_inductive
            from modules.petri_net_viewer import PetriNetViewer
            model = discover_inductive(df)
            panel = PetriNetViewer()
            for _ in range(6):
                panel.show_model(model); app.processEvents()
        elif which == "filter":
            from modules.filter_panel import FilterPanel
            panel = FilterPanel(); panel.set_log(df)
            for n in range(1, 7):
                panel.filters = [{{"type": "variation", "mode": "top_n", "n": n}}]
                panel.raw_df = df; panel.apply_stack(); app.processEvents()
        end = time.time() + 15
        while time.time() < end:
            app.processEvents(); time.sleep(0.02)
        print("SURVIVED")

    if __name__ == "__main__":
        main()
    """
)


@pytest.mark.parametrize("panel", ["statistics", "process_map", "petri", "filter"])
def test_rapid_requests_do_not_crash(tmp_path, panel):
    script = tmp_path / "rapid.py"
    script.write_text(SCRIPT.format(root=str(ROOT)), encoding="utf-8")
    proc = subprocess.run(
        [sys.executable, str(script), panel], capture_output=True, text=True,
        timeout=180, cwd=str(ROOT), env={**os.environ, "QT_QPA_PLATFORM": "offscreen"},
    )
    assert proc.returncode == 0 and "SURVIVED" in proc.stdout, proc.stderr[-2000:]


def test_start_worker_keeps_reference_until_finished():
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtCore import QObject, QThread
    from PySide6.QtWidgets import QApplication

    from modules.qt_workers import running_workers, start_worker

    app = QApplication.instance() or QApplication([])

    class Sleeper(QThread):
        def run(self):
            self.msleep(200)

    owner = QObject()
    for _ in range(3):
        start_worker(owner, Sleeper())  # referensi lama langsung "dibuang"
    assert len(running_workers(owner)) == 3
    import time
    end = time.time() + 5
    while owner.__dict__["_live_workers"] and time.time() < end:
        app.processEvents()
        time.sleep(0.01)
    assert not owner.__dict__["_live_workers"]


EXIT_SCRIPT = textwrap.dedent(
    """
    import os, sys, time
    os.environ["QT_QPA_PLATFORM"] = "offscreen"
    sys.path.insert(0, {root!r})
    from PySide6.QtCore import QObject, QThread, QTimer
    from PySide6.QtWidgets import QApplication
    from modules.qt_workers import finish_application, start_worker

    class Stubborn(QThread):
        # Mensimulasikan perhitungan PM4Py panjang yang tidak bisa disela.
        def run(self):
            end = time.time() + 30
            while time.time() < end:
                sum(range(10000))

    class Polite(QThread):
        def run(self):
            while not self.isInterruptionRequested():
                self.msleep(20)

    def main():
        app = QApplication([])
        owner = QObject()
        start_worker(owner, Polite())
        if sys.argv[1] == "stubborn":
            start_worker(owner, Stubborn())
        QTimer.singleShot(300, app.quit)
        started = time.time()
        code = finish_application(app.exec(), timeout_ms=500)
        print("SELESAI", round(time.time() - started, 1), flush=True)
        return code

    if __name__ == "__main__":
        sys.exit(main())
    """
)


@pytest.mark.parametrize("mode", ["polite", "stubborn"])
def test_menutup_aplikasi_saat_thread_berjalan_tidak_crash(tmp_path, mode):
    # Regresi: dulu proses keluar dengan crash (exit code 127,
    # "QThread: Destroyed while thread is still running").
    script = tmp_path / "exit.py"
    script.write_text(EXIT_SCRIPT.format(root=str(ROOT)), encoding="utf-8")
    proc = subprocess.run(
        [sys.executable, str(script), mode], capture_output=True, text=True,
        timeout=120, cwd=str(ROOT), env={**os.environ, "QT_QPA_PLATFORM": "offscreen"},
    )
    assert proc.returncode == 0, (proc.returncode, proc.stderr[-2000:])
    if mode == "polite":
        assert "SELESAI" in proc.stdout  # berhenti normal, tanpa hard exit


def test_soundness_berhenti_saat_thread_diminta_berhenti():
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    import time

    from PySide6.QtCore import QThread
    from PySide6.QtWidgets import QApplication

    import modules.soundness as soundness

    QApplication.instance() or QApplication([])
    calls = {"n": 0}

    class FakeConnection:
        def poll(self, timeout):
            calls["n"] += 1
            time.sleep(timeout or 0)
            return False

    class Runner(QThread):
        def run(self):
            self.result = soundness._wait_for_result(FakeConnection(), 30)

    runner = Runner()
    runner.start()
    time.sleep(0.5)
    started = time.time()
    runner.requestInterruption()
    assert runner.wait(3000)
    assert runner.result == "interrupted" and time.time() - started < 2
