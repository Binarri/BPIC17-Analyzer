# Process Mining Studio

Aplikasi desktop *process mining* berbasis Python, PySide6, dan PM4Py. Aplikasi ini menggabungkan eksplorasi event log ala **Disco** (statistik, filter, process map, varian) dengan *process discovery* dan evaluasi model ala **ProM** (Alpha, Inductive, dan Heuristics Miner, soundness, conformance checking, kualitas model).

Aplikasi bersifat *general-purpose*: semua fitur bekerja pada event log apa pun yang dimuat lewat GUI. Tidak ada nama dataset, nama aktivitas, atau nilai hasil yang ditanam di kode.

## Fitur

### Impor event log
- Impor `.xes` dan `.xes.gz` langsung, tanpa perlu diekstrak.
- Impor CSV dengan **pemetaan kolom**: pilih kolom *Case ID*, *Activity*, *Timestamp* (wajib) serta *Resource* dan *Lifecycle* (opsional). Pemisah kolom dan format timestamp dapat diatur.
- **Zona waktu asli** log dideteksi otomatis dari offset timestamp XES (mis. `+01:00`/`+02:00` → Europe/Amsterdam).
- Event tanpa timestamp valid dibuang dan jumlahnya dilaporkan.

### Eksplorasi (ala Disco)
- **Dashboard**: total case dan event, cycle time rata-rata, rentang tanggal, aktivitas teratas, event per waktu, serta distribusi durasi case.
- **Statistics**: kartu ringkasan (case, event, aktivitas, varian, durasi), grafik harian, mingguan, atau bulanan. Tersedia tabel:
  - **Events**: data event log aktif, timestamp pada zona waktu asli
  - **Activities**
  - **Resources**
  - **Cases**
  - **Attributes**
- **Process Maps**: Directly-Follows Graph interaktif.
  - Slider persentase aktivitas dan path.
  - Metrik frekuensi atau performa (mean, median, total, max).
  - Ekspor PNG/SVG.
- **Variants**: daftar varian jalur proses beserta jumlah case, persentase, dan durasi rata-rata.
- **Case Explorer**: pencarian dan inspeksi trace per Case ID.

### Filter
Filter disusun sebagai **tumpukan** yang diterapkan berurutan. Setiap langkah menampilkan sisa case dan event. Ringkasan log aktif memuat jumlah case, event, aktivitas unik, dan varian.

| Filter | Pilihan |
|---|---|
| Timeframe | contained, intersecting, started, completed, trim. Batas waktu (milidetik, inklusif) dibaca dalam zona waktu asli log, UTC, atau WIB. |
| Performance | durasi case atau jumlah event per case |
| Endpoints | aktivitas awal/akhir; buang case atau potong (*trim*) |
| Attribute | atribut apa pun; simpan/buang event, case wajib/terlarang memuat nilai, atau rentang angka min–maks (inklusif) |
| Variation | N varian teratas, varian dengan minimal K case, atau varian terpilih |
| Follower | A *directly*/*eventually* diikuti B, simpan atau buang |

Hasil filter berlaku untuk semua halaman (Dashboard, Statistics, Process Maps, Discovery, Case Explorer, dan Export).

### Process discovery & evaluasi model (ala ProM)
- **Alpha Miner**, **Inductive Miner** (dengan *noise threshold*; 0 = IM standar), dan **Heuristics Miner** (parameter *dependency*, *AND*, *loop-2*; default PM4Py).
- Visualisasi **Petri net** dengan initial dan final marking: zoom, fit, geser, ekspor PNG/SVG.
- **Soundness** beserta diagnosisnya (*source/sink place*, node tidak terhubung).
- **Kualitas model**: fitness, precision, generalization, dan simplicity.
- **Workspace**: konsep *resource* dan *action* seperti ProM.
  - Discovery dan analisis soundness (Woflan).
  - *Token-based replay* dan *alignments*.
  - Perbandingan semua model dalam satu tabel.
  - Impor/ekspor **PNML**, sehingga model bisa dipertukarkan dengan ProM.

### Analisis lanjutan & ekspor
- **Process Analysis**: pengulangan aktivitas (*rework*) dan pengulangan oleh *resource* yang sama.
- **Export**: event log aktif ke `.xes` atau `.csv`, serta tabel hasil analisis ke CSV.

## Teknologi

| Teknologi | Kegunaan |
|---|---|
| Python 3.12 | Bahasa pemrograman |
| PM4Py | Pembacaan event log, discovery, conformance, kualitas model |
| pandas | Pengolahan data |
| PySide6 | Antarmuka desktop |
| Matplotlib | Grafik statistik |
| Graphviz | Render Petri net dan process map |

## Instalasi

1. Clone repository:

   ```bash
   git clone https://github.com/Binarri/BPIC17-Analyzer
   cd BPIC17-Analyzer
   ```

2. Buat dan aktifkan virtual environment:

   ```powershell
   python -m venv .venv
   .venv\Scripts\Activate.ps1
   ```

   Command Prompt: `.venv\Scripts\activate.bat`. Linux/macOS: `source .venv/bin/activate`.

3. Instal dependency:

   ```bash
   pip install -r requirements.txt
   ```

4. Instal **Graphviz**, yang diperlukan untuk visualisasi Petri net dan process map. Graphviz adalah program sistem, bukan paket pip.

   ```powershell
   winget install --id Graphviz.Graphviz -e
   ```

   Pastikan `dot -V` berjalan di terminal baru. Jika `dot` belum ada di PATH, aplikasi tetap mencoba folder instalasi standar `C:\Program Files\Graphviz\bin`. Sistem operasi lain: lihat https://graphviz.org/download/.

## Penggunaan

```bash
python app.py
```

1. Buka **Event Logs** lalu pilih file `.xes`, `.xes.gz`, atau `.csv`.
2. Jelajahi log melalui **Dashboard**, **Statistics**, **Process Maps**, dan **Variants**.
3. Susun filter di **Filters**. Semua halaman otomatis memakai log hasil filter.
4. Temukan model di **Process Discovery** atau **Workspace**, lalu periksa soundness dan kualitasnya.
5. Ekspor log atau hasil analisis di **Reports & Export**.

Contoh dataset publik yang dapat dipakai:
- [BPI Challenge 2012](https://data.4tu.nl/articles/dataset/BPI_Challenge_2012/12689204)
- [BPI Challenge 2017](https://data.4tu.nl/articles/dataset/BPI_Challenge_2017/12696884)
- [Sepsis Cases](https://data.4tu.nl/articles/dataset/Sepsis_Cases_-_Event_Log/12707639)

## Struktur proyek

```text
├── app.py                  # Jendela utama dan halaman-halaman aplikasi
├── requirements.txt
├── modules/
│   ├── importer.py, xes_fast.py, csv_import.py, csv_mapping_dialog.py, timezones.py
│   ├── overview.py, statistics.py, statistics_panel.py, event_table.py
│   ├── filtering.py, filter_stack.py, filter_panel.py
│   ├── process_map.py, process_map_panel.py, variants.py, trace_index.py
│   ├── alpha_miner.py, inductive_miner.py, heuristics_miner.py
│   ├── soundness.py, soundness_report.py, model_quality.py, conformance.py
│   ├── petri_net_viz.py, petri_net_viewer.py, pnml_io.py
│   ├── workspace.py, workspace_panel.py
│   ├── exercise_11_7_ab.py, exercise_11_15_18.py   # analisis rework & resource
│   ├── exporter.py
│   └── qt_workers.py       # pengelolaan thread latar (QThread)
├── tests/                  # unit test (pytest)
├── data_uji/               # skrip pembuat dataset uji kecil
└── docs/                   # laporan testing dan panduan testing manual
```

## Ketentuan perhitungan

- Jumlah case dihitung dari `case:concept:name` unik. Cycle time adalah selisih event terakhir dan pertama dalam satu case.
- Timestamp disimpan dalam UTC. Tampilan dan filter waktu memakai zona waktu asli log (bisa diganti ke UTC atau WIB).
- Varian ditentukan dari urutan `concept:name` per case setelah diurutkan menurut timestamp.
- Discovery dan kualitas model memakai PM4Py dengan parameter default, kecuali diubah lewat GUI. Fitness dan precision dihitung dengan *token-based replay*.

## Pengujian

```bash
python -m pytest tests -q
```

Unit test memakai log sintetis kecil supaya setiap aturan dapat diuji secara terkontrol. Dataset uji untuk pengujian manual dapat dibuat dengan `python data_uji/buat_data_uji.py`. Panduannya ada di `docs/panduan-testing-manual.md`.
