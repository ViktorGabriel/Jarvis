import re
import unicodedata
from typing import Any, Dict, List, Tuple

from core.obsidian.memory import MEMORY_NOTE, LongTermMemory
from core.obsidian.vault_manager import ObsidianVaultManager

SNIPPET_CHARS = 500
MAX_FACTS = 120
_STOPWORDS = set(
    "que com para por uma uns umas dos das nos nas pelo pela isso esse essa este esta aquele aquela "
    "como qual quais quando onde quem sobre mais menos muito pouco meu minha seu sua ele ela voce "
    "tem ter foi ser sao era esta estao fazer faz jarvis senhor the and for".split()
)


def _fold(text: str) -> str:
    """Minúsculas e sem acentos, preservando o comprimento do texto."""
    return "".join(
        (unicodedata.normalize("NFKD", ch)[0] if ord(ch) > 127 else ch) for ch in text
    ).lower()


class VaultRAG:
    """Busca por palavras-chave nas notas do cofre."""

    def __init__(self, vault: ObsidianVaultManager):
        self.vault = vault
        # caminho -> (data de modificação, conteúdo, conteúdo normalizado)
        self._cache: Dict[str, Tuple[str, str, str]] = {}

    def _load(self, note: Dict[str, str]) -> Tuple[str, str]:
        cached = self._cache.get(note["path"])
        if not cached or cached[0] != note["modified"]:
            content = self.vault.read_note(note["path"]) or ""
            content = re.sub(r"\A---\n.*?\n---\n", "", content, flags=re.DOTALL)
            cached = (note["modified"], content, _fold(content))
            self._cache[note["path"]] = cached
        return cached[1], cached[2]

    def search_context(self, query: str, limit: int = 5) -> List[Dict[str, Any]]:
        """Notas mais relevantes, com o trecho onde os termos aparecem."""
        terms = {t for t in re.findall(r"\w+", _fold(query)) if len(t) > 2 and t not in _STOPWORDS}
        if not terms:
            return []

        results: List[Dict[str, Any]] = []
        for note in self.vault.list_notes():
            content, folded = self._load(note)
            title = _fold(note["title"])
            score, first_hit = 0, len(folded)
            for term in terms:
                hits = [m.start() for m in re.finditer(rf"\b{re.escape(term)}", folded)]
                score += (5 if term in title else 0) + min(len(hits), 10)
                if hits:
                    score += 3  # cobrir mais termos vale mais que repetir um só
                    first_hit = min(first_hit, hits[0])
            if score:
                start = max(0, first_hit - 80) if first_hit < len(folded) else 0
                results.append({
                    "title": note["title"],
                    "path": note["path"],
                    "snippet": content[start:start + SNIPPET_CHARS].strip().replace("\n", " "),
                    "score": score,
                })

        results.sort(key=lambda r: r["score"], reverse=True)
        return results[:limit]

    def build_system_context(self) -> str:
        """Contexto fixo do modelo: quem é o usuário e a Daily Note de hoje."""
        parts = []
        others = [n for n in self.vault.list_notes("Human/User Context") if n["path"] != MEMORY_NOTE]
        for note in others[:3]:
            content = self.vault.read_note(note["path"])
            if content:
                parts.append(f"### Contexto do usuário: {note['title']}\n{content[:800]}")

        # A memória vai inteira (até MAX_FACTS): cortar no meio esconderia fatos pedidos
        facts = LongTermMemory(self.vault).facts()[-MAX_FACTS:]
        if facts:
            parts.append("### O que o usuário pediu para lembrar\n" + "\n".join(f"- {f}" for f in facts))

        daily = self.vault.read_note(self.vault.daily_note_path())
        if daily:
            parts.append(f"### Daily Note de hoje\n{daily[:1500]}")
        return "\n\n".join(parts) or "Nenhum contexto registrado ainda."
