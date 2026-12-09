"""Edit and run portable workflow presets from a case."""

import json
import sqlite3
import sys

from PySide6.QtWidgets import QComboBox, QDialog, QFileDialog, QHBoxLayout, QInputDialog, QPlainTextEdit, QPushButton, QVBoxLayout

from . import source_index, workflow_presets


class PresetDialog(QDialog):
    def __init__(self, workspace, case_id):
        super().__init__(workspace)
        self.workspace = workspace
        self.case_id = case_id
        self.tr_pair = workspace.tr_pair
        self.setWindowTitle(self.tr_pair("Plans de workflow", "Workflow plans"))
        self.resize(650, 400)
        layout = QVBoxLayout(self)
        self.selection = QComboBox()
        self.selection.setAccessibleName(self.tr_pair("Plan enregistré", "Saved plan"))
        layout.addWidget(self.selection)
        self.editor = QPlainTextEdit()
        self.editor.setAccessibleName(self.tr_pair("Définition JSON du plan", "Plan JSON definition"))
        layout.addWidget(self.editor)
        buttons = QHBoxLayout()
        layout.addLayout(buttons)
        for fr, en, action in (
            ("Enregistrer une révision", "Save revision", self.save),
            ("Importer", "Import", self.import_portable),
            ("Exporter", "Export", self.export_portable),
            ("Lancer la révision enregistrée", "Run saved revision", self.run),
        ):
            button = QPushButton(self.tr_pair(fr, en))
            button.clicked.connect(action)
            buttons.addWidget(button)
        self.selection.currentIndexChanged.connect(self.load)
        self.refresh()

    def refresh(self, selected=None):
        rows = workflow_presets.list_presets(self.workspace.database_path, self.case_id, all_revisions=True)
        self.selection.blockSignals(True)
        self.selection.clear()
        self.selection.addItem(self.tr_pair("Nouveau plan", "New plan"))
        for row in rows:
            self.selection.addItem(f'{row["preset"]["name"]} · v{row["revision"]}', row)
            if row["id"] == selected:
                self.selection.setCurrentIndex(self.selection.count() - 1)
        self.selection.blockSignals(False)
        self.load()

    def load(self):
        row = self.selection.currentData()
        document = row["preset"] if row is not None else {
            "version": 1, "name": "", "directory": None,
            "steps": [{"engine": "entropy.shannon", "sample_bytes": 1048576}],
        }
        self.editor.setPlainText(json.dumps(document, ensure_ascii=False, indent=2))
        self.editor.document().setModified(False)

    def save(self):
        operator = self.workspace.require_operator()
        if not operator:
            return
        row = self.selection.currentData() or {}
        try:
            event = workflow_presets.save_preset(
                self.workspace.database_path, self.case_id, operator, self.editor.toPlainText(),
                identifier=row.get("id"), revision=row.get("revision"),
            )
            self.refresh(event["id"])
        except (OSError, sqlite3.Error, ValueError) as error:
            self.workspace.fail(error)

    def import_portable(self):
        path, _ = QFileDialog.getOpenFileName(self, self.tr_pair("Importer un plan", "Import plan"),
                                               filter="JSON (*.json)")
        if path:
            try:
                document = workflow_presets.read_portable(path)
                self.selection.setCurrentIndex(0)
                self.editor.setPlainText(json.dumps(document, ensure_ascii=False, indent=2))
                self.editor.document().setModified(True)
            except (OSError, ValueError) as error:
                self.workspace.fail(error)

    def export_portable(self):
        row = self.selection.currentData()
        if row is None or self.editor.document().isModified():
            self.workspace.notify("Enregistrez d’abord la révision.", "Save the revision first.")
            return
        path, _ = QFileDialog.getSaveFileName(
            self, self.tr_pair("Exporter le plan", "Export plan"), "workflow.json", "JSON (*.json)",
            options=QFileDialog.Option.DontConfirmOverwrite,
        )
        if path:
            try:
                workflow_presets.write_portable(path, row["preset"])
            except (OSError, ValueError) as error:
                self.workspace.fail(error)

    def run(self):
        row = self.selection.currentData()
        if row is None or self.editor.document().isModified():
            self.workspace.notify("Enregistrez d’abord la révision.", "Save the revision first.")
            return
        operator = self.workspace.require_operator()
        if not operator:
            return
        try:
            snapshots = source_index.list_snapshots(self.workspace.database_path, self.case_id, include_copies=False)
            if not snapshots:
                self.workspace.notify("Aucun inventaire enregistré.", "No saved inventory.")
                return
            labels = [f'{item["created_at"]} · {item["snapshot_id"]}' for item in snapshots]
            label, ok = QInputDialog.getItem(self, self.windowTitle(),
                                            self.tr_pair("Inventaire", "Inventory"), labels, 0, False)
            if ok:
                item = snapshots[labels.index(label)]
                self.workspace.launch_external([
                    sys.executable, "-m", "vigil.cli", "analysis", "run-preset", self.case_id, row["id"],
                    str(row["revision"]), item["source_id"], item["snapshot_id"],
                    "--operator", operator, "--db", str(self.workspace.database_path),
                ], "workflow.plan", case_id=self.case_id)
        except (OSError, sqlite3.Error, ValueError) as error:
            self.workspace.fail(error)
