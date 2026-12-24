"""Diagnóstico de voz: microfone, ruído da sala, palavra de ativação local e fala.

Uso (com o Jarvis fechado, para o microfone estar livre):
    venv\\Scripts\\python -m core.diagnostics.voice
"""
import argparse
import io
import wave
from typing import Dict, List, Optional

import numpy as np

from core.brain.voice_io import BLOCK_SIZE, MIN_VOICED_SECONDS, NoiseFloor
from core.config import config

RATE = 16000


def _volumes(samples: np.ndarray) -> List[float]:
    """Volume (0-100) de cada bloco, na mesma escala que o Jarvis usa para detectar fala."""
    samples = np.asarray(samples, dtype=np.float32).reshape(-1)
    return [min(100.0, float(np.sqrt(np.mean(samples[i:i + BLOCK_SIZE] ** 2)) * 400.0))
            for i in range(0, len(samples) - BLOCK_SIZE + 1, BLOCK_SIZE)]


def _br(value: float) -> str:
    return f"{value:.1f}".replace(".", ",")


def measure_noise(samples: np.ndarray) -> Dict:
    floor = NoiseFloor()
    volumes = _volumes(samples)
    for volume in volumes:
        floor.observe(volume)
    threshold = floor.threshold
    verdict = "silenciosa" if threshold <= 10 else "normal" if threshold <= 20 else "barulhenta"
    return {"level": float(np.median(volumes)) if volumes else 0.0, "threshold": threshold, "verdict": verdict}


def check_phrase(samples: np.ndarray, threshold: float) -> Dict:
    volumes = _volumes(samples)
    peak = max(volumes, default=0.0)
    voiced = sum(1 for v in volumes if v > threshold) * BLOCK_SIZE / RATE
    advice = ""
    if peak <= threshold:
        advice = ("O microfone não captou voz acima do limiar: confira se ele está mudo, o volume de entrada "
                  "nas configurações de som do Windows ou fale mais perto.")
    elif voiced < MIN_VOICED_SECONDS:
        advice = "A fala captada foi curta demais para virar uma frase: fale a frase inteira, sem pausas longas."
    return {"peak": peak, "voiced_seconds": voiced, "advice": advice}


def to_wav(samples: np.ndarray) -> bytes:
    pcm = (np.clip(np.asarray(samples, dtype=np.float32).reshape(-1), -1.0, 1.0) * 32767).astype(np.int16)
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as audio:
        audio.setnchannels(1)
        audio.setsampwidth(2)
        audio.setframerate(RATE)
        audio.writeframes(pcm.tobytes())
    return buffer.getvalue()


def format_report(devices: List[str], default: str, noise: Dict, phrase: Dict, heard: Optional[str],
                  passes_filter: Optional[bool], engine: str) -> str:
    count = f"{len(devices)} microfone{'s' if len(devices) != 1 else ''}"
    lines = [
        f"Microfones: {count} encontrado{'s' if len(devices) != 1 else ''}. Microfone padrão: {default or 'nenhum'}",
        f"Sala {noise['verdict']}: ruído {_br(noise['level'])}, limiar calibrado: {_br(noise['threshold'])}",
        f"Frase de teste: pico {_br(phrase['peak'])}, {_br(phrase['voiced_seconds'])} s de voz",
    ]
    if phrase["advice"]:
        lines.append(f"  Atenção: {phrase['advice']}")
    if heard is None:
        lines.append("Palavra de ativação local: Vosk ou modelo não instalado (as frases vão todas ao Gemini)")
    else:
        destiny = "seguiria para o Gemini" if passes_filter else "seria descartada no computador"
        lines.append(f"Vosk entendeu: \"{heard}\" e a frase {destiny}")
    lines.append(f"Voz: {'Piper' if engine == 'piper' else 'Windows (SAPI)'}")
    return "\n".join(lines)


def main(argv: Optional[List[str]] = None):
    import sounddevice as sd
    from core.brain.speech import Speaker, resolve_engine
    from core.brain.wake_word import load_filter, might_be_wake

    parser = argparse.ArgumentParser(description="Diagnóstico de voz do Jarvis")
    parser.add_argument("--no-speak", action="store_true", help="não testar a fala")
    args = parser.parse_args(argv)

    devices = [d["name"] for d in sd.query_devices() if d["max_input_channels"] > 0]
    try:
        default = sd.query_devices(kind="input")["name"]
    except Exception:
        default = ""

    print("Medindo o ruído da sala por 3 segundos: fique em silêncio...")
    noise_audio = sd.rec(3 * RATE, samplerate=RATE, channels=1, dtype="float32")
    sd.wait()
    noise = measure_noise(noise_audio[:, 0])

    print('Agora diga: "Jarvis, que horas são?" (4 segundos)')
    phrase_audio = sd.rec(4 * RATE, samplerate=RATE, channels=1, dtype="float32")
    sd.wait()
    phrase = check_phrase(phrase_audio[:, 0], noise["threshold"])

    wake_word = config.wake_word if config.wake_word != "off" else "jarvis"
    wake = load_filter(config.vosk_model_path, wake_word)
    heard = wake.transcribe(to_wav(phrase_audio[:, 0])) if wake else None
    passes = might_be_wake(heard, wake_word) if heard is not None else None

    engine = resolve_engine(config.speech_engine, config.piper_model_path)
    if not args.no_speak:
        print("Testando a fala...")
        speaker = Speaker(config.speech_voice, engine=engine, piper_model=config.piper_model_path)
        speaker.speak("Teste de voz do Jarvis. Se o senhor está me ouvindo, a fala está funcionando.").wait(30)
        engine = speaker.engine  # pode ter voltado para a SAPI

    print()
    print(format_report(devices, default, noise, phrase, heard, passes, engine))


if __name__ == "__main__":
    main()
