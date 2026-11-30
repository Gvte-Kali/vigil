import subprocess
import traceback
from PySide6.QtCore import QThread, Signal
from .yara_catalogue import install, install_all, uninstall


class CatalogueWorker(QThread):
    finished_text = Signal(str)
    log_text = Signal(str)

    def start_once(self, key=None, remove=False):
        if not self.isRunning():
            self.key = key
            self.remove = remove
            self.start()

    def run(self):
        try:
            if self.remove:
                result = uninstall(self.key, self.log_text.emit)
            elif self.key is None:
                result = install_all(self.log_text.emit)
            else:
                accepted, rejected = install(self.key, self.log_text.emit)
                result = f"{self.key}: {accepted} compatible / {rejected} rejected"
            self.finished_text.emit(result)
        except Exception as error:
            self.log_text.emit(traceback.format_exc())
            if isinstance(error, subprocess.CalledProcessError):
                self.log_text.emit((error.stderr or b"").decode("utf-8", "replace"))
            self.finished_text.emit(f"ERROR: {error}")
