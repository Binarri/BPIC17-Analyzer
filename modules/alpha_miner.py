from time import perf_counter
import importlib.metadata

import pm4py


def discover_alpha(dataframe):
    """
    Menjalankan Alpha Miner pada event log aktif.

    Parameters
    ----------
    dataframe : pandas.DataFrame
        Event log aktif dari importer.

    Returns
    -------
    dict
        Hasil discovery Alpha Miner.
    """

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

    # Salinan dangkal: PM4Py menambahkan kolom 'start_timestamp' ke DataFrame
    # input, sehingga event log aktif aplikasi tidak boleh diberikan langsung.
    net, initial_marking, final_marking = (
        pm4py.discover_petri_net_alpha(dataframe.copy(deep=False))
    )

    discovery_time = perf_counter() - started

    pm4py_version = importlib.metadata.version("pm4py")

    return {
        "algorithm": "Alpha Miner",
        "net": net,
        "initial_marking": initial_marking,
        "final_marking": final_marking,
        "total_cases": total_cases,
        "total_events": total_events,
        "parameters": "Default",
        "pm4py_version": pm4py_version,
        "discovery_time": discovery_time,
    }