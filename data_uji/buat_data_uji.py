"""
Membuat dataset simulasi kecil untuk testing manual Process Mining Studio.

Jalankan dari root repo:
    .venv\\Scripts\\python data_uji\\buat_data_uji.py

Semua angka yang diharapkan (jumlah case, event, varian, dsb.) ada di
docs/panduan-testing-manual.md.
"""

from datetime import datetime, timedelta, timezone
from pathlib import Path
from xml.sax.saxutils import escape

OUT = Path(__file__).resolve().parent

# ----------------------------------------------------------------------
# Proses pengajuan pinjaman: 12 case, 5 varian, 55 event
# ----------------------------------------------------------------------
V1 = ["Ajukan Pinjaman", "Verifikasi Dokumen", "Cek Fraud", "Setujui", "Kirim Dana"]
V2 = ["Ajukan Pinjaman", "Verifikasi Dokumen", "Tolak"]
V3 = ["Ajukan Pinjaman", "Verifikasi Dokumen", "Cek Fraud", "Cek Fraud", "Setujui", "Kirim Dana"]
V4 = ["Ajukan Pinjaman", "Verifikasi Dokumen", "Minta Dokumen", "Verifikasi Dokumen",
      "Cek Fraud", "Setujui", "Kirim Dana"]
V5 = ["Ajukan Pinjaman", "Tolak"]

RESOURCE = {
    "Ajukan Pinjaman": "Sistem", "Verifikasi Dokumen": "Budi", "Minta Dokumen": "Budi",
    "Cek Fraud": "Sari", "Setujui": "Andi", "Tolak": "Andi", "Kirim Dana": "Sistem",
}

CASES = (
    [("P01", V1), ("P02", V1), ("P03", V1), ("P04", V1), ("P05", V1)]
    + [("P06", V2), ("P07", V2), ("P08", V2)]
    + [("P09", V3), ("P10", V3)]
    + [("P11", V4)]
    + [("P12", V5)]
)


def loan_events():
    """Daftar event (case, aktivitas, waktu, resource, lifecycle)."""
    rows = []
    for number, (case, trace) in enumerate(CASES):
        # Case mulai tiap ~9 hari sejak 5 Jan 2026 jam 08:00 (UTC); tanggal >12
        # dipakai agar salah baca hari/bulan langsung kelihatan.
        t = datetime(2026, 1, 5, 8, 0, tzinfo=timezone.utc) + timedelta(days=9 * number)
        fraud_seen = 0
        for step, activity in enumerate(trace):
            resource = RESOURCE[activity]
            if activity == "Cek Fraud":
                fraud_seen += 1
                # P09: cek fraud dua kali oleh Sari (resource sama -> 11.18);
                # P10: cek fraud kedua oleh Dewi (resource berbeda).
                if case == "P10" and fraud_seen == 2:
                    resource = "Dewi"
            rows.append((case, activity, t, resource, "complete"))
            # Jeda antar aktivitas: 1 hari, kecuali P05 yang sangat lambat (10 hari).
            t += timedelta(days=10 if case == "P05" else 1, hours=step)
    return rows


def write_csv_standard(rows):
    lines = ["case_id,activity,timestamp,resource,lifecycle"]
    for case, act, t, res, life in rows:
        lines.append(f"{case},{act},{t.strftime('%Y-%m-%d %H:%M:%S')},{res},{life}")
    (OUT / "01_pinjaman_standar.csv").write_text("\n".join(lines) + "\n", encoding="utf-8")


def write_csv_indonesia(rows):
    # Titik koma, nama kolom bahasa Indonesia, tanggal hari/bulan/tahun.
    lines = ["Kasus;Kegiatan;Waktu;Petugas"]
    for case, act, t, res, _ in rows:
        lines.append(f"{case};{act};{t.strftime('%d/%m/%Y %H:%M')};{res}")
    (OUT / "02_pinjaman_indonesia.csv").write_text("\n".join(lines) + "\n", encoding="utf-8")


def xes(traces):
    """traces: list (case_id, [ (aktivitas, waktu_atau_teks_atau_None, resource), ... ])."""
    out = ['<?xml version="1.0" encoding="UTF-8"?>',
           '<log xes.version="1.0" xmlns="http://www.xes-standard.org/">',
           '  <extension name="Concept" prefix="concept" uri="http://www.xes-standard.org/concept.xesext"/>',
           '  <extension name="Time" prefix="time" uri="http://www.xes-standard.org/time.xesext"/>',
           '  <extension name="Organizational" prefix="org" uri="http://www.xes-standard.org/org.xesext"/>',
           '  <extension name="Lifecycle" prefix="lifecycle" uri="http://www.xes-standard.org/lifecycle.xesext"/>']
    for case, events in traces:
        out.append("  <trace>")
        out.append(f'    <string key="concept:name" value="{escape(case)}"/>')
        for act, when, res in events:
            out.append("    <event>")
            out.append(f'      <string key="concept:name" value="{escape(act)}"/>')
            out.append(f'      <string key="org:resource" value="{escape(res)}"/>')
            out.append('      <string key="lifecycle:transition" value="complete"/>')
            if isinstance(when, datetime):
                out.append(f'      <date key="time:timestamp" value="{when.isoformat()}"/>')
            elif isinstance(when, str):
                out.append(f'      <date key="time:timestamp" value="{escape(when)}"/>')
            out.append("    </event>")
        out.append("  </trace>")
    out.append("</log>")
    return "\n".join(out) + "\n"


def write_xes_broken_timestamps(rows):
    """Sama dengan log pinjaman, tetapi 4 event tidak punya timestamp yang valid."""
    traces = {}
    for case, act, t, res, _ in rows:
        traces.setdefault(case, []).append([act, t, res])
    traces["P01"][4][1] = None             # Kirim Dana tanpa timestamp
    traces["P06"][2][1] = None             # Tolak tanpa timestamp
    traces["P09"][3][1] = None             # Cek Fraud kedua tanpa timestamp
    traces["P11"][2][1] = "bukan-tanggal"  # timestamp tidak valid
    (OUT / "03_pinjaman_timestamp_rusak.xes").write_text(xes(list(traces.items())), encoding="utf-8")


def write_xes_hospital():
    """Dataset kedua (proses berbeda) untuk uji impor ulang: 8 case, 3 varian, 38 event."""
    a = ["Registrasi", "Triase", "Periksa Dokter", "Pulang"]
    b = ["Registrasi", "Triase", "Periksa Dokter", "Cek Lab", "Periksa Dokter", "Pulang"]
    c = ["Registrasi", "Triase", "Rawat Inap", "Pulang"]
    plan = [("R1", a), ("R2", a), ("R3", a), ("R4", b), ("R5", b), ("R6", b), ("R7", c), ("R8", c)]
    staff = {"Registrasi": "Admin", "Triase": "Perawat", "Periksa Dokter": "dr. Rina",
             "Cek Lab": "Analis", "Rawat Inap": "Perawat", "Pulang": "Admin"}
    traces = []
    for n, (case, trace) in enumerate(plan):
        t = datetime(2026, 3, 2, 7, 30, tzinfo=timezone.utc) + timedelta(hours=5 * n)
        events = []
        for act in trace:
            events.append((act, t, staff[act]))
            t += timedelta(hours=2)
        traces.append((case, events))
    (OUT / "04_rumah_sakit.xes").write_text(xes(traces), encoding="utf-8")


def write_negative_files():
    (OUT / "05_rusak.xes").write_text('<?xml version="1.0"?>\n<log><trace><event>', encoding="utf-8")
    (OUT / "06_header_saja.csv").write_text("case_id,activity,timestamp\n", encoding="utf-8")
    (OUT / "07_model_rusak.pnml").write_text("<pnml><net>", encoding="utf-8")


if __name__ == "__main__":
    rows = loan_events()
    write_csv_standard(rows)
    write_csv_indonesia(rows)
    write_xes_broken_timestamps(rows)
    write_xes_hospital()
    write_negative_files()
    print("Dataset uji dibuat di", OUT)
    for path in sorted(OUT.iterdir()):
        if path.suffix != ".py":
            print(" -", path.name)
