"""Busca nas notas pelo sentido, com embeddings do Gemini.

"manutenção do automóvel" acha a nota "levar o carro na oficina", que a busca por palavras
não acharia. Os vetores ficam em disco e só notas novas ou alteradas são recalculadas, com
um limite por busca para não gastar a cota de uma vez num cofre grande.
"""
import json
import logging
import re
import threading
from pathlib import Path
from typing import Callable, Dict, List, Tuple

import numpy as np

logger = logging.getLogger("SemanticIndex")

DOCUMENT_CHARS = 2000   # início da nota que vira vetor: título e assunto principal
BATCH = 50              # textos por chamada à API
MAX_NEW = 100           # notas novas indexadas por busca; o resto fica para as próximas
# Medido no gemini-embedding-001 (768 dimensões): assuntos ligados ficam perto de 0,88 e
# textos sem relação perto de 0,70. Abaixo do piso, a nota não entra.
MIN_SIMILARITY = 0.72
NEAR_BEST = 0.10        # só entra o que está perto do melhor resultado

Embed = Callable[[List[str], str], List[List[float]]]


class SemanticIndex:
    def __init__(self, vault, embed: Embed, path: Path, model: str = "", max_new: int = MAX_NEW):
        self.vault = vault
        self.embed = embed
        self.path = Path(path)
        self.model = model
        self.max_new = max_new
        self._lock = threading.Lock()
        self._modified: Dict[str, str] = {}
        self.vectors: Dict[str, np.ndarray] = {}
        self._load()

    def _load(self):
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            if data.get("model", "") != self.model:
                return  # outro modelo: vetores incompatíveis
            for note_path, item in data.get("notes", {}).items():
                self._modified[note_path] = item["modified"]
                self.vectors[note_path] = np.asarray(item["vector"], dtype=np.float32)
        except FileNotFoundError:
            pass
        except (ValueError, KeyError, TypeError, AttributeError) as e:
            logger.warning(f"Índice semântico ilegível, recomeçando: {e}")
            self._modified, self.vectors = {}, {}

    def _save(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        notes = {p: {"modified": self._modified[p], "vector": [round(float(v), 5) for v in vec]}
                 for p, vec in self.vectors.items()}
        temp = self.path.with_suffix(".tmp")
        temp.write_text(json.dumps({"model": self.model, "notes": notes}), encoding="utf-8")
        temp.replace(self.path)

    def _document(self, note: Dict[str, str]) -> str:
        content = self.vault.read_note(note["path"]) or ""
        content = re.sub(r"\A---\n.*?\n---\n", "", content, flags=re.DOTALL)
        return f"{note['title']}\n{content}"[:DOCUMENT_CHARS]

    @staticmethod
    def _unit(vector) -> np.ndarray:
        array = np.asarray(vector, dtype=np.float32)
        norm = float(np.linalg.norm(array))
        return array / norm if norm else array

    def refresh(self) -> int:
        """Indexa notas novas ou alteradas (até max_new) e esquece as apagadas. Devolve quantas indexou."""
        notes = self.vault.list_notes()
        current = {n["path"] for n in notes}
        stale = [n for n in notes if self._modified.get(n["path"]) != n["modified"]][: self.max_new]
        removed = [p for p in self.vectors if p not in current]
        for note_path in removed:
            self.vectors.pop(note_path, None)
            self._modified.pop(note_path, None)
        for start in range(0, len(stale), BATCH):
            batch = stale[start:start + BATCH]
            vectors = self.embed([self._document(n) for n in batch], "RETRIEVAL_DOCUMENT")
            for note, vector in zip(batch, vectors, strict=True):  # um vetor por nota
                self.vectors[note["path"]] = self._unit(vector)
                self._modified[note["path"]] = note["modified"]
        if stale or removed:
            self._save()
        return len(stale)

    def search(self, query: str, limit: int = 5) -> List[Tuple[str, float]]:
        """(caminho, similaridade) das notas mais próximas do sentido da pergunta."""
        with self._lock:
            self.refresh()
            if not self.vectors or not query.strip():
                return []
            target = self._unit(self.embed([query], "RETRIEVAL_QUERY")[0])
            paths = list(self.vectors)
            scores = np.stack([self.vectors[p] for p in paths]) @ target
        ranked = sorted(zip(paths, scores.tolist(), strict=True), key=lambda item: item[1], reverse=True)
        if not ranked:
            return []
        floor = max(MIN_SIMILARITY, ranked[0][1] - NEAR_BEST)
        return [(p, s) for p, s in ranked if s >= floor][:limit]
