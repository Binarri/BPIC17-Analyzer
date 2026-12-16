"""
Panel filter ala Disco (GUI) untuk modules.filter_stack.

Pengguna memilih jenis filter, mengatur parameternya, lalu menambahkannya ke
tumpukan. Tumpukan diterapkan ke log asli secara berurutan di background
thread; setiap langkah menampilkan sisa case dan persentasenya. Pilihan nilai
(aktivitas awal/akhir, nilai atribut, varian) diambil dari log aktif saat ini,
yaitu hasil tumpukan sebelumnya, sehingga tidak ada nilai yang ditanam di kode.
"""

import pandas as pd
from PySide6.QtCore import QDateTime, QThread, QTimeZone, Signal
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QDateTimeEdit,
    QDoubleSpinBox,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QSpinBox,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from modules.qt_workers import start_worker
from modules.filter_stack import (
    ACTIVITY,
    CASE,
    TIMESTAMP,
    apply_filter_stack,
    describe_filter,
    numeric_values,
    variant_table,
)
from modules.timezones import UTC, local_wall_to_utc, to_local
from modules.trace_index import case_traces

MAX_ATTRIBUTE_VALUES = 2000
MAX_VARIANTS_LISTED = 300

TYPE_LABELS = [
    ("timeframe", "Timeframe (rentang waktu)"),
    ("performance", "Performance (durasi / jumlah event)"),
    ("endpoints", "Endpoints (aktivitas awal & akhir)"),
    ("attribute", "Attribute (aktivitas, resource, atribut lain)"),
    ("variation", "Variation (varian)"),
    ("follower", "Follower (A diikuti B)"),
]
TIMEFRAME_MODES = [
    ("intersecting", "Intersecting: case punya event di rentang"),
    ("contained", "Contained: seluruh case di dalam rentang"),
    ("started", "Started: case mulai di rentang"),
    ("completed", "Completed: case selesai di rentang"),
    ("trim", "Trim: potong event di luar rentang"),
]
ATTRIBUTE_MODES = [
    ("keep_events", "Simpan event terpilih"),
    ("remove_events", "Buang event terpilih"),
    ("mandatory", "Case wajib memuat nilai terpilih"),
    ("forbidden", "Buang case yang memuat nilai terpilih"),
    ("range", "Rentang angka: simpan case dengan nilai min–maks (inklusif)"),
]
EXTRA_ZONES = [("Asia/Jakarta", "WIB (Asia/Jakarta)")]


def _multi_list(height=170):
    widget = QListWidget()
    widget.setSelectionMode(QAbstractItemView.SelectionMode.MultiSelection)
    widget.setMinimumHeight(height)
    return widget


def _fill_counts(widget, counts):
    """Isi QListWidget dengan 'nilai (n)' dan simpan nilai asli di data item."""
    widget.clear()
    for value, n in counts.items():
        item = QListWidgetItem(f"{value}   ({int(n):,})")
        item.setData(256, str(value))
        widget.addItem(item)


def _selected_values(widget):
    return [item.data(256) for item in widget.selectedItems()]


def _combo(options):
    combo = QComboBox()
    for key, label in options:
        combo.addItem(label, key)
    return combo


class FilterStackWorker(QThread):
    succeeded = Signal(int, object, object)
    failed = Signal(int, str)

    def __init__(self, request_id, dataframe, filters):
        super().__init__()
        self.request_id, self.dataframe, self.filters = request_id, dataframe, list(filters)

    def run(self):
        try:
            result, steps = apply_filter_stack(self.dataframe, self.filters)
            if steps and not result.empty:
                steps[-1]["activities"] = int(result[ACTIVITY].nunique())
                steps[-1]["variants"] = int(case_traces(result, "\x1f").nunique())
            self.succeeded.emit(self.request_id, result, steps)
        except Exception as error:
            self.failed.emit(self.request_id, f"{type(error).__name__}: {error}")


class FilterPanel(QWidget):
    """Emits filters_applied(df_or_None, steps). None berarti tidak ada filter (log asli)."""

    filters_applied = Signal(object, object)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.raw_df = None
        self.current_df = None
        self.source_timezone = None
        self.filters = []
        self.steps = []
        self._worker = None
        self._request_id = 0

        root = QHBoxLayout(self)
        root.setContentsMargins(18, 16, 18, 16)
        root.setSpacing(14)

        editor = QFrame()
        editor.setObjectName("panel")
        e_layout = QVBoxLayout(editor)
        title = QLabel("Tambah Filter")
        title.setObjectName("panelTitle")
        e_layout.addWidget(title)

        self.type_combo = _combo(TYPE_LABELS)
        self.type_combo.currentIndexChanged.connect(self._on_type_changed)
        e_layout.addWidget(self.type_combo)

        self.editors = QStackedWidget()
        self.editors.addWidget(self._build_timeframe())
        self.editors.addWidget(self._build_performance())
        self.editors.addWidget(self._build_endpoints())
        self.editors.addWidget(self._build_attribute())
        self.editors.addWidget(self._build_variation())
        self.editors.addWidget(self._build_follower())
        e_layout.addWidget(self.editors, 1)

        self.add_button = QPushButton("Tambah ke Tumpukan Filter")
        self.add_button.clicked.connect(self.add_filter)
        e_layout.addWidget(self.add_button)
        root.addWidget(editor, 3)

        stack_panel = QFrame()
        stack_panel.setObjectName("panel")
        s_layout = QVBoxLayout(stack_panel)
        s_title = QLabel("Tumpukan Filter (diterapkan berurutan)")
        s_title.setObjectName("panelTitle")
        s_layout.addWidget(s_title)

        self.stack_list = QListWidget()
        self.stack_list.setWordWrap(True)
        s_layout.addWidget(self.stack_list, 1)

        btns = QHBoxLayout()
        self.remove_button = QPushButton("Hapus Filter Terpilih")
        self.remove_button.clicked.connect(self.remove_selected)
        self.clear_button = QPushButton("Kosongkan Semua")
        self.clear_button.clicked.connect(self.clear_filters)
        btns.addWidget(self.remove_button)
        btns.addWidget(self.clear_button)
        s_layout.addLayout(btns)

        self.summary_label = QLabel("Impor event log terlebih dahulu.")
        self.summary_label.setWordWrap(True)
        self.summary_label.setStyleSheet("color:#334155; font-weight:bold; background:transparent;")
        s_layout.addWidget(self.summary_label)
        root.addWidget(stack_panel, 2)

        self.setEnabled(False)

    def _build_timeframe(self):
        w = QWidget()
        form = QFormLayout(w)
        self.tf_zone = QComboBox()
        self.tf_zone.addItem("UTC", UTC)
        self.tf_zone.currentIndexChanged.connect(self._refresh_timeframe_bounds)
        self.tf_start = QDateTimeEdit()
        self.tf_end = QDateTimeEdit()
        for edit in (self.tf_start, self.tf_end):
            edit.setDisplayFormat("yyyy-MM-dd HH:mm:ss.zzz")
            edit.setCalendarPopup(True)
            # Nilai di kotak ini adalah jam dinding pada zona terpilih (Qt diberi
            # zona UTC hanya agar tidak ikut mengubahnya ke zona komputer).
            edit.setTimeZone(QTimeZone.utc())
        self.tf_mode = _combo(TIMEFRAME_MODES)
        form.addRow("Zona waktu:", self.tf_zone)
        form.addRow("Mulai:", self.tf_start)
        form.addRow("Selesai:", self.tf_end)
        form.addRow("Mode:", self.tf_mode)
        note = QLabel("Mulai dan selesai inklusif, dibaca pada zona waktu terpilih.")
        note.setStyleSheet("color:#64748B; background:transparent;")
        form.addRow("", note)
        return w

    def _zone(self):
        return self.tf_zone.currentData() or UTC

    def _fill_zones(self):
        self.tf_zone.blockSignals(True)
        self.tf_zone.clear()
        source = self.source_timezone
        if source and source != UTC:
            self.tf_zone.addItem(f"Zona waktu asli log ({source})", source)
        self.tf_zone.addItem("UTC", UTC)
        for zone, label in EXTRA_ZONES:
            if zone != source:
                self.tf_zone.addItem(label, zone)
        self.tf_zone.setCurrentIndex(0)
        self.tf_zone.blockSignals(False)

    def _refresh_timeframe_bounds(self, *_):
        df = self._active()
        if df is None or df.empty:
            return
        ts = df[TIMESTAMP]
        lo, hi = ts.min(), ts.max()
        for edit, value in ((self.tf_start, lo), (self.tf_end, hi)):
            if pd.notna(value):
                wall = to_local(value, self._zone()).tz_localize(None)
                msecs = int((wall - pd.Timestamp("1970-01-01")) / pd.Timedelta(milliseconds=1))
                edit.setDateTime(QDateTime.fromMSecsSinceEpoch(msecs, QTimeZone.utc()))

    def _build_performance(self):
        w = QWidget()
        form = QFormLayout(w)
        self.pf_metric = _combo([("duration_days", "Durasi case (hari)"), ("events", "Jumlah event per case")])
        self.pf_metric.currentIndexChanged.connect(self._refresh_performance_bounds)
        self.pf_min = QDoubleSpinBox()
        self.pf_max = QDoubleSpinBox()
        for spin in (self.pf_min, self.pf_max):
            spin.setDecimals(2)
            spin.setRange(0, 1e9)
        self.pf_range_label = QLabel("")
        self.pf_range_label.setStyleSheet("color:#64748B; background:transparent;")
        form.addRow("Metrik:", self.pf_metric)
        form.addRow("Minimum:", self.pf_min)
        form.addRow("Maksimum:", self.pf_max)
        form.addRow("", self.pf_range_label)
        return w

    def _build_endpoints(self):
        w = QWidget()
        layout = QVBoxLayout(w)
        self.ep_mode = _combo([("discard", "Buang case yang tidak sesuai"), ("trim", "Potong event di luar awal–akhir")])
        layout.addWidget(QLabel("Mode:"))
        layout.addWidget(self.ep_mode)
        row = QHBoxLayout()
        left, right = QVBoxLayout(), QVBoxLayout()
        left.addWidget(QLabel("Aktivitas awal (kosong = semua):"))
        self.ep_start = _multi_list()
        left.addWidget(self.ep_start)
        right.addWidget(QLabel("Aktivitas akhir (kosong = semua):"))
        self.ep_end = _multi_list()
        right.addWidget(self.ep_end)
        row.addLayout(left)
        row.addLayout(right)
        layout.addLayout(row)
        return w

    def _build_attribute(self):
        w = QWidget()
        layout = QVBoxLayout(w)
        form = QFormLayout()
        self.at_column = QComboBox()
        self.at_column.currentIndexChanged.connect(self._refresh_attribute_values)
        self.at_mode = _combo(ATTRIBUTE_MODES)
        form.addRow("Atribut:", self.at_column)
        form.addRow("Mode:", self.at_mode)
        layout.addLayout(form)
        self.at_mode.currentIndexChanged.connect(self._update_attribute_mode)
        self.at_values_label = QLabel("Nilai (pilih satu atau lebih; angka = jumlah event):")
        layout.addWidget(self.at_values_label)
        self.at_values = _multi_list(220)
        layout.addWidget(self.at_values)
        self.at_range_box = QWidget()
        range_form = QFormLayout(self.at_range_box)
        range_form.setContentsMargins(0, 0, 0, 0)
        self.at_min = QDoubleSpinBox()
        self.at_max = QDoubleSpinBox()
        for spin in (self.at_min, self.at_max):
            spin.setDecimals(2)
            spin.setRange(-1e15, 1e15)
            spin.setGroupSeparatorShown(True)
        self.at_range_info = QLabel("")
        self.at_range_info.setWordWrap(True)
        self.at_range_info.setStyleSheet("color:#64748B; background:transparent;")
        range_form.addRow("Minimum (≥):", self.at_min)
        range_form.addRow("Maksimum (≤):", self.at_max)
        range_form.addRow("", self.at_range_info)
        layout.addWidget(self.at_range_box)
        layout.addStretch()
        self._update_attribute_mode()
        return w

    def _update_attribute_mode(self, *_):
        is_range = self.at_mode.currentData() == "range"
        self.at_values_label.setVisible(not is_range)
        self.at_values.setVisible(not is_range)
        self.at_range_box.setVisible(is_range)

    def _build_variation(self):
        w = QWidget()
        layout = QVBoxLayout(w)
        form = QFormLayout()
        self.va_mode = _combo([("top_n", "N varian teratas"), ("min_cases", "Varian dengan minimal K case"), ("selected", "Varian terpilih dari daftar")])
        self.va_n = QSpinBox()
        self.va_n.setRange(1, 1_000_000)
        self.va_n.setValue(10)
        self.va_min = QSpinBox()
        self.va_min.setRange(1, 1_000_000)
        self.va_min.setValue(2)
        form.addRow("Mode:", self.va_mode)
        form.addRow("N:", self.va_n)
        form.addRow("K:", self.va_min)
        layout.addLayout(form)
        self.va_info = QLabel("")
        self.va_info.setStyleSheet("color:#64748B; background:transparent;")
        layout.addWidget(self.va_info)
        self.va_list = _multi_list(220)
        layout.addWidget(self.va_list)
        return w

    def _build_follower(self):
        w = QWidget()
        form = QFormLayout(w)
        self.fo_source = QComboBox()
        self.fo_target = QComboBox()
        self.fo_relation = _combo([("eventually", "Eventually follows (tidak harus bersebelahan)"), ("directly", "Directly follows (langsung)")])
        self.fo_keep = _combo([(True, "Simpan case yang cocok"), (False, "Buang case yang cocok (never follows)")])
        form.addRow("Aktivitas A:", self.fo_source)
        form.addRow("Aktivitas B:", self.fo_target)
        form.addRow("Relasi:", self.fo_relation)
        form.addRow("Aksi:", self.fo_keep)
        return w

    def set_log(self, dataframe, source_timezone=None):
        """Dipanggil saat event log baru diimpor: tumpukan dikosongkan."""
        self.raw_df = dataframe
        self.current_df = dataframe
        self.source_timezone = source_timezone
        self._fill_zones()
        self.filters, self.steps = [], []
        self._request_id += 1
        self.setEnabled(dataframe is not None)
        self._render_stack()
        self.refresh_options()

    def _active(self):
        return self.current_df if self.current_df is not None else self.raw_df

    def refresh_options(self):
        df = self._active()
        if df is None or df.empty:
            return
        self._refresh_timeframe_bounds()

        ordered = df.sort_values([CASE, TIMESTAMP], kind="stable")
        grouped = ordered.groupby(CASE, sort=False)[ACTIVITY]
        _fill_counts(self.ep_start, grouped.first().astype(str).value_counts())
        _fill_counts(self.ep_end, grouped.last().astype(str).value_counts())

        activities = sorted(df[ACTIVITY].astype(str).unique())
        for combo in (self.fo_source, self.fo_target):
            combo.clear()
            combo.addItems(activities)

        current_col = self.at_column.currentText()
        self.at_column.blockSignals(True)
        self.at_column.clear()
        for col in df.columns:
            if col in (CASE, TIMESTAMP) or col.startswith("_"):
                continue
            self.at_column.addItem(col)
        self.at_column.setCurrentText(current_col if current_col else ACTIVITY)
        self.at_column.blockSignals(False)
        self._refresh_attribute_values()
        self._refresh_performance_bounds()

        if self.type_combo.currentData() == "variation":
            self._refresh_variants()

    def _refresh_attribute_values(self):
        df = self._active()
        col = self.at_column.currentText()
        if df is None or not col or col not in df.columns:
            self.at_values.clear()
            return
        counts = df[col].dropna().astype(str).value_counts()
        _fill_counts(self.at_values, counts.head(MAX_ATTRIBUTE_VALUES))
        if len(counts) > MAX_ATTRIBUTE_VALUES:
            self.at_values_label.setText(
                f"Nilai ({MAX_ATTRIBUTE_VALUES:,} terbanyak dari {len(counts):,}; angka = jumlah event):"
            )
        else:
            self.at_values_label.setText("Nilai (pilih satu atau lebih; angka = jumlah event):")
        numeric = numeric_values(df[col])
        if numeric is None:
            self.at_range_info.setText("Atribut ini bukan angka; mode rentang tidak bisa dipakai.")
        else:
            lo, hi = float(numeric.min()), float(numeric.max())
            self.at_min.setValue(lo)
            self.at_max.setValue(hi)
            self.at_range_info.setText(f"Rentang di log aktif: {lo:,.2f} – {hi:,.2f}")

    def _refresh_performance_bounds(self):
        df = self._active()
        if df is None or df.empty:
            return
        grouped = df.groupby(CASE, sort=False)
        if self.pf_metric.currentData() == "duration_days":
            b = grouped[TIMESTAMP].agg(["min", "max"])
            values = (b["max"] - b["min"]).dt.total_seconds() / 86400.0
        else:
            values = grouped.size().astype(float)
        lo, hi = float(values.min()), float(values.max())
        self.pf_min.setValue(lo)
        self.pf_max.setValue(hi)
        self.pf_range_label.setText(f"Rentang di log aktif: {lo:,.2f} – {hi:,.2f}")

    def _refresh_variants(self):
        df = self._active()
        if df is None or df.empty:
            return
        table = variant_table(df)
        self.va_info.setText(f"{len(table):,} varian di log aktif; daftar menampilkan {min(len(table), MAX_VARIANTS_LISTED):,} teratas.")
        self.va_list.clear()
        for _, row in table.head(MAX_VARIANTS_LISTED).iterrows():
            item = QListWidgetItem(f"{row['Variant']}  ({int(row['Cases']):,} case, {row['Percentage']:.2f}%):  {row['Trace']}")
            item.setData(256, row["Trace"])
            self.va_list.addItem(item)

    def _on_type_changed(self, index):
        self.editors.setCurrentIndex(index)
        if self.type_combo.currentData() == "variation":
            self._refresh_variants()

    def current_spec(self):
        kind = self.type_combo.currentData()
        if kind == "timeframe":
            zone = self._zone()
            to_ts = lambda edit: local_wall_to_utc(
                pd.Timestamp(edit.dateTime().toMSecsSinceEpoch(), unit="ms"), zone
            )
            start, end = to_ts(self.tf_start), to_ts(self.tf_end)
            if start > end:
                raise ValueError("Waktu mulai harus sebelum waktu selesai.")
            return {"type": "timeframe", "start": start, "end": end,
                    "mode": self.tf_mode.currentData(), "timezone": zone}
        if kind == "performance":
            return {"type": "performance", "metric": self.pf_metric.currentData(), "min": self.pf_min.value(), "max": self.pf_max.value()}
        if kind == "endpoints":
            starts, ends = _selected_values(self.ep_start), _selected_values(self.ep_end)
            if not starts and not ends:
                raise ValueError("Pilih minimal satu aktivitas awal atau akhir.")
            return {"type": "endpoints", "start_activities": starts, "end_activities": ends, "mode": self.ep_mode.currentData()}
        if kind == "attribute" and self.at_mode.currentData() == "range":
            column = self.at_column.currentText()
            df = self._active()
            if df is None or column not in df.columns or numeric_values(df[column]) is None:
                raise ValueError(f"Atribut '{column}' bukan angka; pilih atribut angka untuk mode rentang.")
            low, high = self.at_min.value(), self.at_max.value()
            if low > high:
                raise ValueError("Nilai minimum harus ≤ maksimum.")
            return {"type": "attribute", "column": column, "values": [], "mode": "range", "min": low, "max": high}
        if kind == "attribute":
            values = _selected_values(self.at_values)
            if not values:
                raise ValueError("Pilih minimal satu nilai atribut.")
            return {"type": "attribute", "column": self.at_column.currentText(), "values": values, "mode": self.at_mode.currentData()}
        if kind == "variation":
            mode = self.va_mode.currentData()
            spec = {"type": "variation", "mode": mode, "n": self.va_n.value(), "min_cases": self.va_min.value()}
            if mode == "selected":
                spec["selected"] = _selected_values(self.va_list)
                if not spec["selected"]:
                    raise ValueError("Pilih minimal satu varian dari daftar.")
            return spec
        source, target = self.fo_source.currentText(), self.fo_target.currentText()
        if not source or not target:
            raise ValueError("Pilih aktivitas A dan B.")
        return {"type": "follower", "source": source, "target": target,
                "relation": self.fo_relation.currentData(), "keep": self.fo_keep.currentData()}

    def add_filter(self):
        try:
            spec = self.current_spec()
        except ValueError as error:
            QMessageBox.warning(self, "Filter Belum Lengkap", str(error))
            return
        self.filters.append(spec)
        self.apply_stack()

    def remove_selected(self):
        row = self.stack_list.currentRow()
        if 0 <= row < len(self.filters):
            del self.filters[row]
            self.apply_stack()

    def clear_filters(self):
        self.filters = []
        self.apply_stack()

    def apply_stack(self):
        if self.raw_df is None:
            return
        self._request_id += 1
        if not self.filters:
            self.current_df, self.steps = self.raw_df, []
            self._render_stack()
            self.refresh_options()
            self.filters_applied.emit(None, [])
            return
        self.summary_label.setText("Menerapkan filter...")
        self.setEnabled(False)
        self._worker = FilterStackWorker(self._request_id, self.raw_df, self.filters)
        self._worker.succeeded.connect(self._on_applied)
        self._worker.failed.connect(self._on_failed)
        start_worker(self, self._worker)

    def _on_applied(self, request_id, result, steps):
        if request_id != self._request_id:
            return
        self.setEnabled(True)
        if result.empty:
            removed = self.filters.pop()
            QMessageBox.warning(
                self, "Filter Mengosongkan Log",
                f"Filter terakhir menghapus semua case sehingga dibatalkan:\n{describe_filter(removed)}",
            )
            self.apply_stack()
            return
        self.current_df, self.steps = result, steps
        self._render_stack()
        self.refresh_options()
        self.filters_applied.emit(result, steps)

    def _on_failed(self, request_id, message):
        if request_id != self._request_id:
            return
        self.setEnabled(True)
        removed = self.filters.pop() if self.filters else None
        QMessageBox.critical(self, "Filter Gagal", f"{message}\n\nFilter dibatalkan: {describe_filter(removed) if removed else '-'}")
        self.apply_stack()

    def _render_stack(self):
        self.stack_list.clear()
        raw_cases = int(self.raw_df[CASE].nunique()) if self.raw_df is not None else 0
        raw_events = len(self.raw_df) if self.raw_df is not None else 0
        for i, spec in enumerate(self.filters):
            step = self.steps[i] if i < len(self.steps) else None
            suffix = f"\n   → {step['cases']:,} case ({step['case_pct']:.2f}%), {step['events']:,} event" if step else ""
            self.stack_list.addItem(f"{i + 1}. {describe_filter(spec)}{suffix}")
        if self.raw_df is None:
            self.summary_label.setText("Impor event log terlebih dahulu.")
        elif not self.filters:
            self.summary_label.setText(f"Tanpa filter: {raw_cases:,} case, {raw_events:,} event (100%).")
        elif self.steps:
            last = self.steps[-1]
            extra = ""
            if "activities" in last:
                extra = f" Aktivitas unik: {last['activities']:,} · Varian: {last['variants']:,}."
            self.summary_label.setText(
                f"Log aktif: {last['cases']:,} dari {raw_cases:,} case ({last['case_pct']:.2f}%), "
                f"{last['events']:,} dari {raw_events:,} event.{extra}"
            )
