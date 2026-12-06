import pandas as pd
import pytest

from modules.csv_import import build_event_log, detect_separator, guess_mapping, import_csv


def write_csv(path, text):
    path.write_text(text, encoding="utf-8")
    return path


def test_guess_mapping_dari_nama_kolom_umum():
    mapping = guess_mapping(["Case ID", "Activity", "Complete Timestamp", "Resource", "Cost"])
    assert mapping == {
        "case": "Case ID", "activity": "Activity", "timestamp": "Complete Timestamp",
        "resource": "Resource", "lifecycle": None,
    }


def test_guess_mapping_kolom_xes_standar():
    mapping = guess_mapping(["case:concept:name", "concept:name", "time:timestamp", "org:resource"])
    assert mapping["case"] == "case:concept:name"
    assert mapping["activity"] == "concept:name"
    assert mapping["timestamp"] == "time:timestamp"
    assert mapping["resource"] == "org:resource"


def test_detect_separator_titik_koma(tmp_path):
    path = write_csv(tmp_path / "log.csv", "kasus;aksi;waktu\n1;a;2026-01-01\n1;b;2026-01-02\n")
    assert detect_separator(path) == ";"


def test_import_csv_memetakan_ke_atribut_standar(tmp_path):
    path = write_csv(
        tmp_path / "log.csv",
        "Order;Langkah;Waktu;Petugas;Biaya\n"
        "B;kirim;02/01/2026 10:00;u1;5\n"
        "A;daftar;01/01/2026 09:00;u2;6\n"
        "A;kirim;03/01/2026 09:00;u1;7\n"
        "B;daftar;01/01/2026 08:00;;8\n",
    )
    mapping = {"case": "Order", "activity": "Langkah", "timestamp": "Waktu", "resource": "Petugas", "lifecycle": None}
    result = import_csv(path, mapping, timestamp_format="%d/%m/%Y %H:%M")
    df = result["dataframe"]
    assert result["total_cases"] == 2 and result["total_events"] == 4
    assert {"case:concept:name", "concept:name", "time:timestamp", "org:resource", "Biaya"} <= set(df.columns)
    # urutan event per case mengikuti timestamp
    case_a = df[df["case:concept:name"] == "A"]["concept:name"].tolist()
    assert case_a == ["daftar", "kirim"]
    assert str(df["time:timestamp"].dtype).startswith("datetime64")
    assert result["available_optional"] == ["org:resource"]
    assert result["column_mapping"]["case"] == "Order"


def test_kolom_wajib_belum_dipilih():
    df = pd.DataFrame({"a": ["1"], "b": ["x"], "c": ["2026-01-01"]})
    with pytest.raises(ValueError, match="Kolom wajib"):
        build_event_log(df, {"case": "a", "activity": "b", "timestamp": None})


def test_satu_kolom_dua_peran_ditolak():
    df = pd.DataFrame({"a": ["1"], "c": ["2026-01-01"]})
    with pytest.raises(ValueError, match="lebih dari satu peran"):
        build_event_log(df, {"case": "a", "activity": "a", "timestamp": "c"})


def test_timestamp_tidak_terbaca_memberi_pesan():
    df = pd.DataFrame({"a": ["1", "1"], "b": ["x", "y"], "c": ["kemarin", "besok"]})
    with pytest.raises(ValueError, match="Semua timestamp gagal dibaca"):
        build_event_log(df, {"case": "a", "activity": "b", "timestamp": "c"})


def test_case_kosong_ditolak():
    df = pd.DataFrame({"a": ["1", ""], "b": ["x", "y"], "c": ["2026-01-01", "2026-01-02"]})
    with pytest.raises(ValueError, match="nilai kosong"):
        build_event_log(df, {"case": "a", "activity": "b", "timestamp": "c"})


def test_bukan_csv_ditolak(tmp_path):
    path = write_csv(tmp_path / "log.txt", "a,b,c\n")
    with pytest.raises(ValueError, match=".csv"):
        import_csv(path, {"case": "a", "activity": "b", "timestamp": "c"})
