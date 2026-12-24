"""Resposta em streaming: o HUD mostra o texto enquanto o Gemini escreve e a voz começa na
primeira frase completa, em vez de esperar a resposta inteira."""
import asyncio
import re
import threading
from typing import Awaitable, Callable, List, Optional

from core.api.protocol import EventType

# Uma frase termina em . ! ? ou … seguido de espaço; "R$ 5,65." no fim só fecha no final
_SENTENCE = re.compile(r"(.+?[.!?…])\s+", re.DOTALL)

Broadcast = Callable[[EventType, dict], Awaitable[None]]
Speak = Callable[[str], threading.Event]


def _flat(text: str) -> str:
    return " ".join(text.split())


class ReplyStreamer:
    def __init__(self, message_id: str, broadcast: Broadcast, speak: Optional[Speak]):
        self.message_id = message_id
        self.broadcast = broadcast
        self.speak = speak  # None quando a voz está desligada
        self.text = ""
        self._pending = ""
        self._spoken: List[str] = []
        self._playing: List[threading.Event] = []

    def _say(self, sentence: str):
        if self.speak and sentence.strip():
            self._spoken.append(sentence.strip())
            self._playing.append(self.speak(sentence.strip()))

    async def feed(self, delta: str):
        """Mais um pedaço da resposta do modelo."""
        if not delta:
            return
        self.text += delta
        await self.broadcast(EventType.TRANSCRIPT, {
            "id": self.message_id, "sender": "jarvis", "text": self.text, "partial": True,
        })
        self._pending += delta
        while True:
            match = _SENTENCE.match(self._pending)
            if not match:
                break
            self._say(match[1])
            self._pending = self._pending[match.end():]

    async def finish(self, reply: str):
        """Resposta final: pode diferir do que veio em streaming (ex.: uma ação recusada)."""
        if not reply:
            return
        await self.broadcast(EventType.TRANSCRIPT, {"id": self.message_id, "sender": "jarvis", "text": reply})
        said, final = _flat(" ".join(self._spoken)), _flat(reply)
        if said and final.startswith(said):
            self._say(final[len(said):])
        else:
            self._say(reply)

    @property
    def speaking(self) -> bool:
        return any(not done.is_set() for done in self._playing)

    async def wait_spoken(self):
        """Espera a fala terminar ou ser cortada (stop_speaking também sinaliza)."""
        while self.speaking:
            await asyncio.sleep(0.05)
