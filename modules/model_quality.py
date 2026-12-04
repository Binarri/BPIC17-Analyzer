import importlib.metadata
import pm4py


def calculate_fitness(log, net, initial_marking, final_marking):
    """
    Menghitung fitness model menggunakan PM4Py
    Token-Based Replay.
    """

    if log is None or log.empty:
        raise ValueError("Event log belum tersedia atau kosong.")

    if net is None:
        raise ValueError("Petri net belum tersedia.")

    if initial_marking is None or final_marking is None:
        raise ValueError("Initial marking atau final marking belum tersedia.")

    result = pm4py.fitness_token_based_replay(
        log,
        net,
        initial_marking,
        final_marking,
    )

    return {
        "value": float(result["log_fitness"]),
        "pm4py_version": importlib.metadata.version("pm4py"),
    }


def calculate_precision(log, net, initial_marking, final_marking):
    """
    Menghitung precision model menggunakan PM4Py
    Token-Based Replay.
    """

    if log is None or log.empty:
        raise ValueError("Event log belum tersedia atau kosong.")

    if net is None:
        raise ValueError("Petri net belum tersedia.")

    if initial_marking is None or final_marking is None:
        raise ValueError("Initial marking atau final marking belum tersedia.")

    value = pm4py.precision_token_based_replay(
        log,
        net,
        initial_marking,
        final_marking,
    )

    return {
        "value": float(value),
        "pm4py_version": importlib.metadata.version("pm4py"),
    }

# ----------------------------------------------------------------------
# Generalization, Simplicity, dan integrasi empat dimensi kualitas (F12)
# ----------------------------------------------------------------------
def _validate_model_inputs(log, net, initial_marking, final_marking, *, needs_log):
    """Validasi input sesuai kebutuhan masing-masing metrik."""
    if needs_log and (log is None or getattr(log, "empty", False)):
        raise ValueError("Event log belum tersedia atau kosong.")
    if net is None:
        raise ValueError("Petri net belum tersedia.")
    if initial_marking is None or final_marking is None:
        raise ValueError("Initial marking atau final marking belum tersedia.")


def calculate_generalization(log, net, initial_marking, final_marking):
    """Menghitung generalization menggunakan token-based replay PM4Py."""
    _validate_model_inputs(
        log, net, initial_marking, final_marking, needs_log=True
    )
    value = pm4py.generalization_tbr(
        log, net, initial_marking, final_marking
    )
    return {
        "value": float(value),
        "pm4py_version": importlib.metadata.version("pm4py"),
    }


def calculate_simplicity(net, initial_marking, final_marking):
    """Menghitung simplicity Petri net menggunakan PM4Py."""
    _validate_model_inputs(
        None, net, initial_marking, final_marking, needs_log=False
    )
    value = pm4py.simplicity_petri_net(
        net, initial_marking, final_marking
    )
    return {
        "value": float(value),
        "pm4py_version": importlib.metadata.version("pm4py"),
    }


def _evaluate_metric(function, *args):
    """Jalankan satu metrik secara terisolasi agar error tidak merusak metrik lain."""
    try:
        result = function(*args)
        value = float(result["value"])
        if not __import__("math").isfinite(value):
            raise ValueError("PM4Py menghasilkan nilai yang bukan angka finite.")
        return {"value": value, "error": None}
    except Exception as error:
        return {
            "value": None,
            "error": f"{type(error).__name__}: {error}",
        }


def calculate_model_quality(log, net, initial_marking, final_marking):
    """
    Menghitung empat dimensi kualitas secara independen untuk satu Petri net.

    Fitness/Precision merupakan fungsi yang sebelumnya sudah tersedia dan
    dipertahankan; Generalization/Simplicity merupakan tambahan Binar.
    Kegagalan satu metrik dikembalikan sebagai N/A (value=None) tanpa
    menghentikan perhitungan metrik lainnya.
    """
    common_args = (log, net, initial_marking, final_marking)
    results = {
        "fitness": _evaluate_metric(calculate_fitness, *common_args),
        "precision": _evaluate_metric(calculate_precision, *common_args),
        "generalization": _evaluate_metric(calculate_generalization, *common_args),
        "simplicity": _evaluate_metric(
            calculate_simplicity, net, initial_marking, final_marking
        ),
    }
    return results

