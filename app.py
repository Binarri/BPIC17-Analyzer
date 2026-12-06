from pathlib import Path
import importlib.metadata
import platform
import sys

import pandas as pd

from PySide6.QtCore import (
    QAbstractTableModel,
    QDateTime,
    QModelIndex,
    QSortFilterProxyModel,
    QThread,
    QTimeZone,
    QObject,
    Signal,
    Qt,
)
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (
    QApplication,
    QMainWindow,
    QWidget,
    QVBoxLayout,
    QHBoxLayout,
    QGridLayout,
    QStackedWidget,
    QPushButton,
    QLabel,
    QFileDialog,
    QMessageBox,
    QListWidget,
    QProgressBar,
    QLineEdit,
    QTableWidget,
    QTableWidgetItem,
    QTableView,
    QHeaderView,
    QFrame,
    QScrollArea,
    QDialog,
    QComboBox,
    QTextEdit,
    QTabWidget,
    QDateTimeEdit,
    QDoubleSpinBox,
    QAbstractItemView,
    QStatusBar,
)

from matplotlib.figure import Figure
from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg

from modules.importer import import_xes
from modules.overview import generate_overview
from modules.filtering import apply_filters, get_filter_bounds
from modules.exercise_11_7_ab import (
    CASE_COLUMN,
    TIMESTAMP_COLUMN,
)
from modules.exercise_11_15_18 import (
    analyze_1115_1118,
    detect_target_activity,
    list_activities,
)
from modules.alpha_miner import discover_alpha
from modules.inductive_miner import discover_inductive
from modules.soundness import check_soundness
from modules.petri_net_viewer import PetriNetViewer
from modules.soundness_report import soundness_report_html
from modules.model_quality import calculate_model_quality
from modules.process_map import generate_dfg_image
from modules.variants import analyze_variants
from modules.exporter import export_filtered_xes, export_filtered_csv

INDUCTIVE_SOUNDNESS_TIMEOUT = 60
DATETIME_FORMAT = "%Y-%m-%d %H:%M:%S"


def pd_not_null(value):
    if value is None:
        return False
    try:
        return not bool(pd.isna(value))
    except (TypeError, ValueError):
        return True


def format_datetime_series(series):
    converted = pd.to_datetime(series, errors="coerce", utc=True)
    return converted.dt.strftime(DATETIME_FORMAT).fillna("-")


# ======================================================================
# MODEL TABEL CASE
# ======================================================================
class CaseTableModel(QAbstractTableModel):
    HEADERS = ["Case ID", "Start Time", "End Time", "Duration (Days)"]

    def __init__(self, parent=None):
        super().__init__(parent)
        self._display = []
        self._sort = []

    def rowCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self._display)

    def columnCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.HEADERS)

    def headerData(self, section, orientation, role=Qt.ItemDataRole.DisplayRole):
        if role != Qt.ItemDataRole.DisplayRole:
            return None
        if orientation == Qt.Orientation.Horizontal:
            return self.HEADERS[section]
        return section + 1

    def data(self, index, role=Qt.ItemDataRole.DisplayRole):
        if not index.isValid():
            return None
        row, col = index.row(), index.column()
        if role == Qt.ItemDataRole.DisplayRole:
            return self._display[row][col]
        if role == Qt.ItemDataRole.UserRole:
            return self._sort[row][col]
        if role == Qt.ItemDataRole.TextAlignmentRole and col == 3:
            return int(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        return None

    def set_data(self, case_ids, starts, ends, days):
        self.beginResetModel()
        ids = [str(value) for value in pd.Series(case_ids).tolist()]
        start_text = format_datetime_series(pd.Series(starts)).tolist()
        end_text = format_datetime_series(pd.Series(ends)).tolist()
        day_values = pd.Series(days, dtype="float64").tolist()

        day_text = [
            f"{value:.2f}" if pd_not_null(value) else "Tidak tersedia"
            for value in day_values
        ]
        day_sort = [
            float(value) if pd_not_null(value) else -1.0 for value in day_values
        ]

        self._display = list(zip(ids, start_text, end_text, day_text))
        self._sort = list(zip(ids, start_text, end_text, day_sort))
        self.endResetModel()

    def clear(self):
        self.beginResetModel()
        self._display = []
        self._sort = []
        self.endResetModel()


# ======================================================================
# DIALOG RINCIAN CASE
# ======================================================================
class CaseDetailDialog(QDialog):
    COLUMN_LABELS = [
        (TIMESTAMP_COLUMN, "Timestamp"),
        ("concept:name", "Activity"),
        ("lifecycle:transition", "Lifecycle"),
        ("org:resource", "Resource"),
    ]

    def __init__(self, parent, case_id, events):
        super().__init__(parent)
        self.setWindowTitle(f"Rincian Case: {case_id}")
        self.resize(780, 440)

        layout = QVBoxLayout(self)
        timestamps = pd.to_datetime(events[TIMESTAMP_COLUMN], errors="coerce", utc=True)
        has_nat = bool(timestamps.isna().any())
        if has_nat or timestamps.empty:
            duration_text = "tidak tersedia (ada timestamp kosong)"
        else:
            days = (timestamps.max() - timestamps.min()).total_seconds() / 86400
            duration_text = f"{days:.2f} hari"

        summary = QLabel(
            f"Jumlah event: {len(events):,}   |   Durasi case: {duration_text}\n"
            "Urutan event: berdasarkan timestamp; jika timestamp sama, "
            "mengikuti urutan baris pada file XES (sort stabil)."
        )
        summary.setStyleSheet("color: #4A5568;")
        layout.addWidget(summary)

        columns = [(c, label) for c, label in self.COLUMN_LABELS if c in events.columns]
        table = QTableWidget(len(events), len(columns))
        table.setHorizontalHeaderLabels([label for _, label in columns])
        table.setAlternatingRowColors(True)
        table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)

        for col_index, (column, _) in enumerate(columns):
            if column == TIMESTAMP_COLUMN:
                values = format_datetime_series(events[column]).tolist()
            else:
                values = [
                    str(v) if pd_not_null(v) else "-" for v in events[column].tolist()
                ]
            for row_index, value in enumerate(values):
                table.setItem(row_index, col_index, QTableWidgetItem(value))

        layout.addWidget(table)
        close_button = QPushButton("Tutup")
        close_button.clicked.connect(self.accept)
        layout.addWidget(close_button)


# ======================================================================
# WORKERS
# ======================================================================
class ImportWorker(QThread):
    imported = Signal(object)
    overview_ready = Signal(object)
    import_failed = Signal(str)
    overview_failed = Signal(str)

    def __init__(self, file_path):
        super().__init__()
        self.file_path = file_path

    def run(self):
        try:
            result = import_xes(self.file_path)
            self.imported.emit(result)
        except Exception as error:
            self.import_failed.emit(f"{type(error).__name__}: {error}")
            return

        try:
            overview = generate_overview(result["dataframe"])
            self.overview_ready.emit(overview)
        except Exception as error:
            self.overview_failed.emit(f"{type(error).__name__}: {error}")


class AlphaSoundnessWorker(QThread):
    succeeded = Signal(object)
    failed = Signal(str)

    def __init__(self, dataframe):
        super().__init__()
        self.dataframe = dataframe

    def run(self):
        try:
            discovery = discover_alpha(self.dataframe)
            soundness = check_soundness(
                discovery["net"],
                discovery["initial_marking"],
                discovery["final_marking"],
                timeout_seconds=60,
            )
            discovery["soundness"] = soundness
            self.succeeded.emit(discovery)
        except Exception as error:
            self.failed.emit(f"{type(error).__name__}: {error}")


class InductiveSoundnessWorker(QThread):
    succeeded = Signal(object)
    failed = Signal(str)
    progress = Signal(str)

    def __init__(self, dataframe):
        super().__init__()
        self.dataframe = dataframe.copy(deep=False)

    def run(self):
        from time import perf_counter
        try:
            self.progress.emit("Tahap 1/2: Menjalankan Inductive Miner...")
            discovery_started = perf_counter()
            discovery = discover_inductive(self.dataframe)
            discovery_elapsed = perf_counter() - discovery_started

            self.progress.emit(
                "Tahap 2/2: Discovery selesai. Memeriksa soundness dengan "
                f"pm4py.check_soundness (batas {INDUCTIVE_SOUNDNESS_TIMEOUT} detik)..."
            )
            soundness_started = perf_counter()
            soundness = check_soundness(
                discovery["net"],
                discovery["initial_marking"],
                discovery["final_marking"],
                timeout_seconds=INDUCTIVE_SOUNDNESS_TIMEOUT,
            )
            if soundness["is_sound"] is None:
                soundness["diagnostics"] = list(soundness.get("diagnostics", [])) + [
                    "Catatan teori: Inductive Miner membangun model dari process tree "
                    "sehingga secara teori sound by construction (Leemans dkk., 2013), "
                    "tetapi status di atas adalah hasil pemeriksaan PM4Py."
                ]
            soundness_elapsed = perf_counter() - soundness_started
            total_elapsed = discovery_elapsed + soundness_elapsed

            discovery["soundness"] = soundness
            discovery["performance"] = {
                "discovery_time": discovery_elapsed,
                "soundness_time": soundness_elapsed,
                "total_time": total_elapsed,
            }
            self.succeeded.emit(discovery)
        except Exception as error:
            self.failed.emit(f"{type(error).__name__}: {error}")


class ModelQualityWorker(QObject):
    succeeded = Signal(object)
    failed = Signal(str)
    finished = Signal()
    metric_completed = Signal(str, object)

    def __init__(self, dataframe, result):
        super().__init__()
        self.dataframe = dataframe
        self.result = result

    def run(self):
        try:
            quality = calculate_model_quality(
                self.dataframe,
                self.result["net"],
                self.result["initial_marking"],
                self.result["final_marking"],
                progress_callback=self.metric_completed.emit,
                cache=self.result.setdefault("_quality_cache", {}),
            )
            self.succeeded.emit(quality)
        except Exception as error:
            self.failed.emit(f"{type(error).__name__}: {error}")
        finally:
            self.finished.emit()


class ReworkAnalysisWorker(QThread):
    succeeded = Signal(object)
    failed = Signal(str)

    def __init__(self, dataframe, activity):
        super().__init__()
        self.dataframe = dataframe
        self.activity = activity

    def run(self):
        try:
            self.succeeded.emit(analyze_1115_1118(self.dataframe, self.activity))
        except Exception as error:
            self.failed.emit(f"{type(error).__name__}: {error}")


# ======================================================================
# MAIN WINDOW
# ======================================================================
class MainWindow(QMainWindow):
    SIDEBAR_ITEMS = [
        ("Dashboard", "Ringkasan metrik dan statistik event log"),
        ("Event Logs", "Impor dan manajemen dataset XES"),
        ("Process Discovery", "Alpha Miner & Inductive Miner"),
        ("Process Maps", "Visualisasi Directly-Follows Graph (DFG)"),
        ("Process Analysis", "Analisis pengulangan aktivitas & resource"),
        ("Performance Analysis", "Statistik waktu siklus dan durasi aktivitas"),
        ("Variants", "Daftar varian jalur proses"),
        ("Filters", "Filter tanggal, aktivitas, resource, durasi, & urutan"),
        ("Case Explorer", "Pencarian dan inspeksi trace per Case ID"),
        ("Model Evaluation", "Soundness & 4 dimensi kualitas model"),
        ("Reports & Export", "Ekspor event log dan hasil analisis"),
        ("Settings / About", "Informasi sistem dan versi library"),
    ]

    def __init__(self):
        super().__init__()
        self.setWindowTitle("Process Mining Studio — Enterprise Analyzer")
        self.resize(1480, 920)
        self.setMinimumSize(1150, 720)

        self.active_data = None
        self.filtered_dataframe = None
        self.worker = None
        self.worker_alpha = None
        self.worker_inductive = None
        self.worker_alpha_quality = None
        self.worker_inductive_quality = None
        self.thread_alpha_quality = None
        self.thread_inductive_quality = None
        self.worker_rework = None
        self.case_data = None
        self.result_alpha = None
        self.result_inductive = None
        self.result_rework = None
        self._case_groups = None
        self.sidebar_buttons = []

        self.build_interface()

    def get_active_dataframe(self):
        """Mengembalikan dataframe hasil filter jika ada, atau dataframe mentah."""
        if self.filtered_dataframe is not None:
            return self.filtered_dataframe
        if self.active_data is not None:
            return self.active_data["import"]["dataframe"]
        return None

    # ------------------------------------------------------------------
    # MAIN INTERFACE
    # ------------------------------------------------------------------
    def build_interface(self):
        central = QWidget()
        self.setCentralWidget(central)

        root = QVBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # 1. TOP NAVIGATION BAR
        navbar = QWidget()
        navbar.setObjectName("navbar")
        navbar.setFixedHeight(56)
        nav_layout = QHBoxLayout(navbar)
        nav_layout.setContentsMargins(20, 0, 20, 0)
        nav_layout.setSpacing(14)

        brand = QLabel("◆  Process Mining Studio")
        brand.setObjectName("brand")
        nav_layout.addWidget(brand)
        nav_layout.addStretch()

        self.top_dataset_badge = QLabel("Dataset: Belum ada")
        self.top_dataset_badge.setObjectName("topBadge")
        nav_layout.addWidget(self.top_dataset_badge)

        self.top_status_badge = QLabel("Status: Siap")
        self.top_status_badge.setObjectName("topStatus")
        nav_layout.addWidget(self.top_status_badge)

        root.addWidget(navbar)

        # 2. BODY (SIDEBAR + MAIN CONTENT)
        body = QHBoxLayout()
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(0)

        self.sidebar = self.create_sidebar()
        body.addWidget(self.sidebar)

        content_wrapper = QWidget()
        content_layout = QVBoxLayout(content_wrapper)
        content_layout.setContentsMargins(0, 0, 0, 0)
        content_layout.setSpacing(0)

        header_bar = QFrame()
        header_bar.setObjectName("pageHeader")
        header_layout = QVBoxLayout(header_bar)
        header_layout.setContentsMargins(22, 12, 22, 12)
        header_layout.setSpacing(2)

        self.page_breadcrumb = QLabel("Workspace / Dashboard")
        self.page_breadcrumb.setObjectName("breadcrumb")
        header_layout.addWidget(self.page_breadcrumb)

        self.page_title = QLabel("Dashboard")
        self.page_title.setObjectName("pageTitle")
        header_layout.addWidget(self.page_title)

        self.page_desc = QLabel("Ringkasan metrik dan statistik event log")
        self.page_desc.setObjectName("pageDesc")
        header_layout.addWidget(self.page_desc)

        content_layout.addWidget(header_bar)

        self.pages = QStackedWidget()
        self.overview_page = self.create_overview_page()
        self.dataset_page = self.create_dataset_page()
        self.discovery_page = self.create_discovery_hub_page()
        self.process_maps_page = self.create_process_maps_page()
        self.process_analysis_page = self.create_rework_analysis_page()
        self.performance_page = self.create_performance_page()
        self.variants_page = self.create_variants_page()
        self.filters_page = self.create_filters_page()
        self.case_explorer_page = self.create_case_explorer_page()
        self.model_eval_page = self.create_model_eval_page()
        self.reports_page = self.create_reports_page()
        self.settings_page = self.create_settings_page()

        for p in (
            self.overview_page,
            self.dataset_page,
            self.discovery_page,
            self.process_maps_page,
            self.process_analysis_page,
            self.performance_page,
            self.variants_page,
            self.filters_page,
            self.case_explorer_page,
            self.model_eval_page,
            self.reports_page,
            self.settings_page,
        ):
            self.pages.addWidget(p)

        content_layout.addWidget(self.pages, 1)
        body.addWidget(content_wrapper, 1)
        root.addLayout(body, 1)

        # 3. BOTTOM STATUS BAR
        self.status_bar = QStatusBar()
        self.setStatusBar(self.status_bar)
        self.status_dataset_lbl = QLabel("Dataset: Tidak ada")
        self.status_counts_lbl = QLabel("Cases: - | Events: -")
        try:
            pm4py_ver = importlib.metadata.version("pm4py")
        except importlib.metadata.PackageNotFoundError:
            pm4py_ver = "-"
        self.status_pm4py_lbl = QLabel(f"PM4Py v{pm4py_ver}")

        self.status_bar.addWidget(self.status_dataset_lbl, 1)
        self.status_bar.addWidget(self.status_counts_lbl, 1)
        self.status_bar.addPermanentWidget(self.status_pm4py_lbl)

        self.apply_styles()
        self.show_page(0)

    def apply_styles(self):
        self.setStyleSheet("""
            QWidget {
                font-family: "Inter", "Segoe UI", sans-serif;
                font-size: 9pt;
                color: #1E293B;
                background-color: #F8FAFC;
            }
            QMainWindow { background-color: #F8FAFC; }
            QWidget#navbar { background-color: #0F172A; }

            QLabel#brand {
                color: #FFFFFF; background: transparent;
                font-size: 15px; font-weight: bold;
            }
            QLabel#topBadge {
                background-color: #1E293B; color: #E2E8F0;
                padding: 5px 12px; border-radius: 4px; border: 1px solid #334155;
            }
            QLabel#topStatus {
                background-color: #064E3B; color: #A7F3D0;
                padding: 5px 12px; border-radius: 4px; font-weight: bold;
            }

            QWidget#sidebar {
                background-color: #FFFFFF; border-right: 1px solid #E2E8F0;
            }
            QPushButton#sidebarBtn {
                background-color: transparent; color: #475569;
                text-align: left; padding: 10px 16px; border: none;
                border-radius: 6px; margin: 1px 8px; font-weight: 500;
            }
            QPushButton#sidebarBtn:hover {
                background-color: #F1F5F9; color: #0F172A;
            }
            QPushButton#sidebarBtn:checked {
                background-color: #EFF6FF; color: #1D4ED8;
                font-weight: bold; border-left: 3px solid #2563EB;
            }

            QFrame#pageHeader {
                background-color: #FFFFFF; border-bottom: 1px solid #E2E8F0;
            }
            QLabel#breadcrumb { color: #64748B; font-size: 8pt; background: transparent; }
            QLabel#pageTitle { color: #0F172A; font-size: 16px; font-weight: bold; background: transparent; }
            QLabel#pageDesc { color: #64748B; font-size: 9pt; background: transparent; }

            QLabel#sectionTitle {
                background: transparent; color: #0F172A;
                font-size: 10pt; font-weight: bold; padding: 3px 0px;
            }

            QFrame#metricCard {
                background-color: #FFFFFF; border: 1px solid #E2E8F0; border-radius: 8px;
            }
            QLabel#metricTitle { background: transparent; color: #64748B; font-size: 8pt; }
            QLabel#metricValue {
                background: transparent; color: #0F172A;
                font-size: 16px; font-weight: bold;
            }

            QFrame#panel {
                background-color: #FFFFFF; border: 1px solid #E2E8F0; border-radius: 8px;
            }
            QLabel#panelTitle {
                background: transparent; color: #0F172A;
                font-size: 10pt; font-weight: bold;
            }

            QPushButton {
                background-color: #1E3A8A; color: white; border: none;
                border-radius: 5px; padding: 8px 14px; font-weight: 500;
            }
            QPushButton:hover { background-color: #1D4ED8; }
            QPushButton:disabled { background-color: #94A3B8; }

            QLineEdit, QComboBox, QDateTimeEdit, QDoubleSpinBox {
                background-color: #FFFFFF; border: 1px solid #CBD5E1;
                padding: 7px; border-radius: 5px;
            }
            QListWidget, QTableView {
                background-color: #FFFFFF; alternate-background-color: #F8FAFC;
                gridline-color: #E2E8F0; border: 1px solid #E2E8F0;
                selection-background-color: #DBEAFE; selection-color: #1E3A8A;
            }
            QHeaderView::section {
                background-color: #F1F5F9; color: #334155; padding: 8px;
                border: none; border-bottom: 1px solid #CBD5E1; font-weight: bold;
            }
            QProgressBar { background: #E2E8F0; border: none; border-radius: 4px; height: 8px; }
            QProgressBar::chunk { background: #2563EB; border-radius: 4px; }
            QStatusBar { background-color: #FFFFFF; border-top: 1px solid #E2E8F0; color: #475569; }
        """)

    # ------------------------------------------------------------------
    # SIDEBAR
    # ------------------------------------------------------------------
    def create_sidebar(self):
        sidebar = QWidget()
        sidebar.setObjectName("sidebar")
        sidebar.setFixedWidth(235)

        layout = QVBoxLayout(sidebar)
        layout.setContentsMargins(0, 12, 0, 12)
        layout.setSpacing(2)

        for idx, (label, _) in enumerate(self.SIDEBAR_ITEMS):
            btn = QPushButton(label)
            btn.setObjectName("sidebarBtn")
            btn.setCheckable(True)
            btn.clicked.connect(lambda checked=False, i=idx: self.show_page(i))
            layout.addWidget(btn)
            self.sidebar_buttons.append(btn)

        layout.addStretch()

        info_box = QFrame()
        info_box.setStyleSheet("background: #F1F5F9; margin: 8px; border-radius: 6px; padding: 8px;")
        info_layout = QVBoxLayout(info_box)
        self.sidebar_file = QLabel("No dataset selected")
        self.sidebar_file.setWordWrap(True)
        self.side_cases = QLabel("Cases: -")
        self.side_events = QLabel("Events: -")
        for lbl in (self.sidebar_file, self.side_cases, self.side_events):
            lbl.setStyleSheet("background: transparent; font-size: 8pt;")
            info_layout.addWidget(lbl)
        self.sidebar_file.setStyleSheet("font-weight: bold; color: #0F172A; background: transparent; font-size: 8pt;")
        layout.addWidget(info_box)

        return sidebar

    def show_page(self, index):
        if index < 0 or index >= self.pages.count():
            return
        self.pages.setCurrentIndex(index)
        for i, btn in enumerate(self.sidebar_buttons):
            btn.setChecked(i == index)
        title, desc = self.SIDEBAR_ITEMS[index]
        self.page_breadcrumb.setText(f"Workspace / {title}")
        self.page_title.setText(title)
        self.page_desc.setText(desc)

    # ------------------------------------------------------------------
    # KOMPONEN BERSAMA
    # ------------------------------------------------------------------
    def create_metric_card(self, grid, column, title):
        card = QFrame()
        card.setObjectName("metricCard")
        card.setFixedHeight(84)
        card_layout = QVBoxLayout(card)
        card_layout.setContentsMargins(14, 10, 14, 10)
        card_layout.setSpacing(4)

        title_label = QLabel(title)
        title_label.setObjectName("metricTitle")
        value_label = QLabel("-")
        value_label.setObjectName("metricValue")
        value_label.setWordWrap(True)

        card_layout.addWidget(title_label)
        card_layout.addWidget(value_label)
        grid.addWidget(card, 0, column)
        return value_label

    def create_panel(self, title):
        panel = QFrame()
        panel.setObjectName("panel")
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(12, 10, 12, 12)
        layout.setSpacing(8)
        heading = QLabel(title)
        heading.setObjectName("panelTitle")
        layout.addWidget(heading)
        return panel

    @staticmethod
    def wrap_in_scroll(page):
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setWidget(page)
        return scroll

    def create_case_table(self, parent_layout, min_height, max_height=None):
        search = QLineEdit()
        search.setPlaceholderText("Search Case ID...")
        parent_layout.addWidget(search)

        model = CaseTableModel(self)
        proxy = QSortFilterProxyModel(self)
        proxy.setSourceModel(model)
        proxy.setFilterKeyColumn(0)
        proxy.setFilterCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
        proxy.setSortRole(Qt.ItemDataRole.UserRole)
        search.textChanged.connect(lambda text: proxy.setFilterFixedString(text.strip()))

        view = QTableView()
        view.setModel(proxy)
        view.setAlternatingRowColors(True)
        view.setSortingEnabled(True)
        view.setEditTriggers(QTableView.EditTrigger.NoEditTriggers)
        view.setSelectionBehavior(QTableView.SelectionBehavior.SelectRows)
        view.verticalHeader().setDefaultSectionSize(25)
        view.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        for column in range(1, 4):
            view.horizontalHeader().setSectionResizeMode(column, QHeaderView.ResizeMode.ResizeToContents)
        view.setMinimumHeight(min_height)
        if max_height:
            view.setMaximumHeight(max_height)
        view.doubleClicked.connect(self.on_case_double_clicked)
        parent_layout.addWidget(view)
        return model, proxy, view, search

    def create_simple_table(self, headers, min_height, on_double_click=None):
        table = QTableWidget(0, len(headers))
        table.setHorizontalHeaderLabels(headers)
        table.setAlternatingRowColors(True)
        table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        table.setSelectionMode(QTableWidget.SelectionMode.SingleSelection)
        table.verticalHeader().setDefaultSectionSize(25)
        table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        table.setMinimumHeight(min_height)
        if on_double_click is not None:
            table.doubleClicked.connect(on_double_click)
        return table

    @staticmethod
    def fill_table(table, rows):
        table.setUpdatesEnabled(False)
        try:
            table.clearContents()
            table.setRowCount(len(rows))
            for row_index, values in enumerate(rows):
                for column, value in enumerate(values):
                    cell = QTableWidgetItem(value)
                    cell.setToolTip(value)
                    table.setItem(row_index, column, cell)
        finally:
            table.setUpdatesEnabled(True)

    # ------------------------------------------------------------------
    # 1. DASHBOARD PAGE (dengan Diagram Statistik)
    # ------------------------------------------------------------------
    def create_overview_page(self):
        page = QWidget()
        page_layout = QVBoxLayout(page)
        page_layout.setContentsMargins(0, 0, 0, 0)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)

        content = QWidget()
        layout = QVBoxLayout(content)
        layout.setContentsMargins(18, 16, 18, 16)
        layout.setSpacing(12)

        metrics_layout = QGridLayout()
        metrics_layout.setSpacing(12)
        self.metric_cases = self.create_metric_card(metrics_layout, 0, "Total Cases")
        self.metric_events = self.create_metric_card(metrics_layout, 1, "Total Events")
        self.metric_cycle = self.create_metric_card(metrics_layout, 2, "Average Cycle Time")
        self.metric_range = self.create_metric_card(metrics_layout, 3, "Date Range")
        for column in range(4):
            metrics_layout.setColumnStretch(column, 1)
        layout.addLayout(metrics_layout)

        analysis_layout = QHBoxLayout()
        analysis_layout.setSpacing(12)

        chart_panel = self.create_panel("Most Frequent Activities (Top 15)")
        self.activity_figure = Figure(figsize=(6, 2.7), dpi=100)
        self.activity_canvas = FigureCanvasQTAgg(self.activity_figure)
        self.activity_canvas.setMinimumHeight(240)
        chart_panel.layout().addWidget(self.activity_canvas)
        analysis_layout.addWidget(chart_panel, 3)

        activity_panel = self.create_panel("All Activity Frequency")
        self.activity_table = QTableWidget(0, 2)
        self.activity_table.setHorizontalHeaderLabels(["Activity", "Frequency"])
        self.activity_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.activity_table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        self.activity_table.setAlternatingRowColors(True)
        self.activity_table.setFixedHeight(250)
        activity_panel.layout().addWidget(self.activity_table)
        analysis_layout.addWidget(activity_panel, 2)
        layout.addLayout(analysis_layout)

        stats_layout = QHBoxLayout()
        stats_layout.setSpacing(12)

        time_panel = self.create_panel("Events Over Time (Statistik Harian/Bulanan)")
        self.timeline_figure = Figure(figsize=(5, 2.4), dpi=100)
        self.timeline_canvas = FigureCanvasQTAgg(self.timeline_figure)
        self.timeline_canvas.setMinimumHeight(210)
        time_panel.layout().addWidget(self.timeline_canvas)
        stats_layout.addWidget(time_panel, 1)

        dist_panel = self.create_panel("Case Duration Distribution (Hari)")
        self.duration_figure = Figure(figsize=(5, 2.4), dpi=100)
        self.duration_canvas = FigureCanvasQTAgg(self.duration_figure)
        self.duration_canvas.setMinimumHeight(210)
        dist_panel.layout().addWidget(self.duration_canvas)
        stats_layout.addWidget(dist_panel, 1)
        layout.addLayout(stats_layout)

        case_panel = self.create_panel("Case Duration (Double-click untuk rincian case)")
        (
            self.case_model,
            self.case_proxy,
            self.case_view,
            self.case_search,
        ) = self.create_case_table(case_panel.layout(), 180, 230)
        layout.addWidget(case_panel)
        layout.addStretch()

        scroll.setWidget(content)
        page_layout.addWidget(scroll)
        return page

    # ------------------------------------------------------------------
    # 2. FILTERS PAGE (Timeframe, Duration, Activity, Resource, Sequence)
    # ------------------------------------------------------------------
    def create_filters_page(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(20, 18, 20, 18)
        layout.setSpacing(12)

        panel = self.create_panel("Event Log Filtering")
        p_layout = panel.layout()

        date_row = QHBoxLayout()
        date_row.addWidget(QLabel("Start Date (UTC):"))
        self.filter_start_dt = QDateTimeEdit()
        self.filter_start_dt.setDisplayFormat("yyyy-MM-dd HH:mm:ss")
        self.filter_start_dt.setCalendarPopup(True)
        date_row.addWidget(self.filter_start_dt)

        date_row.addWidget(QLabel("End Date (UTC):"))
        self.filter_end_dt = QDateTimeEdit()
        self.filter_end_dt.setDisplayFormat("yyyy-MM-dd HH:mm:ss")
        self.filter_end_dt.setCalendarPopup(True)
        date_row.addWidget(self.filter_end_dt)
        p_layout.addLayout(date_row)

        dur_row = QHBoxLayout()
        dur_row.addWidget(QLabel("Min Duration (Days):"))
        self.filter_min_dur = QDoubleSpinBox()
        self.filter_min_dur.setRange(0.0, 10000.0)
        self.filter_min_dur.setValue(0.0)
        dur_row.addWidget(self.filter_min_dur)

        dur_row.addWidget(QLabel("Max Duration (Days):"))
        self.filter_max_dur = QDoubleSpinBox()
        self.filter_max_dur.setRange(0.0, 10000.0)
        self.filter_max_dur.setValue(10000.0)
        dur_row.addWidget(self.filter_max_dur)
        p_layout.addLayout(dur_row)

        seq_row = QHBoxLayout()
        seq_row.addWidget(QLabel("Contains Activity:"))
        self.filter_contains_combo = QComboBox()
        seq_row.addWidget(self.filter_contains_combo)

        seq_row.addWidget(QLabel("Ends With Activity:"))
        self.filter_endswith_combo = QComboBox()
        seq_row.addWidget(self.filter_endswith_combo)
        p_layout.addLayout(seq_row)

        fol_row = QHBoxLayout()
        fol_row.addWidget(QLabel("Eventually Follows — From:"))
        self.filter_follows_from = QComboBox()
        fol_row.addWidget(self.filter_follows_from)

        fol_row.addWidget(QLabel("To:"))
        self.filter_follows_to = QComboBox()
        fol_row.addWidget(self.filter_follows_to)
        p_layout.addLayout(fol_row)

        lists_row = QHBoxLayout()
        act_box = QVBoxLayout()
        act_box.addWidget(QLabel("Filter Activities (kosongkan = semua):"))
        self.filter_act_list = QListWidget()
        self.filter_act_list.setSelectionMode(QAbstractItemView.SelectionMode.MultiSelection)
        self.filter_act_list.setMaximumHeight(150)
        act_box.addWidget(self.filter_act_list)
        lists_row.addLayout(act_box)

        res_box = QVBoxLayout()
        res_box.addWidget(QLabel("Filter Resources (kosongkan = semua):"))
        self.filter_res_list = QListWidget()
        self.filter_res_list.setSelectionMode(QAbstractItemView.SelectionMode.MultiSelection)
        self.filter_res_list.setMaximumHeight(150)
        res_box.addWidget(self.filter_res_list)
        lists_row.addLayout(res_box)
        p_layout.addLayout(lists_row)

        btn_row = QHBoxLayout()
        self.apply_filter_btn = QPushButton("Apply Filter")
        self.apply_filter_btn.setEnabled(False)
        self.apply_filter_btn.clicked.connect(self.apply_active_filters)
        btn_row.addWidget(self.apply_filter_btn)

        self.reset_filter_btn = QPushButton("Reset Filter")
        self.reset_filter_btn.setEnabled(False)
        self.reset_filter_btn.clicked.connect(self.reset_active_filters)
        btn_row.addWidget(self.reset_filter_btn)
        btn_row.addStretch()
        p_layout.addLayout(btn_row)

        self.filter_status_lbl = QLabel("Status: Impor dataset terlebih dahulu.")
        self.filter_status_lbl.setStyleSheet("color: #64748B;")
        p_layout.addWidget(self.filter_status_lbl)

        layout.addWidget(panel)
        layout.addStretch()
        return page

    def populate_filter_bounds(self, dataframe):
        bounds = get_filter_bounds(dataframe)
        if bounds["min_date"] is not None:
            self.filter_start_dt.setDateTime(
                QDateTime.fromSecsSinceEpoch(int(bounds["min_date"].timestamp()), QTimeZone.utc())
            )
        if bounds["max_date"] is not None:
            self.filter_end_dt.setDateTime(
                QDateTime.fromSecsSinceEpoch(int(bounds["max_date"].timestamp()), QTimeZone.utc())
            )
        self.filter_act_list.clear()
        self.filter_act_list.addItems(bounds["activities"])
        self.filter_res_list.clear()
        self.filter_res_list.addItems(bounds["resources"])
        for combo in (
            self.filter_contains_combo,
            self.filter_endswith_combo,
            self.filter_follows_from,
            self.filter_follows_to,
        ):
            combo.clear()
            combo.addItem("(Semua)")
            combo.addItems(bounds["activities"])
        self.apply_filter_btn.setEnabled(True)
        self.reset_filter_btn.setEnabled(True)
        self.filter_status_lbl.setText("Status: Filter siap digunakan pada dataset aktif.")

    def apply_active_filters(self):
        if self.active_data is None:
            return
        raw_df = self.active_data["import"]["dataframe"]
        start_dt = self.filter_start_dt.dateTime().toPython()
        end_dt = self.filter_end_dt.dateTime().toPython()
        acts = [i.text() for i in self.filter_act_list.selectedItems()]
        ress = [i.text() for i in self.filter_res_list.selectedItems()]
        min_d = self.filter_min_dur.value() if self.filter_min_dur.value() > 0 else None
        max_d = self.filter_max_dur.value() if self.filter_max_dur.value() < 10000.0 else None
        c_act = self.filter_contains_combo.currentText()
        e_act = self.filter_endswith_combo.currentText()
        f_from = self.filter_follows_from.currentText()
        f_to = self.filter_follows_to.currentText()

        filtered = apply_filters(
            raw_df,
            start_date=start_dt,
            end_date=end_dt,
            selected_activities=acts or None,
            selected_resources=ress or None,
            min_duration_days=min_d,
            max_duration_days=max_d,
            contains_activity=None if c_act == "(Semua)" else c_act,
            ends_with_activity=None if e_act == "(Semua)" else e_act,
            follows_from=None if f_from == "(Semua)" else f_from,
            follows_to=None if f_to == "(Semua)" else f_to,
        )
        if filtered.empty:
            QMessageBox.warning(self, "Filter Kosong", "Tidak ada event yang memenuhi kriteria filter.")
            return

        self.filtered_dataframe = filtered
        self._case_groups = None
        overview = generate_overview(filtered)
        self.display_overview(overview)
        self.load_case_explorer()
        self.filter_status_lbl.setText(
            f"Filter aktif: {filtered[CASE_COLUMN].nunique():,} cases, {len(filtered):,} events."
        )
        self.status_counts_lbl.setText(
            f"Cases: {filtered[CASE_COLUMN].nunique():,} | Events: {len(filtered):,} (Filtered)"
        )

    def reset_active_filters(self):
        if self.active_data is None:
            return
        self.filtered_dataframe = None
        self._case_groups = None
        raw_df = self.active_data["import"]["dataframe"]
        self.populate_filter_bounds(raw_df)
        self.filter_min_dur.setValue(0.0)
        self.filter_max_dur.setValue(10000.0)
        overview = generate_overview(raw_df)
        self.display_overview(overview)
        self.load_case_explorer()
        self.filter_status_lbl.setText("Status: Filter direset ke seluruh dataset.")

    # ------------------------------------------------------------------
    # 3. PROCESS ANALYSIS (Rework & Resource Repetition)
    # ------------------------------------------------------------------
    def create_rework_analysis_page(self):
        page = QWidget()
        page_layout = QVBoxLayout(page)
        page_layout.setContentsMargins(0, 0, 0, 0)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        content = QWidget()
        layout = QVBoxLayout(content)
        layout.setContentsMargins(18, 16, 18, 16)
        layout.setSpacing(10)

        action_layout = QHBoxLayout()
        action_layout.addWidget(QLabel("Aktivitas target:"))
        self.rework_activity_combo = QComboBox()
        self.rework_activity_combo.setEnabled(False)
        action_layout.addWidget(self.rework_activity_combo, 1)

        self.run_rework_btn = QPushButton("Analyze Rework && Resource Repetition")
        self.run_rework_btn.setEnabled(False)
        self.run_rework_btn.clicked.connect(self.run_rework_analysis)
        action_layout.addWidget(self.run_rework_btn)

        self.export_rework_btn = QPushButton("Export CSV")
        self.export_rework_btn.setEnabled(False)
        self.export_rework_btn.clicked.connect(self.export_rework_csv)
        action_layout.addWidget(self.export_rework_btn)
        layout.addLayout(action_layout)

        metrics_layout = QGridLayout()
        self.metric_rework_cases = self.create_metric_card(metrics_layout, 0, "Cases with Rework (≥ 2× Complete)")
        self.metric_rework_same_res = self.create_metric_card(metrics_layout, 1, "Cases by Same Resource")
        self.metric_rework_total = self.create_metric_card(metrics_layout, 2, "Total Active Cases")
        layout.addLayout(metrics_layout)

        panel_rep = self.create_panel("Cases with Activity Repetition (Double-click untuk detail)")
        self.table_rework_cases = self.create_simple_table(
            ["Case ID", "Complete Count", "Total Target Events", "Lifecycle Detail"],
            180,
            self.open_rework_case_detail,
        )
        panel_rep.layout().addWidget(self.table_rework_cases)
        layout.addWidget(panel_rep)

        panel_res = self.create_panel("Cases with Repetition by Same Resource")
        self.table_rework_res = self.create_simple_table(
            ["Case ID", "Resource ID", "Complete Count by Resource"],
            160,
            self.open_rework_case_detail,
        )
        panel_res.layout().addWidget(self.table_rework_res)
        layout.addWidget(panel_res)
        layout.addStretch()

        scroll.setWidget(content)
        page_layout.addWidget(scroll)
        return page

    def prepare_rework_analysis(self, imported):
        df = imported["dataframe"]
        self.rework_activity_combo.clear()
        self.rework_activity_combo.addItems(list_activities(df))
        detected = detect_target_activity(df)
        if detected:
            self.rework_activity_combo.setCurrentText(detected)
        self.rework_activity_combo.setEnabled(True)
        self.run_rework_btn.setEnabled("lifecycle:transition" in imported["available_optional"])

    def run_rework_analysis(self):
        df = self.get_active_dataframe()
        act = self.rework_activity_combo.currentText()
        if df is None or not act:
            return
        self.run_rework_btn.setEnabled(False)
        self.worker_rework = ReworkAnalysisWorker(df, act)
        self.worker_rework.succeeded.connect(self.on_rework_succeeded)
        self.worker_rework.failed.connect(lambda m: QMessageBox.critical(self, "Gagal", m))
        self.worker_rework.finished.connect(lambda: self.run_rework_btn.setEnabled(True))
        self.worker_rework.start()

    def on_rework_succeeded(self, result):
        self.result_rework = result
        self.metric_rework_cases.setText(f"{result['ex_1115']['total_cases']:,}")
        self.metric_rework_same_res.setText(f"{result['ex_1118']['total_cases']:,}")
        self.metric_rework_total.setText(f"{result['total_cases_log']:,}")
        self.fill_table(self.table_rework_cases, [
            [str(r.iloc[0]), str(r["complete_count"]), str(r["target_events_all_lifecycle"]), str(r["lifecycle_detail"])]
            for _, r in result["ex_1115"]["per_case"].iterrows()
        ])
        self.fill_table(self.table_rework_res, [
            [str(r.iloc[0]), str(r["org:resource"]), str(r["complete_count"])]
            for _, r in result["ex_1118"]["per_case"].iterrows()
        ])
        self.export_rework_btn.setEnabled(True)

    def open_rework_case_detail(self, index):
        item = self.sender().item(index.row(), 0)
        if item:
            self.open_case_detail(item.text())

    def export_rework_csv(self):
        if self.result_rework is None:
            return
        file_path, _ = QFileDialog.getSaveFileName(self, "Export Rework Analysis", "rework_analysis.csv", "CSV Files (*.csv)")
        if file_path:
            self.result_rework["ex_1115"]["per_case"].to_csv(file_path, index=False)

    # ------------------------------------------------------------------
    # 4. DISCOVERY HUB (Alpha & Inductive Miner)
    # ------------------------------------------------------------------
    def create_discovery_hub_page(self):
        tabs = QTabWidget()
        tabs.addTab(self.wrap_in_scroll(self.create_alpha_page()), "Alpha Miner")
        tabs.addTab(self.wrap_in_scroll(self.create_inductive_page()), "Inductive Miner")
        return tabs

    def create_alpha_page(self):
        page = QWidget()
        page_layout = QVBoxLayout(page)
        page_layout.setContentsMargins(18, 16, 18, 16)
        page_layout.setSpacing(12)

        action_layout = QHBoxLayout()
        self.run_alpha_button = QPushButton("Jalankan Alpha Miner")
        self.run_alpha_button.setEnabled(False)
        self.run_alpha_button.clicked.connect(self.run_alpha_miner)
        action_layout.addWidget(self.run_alpha_button)
        action_layout.addStretch()
        page_layout.addLayout(action_layout)

        self.alpha_status_label = QLabel("Belum ada proses Alpha Miner.")
        page_layout.addWidget(self.alpha_status_label)

        result_layout = QGridLayout()
        for idx, (lbl, attr) in enumerate([
            ("Algorithm:", "alpha_algorithm_value"),
            ("Total Cases:", "alpha_cases_value"),
            ("Total Events:", "alpha_events_value"),
            ("Parameters:", "alpha_parameters_value"),
            ("PM4Py Version:", "alpha_pm4py_value"),
            ("Discovery Time:", "alpha_time_value"),
            ("Soundness:", "alpha_soundness_value"),
        ]):
            result_layout.addWidget(QLabel(lbl), idx, 0)
            val = QLabel("-")
            setattr(self, attr, val)
            result_layout.addWidget(val, idx, 1)
        page_layout.addLayout(result_layout)

        quality_layout = QGridLayout()
        for row, (lbl, attr) in enumerate([
            ("Fitness:", "alpha_fitness_value"),
            ("Precision:", "alpha_precision_value"),
            ("Generalization:", "alpha_generalization_value"),
            ("Simplicity:", "alpha_simplicity_value"),
        ]):
            quality_layout.addWidget(QLabel(lbl), row, 0)
            val = QLabel("-")
            setattr(self, attr, val)
            quality_layout.addWidget(val, row, 1)
        page_layout.addLayout(quality_layout)

        self.alpha_quality_button = QPushButton("Hitung Empat Dimensi Kualitas")
        self.alpha_quality_button.setEnabled(False)
        self.alpha_quality_button.clicked.connect(self.calculate_alpha_quality)
        page_layout.addWidget(self.alpha_quality_button)

        self.alpha_diagnostics = QTextEdit()
        self.alpha_diagnostics.setReadOnly(True)
        self.alpha_diagnostics.setMinimumHeight(240)
        page_layout.addWidget(self.alpha_diagnostics)

        self.alpha_viewer = PetriNetViewer("Visualisasi Petri Net — Alpha Miner")
        page_layout.addWidget(self.alpha_viewer, 1)
        return page

    def create_inductive_page(self):
        page = QWidget()
        page_layout = QVBoxLayout(page)
        page_layout.setContentsMargins(18, 16, 18, 16)
        page_layout.setSpacing(12)

        action_layout = QHBoxLayout()
        self.run_inductive_button = QPushButton("Jalankan Inductive Miner")
        self.run_inductive_button.setEnabled(False)
        self.run_inductive_button.clicked.connect(self.run_inductive_miner)
        action_layout.addWidget(self.run_inductive_button)
        action_layout.addStretch()
        page_layout.addLayout(action_layout)

        self.inductive_status_label = QLabel("Status: Impor dataset terlebih dahulu.")
        page_layout.addWidget(self.inductive_status_label)

        result_layout = QGridLayout()
        for row, (lbl, attr) in enumerate([
            ("Algorithm:", "inductive_algorithm_value"),
            ("Total Cases:", "inductive_cases_value"),
            ("Total Events:", "inductive_events_value"),
            ("Parameters:", "inductive_parameters_value"),
            ("PM4Py Version:", "inductive_pm4py_value"),
            ("Discovery Time:", "inductive_time_value"),
            ("Soundness Time:", "inductive_soundness_time_value"),
            ("Total Processing Time:", "inductive_total_time_value"),
            ("Soundness:", "inductive_soundness_value"),
        ]):
            result_layout.addWidget(QLabel(lbl), row, 0)
            val = QLabel("-")
            setattr(self, attr, val)
            result_layout.addWidget(val, row, 1)
        page_layout.addLayout(result_layout)

        quality_layout = QGridLayout()
        for row, (lbl, attr) in enumerate([
            ("Fitness:", "inductive_fitness_value"),
            ("Precision:", "inductive_precision_value"),
            ("Generalization:", "inductive_generalization_value"),
            ("Simplicity:", "inductive_simplicity_value"),
        ]):
            quality_layout.addWidget(QLabel(lbl), row, 0)
            val = QLabel("-")
            setattr(self, attr, val)
            quality_layout.addWidget(val, row, 1)
        page_layout.addLayout(quality_layout)

        self.inductive_quality_button = QPushButton("Hitung Empat Dimensi Kualitas")
        self.inductive_quality_button.setEnabled(False)
        self.inductive_quality_button.clicked.connect(self.calculate_inductive_quality)
        page_layout.addWidget(self.inductive_quality_button)

        self.inductive_diagnostics = QTextEdit()
        self.inductive_diagnostics.setReadOnly(True)
        self.inductive_diagnostics.setMinimumHeight(240)
        page_layout.addWidget(self.inductive_diagnostics)

        self.inductive_viewer = PetriNetViewer("Visualisasi Petri Net — Inductive Miner")
        page_layout.addWidget(self.inductive_viewer, 1)
        return page

    # ------------------------------------------------------------------
    # 5. CASE EXPLORER, DATASET & SETTINGS
    # ------------------------------------------------------------------
    def create_case_explorer_page(self):
        page = QWidget()
        page_layout = QVBoxLayout(page)
        page_layout.setContentsMargins(18, 16, 18, 16)
        page_layout.setSpacing(12)

        search_layout = QHBoxLayout()
        search_layout.addWidget(QLabel("Cari Case ID:"))
        self.case_explorer_search = QLineEdit()
        self.case_explorer_search.setPlaceholderText("Masukkan Case ID...")
        self.case_explorer_search.textChanged.connect(self.filter_case_explorer)
        self.export_case_explorer_button = QPushButton("Export CSV")
        self.export_case_explorer_button.clicked.connect(self.export_case_explorer_csv)
        self.export_case_explorer_button.setEnabled(False)
        search_layout.addWidget(self.case_explorer_search)
        search_layout.addWidget(self.export_case_explorer_button)
        page_layout.addLayout(search_layout)

        panel = self.create_panel("Daftar Case Aktif (Double-click untuk melihat trace lengkap)")
        self.case_explorer_table = self.create_simple_table(
            ["Case ID", "Events Count"],
            400,
            self.open_case_explorer_detail,
        )
        panel.layout().addWidget(self.case_explorer_table)
        page_layout.addWidget(panel)
        return page

    def create_dataset_page(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(20, 18, 20, 18)
        layout.setSpacing(12)

        self.choose_button = QPushButton("Choose XES File")
        self.choose_button.clicked.connect(self.choose_xes_file)
        layout.addWidget(self.choose_button)

        self.file_label = QLabel("No dataset selected")
        self.status_label = QLabel("Status: Waiting for dataset")
        self.progress = QProgressBar()
        self.progress.setVisible(False)
        self.case_label = QLabel("Total Cases: -")
        self.event_label = QLabel("Total Events: -")
        self.timestamp_label = QLabel("Invalid timestamps: -")
        self.optional_label = QLabel("Optional Attributes: -")

        for w in (
            self.file_label, self.status_label, self.progress,
            self.case_label, self.event_label, self.timestamp_label, self.optional_label,
        ):
            layout.addWidget(w)

        layout.addWidget(QLabel("Available Attributes:"))
        self.attribute_list = QListWidget()
        layout.addWidget(self.attribute_list)
        layout.addStretch()
        return page

    def create_settings_page(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(24, 24, 24, 24)
        panel = self.create_panel("System & Library Information")

        def ver(pkg):
            try:
                return importlib.metadata.version(pkg)
            except importlib.metadata.PackageNotFoundError:
                return "tidak terpasang"

        info = QLabel(
            f"Python: {platform.python_version()}\n"
            f"PM4Py: {ver('pm4py')}\n"
            f"pandas: {ver('pandas')}\n"
            f"PySide6: {ver('PySide6')}\n"
            f"matplotlib: {ver('matplotlib')}"
        )
        info.setStyleSheet("padding: 8px 0; line-height: 1.5;")
        panel.layout().addWidget(info)
        layout.addWidget(panel)
        layout.addStretch()
        return page

    # ------------------------------------------------------------------
    # HANDLERS: IMPORT & OVERVIEW
    # ------------------------------------------------------------------
    def choose_xes_file(self):
        file_path, _ = QFileDialog.getOpenFileName(
            self, "Select XES Dataset", str(Path.cwd()), "XES Files (*.xes)"
        )
        if not file_path:
            return

        self.choose_button.setEnabled(False)
        self.progress.setVisible(True)
        self.progress.setRange(0, 0)
        self.status_label.setText("Status: Reading and validating dataset...")
        self.top_status_badge.setText("Status: Memuat...")

        self.worker = ImportWorker(file_path)
        self.worker.imported.connect(self.import_succeeded)
        self.worker.overview_ready.connect(self.display_overview)
        self.worker.import_failed.connect(self.import_failed)
        self.worker.overview_failed.connect(self.overview_failed)
        self.worker.finished.connect(self.import_finished)
        self.worker.start()

    def import_succeeded(self, imported):
        self.active_data = {"import": imported, "overview": None}
        self.filtered_dataframe = None
        self.result_alpha = None
        self.result_inductive = None
        self._case_groups = None

        self.file_label.setText(f"Active Dataset: {imported['file_name']}")
        self.top_dataset_badge.setText(f"Dataset: {imported['file_name']}")
        self.status_dataset_lbl.setText(f"Dataset: {imported['file_name']}")
        self.status_counts_lbl.setText(
            f"Cases: {imported['total_cases']:,} | Events: {imported['total_events']:,}"
        )
        self.sidebar_file.setText(imported["file_name"])
        self.side_cases.setText(f"Cases: {imported['total_cases']:,}")
        self.side_events.setText(f"Events: {imported['total_events']:,}")

        self.case_label.setText(f"Total Cases: {imported['total_cases']:,}")
        self.event_label.setText(f"Total Events: {imported['total_events']:,}")
        self.timestamp_label.setText(f"Invalid timestamps: {imported['invalid_timestamp_events']:,}")
        optional = imported["available_optional"]
        self.optional_label.setText("Optional Attributes: " + (", ".join(optional) if optional else "None"))

        self.attribute_list.clear()
        self.attribute_list.addItems(imported["available_columns"])

        self.populate_filter_bounds(imported["dataframe"])
        self.prepare_rework_analysis(imported)
        self.load_case_explorer()

        self.run_alpha_button.setEnabled(True)
        self.run_inductive_button.setEnabled(True)
        self.export_case_explorer_button.setEnabled(True)
        self.render_dfg_btn.setEnabled(True)
        self.refresh_variants_btn.setEnabled(True)
        self.refresh_perf_btn.setEnabled(True)
        self.export_xes_btn.setEnabled(True)
        self.export_csv_btn.setEnabled(True)
        self.refresh_model_evaluation()

    def import_failed(self, message):
        self.status_label.setText("Status: Import failed")
        self.top_status_badge.setText("Status: Error")
        QMessageBox.critical(self, "Import Failed", message)

    def import_finished(self):
        self.choose_button.setEnabled(True)
        self.progress.setVisible(False)
        self.top_status_badge.setText("Status: Siap")

    def overview_failed(self, message):
        QMessageBox.warning(self, "Overview Failed", message)

    def display_overview(self, overview):
        if self.active_data is not None:
            self.active_data["overview"] = overview

        average = overview["average_cycle_time_days"]
        self.metric_cases.setText(f"{overview['total_cases']:,}")
        self.metric_events.setText(f"{overview['total_events']:,}")
        self.metric_cycle.setText(f"{average:.2f} days" if average is not None else "N/A")

        start = overview["start_date"]
        end = overview["end_date"]
        start_text = start.strftime(DATETIME_FORMAT) if pd_not_null(start) else "-"
        end_text = end.strftime(DATETIME_FORMAT) if pd_not_null(end) else "-"
        self.metric_range.setText(f"{start_text} — {end_text}")

        activity = overview["activity_frequency"]
        top_activity = activity.head(15).iloc[::-1]
        self.activity_figure.clear()
        ax = self.activity_figure.add_subplot(111)
        bars = ax.barh(top_activity["Activity"].astype(str), top_activity["Frequency"], color="#2563EB", height=0.62)
        ax.bar_label(bars, labels=[f"{int(v):,}" for v in top_activity["Frequency"]], padding=3, fontsize=6)
        ax.tick_params(axis="both", labelsize=7)
        ax.grid(axis="x", linestyle="--", alpha=0.25)
        for side in ("top", "right", "left"):
            ax.spines[side].set_visible(False)
        self.activity_figure.subplots_adjust(left=0.34, right=0.96, top=0.96, bottom=0.16)
        self.activity_canvas.draw()

        self.activity_table.setRowCount(len(activity))
        for row, record in enumerate(activity.itertuples(index=False)):
            self.activity_table.setItem(row, 0, QTableWidgetItem(str(record[0])))
            self.activity_table.setItem(row, 1, QTableWidgetItem(f"{record[1]:,}"))

        df = self.get_active_dataframe()
        if df is not None and not df.empty:
            ts = pd.to_datetime(df[TIMESTAMP_COLUMN], errors="coerce", utc=True).dropna()
            if not ts.empty:
                daily = ts.dt.date.value_counts().sort_index()
                self.timeline_figure.clear()
                ax_t = self.timeline_figure.add_subplot(111)
                ax_t.plot(daily.index, daily.values, color="#0F172A", linewidth=1.5)
                ax_t.fill_between(daily.index, daily.values, color="#DBEAFE", alpha=0.5)
                ax_t.tick_params(axis="both", labelsize=7)
                ax_t.grid(True, linestyle="--", alpha=0.25)
                for side in ("top", "right"):
                    ax_t.spines[side].set_visible(False)
                self.timeline_figure.autofmt_xdate()
                self.timeline_canvas.draw()

        cases = overview["case_durations"]
        valid_days = cases["duration_days"].dropna()
        self.duration_figure.clear()
        ax_d = self.duration_figure.add_subplot(111)
        if not valid_days.empty:
            ax_d.hist(valid_days, bins=20, color="#1E3A8A", edgecolor="white", alpha=0.85)
        ax_d.tick_params(axis="both", labelsize=7)
        ax_d.set_xlabel("Days", fontsize=7)
        ax_d.grid(axis="y", linestyle="--", alpha=0.25)
        for side in ("top", "right"):
            ax_d.spines[side].set_visible(False)
        self.duration_canvas.draw()

        self.case_data = cases
        self.case_model.set_data(cases.iloc[:, 0], cases.iloc[:, 1], cases.iloc[:, 2], cases.iloc[:, 6])
        self.status_label.setText("Status: Import and overview successful")
        self.show_page(0)

    # ------------------------------------------------------------------
    # HANDLERS: CASE EXPLORER, ALPHA & INDUCTIVE
    # ------------------------------------------------------------------
    def get_case_groups(self):
        if self._case_groups is None:
            df = self.get_active_dataframe()
            self._case_groups = df.groupby(CASE_COLUMN, sort=False).indices
        return self._case_groups

    def on_case_double_clicked(self, index):
        if self.active_data is None or not index.isValid():
            return
        case_id = index.sibling(index.row(), 0).data(Qt.ItemDataRole.DisplayRole)
        self.open_case_detail(case_id)

    def open_case_detail(self, case_id):
        df = self.get_active_dataframe()
        positions = self.get_case_groups().get(case_id)
        if positions is None:
            QMessageBox.warning(self, "Case Tidak Ditemukan", f"Case {case_id} tidak ada.")
            return
        events = df.iloc[positions].sort_values(TIMESTAMP_COLUMN, kind="stable")
        CaseDetailDialog(self, case_id, events).exec()

    def filter_case_explorer(self, search_text):
        search_text = search_text.strip().lower()
        for row in range(self.case_explorer_table.rowCount()):
            item = self.case_explorer_table.item(row, 0)
            if item is not None:
                self.case_explorer_table.setRowHidden(row, search_text not in item.text().lower())

    def open_case_explorer_detail(self, index):
        if self.active_data is None or not index.isValid():
            return
        item = self.case_explorer_table.item(index.row(), 0)
        if item is not None:
            self.open_case_detail(item.text())

    def load_case_explorer(self):
        df = self.get_active_dataframe()
        if df is None:
            return
        counts = df.groupby(CASE_COLUMN, sort=False).size()
        rows = [[str(cid), f"{int(cnt):,}"] for cid, cnt in counts.items()]
        self.fill_table(self.case_explorer_table, rows)

    def export_case_explorer_csv(self):
        df = self.get_active_dataframe()
        if df is None:
            return
        counts = df.groupby(CASE_COLUMN, sort=False).size().reset_index(name="Events Count")
        file_path, _ = QFileDialog.getSaveFileName(self, "Export Daftar Case", "case_explorer.csv", "CSV Files (*.csv)")
        if file_path:
            counts.to_csv(file_path, index=False, encoding="utf-8-sig")

    def run_alpha_miner(self):
        df = self.get_active_dataframe()
        if df is None:
            return
        self.run_alpha_button.setEnabled(False)
        self.worker_alpha = AlphaSoundnessWorker(df)
        self.worker_alpha.succeeded.connect(self.on_alpha_succeeded)
        self.worker_alpha.failed.connect(lambda m: QMessageBox.critical(self, "Gagal", m))
        self.worker_alpha.finished.connect(lambda: self.run_alpha_button.setEnabled(True))
        self.worker_alpha.start()

    def on_alpha_succeeded(self, result):
        self.result_alpha = result
        self.alpha_algorithm_value.setText(result["algorithm"])
        self.alpha_cases_value.setText(f"{result['total_cases']:,}")
        self.alpha_events_value.setText(f"{result['total_events']:,}")
        self.alpha_parameters_value.setText(result["parameters"])
        self.alpha_pm4py_value.setText(result["pm4py_version"])
        self.alpha_time_value.setText(f"{result['discovery_time']:.4f} detik")
        self.alpha_soundness_value.setText(result["soundness"]["status"])
        self.alpha_diagnostics.setHtml(soundness_report_html(result["net"], result["soundness"], result["algorithm"]))
        self.alpha_quality_button.setEnabled(True)
        self.alpha_viewer.show_model(result)
        self.refresh_model_evaluation()

    def calculate_alpha_quality(self):
        df = self.get_active_dataframe()
        if df is None or self.result_alpha is None:
            return
        self.alpha_quality_button.setEnabled(False)
        self.thread_alpha_quality = QThread(self)
        self.worker_alpha_quality = ModelQualityWorker(df, self.result_alpha)
        self.worker_alpha_quality.moveToThread(self.thread_alpha_quality)
        self.thread_alpha_quality.started.connect(self.worker_alpha_quality.run)
        self.worker_alpha_quality.succeeded.connect(self.on_alpha_quality_succeeded)
        self.worker_alpha_quality.finished.connect(self.thread_alpha_quality.quit)
        self.thread_alpha_quality.start()

    def on_alpha_quality_succeeded(self, result):
        for k, lbl in [
            ("fitness", self.alpha_fitness_value),
            ("precision", self.alpha_precision_value),
            ("generalization", self.alpha_generalization_value),
            ("simplicity", self.alpha_simplicity_value),
        ]:
            val = result[k]["value"]
            lbl.setText(f"{val:.6f}" if val is not None else "N/A")
        self.alpha_quality_button.setEnabled(True)
        self.refresh_model_evaluation()

    def run_inductive_miner(self):
        df = self.get_active_dataframe()
        if df is None:
            return
        self.run_inductive_button.setEnabled(False)
        self.worker_inductive = InductiveSoundnessWorker(df)
        self.worker_inductive.succeeded.connect(self.on_inductive_succeeded)
        self.worker_inductive.failed.connect(lambda m: QMessageBox.critical(self, "Gagal", m))
        self.worker_inductive.finished.connect(lambda: self.run_inductive_button.setEnabled(True))
        self.worker_inductive.start()

    def on_inductive_succeeded(self, result):
        self.result_inductive = result
        self.inductive_algorithm_value.setText(result["algorithm"])
        self.inductive_cases_value.setText(f"{result['total_cases']:,}")
        self.inductive_events_value.setText(f"{result['total_events']:,}")
        self.inductive_parameters_value.setText(f"noise_threshold = {result['parameters']['noise_threshold']}")
        self.inductive_pm4py_value.setText(result["pm4py_version"])
        self.inductive_time_value.setText(f"{result['discovery_time']:.4f} detik")

        perf = result.get("performance", {})
        self.inductive_soundness_time_value.setText(
            f"{perf['soundness_time']:.4f} detik" if "soundness_time" in perf else "-"
        )
        self.inductive_total_time_value.setText(
            f"{perf['total_time']:.4f} detik" if "total_time" in perf else "-"
        )

        self.inductive_soundness_value.setText(result["soundness"]["status"])
        self.inductive_diagnostics.setHtml(soundness_report_html(result["net"], result["soundness"], result["algorithm"]))
        self.inductive_quality_button.setEnabled(True)
        self.inductive_viewer.show_model(result)
        self.refresh_model_evaluation()

    def calculate_inductive_quality(self):
        df = self.get_active_dataframe()
        if df is None or self.result_inductive is None:
            return
        self.inductive_quality_button.setEnabled(False)
        self.thread_inductive_quality = QThread(self)
        self.worker_inductive_quality = ModelQualityWorker(df, self.result_inductive)
        self.worker_inductive_quality.moveToThread(self.thread_inductive_quality)
        self.thread_inductive_quality.started.connect(self.worker_inductive_quality.run)
        self.worker_inductive_quality.succeeded.connect(self.on_inductive_quality_succeeded)
        self.worker_inductive_quality.finished.connect(self.thread_inductive_quality.quit)
        self.thread_inductive_quality.start()

    def on_inductive_quality_succeeded(self, result):
        for k, lbl in [
            ("fitness", self.inductive_fitness_value),
            ("precision", self.inductive_precision_value),
            ("generalization", self.inductive_generalization_value),
            ("simplicity", self.inductive_simplicity_value),
        ]:
            val = result[k]["value"]
            lbl.setText(f"{val:.6f}" if val is not None else "N/A")
        self.inductive_quality_button.setEnabled(True)
        self.refresh_model_evaluation()

    # ------------------------------------------------------------------
    # MODEL EVALUATION PAGE
    # ------------------------------------------------------------------
    def create_model_eval_page(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(18, 16, 18, 16)
        layout.setSpacing(10)

        top = QHBoxLayout()
        refresh_btn = QPushButton("Refresh Evaluation Summary")
        refresh_btn.clicked.connect(self.refresh_model_evaluation)
        top.addWidget(refresh_btn)
        top.addStretch()
        layout.addLayout(top)

        panel = self.create_panel("Perbandingan Kualitas Model (Alpha Miner vs Inductive Miner)")
        self.model_eval_table = self.create_simple_table(
            ["Metric", "Alpha Miner", "Inductive Miner"],
            320,
        )
        panel.layout().addWidget(self.model_eval_table)
        layout.addWidget(panel, 1)
        return page

    def refresh_model_evaluation(self):
        alpha = self.result_alpha or {}
        ind = self.result_inductive or {}

        def fmt_sound(res):
            return res.get("soundness", {}).get("status", "-") if res else "-"

        def fmt_time(res):
            return f"{res['discovery_time']:.4f} s" if "discovery_time" in res else "-"

        rows = [
            ["Discovery Time", fmt_time(alpha), fmt_time(ind)],
            ["Soundness", fmt_sound(alpha), fmt_sound(ind)],
            ["Fitness", self.alpha_fitness_value.text(), self.inductive_fitness_value.text()],
            ["Precision", self.alpha_precision_value.text(), self.inductive_precision_value.text()],
            ["Generalization", self.alpha_generalization_value.text(), self.inductive_generalization_value.text()],
            ["Simplicity", self.alpha_simplicity_value.text(), self.inductive_simplicity_value.text()],
        ]
        self.fill_table(self.model_eval_table, rows)

    # ------------------------------------------------------------------
    # TAHAP 2: PROCESS MAPS, VARIANTS, PERFORMANCE & EXPORT
    # ------------------------------------------------------------------
    def create_process_maps_page(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(18, 16, 18, 16)
        layout.setSpacing(10)

        ctrl = QHBoxLayout()
        ctrl.addWidget(QLabel("Mode:"))
        self.dfg_mode_combo = QComboBox()
        self.dfg_mode_combo.addItems(["frequency", "performance"])
        ctrl.addWidget(self.dfg_mode_combo)

        self.render_dfg_btn = QPushButton("Generate Process Map")
        self.render_dfg_btn.setEnabled(False)
        self.render_dfg_btn.clicked.connect(self.render_process_map)
        ctrl.addWidget(self.render_dfg_btn)

        self.dfg_fit_btn = QPushButton("Fit to Window")
        self.dfg_fit_btn.setEnabled(False)
        self.dfg_fit_btn.clicked.connect(lambda: self.update_dfg_view(fit=True))
        ctrl.addWidget(self.dfg_fit_btn)

        self.dfg_actual_btn = QPushButton("100% (Asli)")
        self.dfg_actual_btn.setEnabled(False)
        self.dfg_actual_btn.clicked.connect(lambda: self.update_dfg_view(fit=False))
        ctrl.addWidget(self.dfg_actual_btn)

        ctrl.addStretch()
        layout.addLayout(ctrl)

        self.dfg_scroll = QScrollArea()
        self.dfg_scroll.setWidgetResizable(True)
        self.dfg_image_label = QLabel("Impor dataset lalu klik Generate Process Map.")
        self.dfg_image_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.dfg_scroll.setWidget(self.dfg_image_label)
        layout.addWidget(self.dfg_scroll, 1)

        self._dfg_pixmap = None
        return page

    def render_process_map(self):
        df = self.get_active_dataframe()
        if df is None:
            return
        try:
            mode = self.dfg_mode_combo.currentText()
            img_path = generate_dfg_image(df, mode=mode)
            self._dfg_pixmap = QPixmap(img_path)
            self.dfg_fit_btn.setEnabled(True)
            self.dfg_actual_btn.setEnabled(True)
            self.update_dfg_view(fit=True)  # Otomatis Fit to Window saat pertama render
        except Exception as err:
            QMessageBox.critical(self, "Process Map Error", str(err))

    def update_dfg_view(self, fit=True):
        if self._dfg_pixmap is None or self._dfg_pixmap.isNull():
            return
        if fit:
            viewport_size = self.dfg_scroll.viewport().size()
            scaled = self._dfg_pixmap.scaled(
                viewport_size,
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
            self.dfg_image_label.setPixmap(scaled)
        else:
            self.dfg_image_label.setPixmap(self._dfg_pixmap)

    def create_variants_page(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(18, 16, 18, 16)
        layout.setSpacing(10)

        top = QHBoxLayout()
        self.refresh_variants_btn = QPushButton("Analyze Variants")
        self.refresh_variants_btn.setEnabled(False)
        self.refresh_variants_btn.clicked.connect(self.load_variants)
        top.addWidget(self.refresh_variants_btn)
        top.addStretch()
        layout.addLayout(top)

        self.variants_table = self.create_simple_table(
            ["Variant", "Cases", "Percentage (%)", "Avg Duration (Days)", "Trace"],
            420,
        )
        layout.addWidget(self.variants_table, 1)
        return page

    def load_variants(self):
        df = self.get_active_dataframe()
        if df is None:
            return
        v_df = analyze_variants(df)
        rows = [
            [str(r["Variant"]), f"{r['Cases']:,}", f"{r['Percentage (%)']:.2f}%", f"{r['Avg Duration (Days)']:.2f}", str(r["Trace"])]
            for _, r in v_df.iterrows()
        ]
        self.fill_table(self.variants_table, rows)

    def create_performance_page(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(18, 16, 18, 16)
        layout.setSpacing(10)

        top = QHBoxLayout()
        self.refresh_perf_btn = QPushButton("Analyze Activity Performance")
        self.refresh_perf_btn.setEnabled(False)
        self.refresh_perf_btn.clicked.connect(self.load_performance)
        top.addWidget(self.refresh_perf_btn)
        top.addStretch()
        layout.addLayout(top)

        self.perf_table = self.create_simple_table(
            ["Activity", "Event Count", "Cases Involved"],
            420,
        )
        layout.addWidget(self.perf_table, 1)
        return page

    def load_performance(self):
        df = self.get_active_dataframe()
        if df is None:
            return
        stats = (
            df.groupby("concept:name", sort=False)
            .agg(events=("concept:name", "size"), cases=("case:concept:name", "nunique"))
            .sort_values("events", ascending=False)
            .reset_index()
        )
        rows = [[str(r["concept:name"]), f"{r['events']:,}", f"{r['cases']:,}"] for _, r in stats.iterrows()]
        self.fill_table(self.perf_table, rows)

    def create_reports_page(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(20, 18, 20, 18)
        layout.setSpacing(12)

        panel = self.create_panel("Export Active Event Log")
        p_layout = panel.layout()

        self.export_xes_btn = QPushButton("Export Active Log to XES")
        self.export_xes_btn.setEnabled(False)
        self.export_xes_btn.clicked.connect(self.handle_export_xes)
        p_layout.addWidget(self.export_xes_btn)

        self.export_csv_btn = QPushButton("Export Active Log to CSV")
        self.export_csv_btn.setEnabled(False)
        self.export_csv_btn.clicked.connect(self.handle_export_csv)
        p_layout.addWidget(self.export_csv_btn)

        layout.addWidget(panel)
        layout.addStretch()
        return page

    def handle_export_xes(self):
        df = self.get_active_dataframe()
        if df is None:
            return
        path, _ = QFileDialog.getSaveFileName(self, "Export XES", "filtered_log.xes", "XES Files (*.xes)")
        if path:
            export_filtered_xes(df, path)
            QMessageBox.information(self, "Export Berhasil", f"Log disimpan ke {path}")

    def handle_export_csv(self):
        df = self.get_active_dataframe()
        if df is None:
            return
        path, _ = QFileDialog.getSaveFileName(self, "Export CSV", "filtered_log.csv", "CSV Files (*.csv)")
        if path:
            export_filtered_csv(df, path)
            QMessageBox.information(self, "Export Berhasil", f"Log disimpan ke {path}")


if __name__ == "__main__":
    app = QApplication(sys.argv)
    window = MainWindow()
    window.show()
    sys.exit(app.exec())