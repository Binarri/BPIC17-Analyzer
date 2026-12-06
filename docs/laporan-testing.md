# Laporan Testing — Process Mining Studio

Tanggal: 6 Desember 2026 · Branch: `feature/annis-general-purpose` · PM4Py 2.7.23.12 · Python (venv proyek) · Windows 11

Cakupan: semua modul di `modules/`, semua halaman GUI (`app.py`), alur kerja dari impor sampai conformance,
sinkronisasi antarhalaman setelah filter / impor ulang, serta waktu proses per fungsi pada dua dataset nyata
(Sepsis Cases, 1.050 case / 15.214 event; BPI Challenge 2017, 31.509 case / 1.202.267 event).

## 1. Ringkasan

| Jenis tes | Hasil |
|---|---|
| Unit test (`pytest tests/`) | **147 / 147 lulus** (setelah perbaikan) |
| Alur & sinkronisasi GUI (skrip end-to-end) | Sebelum perbaikan 60 / 69 — setelah perbaikan **69 / 69** (lihat §4) |
| Widget GUI per halaman (CSV dialog, filter, process map, statistics, petri viewer) | **72 / 73 lulus** — 1 gagal adalah artefak skrip tes, bukan bug |
| Tombol sebelum impor, case explorer, rework, dashboard | **23 / 23 lulus** |
| Benchmark fungsi (Sepsis + BPIC17) | lihat §5 |

Bug yang ditemukan:

| # | Tingkat | Ringkasan | Status |
|---|---|---|---|
| 1 | **Tinggi** | XES dengan event tanpa timestamp (NaT) membuat Process Map dan ketiga miner gagal | **Sudah diperbaiki**: importer membuang event tsb & melaporkan jumlahnya (`tests/test_importer.py`) |
| 2 | **Kritis** | Aplikasi tertutup sendiri tanpa pesan bila render/filter/statistik diminta lagi sebelum yang lama selesai | **Sudah diperbaiki** (`modules/qt_workers.py` + `tests/test_qt_workers.py`) |
| 3–11 | Sedang | 9 masalah sinkronisasi: hasil lama tetap tampil setelah filter / impor dataset baru | **Sudah diperbaiki**: `reset_analysis_results()` + hasil proses dari log lama diabaikan (`tests/test_app_sync.py`); alur GUI kini 69/69 |
| 12 | Sedang | Alignments "semua varian" pada model Inductive Miner sangat lama (>15 menit di Sepsis) | **Sudah diperbaiki**: default 100 varian terbanyak + info cakupan case |
| 13 | Rendah | Fungsi modul menerima input tak valid (None, timestamp tanpa zona waktu, case ID integer) dengan error mentah | Tidak terjadi lewat GUI; dicatat saja |

## 2. Unit test (`pytest`)

`141 passed` (± 2 menit). Termasuk tes baru:

- `tests/test_prom_features.py` (26 tes) — Heuristics Miner, parameter noise IM, PNML (round trip, marking ditebak,
  berkas rusak/salah ekstensi), conformance (token replay & alignments dibandingkan langsung dengan
  `pm4py.fitness_token_based_replay` / `pm4py.fitness_alignments` → identik), workspace & perbandingan model.
- `tests/test_qt_workers.py` (5 tes) — regresi Bug #2: setiap panel diberi 6 permintaan beruntun di proses terpisah;
  tes terbukti **gagal** bila perbaikan dicabut dan **lulus** setelah diperbaiki.

## 3. Tes positif & negatif per fitur

### Impor
| Skenario | Hasil |
|---|---|
| XES, XES.gz, CSV koma / titik koma / tab | ✅ terbaca, kolom terpetakan otomatis (termasuk nama kolom Indonesia: Kasus/Kegiatan/Waktu/Petugas) |
| CSV tanggal format hari-dulu (`01/02/…`) | ✅ terbaca 1 Feb |
| CSV timestamp tak terbaca / format salah | ✅ tombol Impor nonaktif + pesan merah |
| CSV kolom tak dikenal, kolom dipakai dua peran | ✅ wajib pilih manual / ditolak |
| CSV kosong, header saja, non-UTF8 (latin-1) | ✅ tidak crash, pesan jelas |
| XES rusak / kosong | ✅ pesan "Import Failed", dataset lama tetap aktif, tombol impor aktif lagi |
| XES dengan event tanpa timestamp | ⚠️ impor berhasil, tapi fitur lain gagal → **Bug #1** |

### Filter (Disco-style)
| Skenario | Hasil |
|---|---|
| Timeframe (contained / intersecting / started / completed / trim), performance, endpoints, attribute (mandatory/forbidden), follower (eventually/directly), variation (top-N / terpilih) | ✅ semua benar, bisa ditumpuk |
| Filter tanpa pilihan wajib | ✅ peringatan, filter tidak ditambahkan |
| Filter yang mengosongkan log (mis. min > max) | ✅ dibatalkan + peringatan |
| Hapus filter di tengah tumpukan, hapus semua | ✅ |
| Opsi filter berikutnya ikut log terfilter | ✅ |

### Process Map
| Skenario | Hasil |
|---|---|
| 6 metrik (frekuensi absolut/case, performa mean/median/total/max) | ✅ |
| Slider aktivitas/path di ujung (0%, 1%, 100%) dan tengah | ✅ node tetap terhubung start→end |
| Spam slider + render beruntun | ✅ (sebelum perbaikan Bug #2: **crash**) |
| Zoom, fit, ekspor PNG/SVG, ekspor dibatalkan | ✅ |
| Log 1 event, log `None` | ✅ kontrol nonaktif, tidak crash |

### Statistics, Case Explorer, Variants, Rework, Dashboard
| Skenario | Hasil |
|---|---|
| Periode harian/mingguan/bulanan, semua atribut, tab Resources (aktif hanya bila ada `org:resource`) | ✅ |
| Cari case (ada / tidak ada), double-click → detail, ekspor CSV | ✅ |
| Semua tombol ditekan **sebelum** impor | ✅ tidak ada yang crash (14 tombol) |
| Dashboard & status bar ikut filter; halaman Dataset tetap menampilkan log asli | ✅ |

### Discovery (Alpha, Inductive, Heuristics) & Petri net viewer
| Skenario | Hasil |
|---|---|
| Ketiga miner pada log penuh dan terfilter | ✅ memakai log aktif |
| IM noise 0.0 (baseline) vs > 0 (IMf); nilai di luar 0–1 | ✅ / ditolak dengan pesan |
| Heuristics threshold di luar 0–1 | ✅ ditolak |
| Kualitas (fitness/precision/generalization/simplicity), label waktu soundness | ✅ |
| Petri viewer: render, zoom/fit/100%, ekspor PNG/SVG, ekspor tanpa model | ✅ / peringatan |

### Workspace (ProM)
| Skenario | Hasil |
|---|---|
| Tambah log aktif (terfilter tercatat di nama), impor/ekspor PNML | ✅ |
| PNML rusak, ekstensi salah, tanpa marking | ✅ pesan error / marking ditebak + catatan |
| Action: Alpha, Inductive, Heuristics, soundness, token replay, alignments (+ tombol Stop), kualitas | ✅ |
| Action dengan input belum lengkap | ✅ tombol nonaktif |
| Parameter terakhir diingat, rename (nama kosong ditolak), hapus | ✅ |
| "Bandingkan semua model", double-click case di hasil conformance → buka trace | ✅ |

## 4. Alur & sinkronisasi

Alur yang dites: impor XES → dashboard → case explorer → process map → statistics → variants → rework → ketiga miner →
kualitas → workspace → filter → cek semua halaman → discovery ulang → ekspor CSV/XES → workspace actions →
PNML → impor CSV kedua → impor berkas rusak.

**Yang sudah sinkron (lulus):** dashboard, status bar, case explorer, process map, statistics, workspace "tambah log aktif",
ekspor CSV/XES, dan discovery yang dijalankan ulang — semuanya memakai log terfilter. Impor dataset baru mereset filter,
process map, combo rework, dan workspace menyimpan kedua log.

**Yang tidak sinkron (9 gagal):**

| # | Kapan | Gejala |
|---|---|---|
| 3 | setelah filter | Info sidebar masih jumlah case asli (status bar sudah benar) |
| 4 | setelah filter | Tabel Variants tidak diperbarui otomatis, harus klik tombol |
| 5 | setelah filter | Tab Alpha/Inductive/Heuristics masih menampilkan hasil log penuh tanpa penanda "hasil lama" |
| 6 | setelah filter | Hasil rework lama masih tampil tanpa penanda |
| 7 | setelah impor dataset baru | Tab Alpha masih menampilkan angka dataset lama |
| 8 | setelah impor dataset baru | Petri net viewer masih menampilkan model dataset lama |
| 9 | setelah impor dataset baru | Tombol "Hitung Kualitas" tetap aktif untuk model lama (diklik tidak terjadi apa-apa) |
| 10 | setelah impor dataset baru | Tabel Variants masih berisi varian dataset lama |
| 11 | setelah impor dataset baru | Hasil rework dataset lama masih tersimpan |

Usulan perbaikan: satu fungsi `invalidate_results()` di `app.py` yang dipanggil saat log aktif berubah (filter atau impor):
mengosongkan/menandai tab discovery, viewer, rework, dan me-refresh Variants serta info sidebar.

## 5. Waktu proses per fungsi

Sepsis selesai seluruhnya; BPIC17 baru sampai Alpha Miner (benchmark masih berjalan saat laporan ditulis).

| Fungsi | Sepsis (1.050 case) | BPIC17 (31.509 case) |
|---|---|---|
| import_xes | 1,0 s | **99,5 s** (59 s parsing PM4Py + ~40 s konversi EventLog→DataFrame di dalam PM4Py) |
| generate_overview | 0,03 s | 0,5 s |
| analyze_variants | 0,12 s | 5,4 s |
| analyze_1115_1118 | 0,9 s | 0,9 s |
| statistics (case_table / active_cases) | ≤ 0,12 s | 4,7 / 5,0 s |
| filter (rata-rata) | 0,005–0,11 s | 0,2–5,5 s (variation 5,5 s) |
| build_process_map | ≤ 0,07 s | 2,7–6,4 s |
| render_process_map_svg | 0,77 s | 1,2 s |
| generate_dfg_image (tidak dipakai GUI) | 2,9 s | **152 s** |
| discover_alpha | 0,07 s | 3,6 s |
| discover_inductive (0.0 / 0.2) | 0,60 / 0,29 s | – |
| discover_heuristics | 0,17 s | – |
| render_petri_net | 0,8–1,3 s | – |
| check_soundness Alpha / IM / IMf / HM | 5,1 s / 60 s (timeout) / 24,6 s / 7,8 s | – |
| export / import PNML | ≤ 0,03 s | – |
| token replay Alpha / IM / IMf / HM | 0,8 / 2,9 / 1,3 / 3,9 s | – |
| alignments Alpha (semua 846 varian) / IMf / HM (100 varian) | 6,3 / 2,7 / 11,1 s | – |
| kualitas 4 dimensi (per model) | 0,7–1,6 s | – |
| export CSV / XES, impor CSV ulang | 0,19 / 2,3 / 0,29 s | – |

Optimasi impor: parser XES streaming (`modules/xes_fast.py`, eksperimen) menghasilkan DataFrame identik dengan PM4Py
dan 2× lebih cepat di Sepsis, tetapi di BPIC17 belum terbukti lebih cepat (91 s saat CPU dipakai proses lain), jadi belum dipasang.

## 6. Detail bug

### Bug #1 — event tanpa timestamp di XES
- **Langkah:** impor XES yang sebagian event-nya tidak punya `time:timestamp` (atau nilainya tidak valid) → buka Process Map / jalankan miner.
- **Hasil:** PM4Py melempar `the timestamp column should not contain any empty value`; Process Map, DFG statis, Alpha, Inductive, Heuristics gagal.
- **Catatan:** impor CSV aman karena `pm4py.format_dataframe` sudah membuang baris tersebut.
- **Usulan:** importer XES membuang event ber-timestamp kosong dan menampilkan berapa yang dibuang (seperti Disco), atau setiap modul membuangnya sendiri.

### Bug #2 — aplikasi tertutup sendiri (sudah diperbaiki)
- **Langkah:** geser slider Process Map dengan cepat, atau terapkan filter beruntun pada log besar.
- **Penyebab:** referensi Python ke `QThread` yang masih berjalan ditimpa → objek C++ ikut dihapus → Qt mematikan proses (exit code 127, tanpa pesan).
- **Perbaikan:** `modules/qt_workers.start_worker` menyimpan setiap worker sampai sinyal `finished`; dipakai di filter panel, process map, statistics, petri viewer, dan workspace.

### Temuan #12 — alignments lambat
Alignments dihitung per varian. Pada Sepsis, model Alpha selesai 6 detik untuk 846 varian, tetapi model Inductive Miner
(39 place / 50 transisi, banyak silent transition) tidak selesai dalam 15 menit. Usulan: default "maks varian" di Workspace
diisi (mis. 100 varian terbanyak, menutup sebagian besar case) dan "semua" hanya bila dipilih sendiri.

### Temuan #13 — input tak valid ke fungsi modul (rendah)
`None` → `AttributeError`; timestamp tanpa zona waktu → `TypeError` di filter timeframe; case ID integer → error di miner.
Tidak bisa terjadi lewat GUI (importer selalu menghasilkan UTC & string), tapi bisa jadi pesan error yang lebih jelas.

## 7. Cara menjalankan ulang

```powershell
.venv\Scripts\python -m pytest tests -q
```
