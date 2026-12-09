"""Edit and run portable workflow presets from a case."""

import json
import sqlite3
import sys

from PySide6.QtWidgets import QComboBox, QDialog, QFileDialog, QHBoxLayout, QInputDialog, QPlainTextEdit, QPushButton, QVBoxLayout, QWidget, QLabel, QLineEdit, QSpinBox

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


class GlobalWorkflowPanel(QWidget):
    """Manage reusable workflow definitions independently of the current case."""
    def __init__(self, workspace):
        super().__init__(workspace)
        self.workspace = workspace
        tr = workspace.tr_pair
        layout = QVBoxLayout(self)
        self.selection = QComboBox()
        layout.addWidget(self.selection)
        self.name = QLineEdit()
        self.directory = QLineEdit()
        self.steps = QPlainTextEdit()
        for field, fr, en in ((self.name, "Nom du workflow", "Workflow name"),
                              (self.directory, "Dossier relatif (vide = support entier)", "Relative folder (empty = entire source)")):
            label = QLabel()
            workspace.bind(label.setText, fr, en)
            layout.addWidget(label)
            layout.addWidget(field)
        label = QLabel()
        workspace.bind(label.setText, "Étapes ordonnées · entropie Shannon (octets, 0 = fichier entier)",
                       "Ordered steps · Shannon entropy (bytes, 0 = full file)")
        layout.addWidget(label)
        layout.addWidget(self.steps)
        controls = QHBoxLayout()
        layout.addLayout(controls)
        self.sample = QSpinBox()
        self.sample.setRange(0, 64 * 1024**2)
        self.sample.setValue(1024**2)
        controls.addWidget(self.sample)
        for fr, en, action in (
            ("Ajouter une étape Shannon", "Add Shannon step", self.add_step),
            ("Nouveau", "New", self.new),
            ("Enregistrer", "Save", self.save),
            ("Importer", "Import", self.import_portable),
            ("Exporter", "Export", self.export_portable),
        ):
            button = QPushButton()
            workspace.bind(button.setText, fr, en)
            button.clicked.connect(action)
            controls.addWidget(button)
        controls.addStretch()
        self.selection.currentIndexChanged.connect(self.load)
        self.refresh()

    def refresh(self, selected=None):
        rows = workflow_presets.list_global_presets(self.workspace.database_path)
        self.selection.blockSignals(True)
        self.selection.clear()
        self.selection.addItem(self.workspace.tr_pair("Nouveau workflow", "New workflow"), None)
        for row in rows:
            self.selection.addItem(f'{row["preset"]["name"]} · v{row["revision"]}', row)
            if selected == (row["id"], row["revision"]):
                self.selection.setCurrentIndex(self.selection.count() - 1)
        self.selection.blockSignals(False)
        self.load()

    def load(self):
        row = self.selection.currentData()
        self.set_document(row["preset"] if row else {
            "version": 1, "name": "", "directory": None,
            "steps": [{"engine": "entropy.shannon", "sample_bytes": 1048576}],
        })

    def set_document(self, document):
        self.name.setText(document["name"])
        self.directory.setText(document["directory"] or "")
        self.steps.setPlainText("\n".join(str(step["sample_bytes"]) for step in document["steps"]))

    def document(self):
        return {"version": 1, "name": self.name.text(),
                "directory": self.directory.text() or None,
                "steps": [{"engine": "entropy.shannon", "sample_bytes": int(line)}
                          for line in self.steps.toPlainText().splitlines() if line.strip()]}

    def add_step(self):
        self.steps.appendPlainText(str(self.sample.value()))

    def new(self):
        self.selection.setCurrentIndex(0)
        self.load()

    def save(self):
        operator = self.workspace.require_operator()
        if not operator:
            return
        row = self.selection.currentData() or {}
        try:
            event = workflow_presets.save_global_preset(
                self.workspace.database_path, operator, json.dumps(self.document(), ensure_ascii=False),
                identifier=row.get("id"), revision=row.get("revision"))
            self.refresh((event["id"], event["revision"]))
            self.workspace.refresh_workflow_choices()
        except (OSError, sqlite3.Error, ValueError) as error:
            self.workspace.fail(error)

    def import_portable(self):
        path, _ = QFileDialog.getOpenFileName(self, self.workspace.tr_pair("Importer un workflow", "Import workflow"),
                                               filter="JSON (*.json)")
        if path:
            try:
                self.new()
                self.set_document(workflow_presets.read_portable(path))
            except (OSError, ValueError) as error:
                self.workspace.fail(error)

    def export_portable(self):
        row = self.selection.currentData()
        if not row:
            return
        path, _ = QFileDialog.getSaveFileName(self, self.workspace.tr_pair("Exporter un workflow", "Export workflow"),
                                               "workflow.json", "JSON (*.json)")
        if path:
            try:
                workflow_presets.write_portable(path, row["preset"])
            except (OSError, ValueError) as error:
                self.workspace.fail(error)
