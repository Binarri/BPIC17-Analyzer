"""
Modul Export untuk menyimpan event log terfilter (XES/CSV) dan laporan ringkasan.
"""

import pm4py


def export_filtered_xes(dataframe, file_path):
    if dataframe is None or dataframe.empty:
        raise ValueError("Tidak ada data untuk diekspor.")
    pm4py.write_xes(dataframe, file_path)


def export_filtered_csv(dataframe, file_path):
    if dataframe is None or dataframe.empty:
        raise ValueError("Tidak ada data untuk diekspor.")
    dataframe.to_csv(file_path, index=False, encoding="utf-8-sig")