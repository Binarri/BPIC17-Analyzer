"""
Tabel data event log aktif (ikut filter), dipakai di tab Events halaman Statistics.

Model membaca langsung dari DataFrame dan hanya memformat sel yang terlihat,
sehingga ratusan ribu event tetap ringan. Timestamp ditampilkan pada zona
waktu asli log (bila terdeteksi saat impor), lengkap dengan offset-nya.
"""

import pandas as pd
from PySide6.QtCore import QAbstractTableModel, QModelIndex, Qt
from PySide6.QtWidgets import (
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QTableView,
    QVBoxLayout,
    QWidget,
)

from modules.timezones import UTC, tzinfo_for

CASE = "case:concept:name"
ACTIVITY = "concept:name"
TIMESTAMP = "time:timestamp"
LEADING_COLUMNS = [CASE, ACTIVITY, TIMESTAMP, "lifecycle:transition", "org:resource"]


def event_columns(df):
    """Kolom yang ditampilkan: kolom utama dulu, lalu atribut lain (tanpa kolom internal '_')."""
    leading = [c for c in LEADING_COLUMNS if c in df.columns]
    others = [c for c in df.columns if c not in leading and not str(c).startswith("_")]
    return leading + others


def format_value(value, zone=UTC):
    if value is None or (not isinstance(value, (list, dict)) and pd.isna(value)):
        return ""
    if isinstance(value, pd.Timestamp):
        if value.tzinfo is not None:
            value = value.tz_convert(tzinfo_for(zone))
            text = value.strftime("%Y-%m-%d %H:%M:%S.%f")[:-3]
            offset = value.strftime("%z")
            return f"{text}{offset[:3]}:{offset[3:]}" if offset else text
        return value.strftime("%Y-%m-%d %H:%M:%S.%f")[:-3]
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value)


class EventTableModel(QAbstractTableModel):
    def __init__(self, parent=None):
        super().__init__(parent)
        self._df = pd.DataFrame()
        self._columns = []
        self._zone = UTC

    def set_frame(self, df, zone=UTC):
        self.beginResetModel()
        self._df = df if df is not None else pd.DataFrame()
        self._columns = event_columns(self._df) if not self._df.empty else []
        self._zone = zone or UTC
        self.endResetModel()

    def rowCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self._df)

    def columnCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self._columns)

    def data(self, index, role=Qt.ItemDataRole.DisplayRole):
        if not index.isValid() or role != Qt.ItemDataRole.DisplayRole:
            return None
        column = self._columns[index.column()]
        return format_value(self._df[column].iat[index.row()], self._zone)

    def headerData(self, section, orientation, role=Qt.ItemDataRole.DisplayRole):
        if role != Qt.ItemDataRole.DisplayRole:
            return None
        if orientation == Qt.Orientation.Horizontal:
            column = self._columns[section]
            if column == TIMESTAMP:
                return f"{column} ({self._zone})"
            return column
        return str(section + 1)


class EventTableWidget(QWidget):
    """Label ringkasan + kotak cari Case ID + tabel event."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._df = None
        self._zone = UTC
        layout = QVBoxLayout(self)
        top = QHBoxLayout()
        self.info_label = QLabel("Impor event log terlebih dahulu.")
        self.info_label.setStyleSheet("color:#334155; font-weight:bold; background:transparent;")
        top.addWidget(self.info_label, 1)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Cari Case ID (persis)...")
        self.search.setMaximumWidth(260)
        self.search.textChanged.connect(self._apply_search)
        top.addWidget(self.search)
        layout.addLayout(top)

        self.model = EventTableModel(self)
        self.view = QTableView()
        self.view.setModel(self.model)
        self.view.setAlternatingRowColors(True)
        self.view.setSelectionBehavior(QTableView.SelectionBehavior.SelectRows)
        self.view.verticalHeader().setDefaultSectionSize(24)
        self.view.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        self.view.horizontalHeader().setDefaultSectionSize(170)
        self.view.horizontalHeader().setStretchLastSection(True)
        layout.addWidget(self.view, 1)

    def set_log(self, df, zone=None):
        self._df = df
        self._zone = zone or UTC
        self.search.blockSignals(True)
        self.search.clear()
        self.search.blockSignals(False)
        self._show(df)

    def _show(self, df):
        self.model.set_frame(df, self._zone)
        if df is None or df.empty:
            self.info_label.setText("Impor event log terlebih dahulu." if df is None else "Tidak ada event.")
            return
        total_events = len(self._df) if self._df is not None else len(df)
        shown = "" if len(df) == total_events else f" (ditampilkan {len(df):,} event dari pencarian)"
        self.info_label.setText(
            f"{total_events:,} event · {self._df[CASE].nunique():,} case · "
            f"{self._df[ACTIVITY].nunique():,} aktivitas unik · zona waktu: {self._zone}{shown}"
        )

    def _apply_search(self, text):
        if self._df is None:
            return
        text = text.strip()
        if not text:
            self._show(self._df)
            return
        self._show(self._df[self._df[CASE].astype(str) == text])
