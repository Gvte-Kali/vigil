from PySide6.QtCore import QThread, Signal
from .yara_catalogue import install_all

class CatalogueWorker(QThread):
    finished_text = Signal(str)
    def start_once(self):
        if not self.isRunning():
            self.start()
    def run(self):
        try:
            self.finished_text.emit(install_all())
        except Exception as error:
            self.finished_text.emit(str(error))
