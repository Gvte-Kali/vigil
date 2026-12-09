"""Browse saved index metadata without reopening the source."""

import sqlite3

from PySide6.QtWidgets import (QComboBox, QDialog, QHBoxLayout, QLabel, QLineEdit, QPlainTextEdit,
                               QPushButton, QVBoxLayout)

from . import source_index
from .workflows import display_path


class IndexBrowser(QDialog):
    PAGE = 100

    def __init__(self, workspace, case_id):
        super().__init__(workspace)
        self.workspace = workspace
        self.case_id = case_id
        self.tr_pair = workspace.tr_pair
        self.offset = 0
        self.bounds = (None, None)
        self.setWindowTitle(self.tr_pair("Fichiers inventoriés", "Indexed files"))
        self.resize(760, 500)
        layout = QVBoxLayout(self)
        self.snapshots = QComboBox()
        self.snapshots.setAccessibleName(self.tr_pair("Inventaire", "Inventory"))
        for row in source_index.list_snapshots(workspace.database_path, case_id):
            self.snapshots.addItem(f'{row["created_at"]} · {row["status"]} · {row["snapshot_id"]}', row)
        layout.addWidget(self.snapshots)
        filters = QHBoxLayout()
        layout.addLayout(filters)
        self.minimum = QLineEdit()
        self.maximum = QLineEdit()
        for field, fr, en in ((self.minimum, "Taille min. (octets)", "Min. size (bytes)"),
                              (self.maximum, "Taille max. (octets)", "Max. size (bytes)")):
            field.setAccessibleName(self.tr_pair(fr, en))
            field.setPlaceholderText(self.tr_pair(fr, en))
            field.returnPressed.connect(self.apply)
            filters.addWidget(field)
        apply = QPushButton(self.tr_pair("Filtrer", "Filter"))
        apply.clicked.connect(self.apply)
        filters.addWidget(apply)
        self.rows = QPlainTextEdit(readOnly=True)
        layout.addWidget(self.rows)
        navigation = QHBoxLayout()
        layout.addLayout(navigation)
        self.previous = QPushButton(self.tr_pair("Précédent", "Previous"))
        self.next = QPushButton(self.tr_pair("Suivant", "Next"))
        self.counter = QLabel()
        for widget in (self.previous, self.next, self.counter):
            navigation.addWidget(widget)
        self.previous.clicked.connect(lambda: self.load(max(0, self.offset - self.PAGE)))
        self.next.clicked.connect(lambda: self.load(self.offset + self.PAGE))
        self.snapshots.currentIndexChanged.connect(lambda: self.load(0))
        self.load(0)

    def apply(self):
        try:
            bounds = tuple(int(field.text()) if field.text().strip() else None
                           for field in (self.minimum, self.maximum))
        except ValueError:
            self.workspace.notify("Entrez une taille en octets.", "Enter a size in bytes.")
            return
        if self.load(0, bounds):
            self.bounds = bounds

    def load(self, offset, bounds=None):
        snapshot = self.snapshots.currentData()
        records = []
        if snapshot:
            minimum, maximum = self.bounds if bounds is None else bounds
            try:
                records = source_index.list_indexed_files(
                    self.workspace.database_path, self.case_id, snapshot["source_id"], snapshot["snapshot_id"],
                    limit=self.PAGE + 1, offset=offset, min_size=minimum, max_size=maximum,
                )
            except (OSError, sqlite3.Error, ValueError) as error:
                self.workspace.fail(error)
                return False
        shown = records[:self.PAGE]
        self.rows.setPlainText("\n".join(
            f'{display_path(row["relative_path"])} · {row["size"] if row["size"] is not None else "?"}'
            f' · {row["mime_type"] or "—"} · {row["partition_id"]}'
            for row in shown
        ) or self.tr_pair("Aucun fichier.", "No files."))
        self.offset = offset
        self.counter.setText(f"{offset + 1}–{offset + len(shown)}" if shown else "0")
        self.previous.setEnabled(offset > 0)
        self.next.setEnabled(len(records) > self.PAGE)
        return True
