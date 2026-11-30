from PySide6.QtCore import QThread, Signal
from .yara_catalogue import install, install_all


class CatalogueWorker(QThread):
    finished_text = Signal(str)

    def start_once(self, key=None):
        if not self.isRunning():
            self.key = key
            self.start()

    def run(self):
        try:
            if self.key is None:
                result = install_all()
            else:
                accepted, rejected = install(self.key)
                result = f"{self.key}: {accepted} compatible / {rejected} rejected"
            self.finished_text.emit(result)
        except Exception as error:
            self.finished_text.emit(str(error))
