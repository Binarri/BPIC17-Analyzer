"""
Dialog pemetaan kolom CSV (ala Disco).

Menampilkan pratinjau beberapa baris CSV, lalu pengguna memilih kolom untuk
Case ID, Activity, Timestamp (wajib) serta Resource dan Lifecycle (opsional).
Pemetaan awal ditebak dari nama kolom dan dapat diubah. Pratinjau timestamp
memperlihatkan berapa baris contoh yang berhasil dibaca sebelum impor.
"""

import pandas as pd
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
)

from modules.csv_import import REQUIRED_ROLES, ROLES, guess_mapping, read_csv_file

PREVIEW_ROWS = 200
NONE_OPTION = "(tidak dipakai)"
PICK_OPTION = "(pilih kolom)"
ROLE_LABELS = {
    "case": "Case ID *",
    "activity": "Activity *",
    "timestamp": "Timestamp *",
    "resource": "Resource",
    "lifecycle": "Lifecycle",
}
SEPARATORS = [("Otomatis", None), ("Koma ( , )", ","), ("Titik koma ( ; )", ";"), ("Tab", "\t"), ("Pipa ( | )", "|")]


class CsvMappingDialog(QDialog):
    def __init__(self, file_path, parent=None):
        super().__init__(parent)
        self.file_path = file_path
        self.setWindowTitle("Impor CSV — Pemetaan Kolom")
        self.resize(980, 640)
        self.preview_df = None
        self.separator = None

        layout = QVBoxLayout(self)
        intro = QLabel(
            "Pilih kolom yang berperan sebagai Case ID, Activity, dan Timestamp (wajib). "
            "Kolom lain tetap disimpan sebagai atribut event dan dapat dipakai di filter."
        )
        intro.setWordWrap(True)
        layout.addWidget(intro)

        sep_row = QHBoxLayout()
        sep_row.addWidget(QLabel("Pemisah kolom:"))
        self.sep_combo = QComboBox()
        for label, _ in SEPARATORS:
            self.sep_combo.addItem(label)
        self.sep_combo.currentIndexChanged.connect(self.load_preview)
        sep_row.addWidget(self.sep_combo)
        sep_row.addStretch()
        layout.addLayout(sep_row)

        self.table = QTableWidget()
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.setAlternatingRowColors(True)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        self.table.setMinimumHeight(240)
        layout.addWidget(self.table, 1)

        form = QFormLayout()
        self.role_combos = {}
        for role in ROLES:
            combo = QComboBox()
            combo.currentIndexChanged.connect(self.update_checks)
            self.role_combos[role] = combo
            form.addRow(ROLE_LABELS[role] + ":", combo)

        self.format_edit = QLineEdit()
        self.format_edit.setPlaceholderText("Kosongkan untuk deteksi otomatis, contoh: %d-%m-%Y %H:%M")
        self.format_edit.textChanged.connect(self.update_checks)
        form.addRow("Format timestamp:", self.format_edit)
        self.dayfirst_check = QCheckBox("Tanggal ditulis hari dulu (31/12/2026)")
        self.dayfirst_check.toggled.connect(self.update_checks)
        form.addRow("", self.dayfirst_check)
        layout.addLayout(form)

        self.check_label = QLabel("")
        self.check_label.setWordWrap(True)
        layout.addWidget(self.check_label)

        self.buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        self.buttons.button(QDialogButtonBox.StandardButton.Ok).setText("Impor")
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        layout.addWidget(self.buttons)

        self.load_preview()

    # ------------------------------------------------------------------
    def load_preview(self):
        chosen_sep = SEPARATORS[self.sep_combo.currentIndex()][1]
        try:
            df, sep = read_csv_file(self.file_path, separator=chosen_sep, nrows=PREVIEW_ROWS)
        except Exception as error:
            self.preview_df = None
            self.table.clear()
            self.check_label.setText(f"<span style='color:#C53030'>Gagal membaca CSV: {error}</span>")
            self.buttons.button(QDialogButtonBox.StandardButton.Ok).setEnabled(False)
            return

        self.preview_df, self.separator = df, sep
        self.table.setColumnCount(len(df.columns))
        self.table.setHorizontalHeaderLabels([str(c) for c in df.columns])
        shown = df.head(30)
        self.table.setRowCount(len(shown))
        for r, row in enumerate(shown.itertuples(index=False)):
            for c, value in enumerate(row):
                self.table.setItem(r, c, QTableWidgetItem("" if pd.isna(value) else str(value)))

        guess = guess_mapping(df.columns)
        for role, combo in self.role_combos.items():
            combo.blockSignals(True)
            combo.clear()
            combo.addItem(PICK_OPTION if role in REQUIRED_ROLES else NONE_OPTION)
            combo.addItems([str(c) for c in df.columns])
            if guess.get(role):
                combo.setCurrentText(str(guess[role]))
            combo.blockSignals(False)
        self.update_checks()

    def mapping(self):
        result = {}
        for role, combo in self.role_combos.items():
            text = combo.currentText()
            result[role] = None if (not text or text in (NONE_OPTION, PICK_OPTION)) else text
        return result

    def timestamp_format(self):
        return self.format_edit.text().strip() or None

    def dayfirst(self):
        return self.dayfirst_check.isChecked()

    def update_checks(self):
        ok_button = self.buttons.button(QDialogButtonBox.StandardButton.Ok)
        if self.preview_df is None:
            ok_button.setEnabled(False)
            return
        mapping = self.mapping()
        problems = []
        missing = [ROLE_LABELS[r].rstrip(" *") for r in REQUIRED_ROLES if not mapping.get(r)]
        if missing:
            problems.append("Kolom wajib belum dipilih: " + ", ".join(missing))
        chosen = [v for v in mapping.values() if v]
        dup = sorted({c for c in chosen if chosen.count(c) > 1})
        if dup:
            problems.append("Kolom dipakai lebih dari satu peran: " + ", ".join(dup))

        ts_info = ""
        ts_col = mapping.get("timestamp")
        if ts_col and ts_col in self.preview_df.columns:
            sample = self.preview_df[ts_col]
            fmt = self.timestamp_format()
            parsed = pd.to_datetime(
                sample, format=fmt, errors="coerce", utc=True,
                dayfirst=self.dayfirst() if not fmt else False,
            )
            ok = int(parsed.notna().sum())
            total = int(sample.notna().sum())
            first = parsed.dropna()
            example = first.iloc[0].strftime("%Y-%m-%d %H:%M:%S") if not first.empty else "-"
            ts_info = (
                f"Timestamp terbaca pada {ok:,} dari {total:,} baris pratinjau "
                f"(contoh hasil: {example})."
            )
            if ok == 0:
                problems.append("Timestamp pratinjau tidak ada yang terbaca; isi format timestamp.")

        if problems:
            self.check_label.setText(
                "<span style='color:#C53030'>" + "<br>".join(problems) + "</span>"
                + (f"<br>{ts_info}" if ts_info else "")
            )
        else:
            self.check_label.setText(f"<span style='color:#2F855A'>Pemetaan valid.</span> {ts_info}")
        ok_button.setEnabled(not problems)
