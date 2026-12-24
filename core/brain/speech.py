"""Síntese de voz local e offline: Piper (voz neural, mais natural) ou a SAPI do Windows."""
import importlib.util
import logging
import queue
import re
import threading
from pathlib import Path
from typing import Any, Callable, List, Optional, Set, Tuple

logger = logging.getLogger("Speaker")

_ONECORE_VOICES = r"HKEY_LOCAL_MACHINE\SOFTWARE\Microsoft\Speech_OneCore\Voices"
_SPF_ASYNC = 1
_SPF_PURGE = 2
_SPF_NOT_XML = 16
_PT_BR = "416"
MAX_SPOKEN_CHARS = 600
PLAYBACK_BLOCK = 2048  # amostras tocadas entre uma checagem de cancelamento e outra (~0,1 s)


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


def _required(model: Optional[Path]) -> Path:
    if model is None:
        raise RuntimeError("caminho do modelo Piper não configurado")
    return model


def resolve_engine(setting: str, piper_model: Path) -> str:
    """'piper' quando pedido (ou em 'auto') e instalado; senão 'sapi', que sempre existe no Windows."""
    setting = (setting or "auto").strip().lower()
    if setting == "sapi":
        return "sapi"
    available = Path(piper_model).is_file() and importlib.util.find_spec("piper_tts") is not None
    if setting == "piper" and not available:
        logger.warning("Voz Piper pedida, mas o modelo ou o pacote piper-tts não estão instalados: usando a do Windows.")
    return "piper" if available else "sapi"


class PiperEngine:
    """Voz neural offline. Gera frase a frase e toca em blocos curtos, para poder ser cortada."""

    def __init__(self, model_path: Path):
        from piper_tts import PiperVoice
        self.voice = PiperVoice.load(str(model_path))
        logger.info(f"Voz selecionada: Piper ({Path(model_path).stem})")

    def speak(self, text: str, cancel: threading.Event):
        import sounddevice as sd
        stream = None
        try:
            for chunk in self.voice.synthesize(text):
                if cancel.is_set():
                    return
                if stream is None:
                    stream = sd.OutputStream(samplerate=chunk.sample_rate, channels=1, dtype="int16")
                    stream.start()
                audio = chunk.audio_int16_array.reshape(-1, 1)
                for start in range(0, len(audio), PLAYBACK_BLOCK):
                    if cancel.is_set():
                        return
                    stream.write(audio[start:start + PLAYBACK_BLOCK])
        finally:
            if stream is not None:
                stream.abort() if cancel.is_set() else stream.stop()  # stop espera o fim do áudio
                stream.close()


class Speaker:
    """Fala textos em uma thread dedicada (objetos COM pertencem à thread que os criou)."""

    def __init__(self, voice_name: str = "Daniel", engine: str = "sapi", piper_model: Optional[Path] = None):
        self.voice_name = voice_name
        self.engine = engine
        self._piper_factory: Callable[[], Any] = lambda: PiperEngine(_required(piper_model))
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
        piper = None
        while True:
            text, done, cancel = self._queue.get()
            started = False
            try:
                if cancel.is_set():
                    continue
                if self.engine == "piper" and piper is None:
                    try:
                        piper = self._piper_factory()
                    except Exception as e:
                        logger.error(f"Voz Piper indisponível, usando a do Windows: {e}")
                        self.engine = "sapi"
                if self.engine == "piper":
                    started = True
                    if self.on_start:
                        self.on_start()
                    piper.speak(text, cancel)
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
