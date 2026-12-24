"""Memória de longo prazo: fatos que o usuário pediu para o Jarvis lembrar.

Ficam numa nota do cofre, um por linha, para o usuário ver e editar no próprio Obsidian.
"""
import re
import threading
import unicodedata
from typing import List

MEMORY_NOTE = "Human/User Context/Memória.md"
HEADER = "# Memória do J.A.R.V.I.S.\n\nFatos que você pediu para eu lembrar. Pode editar ou apagar linhas à vontade.\n\n"
_FACT = re.compile(r"^\s*[-*]\s+(.+?)\s*$")


def _key(text: str) -> str:
    plain = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^\w\s]", "", re.sub(r"\s+", " ", plain)).strip()


class LongTermMemory:
    def __init__(self, vault):
        self.vault = vault
        self._lock = threading.Lock()

    def _lines(self) -> List[str]:
        return (self.vault.read_note(MEMORY_NOTE) or "").splitlines()

    def facts(self) -> List[str]:
        return [m[1] for m in map(_FACT.match, self._lines()) if m]

    def remember(self, fact: str) -> bool:
        """False se o fato já estava guardado."""
        fact = fact.strip().rstrip(".").strip()
        if not fact:
            return False
        with self._lock:
            if any(_key(f) == _key(fact) for f in self.facts()):
                return False
            content = self.vault.read_note(MEMORY_NOTE) or HEADER
            if not content.endswith("\n"):
                content += "\n"
            self.vault.write_note(MEMORY_NOTE, f"{content}- {fact}\n")
        return True

    def forget(self, query: str) -> List[str]:
        wanted = _key(query)
        if not wanted:
            return []
        with self._lock:
            kept, removed = [], []
            for line in self._lines():
                match = _FACT.match(line)
                if match and wanted in _key(match[1]):
                    removed.append(match[1])
                else:
                    kept.append(line)
            if removed:
                self.vault.write_note(MEMORY_NOTE, "\n".join(kept) + "\n")
        return removed
