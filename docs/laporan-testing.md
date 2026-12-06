# Laporan Testing — Process Mining Studio

Tanggal: 6 Desember 2026 · Branch: `feature/annis-general-purpose` · PM4Py 2.7.23.12 · Python (venv proyek) · Windows 11

Cakupan: semua modul di `modules/`, semua halaman GUI (`app.py`), alur kerja dari impor sampai conformance,
sinkronisasi antarhalaman setelah filter / impor ulang, serta waktu proses per fungsi pada dua dataset nyata
(Sepsis Cases, 1.050 case / 15.214 event; BPI Challenge 2017, 31.509 case / 1.202.267 event).

## 1. Ringkasan

| Jenis tes | Hasil |
|---|---|
| Unit test (`pytest tests/`) — positif, negatif, regresi | **165 / 165 lulus** |
| Alur & sinkronisasi GUI (skrip end-to-end) | Sebelum perbaikan 60 / 69 — setelah perbaikan **73 / 73** (lihat §4) |
| Widget GUI per halaman (CSV dialog, filter, process map, statistics, petri viewer) | **73 / 73 lulus** |
| Tombol sebelum impor, case explorer, rework, dashboard | **23 / 23 lulus** |
| Workspace ProM (actions, PNML, conformance, tutup aplikasi saat proses berjalan) | **lulus**, exit code 0 |
| Panduan testing manual (`docs/panduan-testing-manual.md`, data `data_uji/`) dicek otomatis | **38 / 38 lulus** |
| Benchmark fungsi sebelum & sesudah optimasi (Sepsis + BPIC17) | lihat §5 |

Bug yang ditemukan:

| # | Tingkat | Ringkasan | Status |
|---|---|---|---|
| 1 | **Tinggi** | XES dengan event tanpa timestamp (NaT) membuat Process Map dan ketiga miner gagal | **Sudah diperbaiki**: importer membuang event tsb & melaporkan jumlahnya (`tests/test_importer.py`) |
| 2 | **Kritis** | Aplikasi tertutup sendiri tanpa pesan bila render/filter/statistik diminta lagi sebelum yang lama selesai | **Sudah diperbaiki** (`modules/qt_workers.py` + `tests/test_qt_workers.py`) |
| 3–11 | Sedang | 9 masalah sinkronisasi: hasil lama tetap tampil setelah filter / impor dataset baru | **Sudah diperbaiki**: `reset_analysis_results()` + hasil proses dari log lama diabaikan (`tests/test_app_sync.py`); alur GUI kini 69/69 |
| 12 | Sedang | Alignments "semua varian" pada model Inductive Miner sangat lama (>15 menit di Sepsis) | **Sudah diperbaiki**: default 100 varian terbanyak + info cakupan case |
| 13 | Rendah | Fungsi modul menerima input tak valid (None, timestamp tanpa zona waktu, case ID integer) dengan error mentah | Tidak terjadi lewat GUI; dicatat saja |
| 14 | **Tinggi** | Menutup aplikasi saat perhitungan masih berjalan (mis. soundness) → "QThread: Destroyed while thread is still running", exit code 127 | **Sudah diperbaiki**: registry thread + `finish_application()`; proses soundness anak dihentikan (`tests/test_qt_workers.py`) |
| 15 | Sedang | Ekspor XES/CSV log besar membekukan jendela (BPIC17: >3 menit) | **Sudah diperbaiki**: ekspor di thread latar + label status, writer XES baru (§5) |
| 16 | Rendah | Halaman Variants kosong sampai tombol "Analyze Variants" diklik | **Sudah diperbaiki**: varian dihitung otomatis saat halaman dibuka / log berubah, tombol disembunyikan |

## 2. Unit test (`pytest`)

`165 passed` (± 3 menit). Termasuk tes baru:

- `tests/test_prom_features.py` (26 tes) — Heuristics Miner, parameter noise IM, PNML (round trip, marking ditebak,
  berkas rusak/salah ekstensi), conformance (token replay & alignments dibandingkan langsung dengan
  `pm4py.fitness_token_based_replay` / `pm4py.fitness_alignments` → identik), workspace & perbandingan model.
- `tests/test_qt_workers.py` (5 tes) — regresi Bug #2: setiap panel diberi 6 permintaan beruntun di proses terpisah;
  tes terbukti **gagal** bila perbaikan dicabut dan **lulus** setelah diperbaiki. Ditambah tes tutup aplikasi
  (thread sopan & thread yang tidak bisa dihentikan → exit 0) dan pembatalan soundness.
- `tests/test_app_sync.py` (4 tes) — regresi masalah sinkronisasi #3–#11.
- `tests/test_xes_fast.py` (8 tes) — parser XES cepat dibandingkan langsung dengan `pm4py.read_xes`
  (XES sintetis, `.xes.gz`, data uji, Sepsis) → identik; fallback ke PM4Py bila parser gagal; XES rusak ditolak.
- `tests/test_trace_index.py` (5 tes) — urutan event per case & trace identik dengan `sort_values` / groupby biasa.
- `tests/test_exporter.py` — ekspor XES dibaca ulang PM4Py → identik; hasil sama untuk berbagai ukuran chunk.
- `tests/test_importer.py` — event tanpa timestamp dibuang & dihitung, case ID selalu teks.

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
| XES dengan event tanpa timestamp | ✅ event dibuang, jumlahnya tampil ("Event tanpa timestamp valid (dibuang): N") — dulu **Bug #1** |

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

**Yang tidak sinkron sebelum perbaikan (9 gagal) — kini semuanya sudah diperbaiki:** sidebar menampilkan
"(terfilter)", Variants dihitung ulang otomatis, hasil discovery/rework/viewer lama dikosongkan, dan hasil proses
yang masih berjalan dari log lama diabaikan.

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

Perbaikan: `reset_analysis_results()` di `app.py` dipanggil setiap log aktif berubah (filter atau impor), ditambah
penghitung generasi log sehingga hasil worker dari log lama diabaikan.

## 5. Waktu proses per fungsi — sebelum & sesudah optimasi

Benchmark akhir dijalankan saat CPU tidak dipakai proses lain (laptop 4 CPU, 7,7 GB RAM). Semua langkah **OK**
di kedua dataset, dan hasil analisis (jumlah case/varian, fitness, precision, soundness) **sama persis**
dengan sebelum optimasi.

| Fungsi | Sepsis sesudah | BPIC17 sebelum | BPIC17 sesudah |
|---|---|---|---|
| import_xes | 1,0 s | 99,5 s | **32,4 s** (parser streaming `modules/xes_fast.py`) |
| analyze_variants | 0,02 s | 5,4 s | **1,0 s** |
| statistics: case_table / overview / active cases | ≤ 0,02 s | 4,7 / 4,8 / 5,0 s | **0,8 / 1,2 / 0,9 s** |
| filter variation / follower / endpoints | ≤ 0,04 s | 5,5 / 2,6 / 2,2 s | **0,7 / 1,9 / 1,9 s** |
| variant_table (daftar varian di filter) | 0,01 s | 9,2 s | **0,6 s** |
| build_process_map (absolut / case / performa) | ≤ 0,07 s | 2,7 / 6,4 / 5,6 s | 2,6 / 5,6 / 4,7 s |
| discover_alpha / heuristics | 0,05 / 0,19 s | 3,6 / 10,7 s | 3,1 / 8,8 s |
| discover_inductive noise 0.0 / 0.2 | 0,57 / 0,20 s | 137 / 106 s | 88 / 65 s (internal PM4Py) |
| token replay Alpha / IM / IMf / HM | 0,7 / 1,2 / 0,9 / 1,0 s | 60 / 182 / 295 / 150 s | **30 / 55 / 55 / 52 s** |
| kualitas: fitness | 0,6–1,0 s | 46–99 s | **26–56 s** |
| alignments 100 varian Alpha / IM / IMf / HM | 5,5 (semua) / – / 2,0 / 9,1 s | 8,5 / 183 / 85 / 194 s | 3,7 / 96 / 56 / 138 s |
| check_soundness Alpha / IM / IMf / HM | 5,3 / 60 (timeout) / 21 / 4,9 s | 5,1 / 60 / 35 / 18 s | 7,2 / 60 (timeout) / 19 / 5,3 s |
| export CSV / impor CSV ulang | 0,15 / 0,23 s | 21,6 / 7,5 s | 14,8 / 8,0 s |
| export XES | 0,23 s | 196 s | **14,7 s** (writer XES baru, di thread latar) |
| generate_dfg_image (tidak dipakai GUI) | 2,6 s | 152 s | 89 s |

Hasil fitness/precision BPIC17 (TBR): Alpha 0,383 / 0,090; IM 1,000 / 0,141; IMf 0,979 / 0,245; HM 0,951 / 0,671.

Optimasi yang dipasang:
- **Impor XES** — `modules/xes_fast.py` membaca XES/XES.gz secara streaming (lxml) langsung ke DataFrame,
  tanpa membangun EventLog PM4Py dulu. Hasil identik dengan `pm4py.read_xes` (dites); bila gagal, otomatis
  kembali ke PM4Py. Atribut bersarang (jarang) disimpan sebagai nilai induknya saja.
- **Urutan trace per case** — `modules/trace_index.py` mengurutkan event memakai kode integer (`factorize` + `lexsort`)
  alih-alih `sort_values` + `groupby` string; dipakai Variants, Statistics, filter, dan conformance.
- **Token replay / fitness** — `model_quality.fast_replay()` menyimpan transisi aktif per marking selama replay;
  hasil identik, ±2–5× lebih cepat.
- **Ekspor XES** — writer XES sendiri yang tervektorisasi (dibaca ulang PM4Py → identik), dijalankan di thread latar.

Masih lama di log sangat besar (algoritma internal PM4Py, tidak diubah): Inductive Miner, alignments IM/HM,
soundness IM (dibatasi 60 s → N/A).

## 6. Detail bug

### Bug #1 — event tanpa timestamp di XES
- **Langkah:** impor XES yang sebagian event-nya tidak punya `time:timestamp` (atau nilainya tidak valid) → buka Process Map / jalankan miner.
- **Hasil:** PM4Py melempar `the timestamp column should not contain any empty value`; Process Map, DFG statis, Alpha, Inductive, Heuristics gagal.
- **Catatan:** impor CSV aman karena `pm4py.format_dataframe` sudah membuang baris tersebut.
- **Perbaikan:** importer XES membuang event ber-timestamp kosong dan menampilkan berapa yang dibuang (seperti Disco).

### Bug #14 — exit code 127 saat aplikasi ditutup
- **Langkah:** jalankan soundness / Inductive Miner di log besar → tutup jendela sebelum selesai.
- **Penyebab:** Qt menghapus `QThread` yang masih berjalan saat keluar.
- **Perbaikan:** semua thread dicatat (`modules/qt_workers.py`); saat keluar diminta berhenti dan ditunggu 2 detik;
  proses anak soundness dihentikan; bila masih ada perhitungan PM4Py yang tidak bisa diinterupsi, proses diakhiri
  bersih (`TerminateProcess`) dengan exit code 0.

### Catatan — Heuristics Miner "Not Sound" pada `data_uji/01_pinjaman_standar.csv`
Ini perilaku algoritma, bukan bug aplikasi. Konversi heuristics net → Petri net di PM4Py menjadikan "Tolak"
sebuah AND-join (butuh token dari dua cabang sekaligus) padahal di log keduanya alternatif (XOR), dan place
self-loop "Cek Fraud" tidak pernah mendapat token sehingga transisinya mati. Akibatnya token replay 0% trace fit
(log fitness 0,867). Heuristics Miner memang **tidak menjamin** model sound; Inductive Miner menjamin
(model pada data yang sama: sound, fitness 1,0). Bisa ditunjukkan di presentasi sebagai perbandingan algoritma.

### Bug #2 — aplikasi tertutup sendiri (sudah diperbaiki)
- **Langkah:** geser slider Process Map dengan cepat, atau terapkan filter beruntun pada log besar.
- **Penyebab:** referensi Python ke `QThread` yang masih berjalan ditimpa → objek C++ ikut dihapus → Qt mematikan proses (exit code 127, tanpa pesan).
- **Perbaikan:** `modules/qt_workers.start_worker` menyimpan setiap worker sampai sinyal `finished`; dipakai di filter panel, process map, statistics, petri viewer, dan workspace.

### Temuan #12 — alignments lambat
Alignments dihitung per varian. Pada Sepsis, model Alpha selesai 6 detik untuk 846 varian, tetapi model Inductive Miner
(39 place / 50 transisi, banyak silent transition) tidak selesai dalam 15 menit. Perbaikan: default "maks varian" di
Workspace = 100 varian terbanyak (hasil menampilkan cakupan case); "0 = semua" hanya bila dipilih sendiri.

### Temuan #13 — input tak valid ke fungsi modul (rendah)
`None` → `AttributeError`; timestamp tanpa zona waktu → `TypeError` di filter timeframe; case ID integer → error di miner.
Tidak bisa terjadi lewat GUI (importer selalu menghasilkan UTC & string), tapi bisa jadi pesan error yang lebih jelas.

## 7. Cara menjalankan ulang

```powershell
.venv\Scripts\python -m pytest tests -q
```
