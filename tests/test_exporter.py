import pandas as pd
import pytest

from modules.exporter import export_filtered_csv, export_filtered_xes


def make_log():
    df = pd.DataFrame([
        ("C1", "A", "2026-01-01 10:00:00"),
        ("C1", "B", "2026-01-01 12:00:00"),
    ], columns=["case:concept:name", "concept:name", "time:timestamp"])
    df["time:timestamp"] = pd.to_datetime(df["time:timestamp"], utc=True)
    return df


def test_export_filtered_csv(tmp_path):
    out = tmp_path / "out.csv"
    export_filtered_csv(make_log(), str(out))
    assert out.exists()
    loaded = pd.read_csv(out)
    assert len(loaded) == 2


def test_export_filtered_xes(tmp_path):
    out = tmp_path / "out.xes"
    export_filtered_xes(make_log(), str(out))
    assert out.exists()
    assert out.stat().st_size > 0


def test_export_empty_raises(tmp_path):
    with pytest.raises(ValueError):
        export_filtered_csv(pd.DataFrame(), str(tmp_path / "empty.csv"))
    with pytest.raises(ValueError):
        export_filtered_xes(pd.DataFrame(), str(tmp_path / "empty.xes"))

def rich_log():
    """Log dengan atribut case, tipe campuran, nilai kosong, karakter XML khusus, urutan acak."""
    rows = [
        ("C2", "Cek & <Validasi>", "2026-01-03 09:00:00.250", 5, 1.5, True, 'kata "kutip"', "Gold"),
        ("C1", "B", "2026-01-01 12:00:00", 2, None, False, None, "Silver"),
        ("C1", "A", "2026-01-01 10:00:00", 1, 2.25, None, "x", "Silver"),
        ("C2", "A", "2026-01-03 08:00:00", 3, 0.0, True, "y", "Gold"),
    ]
    df = pd.DataFrame(rows, columns=[
        "case:concept:name", "concept:name", "time:timestamp", "Seq", "Amount",
        "Flag", "Note", "case:Tier",
    ])
    df["time:timestamp"] = pd.to_datetime(df["time:timestamp"], utc=True, format="ISO8601")
    df["Flag"] = df["Flag"].astype(object)
    return df


def test_export_xes_round_trip_dengan_pm4py(tmp_path):
    import pm4py

    out = tmp_path / "rich.xes"
    export_filtered_xes(rich_log(), str(out))
    back = pm4py.read_xes(str(out), return_legacy_log_object=False)

    assert len(back) == 4
    # Urut per case lalu waktu.
    assert back["case:concept:name"].tolist() == ["C1", "C1", "C2", "C2"]
    assert back["concept:name"].tolist() == ["A", "B", "A", "Cek & <Validasi>"]
    assert back["case:Tier"].tolist() == ["Silver", "Silver", "Gold", "Gold"]
    assert back["Seq"].tolist() == [1, 2, 3, 5]
    assert back["Note"].tolist()[3] == 'kata "kutip"'
    # Nilai kosong tidak ditulis (bukan "nan").
    assert pd.isna(back["Amount"].iloc[1]) and back["Amount"].iloc[0] == 2.25
    assert bool(back["Flag"].iloc[3]) is True and pd.isna(back["Flag"].iloc[0])
    assert back["time:timestamp"].iloc[3] == pd.Timestamp("2026-01-03 09:00:00.250", tz="UTC")
    assert "nan" not in out.read_text(encoding="utf-8")


def test_export_xes_potongan_kecil_sama_dengan_sekali_tulis(tmp_path):
    from modules.exporter import write_xes_dataframe

    one = tmp_path / "one.xes"
    many = tmp_path / "many.xes"
    write_xes_dataframe(rich_log(), one)
    write_xes_dataframe(rich_log(), many, chunk_events=1)
    assert one.read_text(encoding="utf-8") == many.read_text(encoding="utf-8")
