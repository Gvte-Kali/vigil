import traceback
from datetime import datetime

from PySide6.QtCore import QThread, Signal
from PySide6.QtWidgets import QPlainTextEdit

from .yara_catalogue import purge_legacy
from .yara_manager import import_rules, prepare_profiles, set_disabled_collections, change_imports


class CatalogueWorker(QThread):
    finished_text = Signal(str)
    log_text = Signal(str)
    cache_text = Signal(str)
    stage_changed = Signal(int, str)
    summary_ready = Signal(object)

    def start_once(self, *, custom_path=None, profile="standard", purge=False, disabled=None, import_changes=None, removed=None):
        if not self.isRunning():
            self.custom_path = custom_path
            self.profile = profile
            self.purge = purge
            self.disabled = disabled
            self.removed = removed
            self.import_changes = import_changes
            self.start()

    def log(self, message):
        # The existing manager emits these messages only after the actual
        # validation/compilation boundary. Do not infer completion from time.
        for profile, index in (("standard", 2), ("deep", 3)):
            if message.startswith(f"[INFO] {profile}: validating source integrity"):
                self.stage_changed.emit(index - 1, "ok")
                self.stage_changed.emit(index, "running")
            elif message.startswith(f"[OK] {profile}: ") and "compiled rules in" in message:
                self.stage_changed.emit(index, "ok")
        if message.startswith("[INFO] standard: cache verification:"):
            self.stage_changed.emit(4, "running")
        elif message == "[OK] Both profile caches verified":
            self.stage_changed.emit(4, "ok")
            self.stage_changed.emit(5, "running")
        self.log_text.emit(f"{datetime.now():%H:%M:%S} {message}")

    def run(self):
        try:
            self.stage_changed.emit(1, "running")
            self.log('[INFO] Starting YARA catalogue operation')
            if self.import_changes is not None or self.removed is not None:
                profiles = change_imports(self.import_changes or [], self.log, disabled=self.disabled, removed=self.removed)
                result = 'Custom collections updated'
                if self.disabled is not None:
                    result = 'Custom and bundled collections updated'
            elif self.disabled is not None:
                profiles = set_disabled_collections(self.disabled, self.log)
                result = 'Collection selection updated'
            elif self.custom_path is not None:
                self.log(f'[INFO] Importing {self.custom_path} into {self.profile}')
                result = import_rules(self.custom_path, self.profile, log=self.log)
                profiles = result["profiles"]
            else:
                result = purge_legacy(self.log) if self.purge else ""
                profiles = prepare_profiles(self.log, force=True)
            self.cache_text.emit("\n".join(f"{key}: {value['rules']} rules / {value['seconds']} s"
                                           for key, value in profiles.items()))
            self.summary_ready.emit(profiles)
            self.stage_changed.emit(5, "ok")
            self.log('[OK] Catalogue operation completed')
            self.finished_text.emit(str(result))
        except Exception as error:
            self.cache_text.emit("Cache status unknown — see logs")
            self.log(f'[ERROR] {error}')
            self.log(traceback.format_exc())
            self.finished_text.emit(f"ERROR: {error}")


class CatalogueConsole(QPlainTextEdit):
    """Qt adapter for the shared WorkflowDisplay; all rendering on GUI thread."""
    def __init__(self, logs, parent=None):
        super().__init__(parent)
        from PySide6.QtCore import QTimer
        from PySide6.QtGui import QFontDatabase
        self.logs = logs
        self.setReadOnly(True)
        self.setFont(QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont))
        self.logs.setFont(self.font())
        self.logs.setStyleSheet("QPlainTextEdit { color: #a6aeb8; }")
        self.setStyleSheet("QPlainTextEdit { color: #55c5d2; }")
        self.setMinimumHeight(220)
        self.workflow = None
        self.profiles = {}
        self.language = "en"
        self.last_log_stage = None
        self.timer = QTimer(self)
        self.timer.setInterval(1000)
        self.timer.timeout.connect(self.refresh)

    def begin(self, language):
        import io
        from rich.console import Console
        from .render_session import WorkflowDisplay
        self.language = language
        names = (["Préparation et validation", "Compilation Standard",
                  "Compilation Approfondi", "Vérification des caches", "Finalisation"]
                 if language == "fr" else ["Preparation and validation", "Compile Standard",
                  "Compile Deep", "Verify caches", "Finalization"])
        self.workflow = WorkflowDisplay(names, Console(file=io.StringIO(), width=80))
        self.workflow.language = language
        self.profiles = {}
        self.last_log_stage = None
        self.refresh()
        self.timer.start()

    def stage(self, index, state):
        if self.workflow is not None and self.timer.isActive():
            self.workflow.step({"index": index, "state": state})
            self.refresh()

    def log(self, message):
        if self.workflow is not None:
            index = self.workflow.active
            if index != self.last_log_stage:
                self.logs.appendPlainText(
                    ("Logs — étape" if self.language == "fr" else "Logs — step")
                    + f" {index:02} · {self.workflow.names[index-1]}")
                self.last_log_stage = index
        self.logs.appendPlainText(message)

    def set_summary(self, profiles):
        self.profiles = profiles

    def refresh(self, final=False, error=""):
        if self.workflow is None:
            return
        from rich.console import Console
        from rich.text import Text
        from rich.console import Group
        from .terminal_panels import key_values
        import io
        output = io.StringIO()
        width = max(40, self.viewport().width() // max(1, self.fontMetrics().horizontalAdvance("M")) - 2)
        console = Console(file=output, width=width, color_system=None)
        frame = self.workflow.frame(final=final)
        if final:
            rows = [("Résultat" if self.language == "fr" else "Result",
                     ("Échec" if self.language == "fr" else "Failed") if error else
                     ("Terminé" if self.language == "fr" else "Completed"))]
            if error:
                rows.append(("Motif" if self.language == "fr" else "Reason", error))
            else:
                for profile, value in self.profiles.items():
                    rows.append(("Standard" if profile == "standard" else
                                 ("Approfondi" if self.language == "fr" else "Deep"),
                                 f"{value['rules']} " + ("règles" if self.language == "fr" else "rules")
                                 + f" · {value['seconds']} s"))
            frame = Group(Text("VIGIL / " + ("BILAN FINAL" if self.language == "fr" else "FINAL SUMMARY")),
                          frame, key_values(rows))
        console.print(frame)
        self.setPlainText(output.getvalue())
        from PySide6.QtGui import QColor, QTextCursor, QTextCharFormat
        # Apply semantic status colours without interpreting log text as HTML.
        for marker, color in (("[OK]", "#79cda0"), ("[RUN]", "#55c5d2"),
                              ("[FAIL]", "#f87171"), ("[!]", "#e4bc72"),
                              ("[ — ]", "#89939d")):
            cursor = QTextCursor(self.document())
            while True:
                cursor = self.document().find(marker, cursor)
                if cursor.isNull():
                    break
                fmt = QTextCharFormat()
                fmt.setForeground(QColor(color))
                cursor.mergeCharFormat(fmt)
        cursor = self.textCursor()
        cursor.movePosition(QTextCursor.MoveOperation.Start)
        self.setTextCursor(cursor)

    def finish(self, result):
        self.timer.stop()
        self.log(result)
        if self.workflow is not None:
            error = result if result.startswith("ERROR:") else ""
            for index, state in enumerate(self.workflow.states):
                if state in {"running", "waiting"}:
                    self.workflow.states[index] = "failed" if error else "partial"
            self.refresh(final=True, error=error)
