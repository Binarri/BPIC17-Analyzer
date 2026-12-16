"""
Panel Statistics ala Disco: Overview, Events, Activities, Resources, Cases, Attributes.

Seluruh angka dihitung dari log aktif (setelah filter) oleh modules.statistics
di background thread. Tabel dapat diurutkan per kolom; double-click pada tab
Cases membuka rincian trace melalui sinyal case_requested.
"""

import pandas as pd
from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg
from matplotlib.figure import Figure
from PySide6.QtCore import Qt, QThread, Signal
from PySide6.QtWidgets import (
    QComboBox,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QScrollArea,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from modules.event_table import EventTableWidget
from modules.timezones import to_local
from modules.qt_workers import start_worker
from modules.statistics import (
    active_cases_over_time,
    activity_table,
    attribute_columns,
    attribute_table,
    case_table,
    events_over_time,
    overview_stats,
    resource_table,
)

PERIODS = [("D", "Harian"), ("W", "Mingguan"), ("M", "Bulanan")]
DATETIME_FORMAT = "%Y-%m-%d %H:%M:%S"


class SortItem(QTableWidgetItem):
    """Item tabel yang diurutkan berdasarkan nilai aslinya (angka/tanggal), bukan teks."""

    def __init__(self, text, sort_value=None):
        super().__init__(text)
        self.sort_value = sort_value if sort_value is not None else text

    def __lt__(self, other):
        try:
            return self.sort_value < other.sort_value
        except TypeError:
            return str(self.sort_value) < str(other.sort_value)


def _fmt_dt(value, zone=None):
    if not pd.notna(value):
        return "-"
    if zone and getattr(value, "tzinfo", None) is not None:
        value = to_local(value, zone)
    return value.strftime(DATETIME_FORMAT)


def _fmt_days(value):
    return f"{value:,.2f} hari" if value is not None and pd.notna(value) else "-"


class StatisticsWorker(QThread):
    succeeded = Signal(int, object)
    failed = Signal(int, str)

    def __init__(self, request_id, dataframe, period):
        super().__init__()
        self.request_id, self.dataframe, self.period = request_id, dataframe, period

    def run(self):
        try:
            df = self.dataframe
            cases = case_table(df)
            result = {
                "overview": overview_stats(df, cases),
                "cases": cases,
                "activities": activity_table(df),
                "resources": resource_table(df),
                "events_time": events_over_time(df, self.period),
                "active_time": active_cases_over_time(df, self.period, cases),
                "attributes": attribute_columns(df),
            }
            self.succeeded.emit(self.request_id, result)
        except Exception as error:
            self.failed.emit(self.request_id, f"{type(error).__name__}: {error}")


def _table(headers):
    table = QTableWidget(0, len(headers))
    table.setHorizontalHeaderLabels(headers)
    table.setAlternatingRowColors(True)
    table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
    table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
    table.setSortingEnabled(True)
    table.verticalHeader().setDefaultSectionSize(24)
    table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
    table.horizontalHeader().setStretchLastSection(True)
    return table


def _fill(table, rows):
    """rows: list of list of (text, sort_value)."""
    table.setSortingEnabled(False)
    table.setUpdatesEnabled(False)
    table.setRowCount(len(rows))
    for r, row in enumerate(rows):
        for c, (text, value) in enumerate(row):
            table.setItem(r, c, SortItem(text, value))
    table.setUpdatesEnabled(True)
    table.setSortingEnabled(True)
    table.resizeColumnsToContents()


class StatisticsPanel(QWidget):
    case_requested = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.dataframe = None
        self.source_timezone = None
        self.result = None
        self._worker = None
        self._request_id = 0

        root = QVBoxLayout(self)
        root.setContentsMargins(18, 16, 18, 16)
        top = QHBoxLayout()
        top.addWidget(QLabel("Periode grafik:"))
        self.period_combo = QComboBox()
        for key, label in PERIODS:
            self.period_combo.addItem(label, key)
        self.period_combo.currentIndexChanged.connect(self.refresh)
        top.addWidget(self.period_combo)
        top.addStretch()
        self.status_label = QLabel("Impor event log terlebih dahulu.")
        self.status_label.setStyleSheet("color:#475569; background:transparent;")
        top.addWidget(self.status_label)
        root.addLayout(top)

        self.tabs = QTabWidget()
        self.tabs.addTab(self._build_overview(), "Overview")
        self.event_table = EventTableWidget()
        self.tabs.addTab(self.event_table, "Events")
        self.activity_table = _table(["Activity", "Frequency", "Relative (%)", "Cases", "Case (%)", "Pertama", "Terakhir"])
        self.tabs.addTab(self.activity_table, "Activities")
        self.resource_table = _table(["Resource", "Frequency", "Relative (%)", "Cases", "Jumlah aktivitas", "Aktivitas tersering"])
        self.tabs.addTab(self.resource_table, "Resources")
        self.tabs.addTab(self._build_cases(), "Cases")
        self.tabs.addTab(self._build_attributes(), "Attributes")
        root.addWidget(self.tabs, 1)

    def _build_overview(self):
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        page = QWidget()
        scroll.setWidget(page)
        layout = QVBoxLayout(page)
        grid = QGridLayout()
        self.cards = {}
        labels = [
            ("cases", "Cases"), ("events", "Events"), ("activities", "Activities"), ("variants", "Variants"),
            ("mean", "Rata-rata durasi case"), ("median", "Median durasi case"),
            ("range", "Durasi min – max"), ("epc", "Rata-rata event per case"),
            ("resources", "Resources"), ("start", "Mulai log"), ("end", "Akhir log"),
        ]
        for i, (key, title) in enumerate(labels):
            card = QFrame()
            card.setObjectName("metricCard")
            v = QVBoxLayout(card)
            t = QLabel(title)
            t.setObjectName("metricTitle")
            value = QLabel("-")
            value.setObjectName("metricValue")
            value.setWordWrap(True)
            v.addWidget(t)
            v.addWidget(value)
            grid.addWidget(card, i // 4, i % 4)
            self.cards[key] = value
        layout.addLayout(grid)

        charts = QGridLayout()
        self.figures = {}
        for i, (key, title) in enumerate([
            ("events", "Events over time"), ("active", "Active cases over time"),
            ("duration", "Distribusi durasi case (hari)"), ("epc", "Distribusi event per case"),
        ]):
            fig = Figure(figsize=(5, 2.6), dpi=100)
            canvas = FigureCanvasQTAgg(fig)
            canvas.setMinimumHeight(260)
            box = QFrame()
            box.setObjectName("panel")
            b = QVBoxLayout(box)
            head = QLabel(title)
            head.setObjectName("panelTitle")
            b.addWidget(head)
            b.addWidget(canvas)
            charts.addWidget(box, i // 2, i % 2)
            self.figures[key] = (fig, canvas)
        layout.addLayout(charts, 1)
        return scroll

    def _build_cases(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        self.case_search = QLineEdit()
        self.case_search.setPlaceholderText("Cari Case ID atau aktivitas dalam varian...")
        self.case_search.textChanged.connect(self._filter_cases)
        layout.addWidget(self.case_search)
        self.case_table = _table(["Case ID", "Events", "Mulai", "Selesai", "Durasi (hari)", "Variant", "Urutan aktivitas"])
        self.case_table.doubleClicked.connect(self._open_case)
        layout.addWidget(self.case_table, 1)
        return page

    def _build_attributes(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        row = QHBoxLayout()
        row.addWidget(QLabel("Atribut:"))
        self.attr_combo = QComboBox()
        self.attr_combo.currentIndexChanged.connect(self._show_attribute)
        row.addWidget(self.attr_combo, 1)
        layout.addLayout(row)
        self.attr_table = _table(["Nilai", "Frequency", "Relative (%)", "Cases", "Case (%)"])
        layout.addWidget(self.attr_table, 1)
        return page

    def set_log(self, dataframe, source_timezone=None):
        self.dataframe = dataframe
        self.source_timezone = source_timezone
        self.event_table.set_log(dataframe, source_timezone)
        self.refresh()

    def refresh(self, *_):
        if self.dataframe is None:
            return
        self._request_id += 1
        self.status_label.setText("Menghitung statistik...")
        self._worker = StatisticsWorker(self._request_id, self.dataframe, self.period_combo.currentData())
        self._worker.succeeded.connect(self._on_done)
        self._worker.failed.connect(self._on_failed)
        start_worker(self, self._worker)

    def _on_failed(self, request_id, message):
        if request_id == self._request_id:
            self.status_label.setText(f"Statistik gagal: {message}")

    def _on_done(self, request_id, result):
        if request_id != self._request_id:
            return
        self.result = result
        ov = result["overview"]
        self.cards["cases"].setText(f"{ov['cases']:,}")
        self.cards["events"].setText(f"{ov['events']:,}")
        self.cards["activities"].setText(f"{ov['activities']:,}")
        self.cards["variants"].setText(f"{ov['variants']:,}")
        self.cards["mean"].setText(_fmt_days(ov["mean_duration_days"]))
        self.cards["median"].setText(_fmt_days(ov["median_duration_days"]))
        self.cards["range"].setText(
            f"{_fmt_days(ov['min_duration_days'])} – {_fmt_days(ov['max_duration_days'])}"
        )
        self.cards["epc"].setText(f"{ov['mean_events_per_case']:,.2f}" if ov["mean_events_per_case"] else "-")
        self.cards["resources"].setText(f"{ov['resources']:,}" if ov["resources"] is not None else "tidak ada")
        self.cards["start"].setText(_fmt_dt(ov["start"], self.source_timezone))
        self.cards["end"].setText(_fmt_dt(ov["end"], self.source_timezone))
        self._draw_charts(result)

        _fill(self.activity_table, [
            [(str(r.activity), str(r.activity)), (f"{r.frequency:,}", r.frequency),
             (f"{r.relative_pct:.2f}", r.relative_pct), (f"{r.cases:,}", r.cases),
             (f"{r.case_pct:.2f}", r.case_pct), (_fmt_dt(r.first_seen, self.source_timezone), str(r.first_seen)),
             (_fmt_dt(r.last_seen, self.source_timezone), str(r.last_seen))]
            for r in result["activities"].itertuples(index=False)
        ])
        res = result["resources"]
        self.tabs.setTabEnabled(2, not res.empty)
        _fill(self.resource_table, [
            [(str(r.resource), str(r.resource)), (f"{r.frequency:,}", r.frequency),
             (f"{r.relative_pct:.2f}", r.relative_pct), (f"{r.cases:,}", r.cases),
             (f"{r.activities:,}", r.activities), (str(r.top_activity), str(r.top_activity))]
            for r in res.itertuples(index=False)
        ])
        _fill(self.case_table, [
            [(str(r.case), str(r.case)), (f"{r.events:,}", r.events), (_fmt_dt(r.start, self.source_timezone), str(r.start)),
             (_fmt_dt(r.end, self.source_timezone), str(r.end)),
             (f"{r.duration_days:,.2f}" if pd.notna(r.duration_days) else "-", r.duration_days if pd.notna(r.duration_days) else -1.0),
             (f"Variant {r.variant}", r.variant), (str(r.trace), str(r.trace))]
            for r in result["cases"].itertuples(index=False)
        ])
        self._filter_cases(self.case_search.text())

        current = self.attr_combo.currentText()
        self.attr_combo.blockSignals(True)
        self.attr_combo.clear()
        self.attr_combo.addItems(result["attributes"])
        if current in result["attributes"]:
            self.attr_combo.setCurrentText(current)
        self.attr_combo.blockSignals(False)
        self._show_attribute()
        self.status_label.setText(f"Statistik untuk {ov['cases']:,} case dan {ov['events']:,} event (log aktif).")

    def _draw_charts(self, result):
        def style(ax):
            ax.tick_params(axis="both", labelsize=7)
            ax.grid(linestyle="--", alpha=0.25)
            for side in ("top", "right"):
                ax.spines[side].set_visible(False)

        for key, series, color in (
            ("events", result["events_time"], "#1E3A8A"),
            ("active", result["active_time"], "#0F766E"),
        ):
            fig, canvas = self.figures[key]
            fig.clear()
            ax = fig.add_subplot(111)
            if not series.empty:
                x = series.index.to_timestamp()
                ax.plot(x, series.values, color=color, linewidth=1.2)
                ax.fill_between(x, series.values, color=color, alpha=0.15)
            style(ax)
            fig.autofmt_xdate()
            fig.tight_layout()
            canvas.draw()

        cases = result["cases"]
        for key, values, xlabel in (
            ("duration", cases["duration_days"].dropna(), "hari"),
            ("epc", cases["events"], "event per case"),
        ):
            fig, canvas = self.figures[key]
            fig.clear()
            ax = fig.add_subplot(111)
            if len(values):
                ax.hist(values, bins=30, color="#2563EB", edgecolor="white", alpha=0.85)
            ax.set_xlabel(xlabel, fontsize=7)
            style(ax)
            fig.tight_layout()
            canvas.draw()

    def _show_attribute(self, *_):
        column = self.attr_combo.currentText()
        if self.dataframe is None or not column:
            self.attr_table.setRowCount(0)
            return
        table = attribute_table(self.dataframe, column)
        _fill(self.attr_table, [
            [(str(r.value), str(r.value)), (f"{r.frequency:,}", r.frequency), (f"{r.relative_pct:.2f}", r.relative_pct),
             (f"{r.cases:,}", r.cases), (f"{r.case_pct:.2f}", r.case_pct)]
            for r in table.itertuples(index=False)
        ])

    def _filter_cases(self, text):
        needle = text.strip().lower()
        for row in range(self.case_table.rowCount()):
            case_item = self.case_table.item(row, 0)
            trace_item = self.case_table.item(row, 6)
            hay = f"{case_item.text() if case_item else ''} {trace_item.text() if trace_item else ''}".lower()
            self.case_table.setRowHidden(row, bool(needle) and needle not in hay)

    def _open_case(self, index):
        item = self.case_table.item(index.row(), 0)
        if item is not None:
            self.case_requested.emit(item.text())
