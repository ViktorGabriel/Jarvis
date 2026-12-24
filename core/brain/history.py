"""Histórico da conversa salvo em disco: o Jarvis lembra do que foi dito depois de reiniciar."""
import json
import logging
import threading
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path
from typing import List

logger = logging.getLogger("History")

KEEP_TURNS = 50  # mostrados no HUD ao abrir; o modelo recebe só os mais recentes


@dataclass
class Turn:
    user: str
    reply: str
    at: str = field(default_factory=lambda: datetime.now().isoformat(timespec="seconds"))


class ConversationHistory:
    def __init__(self, path: Path, keep: int = KEEP_TURNS):
        self.path = Path(path)
        self.keep = keep
        self._lock = threading.Lock()
        self._turns: List[Turn] = self._load()[-keep:]

    def _load(self) -> List[Turn]:
        try:
            return [Turn(**item) for item in json.loads(self.path.read_text(encoding="utf-8"))]
        except FileNotFoundError:
            return []
        except (ValueError, TypeError) as e:
            logger.warning(f"Histórico ilegível, começando vazio: {e}")
            return []

    def _save(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temp = self.path.with_suffix(".tmp")
        temp.write_text(json.dumps([asdict(t) for t in self._turns], ensure_ascii=False, indent=1), encoding="utf-8")
        temp.replace(self.path)

    def append(self, user: str, reply: str):
        with self._lock:
            self._turns = (self._turns + [Turn(user, reply)])[-self.keep:]
            try:
                self._save()
            except OSError as e:
                logger.warning(f"Não consegui salvar o histórico: {e}")

    def turns(self) -> List[Turn]:
        with self._lock:
            return list(self._turns)

    def recent(self, count: int) -> List[Turn]:
        return self.turns()[-count:]

    def clear(self):
        with self._lock:
            self._turns = []
            self.path.unlink(missing_ok=True)

    def as_messages(self) -> List[dict]:
        """No formato das mensagens do HUD, com ids estáveis para não duplicar ao reconectar."""
        messages = []
        for index, turn in enumerate(self.turns()):
            when = datetime.fromisoformat(turn.at).strftime("%H:%M")
            stamp = turn.at.replace(":", "").replace("-", "")
            messages.append({"id": f"h{stamp}_{index}_u", "sender": "user", "text": turn.user, "time": when})
            messages.append({"id": f"h{stamp}_{index}_j", "sender": "jarvis", "text": turn.reply, "time": when})
        return messages
