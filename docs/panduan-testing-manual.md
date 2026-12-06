# Panduan Testing Manual — Process Mining Studio

Semua dataset uji ada di folder `data_uji/` (dibuat oleh `data_uji/buat_data_uji.py`; jalankan ulang
skrip itu kalau filenya hilang). Angka "Harapan" di bawah sudah dihitung dari dataset tersebut, jadi
tinggal dicocokkan. Centang `[x]` kalau sesuai; kalau tidak, catat apa yang muncul di kolom catatan.

| File | Isi | Dipakai untuk |
|---|---|---|
| `01_pinjaman_standar.csv` | Proses pinjaman, 12 case, 55 event, 5 varian, ada resource & lifecycle | Dataset utama |
| `02_pinjaman_indonesia.csv` | Data sama, tapi `;`, kolom Kasus/Kegiatan/Waktu/Petugas, tanggal hari/bulan/tahun | Uji dialog CSV |
| `03_pinjaman_timestamp_rusak.xes` | Data sama, 4 event tanpa timestamp valid | Uji Bug #1 |
| `04_rumah_sakit.xes` | Proses lain, 8 case, 38 event, 3 varian | Uji ganti dataset (sinkron) |
| `05_rusak.xes` | XML terpotong | Uji negatif impor |
| `06_header_saja.csv` | Hanya header | Uji negatif impor |
| `07_model_rusak.pnml` | PNML terpotong | Uji negatif Workspace |

Jalankan aplikasi:

```powershell
.venv\Scripts\python app.py
```

Ringkasan isi dataset pinjaman (01/02):

| Varian | Jalur | Case |
|---|---|---|
| 1 | Ajukan → Verifikasi → Cek Fraud → Setujui → Kirim Dana | 5 (P01–P05) |
| 2 | Ajukan → Verifikasi → Tolak | 3 (P06–P08) |
| 3 | Ajukan → Verifikasi → Cek Fraud → **Cek Fraud** → Setujui → Kirim Dana | 2 (P09, P10) |
| 4 | Ajukan → Verifikasi → Minta Dokumen → Verifikasi → Cek Fraud → Setujui → Kirim Dana | 1 (P11) |
| 5 | Ajukan → Tolak | 1 (P12) |

P05 sengaja sangat lambat (40,25 hari). P09: Cek Fraud dua kali oleh Sari (resource sama);
P10: Cek Fraud kedua oleh Dewi (resource beda).

---

## A. Event Logs (mulai di sini)

### A1. Sebelum impor apa pun
- [ ] Buka semua menu di sidebar satu per satu → tidak ada yang error/crash.
- [ ] Tombol Jalankan Alpha/Inductive/Heuristics, Analyze Variants, Export **nonaktif**.

### A2. Impor CSV standar (`01_pinjaman_standar.csv`)
Event Logs → tombol impor CSV → pilih file.
- [ ] Dialog pemetaan kolom terisi otomatis: Case ID ← `case_id`, Activity ← `activity`, Timestamp ← `timestamp`,
      Resource ← `resource`, Lifecycle ← `lifecycle`. Pesan hijau "Pemetaan valid".
- [ ] Klik Impor. **Harapan:** Total Cases **12**, Total Events **55**,
      "Event tanpa timestamp valid (dibuang): **0**", Optional Attributes: lifecycle:transition, org:resource.
- [ ] Sidebar kiri bawah: `01_pinjaman_standar.csv`, Cases: 12, Events: 55.
- [ ] Status bar bawah: Cases: 12 | Events: 55.

### A3. Impor negatif
- [ ] Impor CSV `06_header_saja.csv` → dialog menampilkan pesan merah, tombol Impor **nonaktif**. Batalkan.
- [ ] Impor XES `05_rusak.xes` → muncul pesan "Import Failed" (XMLSyntaxError).
- [ ] Setelah dua kegagalan di atas, dataset aktif **tetap** `01_pinjaman_standar.csv` (12 case), tombol impor bisa dipakai lagi.

### A4. CSV format Indonesia (`02_pinjaman_indonesia.csv`) — lakukan sekarang atau nanti di bagian K
- [ ] Separator terdeteksi `;`, pemetaan: Case ← Kasus, Activity ← Kegiatan, Timestamp ← Waktu, Resource ← Petugas,
      Lifecycle kosong (memang tidak ada).
- [ ] Centang **"Tanggal ditulis hari dulu (31/12/2026)"** → contoh timestamp di pratinjau terbaca **5 Jan 2026** (bukan 1 Mei).
- [ ] Impor. **Harapan:** 12 case, 55 event, rentang 2026-01-05 08:00:00 — 2026-04-15 08:00:00 (sama dengan dataset 01).
- [ ] Process Analysis: tombol Analyze **nonaktif** (wajar: dataset ini tidak punya kolom lifecycle).

### A5. XES dengan timestamp rusak (`03_pinjaman_timestamp_rusak.xes`) — uji Bug #1
- [ ] Impor. **Harapan:** 12 case, **51** event, "Event tanpa timestamp valid (dibuang): **4**".
- [ ] Process Maps tampil: **6** dari 6 aktivitas (Minta Dokumen hilang karena event-nya dibuang), 8 path.
- [ ] Process Discovery → Jalankan Alpha Miner **berhasil** (dulu error "timestamp column should not contain any empty value").
- [ ] Variants: **7** varian.

> Setelah A4/A5, impor lagi `01_pinjaman_standar.csv` sebelum lanjut ke B.

---

## B. Dashboard (dataset 01)
- [ ] Total Cases **12**, Total Events **55**, rata-rata cycle time **6.82 days**.
- [ ] Rentang waktu **2026-01-05 08:00:00 — 2026-04-15 08:00:00**.
- [ ] Grafik aktivitas: Ajukan Pinjaman 12, Verifikasi Dokumen 12, Cek Fraud 10, Setujui 8, Kirim Dana 8, Tolak 4, Minta Dokumen 1.

## C. Process Maps
- [ ] Tampil "7 dari 7 aktivitas, 9 dari 9 path".
- [ ] Panah terbesar: Ajukan Pinjaman → Verifikasi Dokumen **11**; Start → Ajukan Pinjaman **12**;
      Kirim Dana → End **8**, Tolak → End **4**.
- [ ] Ganti metrik ke Frekuensi case, Performa rata-rata/median/total/maks → gambar berubah, tidak error.
- [ ] Geser slider aktivitas & path ke 0% lalu ke 100% bolak-balik dengan cepat → **aplikasi tidak tertutup** (Bug #2).
- [ ] Zoom in/out/fit, ekspor PNG dan SVG → file terbuka normal.

## D. Statistics
- [ ] Overview: 12 case, 55 event.
- [ ] Tab Cases: P05 durasi paling lama (**40,25 hari**), P12 paling cepat (1 hari).
- [ ] Tab Resources aktif: Sistem 20, Budi 13, Andi 12, Sari 9, Dewi 1.
- [ ] Ganti periode Harian/Mingguan/Bulanan → grafik berubah.
- [ ] Cari "P1" di tabel case → P10, P11, P12. Double-click → detail case terbuka.

## E. Variants
- [ ] Klik Analyze Variants → **5 varian**: 5 case (41,67%), 3 (25%), 2 (16,67%), 1 (8,33%), 1 (8,33%).
- [ ] Avg Duration: 11,45 / 2,04 / 5,42 / 6,62 / 1,00 hari.

## F. Filters + cek SINKRON (bagian terpenting)
Sebelum filter, jalankan dulu **Alpha Miner** (Process Discovery) dan **Rework** (Process Analysis, aktivitas `Cek Fraud`)
supaya ada hasil lama yang harus dibersihkan.

F1. Tambah filter **Attribute** → `concept:name` = `Tolak`, mode "Case wajib memuat nilai terpilih" → Terapkan.
- [ ] Status bar: Cases: **4 / 12** (Filtered, 1 filter).
- [ ] Sidebar: Cases: **4 (terfilter)**.
- [ ] Dashboard: 4 case. Case Explorer: 4 baris (P06, P07, P08, P12).
- [ ] Process Maps & Statistics: 4 case.
- [ ] Variants (buka halamannya): langsung **2 varian** (3 case dan 1 case) tanpa klik tombol.
- [ ] Tab Alpha: angka lama jadi "-", Petri net kosong, tombol Hitung Kualitas nonaktif,
      status "Log aktif: 01_pinjaman_standar.csv (terfilter, 4 case)…".
- [ ] Process Analysis: angka rework lama jadi "-".
- [ ] Jalankan Alpha lagi → Total Cases **4**.

F2. Hapus filter, ganti dengan **Performance** → jumlah event ≥ 6.
- [ ] **3 case** (P09, P10, P11).

F3. Hapus, ganti dengan **Variation** → top 1 varian.
- [ ] **5 case** (P01–P05).

F4. Tumpuk filter yang mengosongkan log (misal Performance durasi minimal > maksimal).
- [ ] Muncul peringatan "Filter Mengosongkan Log", filter tidak ditambahkan.

F5. Filter tanpa pilihan (misal Attribute tanpa nilai dicentang).
- [ ] Muncul peringatan "Filter Belum Lengkap".

F6. Hapus semua filter.
- [ ] Semua halaman kembali ke 12 case.

## G. Case Explorer
- [ ] 12 case. Cari "P1" → 3 baris. Double-click **P11** → 7 event, ada Minta Dokumen.
- [ ] Ekspor CSV daftar case → file berisi 12 baris.

## H. Process Analysis (rework, data 01)
- [ ] Pilih aktivitas **Cek Fraud** → Analyze.
- [ ] Cases with Rework **2** (P09, P10); Cases by Same Resource **1** (P09, Sari); Total Active Cases **12**.
- [ ] Double-click baris → detail case. Export CSV berhasil.

## I. Process Discovery (data 01, tanpa filter)
- [ ] Alpha Miner: selesai; Petri net tampil (6 place, 7 transisi); status soundness terisi.
- [ ] Hitung Empat Dimensi Kualitas → keempat nilai terisi (angka 0–1).
- [ ] Inductive Miner noise 0.00 → 9 place, 12 transisi; label Soundness Time & Total Processing Time terisi.
- [ ] Ubah noise ke 0.20 → algoritma "Inductive Miner - infrequent". Tombol Baseline (0.0) mengembalikan 0.00.
- [ ] Heuristics Miner default → 8 place, 8 transisi. Ubah threshold lalu jalankan lagi → tetap jalan.
- [ ] Petri viewer: zoom, fit, 100%, ekspor PNG/SVG.

## J. Workspace (ProM)
- [ ] Daftar kiri berisi log dan semua model dari bagian I.
- [ ] Pilih log + model → action **Token replay** → hasil: fitness, tabel Case/Varian/Aktivitas.
      Centang "Hanya case yang menyimpang" → tabel menyaring.
- [ ] Action **Alignments** → parameter "Maks. varian terbanyak" default **100**; hasil tampil.
- [ ] Action **Soundness** dan **Evaluate model quality** → hasil tampil.
- [ ] **Bandingkan semua model** → tabel perbandingan semua model.
- [ ] Double-click case di hasil conformance → detail trace terbuka.
- [ ] **Ekspor PNML** model → lalu **Impor PNML** file tadi → model baru muncul, bisa dipakai action lagi.
- [ ] Impor PNML `07_model_rusak.pnml` → pesan "Impor PNML gagal", aplikasi tetap jalan.
- [ ] Ganti nama objek (nama kosong ditolak), Hapus objek.

## K. Ganti dataset (cek SINKRON impor ulang)
Pastikan masih ada hasil Alpha/Inductive dari data 01, lalu impor XES `04_rumah_sakit.xes`.
- [ ] Event Logs: **8** case, **38** event, dibuang 0.
- [ ] Sidebar & status bar: 8 case, 38 event. Filter direset.
- [ ] Tab Alpha/Inductive/Heuristics kosong ("-"), Petri net kosong, tombol kualitas nonaktif.
- [ ] Variants: **3 varian** (3, 3, 2 case).
- [ ] Process Analysis: combo aktivitas berisi Registrasi, Triase, Periksa Dokter, Cek Lab, Rawat Inap, Pulang.
- [ ] Workspace: **kedua** log tetap ada, model dari data 01 juga tetap ada.
- [ ] Process Maps: 6 aktivitas; Periksa Dokter 9 kali.

## L. Reports & Export
- [ ] Pasang filter apa saja, lalu Export CSV dan Export XES → isi file = log terfilter.
- [ ] Impor kembali CSV hasil ekspor → jumlah case/event sama dengan saat diekspor.
- [ ] Batal di dialog simpan → tidak ada error.

## M. Settings / About
- [ ] Versi Python, PM4Py, pandas, PySide6 tampil.

## N. Opsional: dataset besar
- [ ] Sepsis (`Sepsis Cases - Event Log_1_all/…xes.gz`): impor ±1 detik, 1.050 case, 15.214 event.
- [ ] BPIC17: impor ±100 detik (sedang dioptimasi) — jangan dibuka bersamaan dengan proses berat lain, RAM ±1,6 GB.

---

Catatan temuan:

| Bagian | Yang terjadi | Screenshot |
|---|---|---|
| | | |
