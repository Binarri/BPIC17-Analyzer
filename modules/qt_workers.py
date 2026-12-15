"""
Utilitas QThread yang aman.

Masalah 1: bila referensi Python ke QThread yang MASIH BERJALAN ditimpa
(mis. self._worker = Worker(...) saat render sebelumnya belum selesai),
objek C++-nya ikut dihapus dan Qt menghentikan seluruh aplikasi tanpa
pesan. start_worker menyimpan setiap worker di owner sampai thread-nya
selesai, lalu melepasnya setelah sinyal finished selesai diproses.

Masalah 2: menutup aplikasi saat perhitungan masih berjalan (mis. soundness
60 detik) membuat Qt membatalkan proses ("QThread: Destroyed while thread is
still running", exit code 127). Semua thread dicatat di registry global;
finish_application() menunggu sebentar lalu keluar dengan bersih bila
masih ada perhitungan PM4Py yang tidak bisa dihentikan.
"""

import os

from PySide6.QtCore import QTimer

_RUNNING = set()   # semua thread yang dimulai lewat modul ini dan belum selesai


def _register(owner, thread):
    live = owner.__dict__.setdefault("_live_workers", set())
    live.add(thread)
    _RUNNING.add(thread)

    def release():
        # Ditunda ke putaran event loop berikutnya agar objek tidak dihapus
        # di tengah pemrosesan sinyal finished miliknya sendiri.
        def drop():
            live.discard(thread)
            _RUNNING.discard(thread)
        QTimer.singleShot(0, drop)

    thread.finished.connect(release)


def start_worker(owner, worker):
    """Mulai QThread dan simpan referensinya sampai thread selesai."""
    _register(owner, worker)
    worker.start()
    return worker


def track_thread(owner, thread):
    """Catat QThread yang dimulai di tempat lain (pola moveToThread)."""
    _register(owner, thread)
    return thread


def running_workers(owner):
    return [w for w in owner.__dict__.get("_live_workers", ()) if w.isRunning()]


def stop_all_workers(timeout_ms=2000):
    """Minta semua thread berhenti dan tunggu; kembalikan jumlah yang masih berjalan."""
    threads = [t for t in list(_RUNNING) if _alive(t)]
    for thread in threads:
        thread.requestInterruption()
        thread.quit()
    still_running = 0
    for thread in threads:
        if not thread.wait(timeout_ms):
            still_running += 1
    return still_running


def finish_application(exit_code=0, timeout_ms=2000):
    """
    Dipanggil setelah app.exec(): bila masih ada perhitungan yang berjalan,
    proses diakhiri langsung (os._exit) agar Qt tidak membatalkannya dengan crash.
    """
    if stop_all_workers(timeout_ms):
        _hard_exit(exit_code)
    return exit_code


def _hard_exit(exit_code):
    """Akhiri proses tanpa membongkar Qt/thread yang masih di kode native."""
    import sys

    sys.stdout.flush()
    sys.stderr.flush()
    if os.name == "nt":
        import ctypes

        kernel32 = ctypes.windll.kernel32
        kernel32.TerminateProcess(kernel32.GetCurrentProcess(), int(exit_code) & 0xFFFFFFFF)
    os._exit(exit_code)


def _alive(thread):
    try:
        return thread.isRunning()
    except RuntimeError:   # objek C++ sudah dihapus
        return False
