"""Síntese de voz local via SAPI do Windows (offline, sem custo de API)."""
import logging
import queue
import re
import threading
from typing import Callable, List, Optional, Set, Tuple

logger = logging.getLogger("Speaker")

_ONECORE_VOICES = r"HKEY_LOCAL_MACHINE\SOFTWARE\Microsoft\Speech_OneCore\Voices"
_SPF_ASYNC = 1
_SPF_PURGE = 2
_SPF_NOT_XML = 16
_PT_BR = "416"
MAX_SPOKEN_CHARS = 600


def to_speakable(text: str) -> str:
    """Remove o que soa mal em voz alta: código, Markdown, URLs e emojis."""
    text = re.sub(r"```.*?(?:```|$)", " (código exibido na tela) ", text, flags=re.DOTALL)
    text = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", text)
    text = re.sub(r"https?://\S+", "link", text)
    text = re.sub(r"^\s*(?:#{1,6}|[-*•]|>)\s+", "", text, flags=re.MULTILINE)
    text = re.sub(r"[*_`#|]+", " ", text)
    text = re.sub(r"[\U0001F000-\U0001FAFF\u2600-\u27BF\uFE0F]", "", text)
    text = text.replace("J.A.R.V.I.S.", "Jarvis").replace("J.A.R.V.I.S", "Jarvis")
    text = re.sub(r"\s+", " ", text).strip()
    if len(text) > MAX_SPOKEN_CHARS:
        cut = text[:MAX_SPOKEN_CHARS]
        end = max(cut.rfind(". "), cut.rfind("! "), cut.rfind("? "))
        text = (cut[:end + 1] if end > 200 else cut.rsplit(" ", 1)[0] + ".") + " O restante está na tela."
    return text


class Speaker:
    """Fala textos em uma thread dedicada (objetos COM pertencem à thread que os criou)."""

    def __init__(self, voice_name: str = "Daniel"):
        self.voice_name = voice_name
        self.on_start: Optional[Callable[[], None]] = None
        self.on_end: Optional[Callable[[], None]] = None
        # Cada fala carrega seu próprio cancelamento: um stop() seguido de speak() não se atropela
        self._queue: "queue.Queue[Tuple[str, threading.Event, threading.Event]]" = queue.Queue()
        self._cancels: Set[threading.Event] = set()
        self._thread: Optional[threading.Thread] = None

    def _ensure_thread(self):
        if not self._thread or not self._thread.is_alive():
            self._thread = threading.Thread(target=self._run, name="speaker", daemon=True)
            self._thread.start()

    def _create_voice(self):
        import comtypes.client
        voice = comtypes.client.CreateObject("SAPI.SpVoice")
        tokens: List = list(voice.GetVoices())
        try:
            # As vozes OneCore (ex.: Daniel) não aparecem em GetVoices(), mas o SAPI as aceita
            category = comtypes.client.CreateObject("SAPI.SpObjectTokenCategory")
            category.SetId(_ONECORE_VOICES, False)
            tokens = list(category.EnumerateTokens()) + tokens
        except Exception as e:
            logger.debug(f"Vozes OneCore indisponíveis: {e}")

        portuguese = [t for t in tokens if _PT_BR in t.GetAttribute("Language")]
        named = [t for t in tokens if self.voice_name.lower() in t.GetDescription().lower()]
        for token in named + portuguese:
            try:
                voice.Voice = token
                logger.info(f"Voz selecionada: {token.GetDescription()}")
                break
            except Exception:
                continue
        voice.Rate = 1
        return voice

    def _run(self):
        import comtypes
        comtypes.CoInitialize()
        voice = None
        while True:
            text, done, cancel = self._queue.get()
            started = False
            try:
                if cancel.is_set():
                    continue
                voice = voice or self._create_voice()
                started = True
                if self.on_start:
                    self.on_start()
                voice.Speak(text, _SPF_ASYNC | _SPF_NOT_XML)
                while not voice.WaitUntilDone(80):
                    if cancel.is_set():
                        voice.Speak("", _SPF_ASYNC | _SPF_PURGE)
                        break
            except Exception as e:
                logger.error(f"Falha na síntese de voz: {e}")
            finally:
                self._cancels.discard(cancel)
                if started and self.on_end:
                    self.on_end()
                done.set()

    def speak(self, text: str) -> threading.Event:
        """Enfileira a fala e devolve um evento sinalizado quando ela termina ou é cortada."""
        done = threading.Event()
        spoken = to_speakable(text)
        if not spoken:
            done.set()
            return done
        cancel = threading.Event()
        self._cancels.add(cancel)
        self._ensure_thread()
        self._queue.put((spoken, done, cancel))
        return done

    def stop(self):
        for cancel in list(self._cancels):
            cancel.set()
