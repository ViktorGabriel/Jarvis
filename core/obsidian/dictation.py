"""Modo ditado: cada frase falada vira um parágrafo de uma nota do Obsidian.

Enquanto está ativo, nada vai para o Gemini e o Jarvis não responde: o texto só é anotado,
até o usuário dizer "parar ditado".
"""
import threading
from datetime import datetime
from typing import Callable, Optional, Tuple

FOLDER = "Human/Voice Notes"


class Dictation:
    def __init__(self, vault, clock: Callable[[], datetime] = datetime.now):
        self.vault = vault
        self.clock = clock
        self.path: Optional[str] = None
        self.words = 0
        self._lock = threading.Lock()

    @property
    def active(self) -> bool:
        return self.path is not None

    def start(self) -> str:
        with self._lock:
            if self.path:
                return self.path
            moment = self.clock()
            self.path = f"{FOLDER}/Ditado {moment:%Y-%m-%d %H%M}.md"
            self.words = 0
            if not self.vault.read_note(self.path):
                self.vault.write_note(self.path, f"# Ditado de {moment:%d/%m/%Y} às {moment:%H:%M}\n\n")
            return self.path

    def add(self, text: str):
        text = " ".join(text.split())
        if not text or not self.path:
            return
        text = text[0].upper() + text[1:]
        if text[-1] not in ".!?…:;":
            text += "."
        with self._lock:
            self.vault.write_note(self.path, f"{text}\n\n", append=True)
            self.words += len(text.split())

    def stop(self) -> Tuple[Optional[str], int]:
        with self._lock:
            path, words = self.path, self.words
            self.path, self.words = None, 0
            return path, words
