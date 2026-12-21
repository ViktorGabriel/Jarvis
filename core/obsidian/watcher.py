import logging
import os
import threading
import time
from pathlib import Path
from typing import Callable, Dict, Optional

from watchdog.events import FileSystemEventHandler
from watchdog.observers import Observer

logger = logging.getLogger("VaultWatcher")

DEBOUNCE_SECONDS = 1.0


class VaultChangeHandler(FileSystemEventHandler):
    def __init__(self, callback: Callable[[str, str], None]):
        super().__init__()
        self.callback = callback
        self._last: Dict[str, float] = {}
        self._lock = threading.Lock()

    def _emit(self, change_type: str, path: str):
        if not path.endswith(".md"):
            return
        # O Windows dispara vários eventos para um único salvamento
        with self._lock:
            now = time.time()
            if now - self._last.get(path, 0.0) < DEBOUNCE_SECONDS:
                return
            self._last[path] = now
        self.callback(change_type, path)

    def on_modified(self, event):
        if not event.is_directory:
            self._emit("modified", event.src_path)

    def on_created(self, event):
        if not event.is_directory:
            self._emit("created", event.src_path)

    def on_moved(self, event):
        # Editores que salvam de forma atômica gravam em um temporário e renomeiam
        if not event.is_directory:
            self._emit("modified", event.dest_path)


class ObsidianWatcher:
    def __init__(self, vault_path: Path, on_change: Optional[Callable[[str, str], None]] = None):
        self.vault_path = vault_path
        self.on_change = on_change
        self.observer = None

    def start(self):
        self.vault_path.mkdir(parents=True, exist_ok=True)
        self.observer = Observer()
        self.observer.schedule(VaultChangeHandler(self._handle_change), str(self.vault_path), recursive=True)
        self.observer.daemon = True
        self.observer.start()
        logger.info(f"Monitorando o cofre: {self.vault_path}")

    def _handle_change(self, change_type: str, file_path: str):
        if self.on_change:
            self.on_change(change_type, os.path.relpath(file_path, str(self.vault_path)).replace("\\", "/"))

    def stop(self):
        if self.observer:
            self.observer.stop()
            self.observer.join()
            self.observer = None
