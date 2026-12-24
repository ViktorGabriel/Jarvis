"""Lembretes e timers salvos em disco: sobrevivem a um reinício do Jarvis."""
import json
import logging
import re
import threading
import unicodedata
import uuid
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta
from pathlib import Path
from typing import List, Optional

logger = logging.getLogger("Reminders")

_CLOCK = re.compile(r"^(\d{1,2})(?::|h)?(\d{2})?$")


def now() -> datetime:
    return datetime.now()


@dataclass
class Reminder:
    id: str
    text: str
    due: str  # ISO, hora local

    @property
    def due_at(self) -> datetime:
        return datetime.fromisoformat(self.due)


def parse_when(minutes: float = 0, at: str = "", now: Optional[datetime] = None) -> Optional[datetime]:
    """Momento do lembrete: daqui a N minutos, a um horário (hoje ou amanhã) ou data ISO."""
    now = now or datetime.now()
    if minutes and float(minutes) > 0:
        return now + timedelta(minutes=float(minutes))
    at = (at or "").strip().lower()
    if not at:
        return None
    clock = _CLOCK.match(at)
    if clock:
        hour, minute = int(clock[1]), int(clock[2] or 0)
        if hour > 23 or minute > 59:
            return None
        when = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
        return when if when > now else when + timedelta(days=1)
    try:
        return datetime.fromisoformat(at)
    except ValueError:
        return None


def _fold(text: str) -> str:
    return unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode().lower()


class ReminderStore:
    def __init__(self, path: Path):
        self.path = Path(path)
        self._lock = threading.Lock()
        self._items: List[Reminder] = self._load()

    def _load(self) -> List[Reminder]:
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            return [Reminder(**item) for item in data]
        except FileNotFoundError:
            return []
        except (ValueError, TypeError) as e:
            logger.warning(f"Arquivo de lembretes ilegível, começando vazio: {e}")
            return []

    def _save(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temp = self.path.with_suffix(".tmp")
        temp.write_text(json.dumps([asdict(r) for r in self._items], ensure_ascii=False, indent=1), encoding="utf-8")
        temp.replace(self.path)  # gravação atômica: nunca deixa o arquivo pela metade

    def add(self, text: str, due: datetime) -> Reminder:
        with self._lock:
            reminder = Reminder(id=uuid.uuid4().hex[:8], text=text.strip(), due=due.isoformat(timespec="seconds"))
            self._items.append(reminder)
            self._items.sort(key=lambda r: r.due_at)
            self._save()
        return reminder

    def pending(self) -> List[Reminder]:
        with self._lock:
            return list(self._items)

    def pop_due(self, when: datetime) -> List[Reminder]:
        with self._lock:
            due = [r for r in self._items if r.due_at <= when]
            if due:
                self._items = [r for r in self._items if r.due_at > when]
                self._save()
        return due

    def cancel(self, query: str) -> List[Reminder]:
        """Cancela os que contêm o texto; vazio cancela o próximo a vencer."""
        with self._lock:
            wanted = _fold(query.strip())
            if wanted:
                removed = [r for r in self._items if wanted in _fold(r.text)]
            else:
                removed = self._items[:1]
            if removed:
                self._items = [r for r in self._items if r not in removed]
                self._save()
        return removed


def describe(when: datetime, reference: datetime) -> str:
    """'às 14:20', 'amanhã às 09:30' ou 'em 31/12 às 23:59'."""
    if when.date() == reference.date():
        return f"às {when:%H:%M}"
    if when.date() == (reference + timedelta(days=1)).date():
        return f"amanhã às {when:%H:%M}"
    return f"em {when:%d/%m} às {when:%H:%M}"
