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