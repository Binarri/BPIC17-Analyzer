"""
Utilitas QThread yang aman.

Masalah: bila referensi Python ke QThread yang MASIH BERJALAN ditimpa
(mis. self._worker = Worker(...) saat render sebelumnya belum selesai),
objek C++-nya ikut dihapus dan Qt menghentikan seluruh aplikasi tanpa
pesan. start_worker menyimpan setiap worker di owner sampai thread-nya
selesai, lalu melepasnya setelah sinyal finished selesai diproses.
"""

from PySide6.QtCore import QTimer


def start_worker(owner, worker):
    live = owner.__dict__.setdefault("_live_workers", set())
    live.add(worker)

    def release():
        # Ditunda ke putaran event loop berikutnya agar objek tidak dihapus
        # di tengah pemrosesan sinyal finished miliknya sendiri.
        QTimer.singleShot(0, lambda: live.discard(worker))

    worker.finished.connect(release)
    worker.start()
    return worker


def running_workers(owner):
    return [w for w in owner.__dict__.get("_live_workers", ()) if w.isRunning()]
