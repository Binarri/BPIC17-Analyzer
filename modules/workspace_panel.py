"""
Halaman Workspace ala ProM.

Tiga kolom:
- Workspace : daftar resource (event log, Petri net, hasil analisis) beserta
              tombol impor/ekspor PNML, ganti nama, dan hapus.
- Actions   : daftar plugin. Action yang inputnya belum tersedia di
              workspace dinonaktifkan (seperti ProM menandai plugin merah).
              Setelah dipilih, slot input, parameter, dan tombol Jalankan
              ditampilkan. Hasil action masuk kembali ke workspace.
- View      : visualisasi resource terpilih (Petri net, laporan soundness,
              hasil conformance per case/varian/aktivitas, kualitas model).
"""

import pandas as pd
from PySide6.QtCore import QAbstractTableModel, QModelIndex, QSortFilterProxyModel, Qt, QThread, Signal
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QHeaderView,
    QInputDialog,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QSpinBox,
    QSplitter,
    QStackedWidget,
    QTableView,
    QTabWidget,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

from modules.qt_workers import start_worker
from modules.pnml_io import export_pnml, import_pnml
from modules.petri_net_viewer import PetriNetViewer
from modules.soundness_report import soundness_report_html
from modules.workspace import (
    ACTIONS, KIND_LABELS, Workspace, add_outputs, compare_models, execute_action,
)

CASE_KEY = "case:concept:name"
ACTIVITY_KEY = "concept:name"


# ----------------------------------------------------------------------
# Tabel DataFrame (sortable, cepat untuk ribuan baris)
# ----------------------------------------------------------------------
class DataFrameModel(QAbstractTableModel):
    def __init__(self, df=None, headers=None, parent=None):
        super().__init__(parent)
        self.set_frame(df if df is not None else pd.DataFrame(), headers)

    def set_frame(self, df, headers=None):
        self.beginResetModel()
        self._df = df.reset_index(drop=True)
        self._headers = headers or [str(c) for c in self._df.columns]
        self._values = self._df.to_numpy(dtype=object)
        self.endResetModel()

    def rowCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self._df)

    def columnCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self._df.columns)

    def headerData(self, section, orientation, role=Qt.ItemDataRole.DisplayRole):
        if role != Qt.ItemDataRole.DisplayRole:
            return None
        if orientation == Qt.Orientation.Horizontal:
            return self._headers[section]
        return str(section + 1)

    def data(self, index, role=Qt.ItemDataRole.DisplayRole):
        if not index.isValid():
            return None
        value = self._values[index.row(), index.column()]
        if role == Qt.ItemDataRole.UserRole:  # nilai mentah untuk sorting
            if value is None or (isinstance(value, float) and pd.isna(value)):
                return float("-inf")
            return value
        if role == Qt.ItemDataRole.DisplayRole:
            if value is None or (isinstance(value, float) and pd.isna(value)):
                return "-"
            if isinstance(value, bool):
                return "Ya" if value else "Tidak"
            if isinstance(value, float):
                return f"{value:.4f}"
            if isinstance(value, int):
                return f"{value:,}"
            return str(value)
        if role == Qt.ItemDataRole.TextAlignmentRole and isinstance(value, (int, float)):
            return int(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        return None

    def frame(self):
        return self._df


def make_table():
    view = QTableView()
    model = DataFrameModel()
    proxy = QSortFilterProxyModel()
    proxy.setSourceModel(model)
    proxy.setSortRole(Qt.ItemDataRole.UserRole)
    view.setModel(proxy)
    view.setSortingEnabled(True)
    view.setAlternatingRowColors(True)
    view.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
    view.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
    view.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
    view.horizontalHeader().setStretchLastSection(True)
    view.verticalHeader().setVisible(False)
    view.source_model = model
    return view


def fill_table(view, df, headers=None):
    view.source_model.set_frame(df, headers)
    # Pertahankan urutan bawaan DataFrame (mis. deviasi terbanyak) sampai
    # pengguna mengklik header kolom.
    view.horizontalHeader().setSortIndicator(-1, Qt.SortOrder.AscendingOrder)
    view.model().sort(-1)
    view.resizeColumnsToContents()
    for column in range(view.model().columnCount()):
        if view.columnWidth(column) > 360:
            view.setColumnWidth(column, 360)


def _pct(value):
    return f"{value:.2f}%"


# ----------------------------------------------------------------------
# Viewer hasil conformance
# ----------------------------------------------------------------------
class ConformanceView(QWidget):
    case_requested = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.result = None
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)

        self.summary = QTextBrowser()
        self.summary.setMaximumHeight(170)
        layout.addWidget(self.summary)

        self.tabs = QTabWidget()
        cases_page = QWidget()
        cases_layout = QVBoxLayout(cases_page)
        row = QHBoxLayout()
        self.only_deviating = QCheckBox("Hanya case yang menyimpang")
        self.only_deviating.setChecked(True)
        self.only_deviating.toggled.connect(self._fill_cases)
        row.addWidget(self.only_deviating)
        row.addStretch()
        hint = QLabel("Double-click case untuk melihat trace.")
        row.addWidget(hint)
        cases_layout.addLayout(row)
        self.cases_table = make_table()
        self.cases_table.doubleClicked.connect(self._open_case)
        cases_layout.addWidget(self.cases_table)
        self.tabs.addTab(cases_page, "Case")

        self.variants_table = make_table()
        self.tabs.addTab(self.variants_table, "Varian")
        self.activity_table = make_table()
        self.tabs.addTab(self.activity_table, "Aktivitas")
        layout.addWidget(self.tabs, 1)

        export_row = QHBoxLayout()
        export_row.addStretch()
        self.export_button = QPushButton("Ekspor tabel aktif ke CSV")
        self.export_button.clicked.connect(self._export)
        export_row.addWidget(self.export_button)
        layout.addLayout(export_row)

    def show_result(self, result):
        self.result = result
        tokens = result.get("tokens")
        if result["technique"] == "Token-based replay":
            lines = [
                f"<b>Token-based replay</b> — model <i>{result.get('model_name', '-')}</i> "
                f"pada log <i>{result.get('log_name', '-')}</i>",
                f"Log fitness (token): <b>{result['log_fitness']:.4f}</b>",
                f"Case fit: <b>{result['fitting_cases']:,}</b> dari {result['total_cases']:,} "
                f"({_pct(result['fitting_percentage'])})",
                f"Rata-rata trace fitness: {result['average_trace_fitness']:.4f}",
                f"Token: missing {tokens['missing']:,}, remaining {tokens['remaining']:,}, "
                f"consumed {tokens['consumed']:,}, produced {tokens['produced']:,}",
            ]
            if result["activities_not_in_model"]:
                lines.append(
                    "<span style='color:#C53030'>Aktivitas di log yang tidak ada di model: "
                    + ", ".join(result["activities_not_in_model"])
                    + f" ({result['cases_with_outside_activities']:,} case). Token replay PM4Py "
                    "melewati event tersebut, jadi case-nya bisa tetap terhitung fit; "
                    "gunakan alignments untuk melihatnya sebagai log move.</span>"
                )
            activity = result["activity_problems"].rename(columns={
                "activity": "Aktivitas", "cases": "Case bermasalah", "percentage": "% case",
            })
            variant_cols = ["variant_id", "cases", "events", "fit", "trace_fitness", "missing",
                            "remaining", "problem_activities", "outside_model", "trace"]
            variant_headers = ["Varian", "Case", "Event", "Fit", "Trace fitness", "Missing",
                               "Remaining", "Transisi bermasalah", "Di luar model", "Trace"]
            self.tabs.setTabText(2, "Aktivitas bermasalah")
        else:
            fitness = result["average_trace_fitness"]
            lines = [
                f"<b>Alignments</b> — model <i>{result.get('model_name', '-')}</i> "
                f"pada log <i>{result.get('log_name', '-')}</i>",
                "Log fitness (alignment): <b>"
                + (f"{result['log_fitness']:.4f}" if result.get("log_fitness") is not None else "-")
                + "</b> &nbsp; Rata-rata trace fitness: "
                + (f"{fitness:.4f}" if fitness is not None else "-"),
                f"Case tanpa deviasi: <b>{result['fitting_cases']:,}</b> dari "
                f"{result['aligned_cases']:,} case ter-align ({_pct(result['fitting_percentage'])})",
                f"Varian ter-align: {result['variants_aligned']:,} dari {result['variants_in_log']:,}"
                f" (timeout: {result['variants_timeout']:,})",
            ]
            if result["variants_aligned"] < result["variants_in_log"]:
                coverage = result["aligned_cases"] / result["total_cases"] * 100 if result["total_cases"] else 0
                lines.append(
                    f"Hanya varian terbanyak yang di-align: mencakup {result['aligned_cases']:,} dari "
                    f"{result['total_cases']:,} case ({coverage:.1f}%). Isi 'Maks. varian' = 0 untuk semua varian."
                )
            if result.get("stopped"):
                lines.append("<span style='color:#C53030'>Proses dihentikan sebelum selesai.</span>")
            activity = result["activity_moves"].rename(columns={
                "activity": "Aktivitas", "sync_moves": "Sync move", "log_moves": "Log move",
                "model_moves": "Model move", "deviation_ratio": "Rasio deviasi",
            })
            variant_cols = ["variant_id", "cases", "events", "status", "fitness", "log_moves",
                            "model_moves", "deviations", "trace"]
            variant_headers = ["Varian", "Case", "Event", "Status", "Fitness", "Log move",
                               "Model move", "Deviasi (+log / −model)", "Trace"]
            self.tabs.setTabText(2, "Aktivitas (move)")
        lines.append(f"Waktu proses: {result['elapsed']:.2f} detik.")
        self.summary.setHtml("<br>".join(lines))
        fill_table(self.variants_table, result["variants"][variant_cols], variant_headers)
        fill_table(self.activity_table, activity)
        self._fill_cases()

    def _fill_cases(self):
        if self.result is None:
            return
        cases = self.result["cases"]
        if self.result["technique"] == "Token-based replay":
            if self.only_deviating.isChecked():
                cases = cases[~cases["fit"] | (cases["outside_model"] != "")]
            cols = ["case", "variant_id", "events", "fit", "trace_fitness", "missing",
                    "remaining", "problem_activities", "outside_model"]
            headers = ["Case", "Varian", "Event", "Fit", "Trace fitness", "Missing",
                       "Remaining", "Transisi bermasalah", "Di luar model"]
        else:
            if self.only_deviating.isChecked():
                cases = cases[(cases["log_moves"].fillna(1) > 0) | (cases["model_moves"].fillna(1) > 0)]
            cols = ["case", "variant_id", "events", "status", "fitness", "log_moves",
                    "model_moves", "deviations"]
            headers = ["Case", "Varian", "Event", "Status", "Fitness", "Log move",
                       "Model move", "Deviasi (+log / −model)"]
        fill_table(self.cases_table, cases[cols], headers)

    def _open_case(self, index):
        source = self.cases_table.model().mapToSource(index)
        case_id = self.cases_table.source_model.frame().iloc[source.row()]["case"]
        self.case_requested.emit(str(case_id))

    def _export(self):
        table = [self.cases_table, self.variants_table, self.activity_table][self.tabs.currentIndex()]
        df = table.source_model.frame()
        if df.empty:
            return
        path, _ = QFileDialog.getSaveFileName(self, "Ekspor tabel", "conformance.csv", "CSV Files (*.csv)")
        if path:
            df.to_csv(path, index=False, encoding="utf-8-sig")


# ----------------------------------------------------------------------
# Worker
# ----------------------------------------------------------------------
class _Progress:
    def __init__(self, worker):
        self.worker = worker

    def __call__(self, done, total):
        self.worker.progress.emit(int(done), int(total))

    def should_stop(self):
        return self.worker.stop_requested


class ActionWorker(QThread):
    progress = Signal(int, int)
    succeeded = Signal(object)
    failed = Signal(str)

    def __init__(self, action, inputs, params):
        super().__init__()
        self.action, self.inputs, self.params = action, inputs, params
        self.stop_requested = False

    def run(self):
        try:
            self.succeeded.emit(execute_action(self.action, self.inputs, self.params,
                                               _Progress(self)))
        except Exception as error:
            self.failed.emit(f"{type(error).__name__}: {error}")


# ----------------------------------------------------------------------
# Panel utama
# ----------------------------------------------------------------------
class WorkspacePanel(QWidget):
    # (DataFrame log asal, case id): dipakai halaman utama untuk membuka trace.
    case_requested = Signal(object, str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.workspace = Workspace()
        self.active_log_provider = None
        self.worker = None
        self._param_widgets = {}
        self._input_combos = {}
        self._last_params = {}  # action -> nilai parameter terakhir

        root = QHBoxLayout(self)
        root.setContentsMargins(12, 12, 12, 12)
        splitter = QSplitter(Qt.Orientation.Horizontal)
        splitter.addWidget(self._build_workspace_column())
        splitter.addWidget(self._build_actions_column())
        splitter.addWidget(self._build_view_column())
        splitter.setSizes([380, 380, 860])
        root.addWidget(splitter)
        self._refresh_actions()

    # ------------------------------------------------------------------
    def _build_workspace_column(self):
        box = QWidget()
        layout = QVBoxLayout(box)
        layout.setContentsMargins(0, 0, 6, 0)
        title = QLabel("Workspace")
        title.setObjectName("panelTitle")
        layout.addWidget(title)
        self.object_list = QListWidget()
        self.object_list.setWordWrap(True)
        self.object_list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.object_list.currentItemChanged.connect(self._on_object_selected)
        layout.addWidget(self.object_list, 1)

        self.add_log_button = QPushButton("Tambahkan log aktif")
        self.add_log_button.setToolTip("Simpan event log aktif (termasuk hasil filter) ke workspace.")
        self.add_log_button.clicked.connect(self._add_active_log)
        layout.addWidget(self.add_log_button)
        import_button = QPushButton("Impor PNML...")
        import_button.clicked.connect(self._import_pnml)
        layout.addWidget(import_button)
        self.compare_button = QPushButton("Bandingkan semua model")
        self.compare_button.setToolTip(
            "Tabel perbandingan semua Petri net: ukuran, soundness, dan 4 dimensi kualitas."
        )
        self.compare_button.clicked.connect(self.show_comparison)
        layout.addWidget(self.compare_button)
        self.export_button = QPushButton("Ekspor PNML...")
        self.export_button.clicked.connect(self._export_pnml)
        layout.addWidget(self.export_button)
        row = QHBoxLayout()
        self.rename_button = QPushButton("Ganti nama")
        self.rename_button.clicked.connect(self._rename)
        self.remove_button = QPushButton("Hapus")
        self.remove_button.clicked.connect(self._remove)
        row.addWidget(self.rename_button)
        row.addWidget(self.remove_button)
        layout.addLayout(row)
        self._update_object_buttons()
        return box

    def _build_actions_column(self):
        box = QWidget()
        layout = QVBoxLayout(box)
        layout.setContentsMargins(6, 0, 6, 0)
        title = QLabel("Actions")
        title.setObjectName("panelTitle")
        layout.addWidget(title)
        self.action_list = QListWidget()
        for action in ACTIONS:
            item = QListWidgetItem(f"{action.category}: {action.name}")
            item.setData(Qt.ItemDataRole.UserRole, action.key)
            self.action_list.addItem(item)
        self.action_list.currentItemChanged.connect(self._on_action_selected)
        layout.addWidget(self.action_list, 1)

        self.action_desc = QLabel("Pilih action untuk melihat input dan parameter.")
        self.action_desc.setWordWrap(True)
        layout.addWidget(self.action_desc)
        self.form_host = QWidget()
        self.form = QFormLayout(self.form_host)
        self.form.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.form_host)

        run_row = QHBoxLayout()
        self.run_button = QPushButton("Jalankan")
        self.run_button.setEnabled(False)
        self.run_button.clicked.connect(self._run_action)
        self.stop_button = QPushButton("Hentikan")
        self.stop_button.setEnabled(False)
        self.stop_button.clicked.connect(self._stop_action)
        run_row.addWidget(self.run_button)
        run_row.addWidget(self.stop_button)
        layout.addLayout(run_row)
        self.progress = QProgressBar()
        self.progress.setVisible(False)
        layout.addWidget(self.progress)
        self.action_status = QLabel("")
        self.action_status.setWordWrap(True)
        layout.addWidget(self.action_status)
        return box

    def _build_view_column(self):
        box = QWidget()
        layout = QVBoxLayout(box)
        layout.setContentsMargins(6, 0, 0, 0)
        self.view_title = QLabel("View")
        self.view_title.setObjectName("panelTitle")
        layout.addWidget(self.view_title)
        self.views = QStackedWidget()
        self.empty_view = QLabel(
            "Workspace masih kosong.\n\nImpor event log di halaman Event Logs (otomatis "
            "masuk ke sini), impor Petri net dari PNML, lalu jalankan action seperti di ProM."
        )
        self.empty_view.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty_view.setWordWrap(True)
        self.text_view = QTextBrowser()
        self.model_viewer = PetriNetViewer("Petri net")
        self.conformance_view = ConformanceView()
        self.conformance_view.case_requested.connect(self._on_case_requested)
        self.compare_view = QWidget()
        compare_layout = QVBoxLayout(self.compare_view)
        compare_layout.setContentsMargins(0, 0, 0, 0)
        self.compare_note = QLabel(
            "Kualitas terisi setelah dihitung di tab Process Discovery atau lewat action "
            "\"Evaluate model quality\"; soundness lewat discovery atau action Woflan."
        )
        self.compare_note.setWordWrap(True)
        compare_layout.addWidget(self.compare_note)
        self.compare_table = make_table()
        compare_layout.addWidget(self.compare_table, 1)
        compare_row = QHBoxLayout()
        compare_row.addStretch()
        compare_export = QPushButton("Ekspor perbandingan ke CSV")
        compare_export.clicked.connect(self._export_comparison)
        compare_row.addWidget(compare_export)
        compare_layout.addLayout(compare_row)
        for widget in (self.empty_view, self.text_view, self.model_viewer, self.conformance_view,
                       self.compare_view):
            self.views.addWidget(widget)
        layout.addWidget(self.views, 1)
        return box

    # ------------------------------------------------------------------
    # API untuk halaman lain
    # ------------------------------------------------------------------
    def set_active_log_provider(self, provider):
        """provider() -> (DataFrame, nama) log aktif saat ini, atau (None, None)."""
        self.active_log_provider = provider

    def add_log(self, dataframe, name, source=""):
        obj = self.workspace.add("log", name, {"dataframe": dataframe, "source": source},
                                 description=f"{dataframe[CASE_KEY].nunique():,} case, "
                                             f"{len(dataframe):,} event")
        self._append_object(obj, select=False)
        return obj

    def add_model(self, model, name=None, description=""):
        obj = self.workspace.add("model", name or model.get("algorithm", "Model"), model,
                                 description=description)
        self._append_object(obj, select=False)
        return obj

    # ------------------------------------------------------------------
    def _append_object(self, obj, select=True):
        item = QListWidgetItem(obj.label)
        item.setData(Qt.ItemDataRole.UserRole, obj.oid)
        item.setToolTip(obj.description or obj.name)
        self.object_list.addItem(item)
        if select or self.object_list.count() == 1:
            self.object_list.setCurrentItem(item)
        self._refresh_actions()
        self._update_object_buttons()

    def _selected_object(self):
        item = self.object_list.currentItem()
        return None if item is None else self.workspace.get(item.data(Qt.ItemDataRole.UserRole))

    def show_comparison(self):
        table = compare_models(self.workspace)
        if table.empty:
            QMessageBox.information(self, "Workspace", "Belum ada Petri net di workspace.")
            return
        self.object_list.blockSignals(True)
        self.object_list.setCurrentRow(-1)
        self.object_list.blockSignals(False)
        self._update_object_buttons()
        fill_table(self.compare_table, table)
        self.view_title.setText(f"View — Perbandingan {len(table)} model")
        self.views.setCurrentWidget(self.compare_view)

    def _export_comparison(self):
        df = self.compare_table.source_model.frame()
        if df.empty:
            return
        path, _ = QFileDialog.getSaveFileName(self, "Ekspor perbandingan", "perbandingan_model.csv",
                                              "CSV Files (*.csv)")
        if path:
            df.to_csv(path, index=False, encoding="utf-8-sig")

    def _update_object_buttons(self):
        obj = self._selected_object()
        self.export_button.setEnabled(obj is not None and obj.kind == "model")
        self.compare_button.setEnabled(bool(self.workspace.objects("model")))
        self.rename_button.setEnabled(obj is not None)
        self.remove_button.setEnabled(obj is not None)

    def _on_object_selected(self, *_):
        self._update_object_buttons()
        obj = self._selected_object()
        if obj is None:
            self.view_title.setText("View")
            self.views.setCurrentWidget(self.empty_view)
            return
        self.view_title.setText(f"View — {obj.label}")
        if obj.kind == "model":
            self.model_viewer.show_model(obj.data)
            self.views.setCurrentWidget(self.model_viewer)
        elif obj.kind == "conformance":
            self.conformance_view.show_result(obj.data)
            self.views.setCurrentWidget(self.conformance_view)
        else:
            self.text_view.setHtml(self._object_html(obj))
            self.views.setCurrentWidget(self.text_view)
        self._preselect_inputs(obj)

    def _object_html(self, obj):
        if obj.kind == "log":
            df = obj.data["dataframe"]
            return (
                f"<h3>{obj.name}</h3>"
                f"<p>Case: <b>{df[CASE_KEY].nunique():,}</b><br>"
                f"Event: <b>{len(df):,}</b><br>"
                f"Aktivitas: <b>{df[ACTIVITY_KEY].nunique():,}</b><br>"
                f"Sumber: {obj.data.get('source') or '-'}<br>"
                f"Ditambahkan: {obj.created:%Y-%m-%d %H:%M:%S}</p>"
                f"<p>Kolom: {', '.join(map(str, df.columns))}</p>"
            )
        if obj.kind == "soundness":
            return soundness_report_html(obj.data["net"], obj.data["soundness"],
                                         obj.data["model_name"])
        if obj.kind == "quality":
            rows = []
            for key in ("fitness", "precision", "generalization", "simplicity"):
                metric = obj.data.get(key, {})
                value = metric.get("value")
                shown = f"{value:.6f}" if value is not None else f"N/A ({metric.get('error')})"
                rows.append(f"<tr><td>{key.capitalize()}</td><td><b>{shown}</b></td></tr>")
            return (
                f"<h3>{obj.name}</h3><table cellpadding='6'>" + "".join(rows) + "</table>"
            )
        return f"<p>{obj.name}</p>"

    # ------------------------------------------------------------------
    # Actions
    # ------------------------------------------------------------------
    def _current_action(self):
        item = self.action_list.currentItem()
        if item is None:
            return None
        key = item.data(Qt.ItemDataRole.UserRole)
        return next(a for a in ACTIONS if a.key == key)

    def _refresh_actions(self):
        kinds = {o.kind for o in self.workspace.objects()}
        for row in range(self.action_list.count()):
            item = self.action_list.item(row)
            action = next(a for a in ACTIONS if a.key == item.data(Qt.ItemDataRole.UserRole))
            missing = [KIND_LABELS[k] for _, k in action.inputs if k not in kinds]
            enabled = not missing
            flags = item.flags()
            item.setForeground(Qt.GlobalColor.black if enabled else Qt.GlobalColor.gray)
            item.setToolTip(action.description if enabled
                            else "Butuh input: " + ", ".join(missing))
            item.setFlags(flags)
        self._on_action_selected()

    def _on_action_selected(self, *_):
        while self.form.rowCount():
            self.form.removeRow(0)
        self._param_widgets, self._input_combos = {}, {}
        action = self._current_action()
        if action is None:
            self.run_button.setEnabled(False)
            return
        self.action_desc.setText(f"<b>{action.name}</b><br>{action.description}")
        ready = True
        for slot, kind in action.inputs:
            combo = QComboBox()
            for obj in self.workspace.objects(kind):
                combo.addItem(obj.name, obj.oid)
            if combo.count() == 0:
                combo.addItem(f"(belum ada {KIND_LABELS[kind].lower()})", None)
                ready = False
            self._input_combos[slot] = combo
            self.form.addRow(f"Input {KIND_LABELS[kind].lower()}:", combo)
        for param in action.params:
            if param.kind == "int":
                widget = QSpinBox()
                widget.setRange(int(param.minimum), int(param.maximum))
                widget.setSingleStep(int(param.step) or 1)
                widget.setValue(int(param.default))
            else:
                widget = QDoubleSpinBox()
                widget.setDecimals(2)
                widget.setRange(param.minimum, param.maximum)
                widget.setSingleStep(param.step)
                widget.setValue(param.default)
            if param.help:
                widget.setToolTip(param.help)
            remembered = self._last_params.get(action.key, {}).get(param.key)
            if remembered is not None:
                widget.setValue(remembered)
            self._param_widgets[param.key] = widget
            self.form.addRow(param.label + ":", widget)
        self._preselect_inputs(self._selected_object())
        self.run_button.setEnabled(ready and self.worker is None)

    def _preselect_inputs(self, obj):
        if obj is None:
            return
        combo = self._input_combos.get(obj.kind)
        if combo is not None:
            index = combo.findData(obj.oid)
            if index >= 0:
                combo.setCurrentIndex(index)

    def _run_action(self):
        action = self._current_action()
        if action is None or self.worker is not None:
            return
        inputs = {}
        for slot, combo in self._input_combos.items():
            oid = combo.currentData()
            if oid is None:
                QMessageBox.warning(self, "Input belum lengkap", f"Input '{slot}' belum tersedia.")
                return
            inputs[slot] = self.workspace.get(oid)
        params = {key: w.value() for key, w in self._param_widgets.items()}
        self._last_params[action.key] = dict(params)

        self.run_button.setEnabled(False)
        self.stop_button.setEnabled(action.key == "alignments")
        self.progress.setVisible(True)
        self.progress.setRange(0, 0)
        self.action_status.setText(f"Menjalankan {action.name}...")
        self.worker = ActionWorker(action, inputs, params)
        self.worker.progress.connect(self._on_progress)
        self.worker.succeeded.connect(lambda outputs, i=inputs: self._on_action_done(outputs, i))
        self.worker.failed.connect(self._on_action_failed)
        self.worker.finished.connect(self._on_worker_finished)
        start_worker(self, self.worker)

    def _stop_action(self):
        if self.worker is not None:
            self.worker.stop_requested = True
            self.action_status.setText("Menghentikan setelah varian yang sedang diproses...")

    def _on_progress(self, done, total):
        self.progress.setRange(0, max(total, 1))
        self.progress.setValue(done)
        self.action_status.setText(f"Alignment varian {done:,} dari {total:,}...")

    def _on_action_done(self, outputs, inputs):
        created = add_outputs(self.workspace, outputs, inputs)
        for obj in created:
            self._append_object(obj, select=True)
        names = ", ".join(o.name for o in created)
        self.action_status.setText(f"Selesai. Hasil ditambahkan ke workspace: {names}")

    def _on_action_failed(self, message):
        self.action_status.setText(f"<span style='color:#C53030'>Gagal: {message}</span>")

    def _on_worker_finished(self):
        self.worker = None
        self.progress.setVisible(False)
        self.stop_button.setEnabled(False)
        self._on_action_selected()

    def _on_case_requested(self, case_id):
        obj = self._selected_object()
        if obj is None:
            return
        for parent_id in obj.parents:
            try:
                parent = self.workspace.get(parent_id)
            except KeyError:
                continue
            if parent.kind == "log":
                self.case_requested.emit(parent.data["dataframe"], case_id)
                return
        QMessageBox.information(self, "Workspace", "Log asal hasil ini sudah dihapus dari workspace.")

    # ------------------------------------------------------------------
    # Tombol workspace
    # ------------------------------------------------------------------
    def _add_active_log(self):
        if self.active_log_provider is None:
            return
        df, name = self.active_log_provider()
        if df is None:
            QMessageBox.information(self, "Workspace", "Belum ada event log aktif.")
            return
        obj = self.add_log(df, name, source="log aktif aplikasi")
        self.object_list.setCurrentRow(self.object_list.count() - 1)
        return obj

    def _import_pnml(self):
        path, _ = QFileDialog.getOpenFileName(self, "Impor Petri net", "", "PNML Files (*.pnml)")
        if not path:
            return
        try:
            model = import_pnml(path)
        except Exception as error:
            QMessageBox.critical(self, "Impor PNML gagal", f"{type(error).__name__}: {error}")
            return
        obj = self.workspace.add("model", model["algorithm"].replace("PNML: ", ""), model,
                                 description="; ".join(model["notes"]) or "Diimpor dari PNML")
        self._append_object(obj, select=True)
        if model["notes"]:
            QMessageBox.information(self, "Impor PNML", "\n".join(model["notes"]))

    def _export_pnml(self):
        obj = self._selected_object()
        if obj is None or obj.kind != "model":
            return
        safe = "".join(ch if ch.isalnum() or ch in " -_" else "_" for ch in obj.name).strip()
        path, _ = QFileDialog.getSaveFileName(self, "Ekspor Petri net", f"{safe}.pnml",
                                              "PNML Files (*.pnml)")
        if not path:
            return
        try:
            saved = export_pnml(obj.data["net"], obj.data["initial_marking"],
                                obj.data["final_marking"], path)
        except Exception as error:
            QMessageBox.critical(self, "Ekspor PNML gagal", f"{type(error).__name__}: {error}")
            return
        self.action_status.setText(f"PNML disimpan: {saved}")

    def _rename(self):
        obj = self._selected_object()
        if obj is None:
            return
        name, ok = QInputDialog.getText(self, "Ganti nama", "Nama baru:", text=obj.name)
        if ok and name.strip():
            self.workspace.rename(obj.oid, name)
            self.object_list.currentItem().setText(obj.label)
            self._on_action_selected()

    def _remove(self):
        obj = self._selected_object()
        if obj is None:
            return
        self.workspace.remove(obj.oid)
        self.object_list.takeItem(self.object_list.currentRow())
        self._refresh_actions()
        if self.object_list.count() == 0:
            self._on_object_selected()
