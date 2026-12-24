"""Pré-filtro local da palavra de ativação com o Vosk (offline).

Sem ele, toda frase captada pelo microfone vai ao Gemini para ser transcrita, só para depois
descobrir que não começava com "Jarvis": gasta cota e manda conversa alheia para fora.

O modelo pequeno em português não conhece a palavra "jarvis"; ela sai como "aves",
"árvores", "já vi", "já diz" (medido com as vozes Daniel e Maria). Por isso o filtro só
descarta frases que ele entendeu com clareza e que não têm nada parecido. Na dúvida, a frase
segue para o Gemini, como antes: ignorar o usuário é pior que gastar uma transcrição.
"""
import io
import json
import logging
import unicodedata
import wave
from difflib import SequenceMatcher
from pathlib import Path
from typing import Any, Optional

logger = logging.getLogger("WakeWord")

JARVIS_SOUNDALIKES = {"jarvis", "jarves", "javis", "jarbas", "jarvas", "aves", "arvore", "arvores", "chaves"}
MIN_WORDS = 3          # frases mais curtas sempre seguem: pouco texto para ter certeza
MIN_SIMILARITY = 0.75  # palavra ou par de palavras parecido com a palavra de ativação


def _plain(text: str) -> str:
    return unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode().lower()


def might_be_wake(heard: str, wake_word: str) -> bool:
    """False só quando dá para afirmar que a frase não chamou o assistente."""
    words = _plain(heard).split()
    if len(words) < MIN_WORDS:
        return True
    target = _plain(wake_word).strip()
    if target == "jarvis" and ("ja" in words or JARVIS_SOUNDALIKES & set(words)):
        return True
    candidates = words + [a + b for a, b in zip(words, words[1:], strict=False)]  # "ja vi" -> "javi"
    return any(SequenceMatcher(None, c, target).ratio() >= MIN_SIMILARITY for c in candidates)


class LocalWakeFilter:
    def __init__(self, model: Any, wake_word: str):
        self.model = model
        self.wake_word = wake_word

    def transcribe(self, wav_bytes: bytes) -> str:
        from vosk import KaldiRecognizer
        with wave.open(io.BytesIO(wav_bytes), "rb") as audio:
            recognizer = KaldiRecognizer(self.model, audio.getframerate())
            while True:
                data = audio.readframes(4000)
                if not data:
                    break
                recognizer.AcceptWaveform(data)
        return json.loads(recognizer.FinalResult()).get("text", "")

    def might_contain(self, wav_bytes: bytes) -> bool:
        try:
            heard = self.transcribe(wav_bytes)
        except Exception as e:  # áudio estranho ou Vosk com problema: deixa o Gemini decidir
            logger.warning(f"Pré-filtro local falhou: {e}")
            return True
        keep = might_be_wake(heard, self.wake_word)
        if not keep:
            logger.debug("Frase sem a palavra de ativação descartada no computador.")
        return keep


def load_filter(model_dir: Path, wake_word: str) -> Optional[LocalWakeFilter]:
    """None quando não há palavra de ativação, modelo baixado ou o pacote vosk."""
    if wake_word == "off" or not Path(model_dir).is_dir():
        return None
    try:
        from vosk import Model, SetLogLevel
        SetLogLevel(-1)
        model = Model(str(model_dir))
    except Exception as e:
        logger.warning(f"Vosk indisponível, a palavra de ativação será conferida pelo Gemini: {e}")
        return None
    logger.info("Palavra de ativação com pré-filtro local (Vosk).")
    return LocalWakeFilter(model, wake_word)
