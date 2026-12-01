import traceback

from PySide6.QtCore import QThread, Signal

from .yara_catalogue import purge_legacy
from .yara_manager import import_rules, prepare_profiles


class CatalogueWorker(QThread):
    finished_text = Signal(str)
    log_text = Signal(str)
    cache_text = Signal(str)

    def start_once(self, *, custom_path=None, profile="standard", purge=False):
        if not self.isRunning():
            self.custom_path = custom_path
            self.profile = profile
            self.purge = purge
            self.start()

    def run(self):
        try:
            if self.custom_path is not None:
                result = import_rules(self.custom_path, self.profile)
                profiles = result["profiles"]
            else:
                result = purge_legacy(self.log_text.emit) if self.purge else ""
                profiles = prepare_profiles(self.log_text.emit, force=True)
            self.cache_text.emit("\n".join(f"{key}: {value['rules']} rules / {value['seconds']} s"
                                           for key, value in profiles.items()))
            self.finished_text.emit(str(result))
        except Exception as error:
            self.cache_text.emit("Cache status unknown — see logs")
            self.log_text.emit(traceback.format_exc())
            self.finished_text.emit(f"ERROR: {error}")
