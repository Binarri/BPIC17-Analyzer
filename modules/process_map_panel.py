"""
Panel Process Map interaktif (ala Disco).

Slider % aktivitas dan % path menyederhanakan peta; pilihan metrik frekuensi
(absolut / case) atau performa (mean / median / total / max). Peta dihitung
dan dirender di background thread setiap kali pengaturan berubah (dengan
jeda singkat agar tidak merender berulang saat slider digeser). Gambar dapat
di-zoom, di-fit, digeser, dan diekspor ke PNG/SVG.
"""

from pathlib import Path

from PySide6.QtCore import QByteArray, Qt, QThread, QTimer, Signal
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtSvgWidgets import QGraphicsSvgItem
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QFileDialog,
    QFrame,
    QGraphicsScene,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QSlider,
    QVBoxLayout,
    QWidget,
)

from modules.qt_workers import start_worker
from modules.petri_net_viewer import ZOOM_STEP, ZoomableGraphicsView
from modules.process_map import METRICS, build_process_map, render_process_map_svg

RENDER_DELAY_MS = 350


class ProcessMapWorker(QThread):
    succeeded = Signal(int, object, object)
    failed = Signal(int, str)

    def __init__(self, request_id, dataframe, activities_pct, paths_pct, metric):
        super().__init__()
        self.args = (request_id, dataframe, activities_pct, paths_pct, metric)

    def run(self):
        request_id, df, acts, paths, metric = self.args
        try:
            process_map = build_process_map(df, acts, paths, metric)
            svg = render_process_map_svg(process_map, "svg")
            self.succeeded.emit(request_id, process_map, svg)
        except Exception as error:
            self.failed.emit(request_id, f"{type(error).__name__}: {error}")


def _slider(value):
    slider = QSlider(Qt.Orientation.Horizontal)
    slider.setRange(0, 100)
    slider.setValue(value)
    slider.setTickInterval(10)
    slider.setTickPosition(QSlider.TickPosition.TicksBelow)
    return slider


class ProcessMapPanel(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.dataframe = None
        self.process_map = None
        self._svg = None
        self._worker = None
        self._request_id = 0
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self.render)

        root = QVBoxLayout(self)
        root.setContentsMargins(18, 16, 18, 16)
        root.setSpacing(10)

        controls = QFrame()
        controls.setObjectName("panel")
        grid = QGridLayout(controls)
        grid.addWidget(QLabel("Metrik:"), 0, 0)
        self.metric_combo = QComboBox()
        for key, label in METRICS.items():
            self.metric_combo.addItem(label, key)
        self.metric_combo.currentIndexChanged.connect(self.schedule_render)
        grid.addWidget(self.metric_combo, 0, 1)

        self.act_slider = _slider(100)
        self.path_slider = _slider(100)
        self.act_label = QLabel()
        self.path_label = QLabel()
        for slider in (self.act_slider, self.path_slider):
            slider.valueChanged.connect(self._update_slider_labels)
            slider.valueChanged.connect(self.schedule_render)
        grid.addWidget(QLabel("Aktivitas:"), 1, 0)
        grid.addWidget(self.act_slider, 1, 1)
        grid.addWidget(self.act_label, 1, 2)
        grid.addWidget(QLabel("Path:"), 2, 0)
        grid.addWidget(self.path_slider, 2, 1)
        grid.addWidget(self.path_label, 2, 2)
        grid.setColumnStretch(1, 1)
        root.addWidget(controls)

        toolbar = QHBoxLayout()
        self.zoom_in_btn = QPushButton("Zoom In")
        self.zoom_out_btn = QPushButton("Zoom Out")
        self.fit_btn = QPushButton("Fit")
        self.png_btn = QPushButton("Export PNG")
        self.svg_btn = QPushButton("Export SVG")
        self.zoom_in_btn.clicked.connect(lambda: self.view.zoom_by(ZOOM_STEP))
        self.zoom_out_btn.clicked.connect(lambda: self.view.zoom_by(1 / ZOOM_STEP))
        self.fit_btn.clicked.connect(lambda: self.view.fit())
        self.png_btn.clicked.connect(lambda: self.export("png"))
        self.svg_btn.clicked.connect(lambda: self.export("svg"))
        for b in (self.zoom_in_btn, self.zoom_out_btn, self.fit_btn, self.png_btn, self.svg_btn):
            toolbar.addWidget(b)
        toolbar.addStretch()
        self.info_label = QLabel("Impor event log terlebih dahulu.")
        self.info_label.setStyleSheet("color:#475569; background:transparent;")
        toolbar.addWidget(self.info_label)
        root.addLayout(toolbar)

        self.scene = QGraphicsScene(self)
        self.view = ZoomableGraphicsView()
        self.view.setScene(self.scene)
        root.addWidget(self.view, 1)

        hint = QLabel(
            "Warna node = nilai aktivitas, tebal panah = nilai perpindahan. ▶ Start / ■ End menunjukkan "
            "berapa case diawali/diakhiri aktivitas tersebut. Mode performa: label panah = waktu antar "
            "aktivitas. Ctrl + scroll untuk zoom, drag untuk menggeser."
        )
        hint.setWordWrap(True)
        hint.setStyleSheet("color:#64748B; font-style:italic; background:transparent;")
        root.addWidget(hint)

        self._update_slider_labels()
        self._set_enabled(False)

    # ------------------------------------------------------------------
    def _set_enabled(self, enabled):
        for w in (self.metric_combo, self.act_slider, self.path_slider):
            w.setEnabled(self.dataframe is not None)
        for b in (self.zoom_in_btn, self.zoom_out_btn, self.fit_btn, self.png_btn, self.svg_btn):
            b.setEnabled(enabled)

    def _update_slider_labels(self):
        self.act_label.setText(f"{self.act_slider.value()}%")
        self.path_label.setText(f"{self.path_slider.value()}%")

    def set_log(self, dataframe):
        """Log aktif berubah (impor baru atau filter): gambar ulang dengan pengaturan sekarang."""
        self.dataframe = dataframe
        self.process_map, self._svg = None, None
        self.scene.clear()
        self._set_enabled(False)
        if dataframe is None:
            self.info_label.setText("Impor event log terlebih dahulu.")
            return
        self.schedule_render()

    def schedule_render(self, *_):
        if self.dataframe is not None:
            self._timer.start(RENDER_DELAY_MS)

    def render(self):
        if self.dataframe is None:
            return
        self._request_id += 1
        self.info_label.setText("Menghitung peta proses...")
        self._worker = ProcessMapWorker(
            self._request_id, self.dataframe, self.act_slider.value(),
            self.path_slider.value(), self.metric_combo.currentData(),
        )
        self._worker.succeeded.connect(self._on_rendered)
        self._worker.failed.connect(self._on_failed)
        start_worker(self, self._worker)

    def _on_rendered(self, request_id, process_map, svg):
        if request_id != self._request_id:
            return  # pengaturan sudah berubah; abaikan hasil lama
        renderer = QSvgRenderer(QByteArray(svg))
        if not renderer.isValid():
            self._on_failed(request_id, "SVG peta proses tidak valid.")
            return
        first = self.process_map is None
        self.process_map, self._svg = process_map, svg
        self.scene.clear()
        item = QGraphicsSvgItem()
        item.setSharedRenderer(renderer)
        self._renderer = renderer
        self.scene.addItem(item)
        self.scene.setSceneRect(item.boundingRect())
        if first:
            self.view.fit()
        pm = process_map
        self.info_label.setText(
            f"{pm['shown_activities']} dari {pm['total_activities']} aktivitas, "
            f"{pm['shown_paths']} dari {pm['total_paths']} path — {METRICS[pm['metric']]}"
        )
        self._set_enabled(True)

    def _on_failed(self, request_id, message):
        if request_id != self._request_id:
            return
        self.scene.clear()
        self.process_map, self._svg = None, None
        self._set_enabled(False)
        self.info_label.setText(f"Peta proses gagal: {message}")

    def export(self, fmt):
        if self.process_map is None:
            return
        path, _ = QFileDialog.getSaveFileName(
            self, f"Simpan Peta Proses ({fmt.upper()})",
            str(Path.cwd() / f"process_map.{fmt}"), f"{fmt.upper()} Files (*.{fmt})",
        )
        if not path:
            return
        if not path.lower().endswith(f".{fmt}"):
            path += f".{fmt}"
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            content = self._svg if fmt == "svg" else render_process_map_svg(self.process_map, "png")
            Path(path).write_bytes(content)
        except Exception as error:
            QApplication.restoreOverrideCursor()
            QMessageBox.critical(self, "Ekspor Gagal", f"{type(error).__name__}: {error}")
            return
        QApplication.restoreOverrideCursor()
        QMessageBox.information(self, "Ekspor Berhasil", f"Peta proses disimpan ke:\n{path}")
