
"""
Soundness checker menggunakan PM4Py.

WOFLAN dijalankan dalam proses terpisah agar GUI
tetap responsif dan pemeriksaan dapat dihentikan
ketika melewati batas waktu.
"""

import sys
from multiprocessing import get_context
from time import monotonic
import pm4py


def _extract_diagnostic_messages(diagnostics):
    if diagnostics is None:
        return []

    if isinstance(diagnostics, dict):
        messages = []

        for key, value in diagnostics.items():
            if "diagnostic" not in str(key).lower():
                continue

            if isinstance(value, (list, tuple, set)):
                messages.extend(str(item) for item in value)
            elif value is not None:
                messages.append(str(value))

        return messages

    if isinstance(diagnostics, (list, tuple, set)):
        return [str(item) for item in diagnostics]

    return [str(diagnostics)]


def _soundness_child(connection, net, initial_marking, final_marking):
    try:
        result = pm4py.check_soundness(
            net,
            initial_marking,
            final_marking,
        )

        if isinstance(result, tuple):
            is_sound = bool(result[0])
            diagnostics = result[1] if len(result) > 1 else None
        else:
            is_sound = bool(result)
            diagnostics = None

        connection.send({
            "ok": True,
            "is_sound": is_sound,
            "diagnostics": _extract_diagnostic_messages(diagnostics),
        })

    except Exception as error:
        connection.send({
            "ok": False,
            "error": f"{type(error).__name__}: {error}",
        })

    finally:
        connection.close()


def _interruption_requested():
    """True bila thread Qt yang menjalankan fungsi ini diminta berhenti."""
    qt_core = sys.modules.get("PySide6.QtCore")
    if qt_core is None:
        return False
    try:
        return bool(qt_core.QThread.currentThread().isInterruptionRequested())
    except Exception:
        return False


def _wait_for_result(connection, timeout):
    """
    Tunggu hasil proses anak dalam langkah kecil agar penutupan aplikasi
    dapat menghentikannya. True = hasil siap, False = timeout,
    "interrupted" = thread diminta berhenti.
    """
    deadline = None if timeout is None else monotonic() + timeout
    while True:
        step = 0.2 if deadline is None else max(0.0, min(0.2, deadline - monotonic()))
        if connection.poll(step):
            return True
        if _interruption_requested():
            return "interrupted"
        if deadline is not None and monotonic() >= deadline:
            return False


def check_soundness(
    net,
    initial_marking,
    final_marking,
    timeout_seconds=30,
):
    started = monotonic()

    if net is None or initial_marking is None or final_marking is None:
        return {
            "status": "N/A",
            "is_sound": None,
            "diagnostics": ["Petri net atau marking belum tersedia."],
            "elapsed": 0,
        }

    if timeout_seconds is not None and timeout_seconds <= 0:
        return {
            "status": "N/A",
            "is_sound": None,
            "diagnostics": ["Timeout harus lebih dari 0 detik."],
            "elapsed": 0,
        }

    context = get_context("spawn")
    parent_conn, child_conn = context.Pipe(duplex=False)

    process = context.Process(
        target=_soundness_child,
        args=(child_conn, net, initial_marking, final_marking),
        daemon=True,
    )

    try:
        process.start()
        child_conn.close()

        remaining = None

        if timeout_seconds is not None:
            remaining = max(
                0,
                timeout_seconds - (monotonic() - started),
            )

        ready = _wait_for_result(parent_conn, remaining)
        if ready == "interrupted":
            process.terminate()
            process.join(timeout=3)
            return {
                "status": "N/A",
                "is_sound": None,
                "diagnostics": ["Pemeriksaan soundness dibatalkan (aplikasi ditutup)."],
                "elapsed": monotonic() - started,
            }
        if not ready:
            if process.is_alive():
                process.terminate()

            process.join(timeout=3)

            return {
                "status": "N/A",
                "is_sound": None,
                "diagnostics": [
                    f"Timeout: soundness melebihi {timeout_seconds} detik. "
                    "Model belum dapat dinyatakan Sound maupun Not Sound."
                ],
                "elapsed": monotonic() - started,
            }

        result = parent_conn.recv()

        process.join(timeout=3)

        if process.is_alive():
            process.terminate()
            process.join(timeout=3)

        elapsed = monotonic() - started

        if not result.get("ok"):
            return {
                "status": "N/A",
                "is_sound": None,
                "diagnostics": [result.get("error", "Soundness gagal.")],
                "elapsed": elapsed,
            }

        is_sound = result["is_sound"]

        return {
            "status": "Sound" if is_sound else "Not Sound",
            "is_sound": is_sound,
            "diagnostics": result.get("diagnostics", []),
            "elapsed": elapsed,
        }

    except Exception as error:
        if process.is_alive():
            process.terminate()

        process.join(timeout=3)

        return {
            "status": "N/A",
            "is_sound": None,
            "diagnostics": [
                f"{type(error).__name__}: {error}"
            ],
            "elapsed": monotonic() - started,
        }

    finally:
        parent_conn.close()
        child_conn.close()

        if process.is_alive():
            process.terminate()
            process.join(timeout=3)

        process.close()
