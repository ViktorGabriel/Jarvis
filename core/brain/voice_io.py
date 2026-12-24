import io
import logging
import threading
import time
import wave
from collections import deque
from typing import Callable, Deque, List, Optional

import numpy as np
import sounddevice as sd

from core.brain.speech import Speaker, resolve_engine
from core.config import config

logger = logging.getLogger("VoiceIO")

BLOCK_SIZE = 1024
DEFAULT_THRESHOLD = 12.0     # volume (0-100) que conta como fala, até medir o ruído da sala
SILENCE_SECONDS = 1.1        # silêncio que encerra a frase
MIN_VOICED_SECONDS = 0.35    # som acima do limiar; descarta cliques e batidas
MAX_PHRASE_SECONDS = 30.0    # evita gravar ruído contínuo para sempre
ECHO_TAIL_SECONDS = 0.35     # reverberação da própria voz após falar


class NoiseFloor:
    """Mede o ruído ambiente e ajusta o volume que conta como fala.

    Numa sala silenciosa uma voz baixa já passa; com ventilador ou ar-condicionado o limiar
    sobe para o ruído não virar frase. Volumes acima do limiar (fala) não entram na medição.
    """
    WINDOW = 160        # ~10 s de blocos de 1024 amostras a 16 kHz
    MIN_SAMPLES = 15    # ~1 s antes de confiar na medição
    MIN, MAX = 5.0, 40.0

    def __init__(self):
        self._levels: Deque[float] = deque(maxlen=self.WINDOW)

    @property
    def threshold(self) -> float:
        if len(self._levels) < self.MIN_SAMPLES:
            return DEFAULT_THRESHOLD
        noise = float(np.median(self._levels))
        return min(self.MAX, max(self.MIN, noise * 2.5 + 3.0))

    def observe(self, volume: float):
        if volume > self.threshold:
            return  # é fala (ou uma batida), não o ruído da sala
        self._levels.append(volume)


class VoiceIO:
    """Dona do microfone e do alto-falante, para que o assistente não ouça a si mesmo."""

    def __init__(self, sample_rate: int = 16000, voice_name: str = "Daniel"):
        self.sample_rate = sample_rate
        self.on_volume_level: Optional[Callable[[float], None]] = None
        self.on_phrase_recorded: Optional[Callable[[bytes], None]] = None
        self.on_barge_in: Optional[Callable[[], None]] = None

        self.is_recording = False
        self.is_playing = False
        self.noise = NoiseFloor()
        self.speaker = Speaker(
            voice_name,
            engine=resolve_engine(config.speech_engine, config.piper_model_path),
            piper_model=config.piper_model_path,
        )
        self.speaker.on_start = self._on_speech_start
        self.speaker.on_end = self._on_speech_end

        self._stream: Optional[sd.InputStream] = None
        self._speech_buffer: List[bytes] = []
        self._pre_roll: Deque[bytes] = deque(maxlen=5)  # ~0,3 s antes do limiar
        self._is_speaking_active = False
        self._voiced_blocks = 0
        self._last_speech_time = 0.0
        self._speech_lock = threading.Lock()
        self._stop_monitor = threading.Event()

        self._playback_started = 0.0
        self._playback_ended = 0.0
        self._echo_level = 0.0
        self._loud_blocks = 0
        self._interrupted = False

    @property
    def speech_threshold(self) -> float:
        """SPEECH_THRESHOLD no .env fixa o valor; sem ele, segue o ruído medido."""
        return config.speech_threshold if config.speech_threshold is not None else self.noise.threshold

    def set_volume_listener(self, callback: Callable[[float], None]):
        self.on_volume_level = callback

    def set_phrase_listener(self, callback: Callable[[bytes], None]):
        self.on_phrase_recorded = callback

    # ── Fala do assistente ───────────────────────────────────────────────────
    def _on_speech_start(self):
        self._playback_started = time.time()
        self._echo_level = 0.0
        self._loud_blocks = 0
        self._interrupted = False
        self.is_playing = True
        with self._speech_lock:
            self._reset_phrase()

    def _on_speech_end(self):
        # Após um barge-in o usuário já está falando: não descarta o começo da frase dele
        self._playback_ended = 0.0 if self._interrupted else time.time()
        self.is_playing = False

    def speak(self, text: str) -> threading.Event:
        return self.speaker.speak(text)

    def stop_speaking(self):
        self.speaker.stop()

    def _detect_barge_in(self, vol: float) -> bool:
        """Fala do usuário por cima do assistente: bem acima do eco medido nas caixas de som."""
        if time.time() - self._playback_started < 0.6:
            self._echo_level = max(self._echo_level, vol)
            return False
        if vol > max(20.0, self._echo_level * 2.0):
            self._loud_blocks += 1
        else:
            self._loud_blocks = 0
            self._echo_level = max(vol, self._echo_level * 0.98)
        return self._loud_blocks >= 4

    # ── Captura do microfone ─────────────────────────────────────────────────
    def _pcm_to_wav(self, pcm_data: bytes) -> bytes:
        buf = io.BytesIO()
        with wave.open(buf, "wb") as wf:
            wf.setnchannels(1)
            wf.setsampwidth(2)
            wf.setframerate(self.sample_rate)
            wf.writeframes(pcm_data)
        return buf.getvalue()

    def _reset_phrase(self):
        self._speech_buffer.clear()
        self._pre_roll.clear()
        self._voiced_blocks = 0
        self._is_speaking_active = False

    def _take_finished_phrase(self) -> Optional[bytes]:
        """Devolve o WAV da frase se ela terminou; senão None."""
        with self._speech_lock:
            if not self._is_speaking_active:
                return None
            size = sum(len(b) for b in self._speech_buffer)
            seconds = size / (self.sample_rate * 2)
            silence = time.time() - self._last_speech_time
            if silence <= SILENCE_SECONDS and seconds < MAX_PHRASE_SECONDS:
                return None
            pcm = b"".join(self._speech_buffer)
            voiced_seconds = self._voiced_blocks * BLOCK_SIZE / self.sample_rate
            self._reset_phrase()
        return self._pcm_to_wav(pcm) if voiced_seconds >= MIN_VOICED_SECONDS else None

    def _monitor_silence(self):
        while not self._stop_monitor.wait(0.15):
            phrase = self._take_finished_phrase()
            if phrase and self.on_phrase_recorded:
                try:
                    self.on_phrase_recorded(phrase)
                except Exception:
                    logger.exception("Erro ao despachar frase capturada")

    def _audio_input_callback(self, indata, frames, time_info, status):
        if status:
            logger.debug(f"Status do microfone: {status}")

        rms = np.sqrt(np.mean(indata ** 2))
        vol = min(100.0, float(rms * 400.0))
        if self.on_volume_level:
            self.on_volume_level(vol)

        if self.is_playing:
            if self._detect_barge_in(vol):
                logger.info("Barge-in detectado: interrompendo a fala.")
                self._loud_blocks = 0
                self._interrupted = True
                self.stop_speaking()
                if self.on_barge_in:
                    self.on_barge_in()
            return
        if time.time() - self._playback_ended < ECHO_TAIL_SECONDS or not self.on_phrase_recorded:
            return

        pcm16 = (np.clip(indata, -1.0, 1.0) * 32767).astype(np.int16).tobytes()
        threshold = self.speech_threshold
        with self._speech_lock:
            if not self._is_speaking_active:
                self.noise.observe(vol)
            if vol > threshold:
                if not self._is_speaking_active:
                    self._speech_buffer.extend(self._pre_roll)
                    self._pre_roll.clear()
                self._is_speaking_active = True
                self._voiced_blocks += 1
                self._last_speech_time = time.time()
            if self._is_speaking_active:
                self._speech_buffer.append(pcm16)
            else:
                self._pre_roll.append(pcm16)

    def start_listening(self) -> bool:
        if self.is_recording:
            return True
        try:
            self._stream = sd.InputStream(
                samplerate=self.sample_rate,
                channels=1,
                dtype="float32",
                callback=self._audio_input_callback,
                blocksize=BLOCK_SIZE,
            )
            self._stream.start()
        except Exception as e:
            logger.error(f"Microfone indisponível: {e}")
            self._stream = None
            return False
        self.is_recording = True
        self._stop_monitor = threading.Event()
        threading.Thread(target=self._monitor_silence, name="vad", daemon=True).start()
        logger.info("Microfone ativo.")
        return True

    def stop_listening(self):
        """Libera o microfone de verdade: o Windows deixa de mostrá-lo em uso."""
        self._stop_monitor.set()
        self.is_recording = False
        if self._stream:
            self._stream.stop()
            self._stream.close()
            self._stream = None
        with self._speech_lock:
            self._reset_phrase()
        logger.info("Microfone desligado.")
