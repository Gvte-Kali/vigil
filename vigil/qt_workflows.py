"""Read and qualify the active case's workflow history in Qt."""

import sqlite3

from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QFileDialog, QHBoxLayout, QInputDialog,
                               QLineEdit, QPlainTextEdit, QPushButton, QVBoxLayout)

from . import storage, workflows
from .workflow_selection import case_selection
from .workflow_report import create_report


class WorkflowDialog(QDialog):
    def __init__(self, workspace, case_id):
        super().__init__(workspace)
        self.workspace = workspace
        self.case_id = case_id
        self.run = None
        tr = workspace.tr_pair
        self.setWindowTitle(tr("Résultats de workflows", "Workflow results"))
        self.resize(760, 500)
        layout = QVBoxLayout(self)
        self.selection = QComboBox()
        layout.addWidget(self.selection)
        self.history = QCheckBox(tr("Afficher tout l’historique", "Show full history"))
        layout.addWidget(self.history)
        self.notices = {}
        self.filter = QLineEdit()
        self.filter.setPlaceholderText(tr("Filtrer le chemin ou l’état", "Filter by path or status"))
        layout.addWidget(self.filter)
        self.view = QPlainTextEdit(readOnly=True)
        layout.addWidget(self.view)
        buttons = QHBoxLayout()
        self.qualify_button = QPushButton(tr("Qualifier", "Qualify"))
        self.report_button = QPushButton(tr("Générer le PDF", "Generate PDF"))
        for button in (self.qualify_button, self.report_button):
            buttons.addWidget(button)
        buttons.addStretch()
        layout.addLayout(buttons)
        self.selection.currentIndexChanged.connect(self.load_run)
        self.filter.textChanged.connect(self.render)
        self.qualify_button.clicked.connect(self.qualify)
        self.report_button.clicked.connect(self.report)
        self.history.toggled.connect(self.load_choices)
        self.load_choices()

    def load_choices(self):
        try:
            if self.history.isChecked():
                rows = workflows.list_runs(self.workspace.database_path, self.case_id)
            else:
                with storage.database(self.workspace.database_path) as connection:
                    rows = case_selection(connection, self.case_id)
        except (OSError, sqlite3.Error, ValueError) as error:
            self.workspace.fail(error)
            return
        previous = self.selection.currentData()
        self.selection.blockSignals(True)
        self.selection.clear()
        self.notices = {row["id"]: row.get("newer_attempt") for row in rows}
        for row in rows:
            self.selection.addItem(f'{row["started_at"]} · {row["engine"]} · {row["status"]}', row["id"])
        index = self.selection.findData(previous)
        if index >= 0:
            self.selection.setCurrentIndex(index)
        self.selection.blockSignals(False)
        self.load_run()


    def load_run(self):
        self.run = None
        run_id = self.selection.currentData()
        if run_id:
            try:
                self.run = workflows.show_run(self.workspace.database_path, self.case_id, run_id)
            except (OSError, sqlite3.Error, ValueError) as error:
                self.workspace.fail(error)
        enabled = self.run is not None and self.run["status"] != "running"
        self.qualify_button.setEnabled(enabled)
        self.report_button.setEnabled(enabled)
        self.render()

    def render(self):
        if self.run is None:
            self.view.setPlainText(self.workspace.tr_pair("Aucun résultat.", "No results."))
            return
        needle = self.filter.text().casefold()
        lines = [f'{self.run["id"]} · {self.run["status"]}']
        newer = self.notices.get(self.run["id"])
        if newer:
            label = self.workspace.tr_pair("Tentative plus récente", "Newer attempt")
            lines.append(f'{label} · {newer["id"]} · {newer["status"]} · {newer["ended_at"]}'
                         f' · {newer["diagnostic"] or "—"}')
        if self.run["diagnostic"]:
            lines.append(self.run["diagnostic"])
        for row in self.run["findings"]:
            value = "" if row["value"] is None else f'{row["value"]:.5f} bits/byte'
            line = f'{row["path"]} · {row["state"]} · {row["bytes_read"]}/{row["size"]} · {value}'
            if needle in line.casefold():
                lines.append(line)
        for event in self.run["qualifications"]:
            lines.append(f'{event["time"]} · {event["operator"]} · {event["assessment"]}')
        self.view.setPlainText("\n".join(lines))

    def qualify(self):
        operator = self.workspace.require_operator()
        if not operator or self.run is None:
            return
        tr = self.workspace.tr_pair
        value, accepted = QInputDialog.getMultiLineText(
            self, tr("Qualification", "Qualification"), tr("Observation", "Assessment"),
        )
        if accepted:
            try:
                workflows.qualify_run(self.workspace.database_path, self.case_id, self.run["id"], operator, value)
                self.load_run()
            except (OSError, sqlite3.Error, ValueError) as error:
                self.workspace.fail(error)

    def report(self):
        if self.run is None:
            return
        tr = self.workspace.tr_pair
        destination = QFileDialog.getExistingDirectory(self, tr("Destination du PDF", "PDF destination"))
        if destination:
            try:
                path = create_report(self.workspace.database_path, self.case_id, self.run["id"], destination,
                                     interface=self.workspace.language)
                self.workspace.notify(f"Rapport créé : {path}", f"Report created: {path}")
            except (OSError, sqlite3.Error, ValueError) as error:
                self.workspace.fail(error)
