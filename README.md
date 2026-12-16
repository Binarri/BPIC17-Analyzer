# BPIC17 Analyzer

**Aplikasi Desktop untuk Analisis Event Log BPI Challenge 2017**

BPIC17 Analyzer merupakan aplikasi desktop yang dikembangkan menggunakan Python dan PM4Py untuk melakukan analisis terhadap event log BPI Challenge 2017 (BPIC17) dalam format XES.

Aplikasi ini dikembangkan sebagai proyek kelompok untuk menjawab latihan pada Bab 11 materi *Fundamentals of Business Process Management (FBPM)*. Analisis dilakukan secara dinamis berdasarkan dataset yang diimpor pengguna, kemudian hasilnya ditampilkan melalui antarmuka grafis.

## Tujuan Proyek

1. Mengimpor dan memvalidasi event log dalam format XES.
2. Menampilkan informasi umum dan statistik dasar event log.
3. Menghitung hasil latihan berdasarkan aturan analisis yang telah ditentukan.
4. Menampilkan daftar case dan bukti event yang mendasari hasil analisis.
5. Menyediakan aplikasi desktop yang dapat digunakan untuk mengeksplorasi dan menganalisis event log.

## Cakupan Fitur

| Kode | Fitur | Deskripsi |
|---|---|---|
| F01 | Impor dan Validasi Event Log | Mengimpor file XES, memvalidasi atribut wajib, dan mendeteksi atribut opsional. |
| F02 | Event Log Overview | Menampilkan jumlah case, event, frekuensi aktivitas, rentang waktu, dan rata-rata cycle time. |
| F03 | Exercise 11.7 A–E | Menganalisis jumlah case, cycle time, successful, unsuccessful, dan canceled cases. |
| F04 | Repeated Activity (11.15) | Mengidentifikasi case dengan aktivitas W_Assess Potential Fraud berstatus complete minimal dua kali. |
| F05 | Same Resource (11.18) | Mengidentifikasi pengulangan aktivitas complete yang dilakukan oleh resource yang sama. |
| F06 | Event Ordering (11.22) | Mengidentifikasi case dengan O_Cancelled yang kemudian diikuti O_Accepted. |
| F07 | Case Explorer dan Ekspor | Menampilkan detail case, urutan event, pencarian case, bukti analisis, dan ekspor hasil. |

## Pembagian Tugas Anggota

| Anggota | Tanggung Jawab | Cakupan |
|---|---|---|
| Binar | Impor XES, validasi, dan Event Log Overview | F01–F02 |
| Tiwi | Analisis jumlah case dan cycle time | Exercise 11.7 A–B |
| Hana | Analisis successful, unsuccessful, dan canceled cases | Exercise 11.7 C–E |
| Annis | Analisis repeated complete dan same resource | Exercise 11.15 dan 11.18 |
| Kayla | Analisis event ordering dan Case Explorer | Exercise 11.22 dan F07 |

## Teknologi yang Digunakan

| Teknologi | Kegunaan |
|---|---|
| Python | Bahasa pemrograman utama |
| PM4Py | Membaca dan memproses event log XES |
| Pandas | Pengolahan dan analisis data |
| PySide6 | Pembuatan antarmuka aplikasi desktop |
| Matplotlib | Visualisasi statistik dan aktivitas |

## Struktur Proyek

```text
BPIC17-Analyzer/
├── app.py
├── requirements.txt
├── README.md
├── .gitignore
├── modules/
│   ├── __init__.py
│   ├── importer.py
│   ├── xes_fast.py
│   ├── timezones.py
│   ├── csv_import.py
│   ├── csv_mapping_dialog.py
│   ├── overview.py
│   ├── filtering.py
│   ├── filter_stack.py
│   ├── filter_panel.py
│   ├── process_map.py
│   ├── process_map_panel.py
│   ├── statistics.py
│   ├── statistics_panel.py
│   ├── event_table.py
│   ├── variants.py
│   ├── trace_index.py
│   ├── exporter.py
│   ├── exercise_11_7_ab.py
│   ├── exercise_11_15_18.py
│   ├── alpha_miner.py
│   ├── inductive_miner.py
│   ├── heuristics_miner.py
│   ├── conformance.py
│   ├── pnml_io.py
│   ├── workspace.py
│   ├── workspace_panel.py
│   ├── soundness.py
│   ├── soundness_report.py
│   ├── model_quality.py
│   ├── petri_net_viz.py
│   ├── petri_net_viewer.py
│   └── qt_workers.py
├── docs/
│   ├── laporan-testing.md
│   └── panduan-testing-manual.md
├── data_uji/
│   └── buat_data_uji.py
└── tests/
    ├── test_importer.py
    ├── test_csv_import.py
    ├── test_overview.py
    ├── test_filtering.py
    ├── test_filter_stack.py
    ├── test_statistics.py
    ├── test_process_map.py
    ├── test_variants.py
    ├── test_exporter.py
    ├── test_exercise_11_7_ab.py
    ├── test_exercise_11_15_18.py
    ├── test_alpha_miner.py
    ├── test_inductive_miner.py
    ├── test_soundness.py
    ├── test_soundness_report.py
    ├── test_model_quality.py
    ├── test_prom_features.py
    ├── test_petri_net_viz.py
    ├── test_xes_fast.py
    ├── test_trace_index.py
    ├── test_timezone_range_events.py
    ├── test_app_sync.py
    └── test_qt_workers.py
```

Keterangan:
- `app.py`: Aplikasi utama, antarmuka pengguna (12 menu *sidebar*), dan penghubung antarmodul.
- `requirements.txt`: Daftar *dependency* yang diperlukan.
- `modules/`: Tempat penyimpanan modul analisis (impor, *filtering*, *process map*, *variants*, *discovery*, *soundness*, *model quality*, dan *exporter*).
- `tests/`: Unit test untuk seluruh modul menggunakan *pytest*.
- `docs/`: Laporan testing (hasil uji & waktu proses per fungsi) dan panduan testing manual.
- `data_uji/`: Skrip pembuat dataset simulasi kecil untuk testing manual (`python data_uji/buat_data_uji.py`).
- `modules/xes_fast.py`: Pembaca XES streaming (hasil sama dengan `pm4py.read_xes`, ±3x lebih cepat pada log besar).
- `modules/trace_index.py`: Pengurutan trace per case berbasis kode integer untuk varian, statistik, dan filter.
- `modules/timezones.py`: Deteksi zona waktu asli log dari offset timestamp XES (mis. Europe/Amsterdam) dan konversi jam lokal ↔ UTC.
- `modules/event_table.py`: Tabel data event log aktif (tab Events di Statistics) dengan timestamp pada zona waktu asli.
- `modules/qt_workers.py`: Penjaga referensi QThread agar aplikasi tidak tertutup saat permintaan beruntun.

## Fitur Utama

Aplikasi bersifat *general-purpose*: semua fitur bekerja pada event log apa pun yang dimuat lewat GUI (tidak ada nama dataset, nama aktivitas, atau nilai hasil yang ditanam di kode).

1. **Dashboard**: Ringkasan metrik (*Total Cases*, *Total Events*, *Average Cycle Time*, *Date Range*), grafik *Top 15 Activities*, *Events Over Time*, *Case Duration Distribution*, dan tabel durasi *case*.
2. **Event Logs** (ala Disco):
   - Impor `.xes` maupun `.xes.gz` langsung (tanpa ekstrak). **Zona waktu asli** log dideteksi otomatis dari offset timestamp (mis. `+01:00`/`+02:00` → Europe/Amsterdam) dan ditampilkan.
   - Impor **CSV dengan pemetaan kolom**: pratinjau data, pilih kolom untuk *Case ID*, *Activity*, *Timestamp* (wajib) serta *Resource* dan *Lifecycle* (opsional); pemisah kolom dan format timestamp dapat diatur. Kolom lain tetap menjadi atribut event. Data diformat dengan `pm4py.format_dataframe`.
3. **Process Discovery** (ala ProM): *Alpha Miner*, *Inductive Miner*, dan *Heuristics Miner*, lengkap dengan visualisasi *Petri net*, pemeriksaan *soundness*, serta 4 dimensi kualitas model (*Fitness*, *Precision*, *Generalization*, *Simplicity*).
   - *Inductive Miner*: parameter **noise threshold** (0.0 = baseline IM standar; > 0 = *Inductive Miner - infrequent*).
   - *Heuristics Miner*: parameter *dependency*, *AND*, dan *loop-2 threshold* (default PM4Py/ProM 0.5 / 0.65 / 0.5).
4. **Process Maps** (ala Disco): peta proses interaktif dengan **slider % aktivitas dan % path** (penyederhanaan memakai `filter_dfg_on_activities_percentage` dan `filter_dfg_on_paths_percentage` PM4Py), metrik **frekuensi absolut / frekuensi case** dan **performa mean / median / total / max**, zoom, fit, ekspor PNG/SVG.
5. **Process Analysis**: Analisis pengulangan aktivitas (*rework*) berdasarkan *lifecycle* `complete` dan pengulangan oleh *resource* yang sama.
6. **Statistics** (ala Disco): kartu ringkasan (cases, events, aktivitas, varian, durasi rata-rata/median/min–max, event per case), grafik *events over time*, *active cases over time*, distribusi durasi case dan event per case (periode harian/mingguan/bulanan), serta tabel **Events** (data event log aktif, timestamp pada zona waktu asli, cari Case ID), **Activities**, **Resources**, **Cases** (dengan varian dan urutan aktivitas), dan **Attributes** untuk atribut apa pun.
7. **Variants**: daftar varian jalur proses beserta persentase dan rata-rata durasi.
8. **Filters** (ala Disco): **tumpukan filter** yang diterapkan berurutan, setiap langkah menampilkan sisa case (%) dan event:
   - *Timeframe*: contained, intersecting, started, completed, atau trim; batas waktu (presisi milidetik, inklusif) dibaca pada **zona waktu asli log** (default), UTC, atau WIB.
   - *Performance*: durasi case atau jumlah event per case.
   - *Endpoints*: aktivitas awal/akhir, buang case atau potong (*trim*).
   - *Attribute*: atribut apa pun (aktivitas, resource, kolom lain) dengan mode simpan/buang event, case wajib/terlarang memuat nilai, atau **rentang angka** min–maks inklusif (juga untuk atribut teks berisi angka, mis. `AMOUNT_REQ`).
   - *Variation*: N varian teratas, varian dengan minimal K case, atau varian terpilih.
   - *Follower*: A *directly*/*eventually* diikuti B, simpan atau buang (*never follows*).

   Ringkasan filter menampilkan jumlah case, event, aktivitas unik, dan varian log aktif. Hasil filter berlaku untuk Dashboard, Process Maps, Statistics, Case Explorer, Discovery, dan Export.
9. **Workspace (ProM)**: konsep *resource* dan *action* seperti ProM.
   - *Workspace* berisi event log (otomatis saat impor, atau log aktif hasil filter), Petri net (hasil discovery atau **impor PNML**), dan hasil analisis.
   - *Actions*: Alpha / Inductive / Heuristics Miner, *Analyze with Woflan* (soundness), *Replay log: token-based*, *Replay log: alignments*, dan *Evaluate model quality*. Action yang inputnya belum tersedia dinonaktifkan; hasil action masuk kembali ke workspace.
   - **Conformance checking**: *token-based replay* (log fitness, case fit, missing/remaining token, transisi bermasalah) dan *alignments* (log move, model move, deviasi per case/varian/aktivitas, batas waktu per varian, tombol hentikan). Replay dilakukan per varian lalu dipetakan ke case; hasilnya sama dengan `pm4py.fitness_token_based_replay` dan `pm4py.fitness_alignments`. Double-click case untuk melihat trace; tabel dapat diekspor ke CSV.
   - **Bandingkan semua model**: tabel perbandingan semua Petri net di workspace (soundness, fitness, precision, generalization, simplicity, ukuran net, waktu discovery, parameter), dapat diekspor ke CSV.
   - **Impor/ekspor PNML** sehingga model dapat dibuka di ProM atau model dari ProM dapat dievaluasi di aplikasi (marking yang tidak tersimpan ditebak dari place source/sink).
10. **Case Explorer & Export**: Pencarian dan inspeksi *trace* per *Case ID*, serta ekspor *event log* aktif ke format `.xes` atau `.csv`.

## Instalasi

### 1. Clone repository

```bash
git clone https://github.com/Binarri/BPIC17-Analyzer
cd BPIC17-Analyzer
```

### 2. Buat virtual environment

```bash
python -m venv .venv
```

### 3. Aktifkan virtual environment

Windows PowerShell:

```powershell
.venv\Scripts\Activate.ps1
```

Windows Command Prompt:

```cmd
.venv\Scripts\activate.bat
```

### 4. Instal dependency

```bash
pip install -r requirements.txt
```

### 5. Instal Graphviz (wajib untuk visualisasi Petri net & Process Map)

Visualisasi Petri net dan Process Map (DFG) menggunakan **Graphviz** (program `dot`). Graphviz adalah program sistem, bukan paket pip, sehingga perlu dipasang terpisah.

Windows:

```powershell
winget install --id Graphviz.Graphviz -e
```

Pastikan folder `C:\Program Files\Graphviz\bin` ada di PATH, lalu buka ulang terminal dan cek dengan `dot -V`. Jika `dot` belum masuk PATH, aplikasi tetap mencoba folder instalasi standar tersebut secara otomatis. Sistem operasi lain: lihat https://graphviz.org/download/.

## Menjalankan Aplikasi

Jalankan perintah berikut dari direktori utama proyek:

```bash
python app.py
```

Setelah aplikasi terbuka, impor dataset berformat `.xes` melalui menu **Event Logs** -> **Choose XES File**.

## Dataset

Proyek ini mendukung dataset **BPI Challenge 2017 (BPIC17)** maupun dataset `.xes` standar lainnya (seperti *Sepsis*).

- [BPI Challenge 2017 – 4TU.ResearchData](https://data.4tu.nl/articles/dataset/BPI_Challenge_2017/12696884)

## Ketentuan Analisis

- Seluruh hasil analisis dihitung berdasarkan dataset XES aktif (atau hasil *filter* yang sedang diterapkan).
- Jumlah *case* dihitung berdasarkan `case:concept:name` unik, bukan jumlah *event*.
- *Cycle time* dihitung dari *timestamp* *event* terakhir dikurangi *timestamp* *event* pertama pada setiap *case*.
- Filter *Contains* memilih *case* yang memiliki aktivitas tertentu; *Ends With* memilih *case* berdasarkan aktivitas terakhir dalam *trace*.
- Analisis pengulangan aktivitas (*rework*) dihitung berdasarkan `lifecycle:transition = complete`, dan analisis *same resource* mensyaratkan `org:resource` yang sama dan teridentifikasi.
- Filter *Eventually Follows* memperhatikan urutan *event* dalam *trace* tanpa mengharuskan kedua *event* bersebelahan.

### Visualisasi Petri Net & Soundness

- Modul `modules/petri_net_viz.py` merender Petri net hasil *discovery* memakai `pm4py.visualization.petri_net` dan Graphviz.
- Modul `modules/petri_net_viewer.py` menyediakan kontrol *zoom in/out*, *Fit*, *100%*, *drag*, serta ekspor PNG dan SVG.
- Diagnosis *soundness* ditampilkan oleh `modules/soundness_report.py` berdasarkan hasil `pm4py.check_soundness` dan syarat *workflow net* (*source place*, *sink place*, dan daftar node yang tidak terhubung).

## Pengujian

Seluruh unit test menggunakan log sintetis agar aturan analisis dapat diuji secara terkontrol. Jalankan dari folder utama proyek:

```bash
python -m pytest tests -v
```