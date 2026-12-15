"""
Widget viewer Petri net (F10) — Annis.

Satu komponen yang sama dipasang di halaman Alpha Miner dan Inductive Miner.
Viewer menerima hasil discovery (dict berisi net, initial_marking,
final_marking, algorithm) lalu menggambarnya lewat modules.petri_net_viz
tanpa menjalankan discovery ulang.

Fitur: render di background thread, zoom in/out (tombol atau Ctrl + scroll),
fit to view, ukuran 100%, geser dengan drag, serta ekspor PNG dan SVG.
"""

from pathlib import Path

from PySide6.QtCore import QByteArray, QThread, Qt, Signal
from PySide6.QtGui import QPainter
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtSvgWidgets import QGraphicsSvgItem
from PySide6.QtWidgets import (
    QApplication,
    QFileDialog,
    QFrame,
    QGraphicsScene,
    QGraphicsView,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from modules.qt_workers import start_worker
from modules.petri_net_viz import export_petri_net, render_petri_net

ZOOM_STEP = 1.25
MIN_SCALE = 0.05
MAX_SCALE = 8.0

LEGEND_TEXT = (
    "Notasi: lingkaran = place · kotak berlabel = transition (aktivitas) · "
    "kotak hitam = transisi τ (silent) · panah = arc · "
    "● = token initial marking · ■ = final marking"
)


class PetriRenderWorker(QThread):
    """Render SVG di background agar GUI tidak membeku."""

    succeeded = Signal(int, object)
    failed = Signal(int, str)

    def __init__(self, request_id, net, initial_marking, final_marking):
        super().__init__()
        self.request_id = request_id
        self.net = net
        self.initial_marking = initial_marking
        self.final_marking = final_marking

    def run(self):
        try:
            rendered = render_petri_net(
                self.net, self.initial_marking, self.final_marking, fmt="svg"
            )
            self.succeeded.emit(self.request_id, rendered)
        except Exception as error:
            self.failed.emit(self.request_id, f"{type(error).__name__}: {error}")


class ZoomableGraphicsView(QGraphicsView):
    """QGraphicsView dengan zoom Ctrl + scroll dan geser dengan drag."""

    zoom_changed = Signal(float)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)
        self.setDragMode(QGraphicsView.DragMode.ScrollHandDrag)
        self.setTransformationAnchor(QGraphicsView.ViewportAnchor.AnchorUnderMouse)
        self.setResizeAnchor(QGraphicsView.ViewportAnchor.AnchorViewCenter)
        self.setBackgroundBrush(Qt.GlobalColor.white)

    def current_scale(self):
        return self.transform().m11()

    def zoom_by(self, factor):
        target = self.current_scale() * factor
        if target < MIN_SCALE or target > MAX_SCALE:
            return
        self.scale(factor, factor)
        self.zoom_changed.emit(self.current_scale())

    def reset_zoom(self):
        self.resetTransform()
        self.zoom_changed.emit(1.0)

    def fit(self):
        rect = self.scene().itemsBoundingRect() if self.scene() else None
        if rect is None or rect.isEmpty():
            return
        self.fitInView(rect.adjusted(-10, -10, 10, 10), Qt.AspectRatioMode.KeepAspectRatio)
        self.zoom_changed.emit(self.current_scale())

    def wheelEvent(self, event):
        if event.modifiers() & Qt.KeyboardModifier.ControlModifier:
            self.zoom_by(ZOOM_STEP if event.angleDelta().y() > 0 else 1 / ZOOM_STEP)
            event.accept()
        else:
            super().wheelEvent(event)


class PetriNetViewer(QFrame):
    """Panel visualisasi Petri net yang dapat dipakai ulang oleh kedua algoritma."""

    def __init__(self, title="Visualisasi Petri Net", parent=None):
        super().__init__(parent)
        self.setObjectName("panel")
        self._model = None          # hasil discovery yang sedang digambar
        self._svg_bytes = None
        self._renderer = None
        self._worker = None
        self._request_id = 0

        layout = QVBoxLayout(self)
        layout.setContentsMargins(9, 8, 9, 9)
        layout.setSpacing(7)

        heading = QLabel(title)
        heading.setObjectName("panelTitle")
        layout.addWidget(heading)

        toolbar = QHBoxLayout()
        self.zoom_in_button = QPushButton("Zoom In")
        self.zoom_out_button = QPushButton("Zoom Out")
        self.fit_button = QPushButton("Fit")
        self.actual_button = QPushButton("100%")
        self.export_png_button = QPushButton("Export PNG")
        self.export_svg_button = QPushButton("Export SVG")
        self.zoom_label = QLabel("Zoom: -")
        self.zoom_label.setStyleSheet("color: #4A5568; background: transparent;")

        self.zoom_in_button.clicked.connect(lambda: self.view.zoom_by(ZOOM_STEP))
        self.zoom_out_button.clicked.connect(lambda: self.view.zoom_by(1 / ZOOM_STEP))
        self.fit_button.clicked.connect(lambda: self.view.fit())
        self.actual_button.clicked.connect(lambda: self.view.reset_zoom())
        self.export_png_button.clicked.connect(lambda: self.export_image("png"))
        self.export_svg_button.clicked.connect(lambda: self.export_image("svg"))

        for button in (
            self.zoom_in_button, self.zoom_out_button, self.fit_button,
            self.actual_button, self.export_png_button, self.export_svg_button,
        ):
            toolbar.addWidget(button)
        toolbar.addStretch()
        toolbar.addWidget(self.zoom_label)
        layout.addLayout(toolbar)

        self.status_label = QLabel("Belum ada model. Jalankan discovery terlebih dahulu.")
        self.status_label.setWordWrap(True)
        self.status_label.setStyleSheet("color: #718096; background: transparent;")
        layout.addWidget(self.status_label)

        self.scene = QGraphicsScene(self)
        self.view = ZoomableGraphicsView()
        self.view.setScene(self.scene)
        self.view.setMinimumHeight(480)
        self.view.zoom_changed.connect(
            lambda scale: self.zoom_label.setText(f"Zoom: {scale * 100:.0f}%")
        )
        layout.addWidget(self.view, 1)

        self.info_label = QLabel("")
        self.info_label.setWordWrap(True)
        self.info_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.info_label.setStyleSheet("color: #354252; background: transparent;")
        layout.addWidget(self.info_label)

        legend = QLabel(LEGEND_TEXT + "\nCtrl + scroll untuk zoom, drag untuk menggeser gambar.")
        legend.setWordWrap(True)
        legend.setStyleSheet("color: #718096; font-style: italic; background: transparent;")
        layout.addWidget(legend)

        self._set_controls_enabled(False)

    # ------------------------------------------------------------------
    def _set_controls_enabled(self, enabled):
        for button in (
            self.zoom_in_button, self.zoom_out_button, self.fit_button,
            self.actual_button, self.export_png_button, self.export_svg_button,
        ):
            button.setEnabled(enabled)

    def _clear_scene(self):
        self.scene.clear()
        self._renderer = None
        self._svg_bytes = None
        self.view.resetTransform()
        self.zoom_label.setText("Zoom: -")

    def clear(self, message="Belum ada model. Jalankan discovery terlebih dahulu."):
        """Kosongkan gambar (dipanggil saat discovery baru dimulai, gagal, atau dataset diganti)."""
        self._request_id += 1      # hasil render lama yang masih berjalan diabaikan
        self._model = None
        self._clear_scene()
        self._set_controls_enabled(False)
        self.info_label.setText("")
        self.status_label.setText(message)

    def show_model(self, discovery):
        """Gambar model dari dict hasil discovery (net, initial_marking, final_marking, algorithm)."""
        self.clear("Merender Petri net dengan PM4Py + Graphviz...")
        self._model = discovery
        self._request_id += 1
        request_id = self._request_id

        self._worker = PetriRenderWorker(
            request_id,
            discovery.get("net"),
            discovery.get("initial_marking"),
            discovery.get("final_marking"),
        )
        self._worker.succeeded.connect(self._on_rendered)
        self._worker.failed.connect(self._on_render_failed)
        start_worker(self, self._worker)

    def _on_rendered(self, request_id, rendered):
        if request_id != self._request_id or self._model is None:
            return  # model sudah diganti; jangan tampilkan gambar lama
        renderer = QSvgRenderer(QByteArray(rendered["content"]))
        if not renderer.isValid():
            self._on_render_failed(request_id, "SVG hasil Graphviz tidak valid.")
            return

        self._clear_scene()
        self._renderer = renderer
        self._svg_bytes = rendered["content"]
        item = QGraphicsSvgItem()
        item.setSharedRenderer(renderer)
        self.scene.addItem(item)
        self.scene.setSceneRect(item.boundingRect())
        self.view.fit()

        summary = rendered["summary"]
        algorithm = self._model.get("algorithm", "Model")
        self.info_label.setText(
            f"{algorithm}: {summary['places']} place, {summary['transitions']} transition "
            f"({summary['visible_transitions']} berlabel, {summary['silent_transitions']} τ), "
            f"{summary['arcs']} arc.\n"
            f"Initial marking: {summary['initial_marking']}   |   "
            f"Final marking: {summary['final_marking']}"
        )
        self.status_label.setText(
            f"Petri net {algorithm} berhasil dirender "
            f"(waktu render {rendered['render_time']:.2f} detik, tidak termasuk waktu discovery)."
        )
        self._set_controls_enabled(True)

    def _on_render_failed(self, request_id, message):
        if request_id != self._request_id:
            return
        self._clear_scene()
        self._set_controls_enabled(False)
        self.info_label.setText("")
        self.status_label.setText(f"Visualisasi gagal: {message}")

    def export_image(self, fmt):
        if self._model is None or self._svg_bytes is None:
            QMessageBox.warning(self, "Belum Ada Model", "Belum ada Petri net yang dapat diekspor.")
            return

        algorithm = str(self._model.get("algorithm", "petri_net")).lower().replace(" ", "_")
        file_path, _ = QFileDialog.getSaveFileName(
            self,
            f"Simpan Petri Net ({fmt.upper()})",
            str(Path.cwd() / f"petri_net_{algorithm}.{fmt}"),
            f"{fmt.upper()} Files (*.{fmt})",
        )
        if not file_path:
            return
        if not file_path.lower().endswith(f".{fmt}"):
            file_path += f".{fmt}"

        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            saved = export_petri_net(
                self._model["net"],
                self._model["initial_marking"],
                self._model["final_marking"],
                file_path,
            )
        except Exception as error:
            QApplication.restoreOverrideCursor()
            QMessageBox.critical(self, "Ekspor Gagal", f"{type(error).__name__}: {error}")
            return
        QApplication.restoreOverrideCursor()
        QMessageBox.information(self, "Ekspor Berhasil", f"Petri net disimpan ke:\n{saved}")
