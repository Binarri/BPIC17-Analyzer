"""
Sinkronisasi antarhalaman saat log aktif berubah (filter / impor dataset baru).

Regresi: dulu hasil discovery, viewer Petri net, tombol kualitas, tabel
Variants, hasil rework, dan info sidebar tetap menampilkan log lama.
"""

import os

import pandas as pd
import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
QtWidgets = pytest.importorskip("PySide6.QtWidgets")

import app as A  # noqa: E402

CASE, ACT, TS = "case:concept:name", "concept:name", "time:timestamp"


def make_log(prefix, n_cases):
    rows = []
    for c in range(n_cases):
        acts = ["a", "b", "c"] if c % 2 else ["a", "c"]
        for i, act in enumerate(acts):
            rows.append({CASE: f"{prefix}{c}", ACT: act,
                         TS: pd.Timestamp("2026-01-01", tz="UTC") + pd.Timedelta(hours=c * 10 + i)})
    return pd.DataFrame(rows)


def imported(df, name):
    return {
        "dataframe": df, "file_name": name, "file_path": name,
        "total_cases": int(df[CASE].nunique()), "total_events": len(df),
        "available_columns": list(df.columns), "available_optional": [],
        "invalid_timestamp_events": 0, "source_format": "CSV",
    }


@pytest.fixture(scope="module")
def qapp():
    return QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


@pytest.fixture
def window(qapp):
    w = A.MainWindow()
    w.import_succeeded(imported(make_log("c", 6), "log1.csv"))
    yield w
    w.close()


def variants_index(w):
    return [title for title, _ in w.SIDEBAR_ITEMS].index("Variants")


def fake_discovery_state(w):
    w.result_alpha = {"dummy": True}
    w.alpha_cases_value.setText("6")
    w.alpha_quality_button.setEnabled(True)
    w.result_rework = {"dummy": True}
    w.metric_rework_cases.setText("3")
    w.export_rework_btn.setEnabled(True)


def test_filter_menyinkronkan_sidebar_dan_membersihkan_hasil_lama(window):
    fake_discovery_state(window)
    raw = window.active_data["import"]["dataframe"]
    filtered = raw[raw[CASE].isin(["c1", "c3", "c5"])]
    window.on_filters_applied(filtered, [{"type": "dummy"}])

    assert window.side_cases.text().startswith("Cases: 3")
    assert window.result_alpha is None and window.result_rework is None
    assert window.alpha_cases_value.text() == "-"
    assert not window.alpha_quality_button.isEnabled()
    assert window.metric_rework_cases.text() == "-"
    assert not window.export_rework_btn.isEnabled()


def test_variants_dihitung_ulang_saat_halaman_dibuka(window):
    window.show_page(variants_index(window))
    assert window.variants_table.rowCount() == 2  # log1 punya 2 varian
    window.show_page(0)

    raw = window.active_data["import"]["dataframe"]
    window.on_filters_applied(raw[raw[CASE].isin(["c1", "c3"])], [{"type": "dummy"}])
    assert window.variants_table.rowCount() == 0  # varian lama tidak tampil lagi
    window.show_page(variants_index(window))
    assert window.variants_table.rowCount() == 1


def test_impor_baru_membersihkan_hasil_dataset_lama(window):
    fake_discovery_state(window)
    window.import_succeeded(imported(make_log("x", 4), "log2.csv"))
    assert window.result_alpha is None
    assert window.alpha_cases_value.text() == "-"
    assert not window.alpha_quality_button.isEnabled()
    assert window.side_cases.text().startswith("Cases: 4")


def test_hasil_proses_dari_log_lama_diabaikan(window):
    window.start_job("alpha")
    window.start_job("rework")
    raw = window.active_data["import"]["dataframe"]
    window.on_filters_applied(raw[raw[CASE].isin(["c1"])], [{"type": "dummy"}])

    # Hasil yang selesai setelah log berubah tidak boleh tampil / disimpan.
    window.on_alpha_succeeded({"algorithm": "Alpha Miner"})
    window.on_rework_succeeded({"ex_1115": {}, "ex_1118": {}})
    assert window.result_alpha is None
    assert window.result_rework is None
    assert "diabaikan" in window.alpha_status_label.text()
