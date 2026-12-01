import traceback
from datetime import datetime

from PySide6.QtCore import QThread, Signal

from .yara_catalogue import purge_legacy
from .yara_manager import import_rules, prepare_profiles, set_disabled_collections, change_imports


class CatalogueWorker(QThread):
    finished_text = Signal(str)
    log_text = Signal(str)
    cache_text = Signal(str)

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
        self.log_text.emit(f"{datetime.now():%H:%M:%S} {message}")

    def run(self):
        try:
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
            self.log('[OK] Catalogue operation completed')
            self.finished_text.emit(str(result))
        except Exception as error:
            self.cache_text.emit("Cache status unknown — see logs")
            self.log(f'[ERROR] {error}')
            self.log(traceback.format_exc())
            self.finished_text.emit(f"ERROR: {error}")
