import subprocess
import traceback
from PySide6.QtCore import QThread, Signal
from .yara_catalogue import install, install_all, uninstall, purge_legacy
from .yara_manager import prepare_profiles, import_rules


class CatalogueWorker(QThread):
    finished_text = Signal(str)
    log_text = Signal(str)
    cache_text = Signal(str)

    def start_once(self, key=None, remove=False, rebuild=False, auto=True, custom_path=None):
        if not self.isRunning():
            self.custom_path = custom_path
            self.key = key
            self.remove = remove
            self.rebuild = rebuild
            self.auto = auto
            self.start()

    def run(self):
        try:
            if self.custom_path is None and not self.remove and not self.rebuild:
                purge_legacy(self.log_text.emit)
            if self.custom_path is not None:
                result = str(import_rules(self.custom_path))
            elif self.rebuild:
                result = "Manual rebuild"
            elif isinstance(self.key, (list, tuple)):
                results = []
                for key in self.key:
                    try:
                        if self.remove:
                            results.append(uninstall(key, self.log_text.emit))
                        else:
                            accepted, rejected = install(key, self.log_text.emit)
                            results.append(f"{key}: {accepted} compatible / {rejected} rejected")
                    except Exception as error:
                        self.log_text.emit(traceback.format_exc())
                        if isinstance(error, subprocess.CalledProcessError):
                            self.log_text.emit((error.stderr or b"").decode("utf-8", "replace"))
                        results.append(f"ERROR {key}: {error}")
                result = "\n".join(results)
            elif self.remove:
                result = uninstall(self.key, self.log_text.emit)
            elif self.key is None:
                result = install_all(self.log_text.emit)
            else:
                accepted, rejected = install(self.key, self.log_text.emit)
                result = f"{self.key}: {accepted} compatible / {rejected} rejected"
            if self.auto or self.rebuild:
                profiles = prepare_profiles(self.log_text.emit, force=self.rebuild)
                self.cache_text.emit("\n".join(f"{key}: {value['rules']} rules / {value['seconds']} s" for key, value in profiles.items()))
            else:
                self.cache_text.emit("Cache status not checked")
            self.finished_text.emit(result)
        except Exception as error:
            self.cache_text.emit("Cache status unknown — see logs")
            self.log_text.emit(traceback.format_exc())
            if isinstance(error, subprocess.CalledProcessError):
                self.log_text.emit((error.stderr or b"").decode("utf-8", "replace"))
            self.finished_text.emit(f"ERROR: {error}")
