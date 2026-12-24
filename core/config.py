import os
from pathlib import Path
from typing import List, Optional
from pydantic import BaseModel, Field
from dotenv import load_dotenv

load_dotenv()

BASE_DIR = Path(__file__).resolve().parent.parent


def _env(name: str, default: str = "") -> str:
    """Lê a variável tratando valor em branco como ausente."""
    return (os.getenv(name) or "").strip() or default


def _env_list(name: str, default: str) -> List[str]:
    return [item.strip() for item in _env(name, default).split(",") if item.strip()]


def _env_optional(name: str, default: str) -> str:
    """Valor que pode ser desligado com "off" (em branco vale o padrão, como nas outras variáveis)."""
    value = _env(name, default)
    return "" if value.lower() in ("", "off") else value


def _env_bool(name: str, default: bool) -> bool:
    return _env(name, "1" if default else "0").lower() in ("1", "true", "yes", "sim", "on")


class JarvisConfig(BaseModel):
    # API e rede
    gemini_api_key: str = Field(default_factory=lambda: _env("GEMINI_API_KEY"))
    gemini_model: str = Field(default_factory=lambda: _env("GEMINI_MODEL", "gemini-3.5-flash-lite"))
    # Contingência para picos de demanda, do mais rápido ao mais lento
    gemini_fallback_models: List[str] = Field(default_factory=lambda: _env_list(
        "GEMINI_FALLBACK_MODELS",
        "gemini-3.5-flash-lite,gemini-flash-lite-latest,gemini-3.5-flash,gemini-flash-latest",
    ))
    # Pedidos complexos (planejar, analisar, escrever textos) vão antes para este; off desliga
    gemini_complex_model: str = Field(default_factory=lambda: _env_optional("GEMINI_COMPLEX_MODEL", "gemini-3.6-flash"))
    gemini_timeout_s: int = Field(default_factory=lambda: int(_env("GEMINI_TIMEOUT", "25")))
    ws_host: str = Field(default_factory=lambda: _env("WS_HOST", "127.0.0.1"))
    ws_port: int = Field(default_factory=lambda: int(_env("WS_PORT", "8765")))

    # Cofre do Obsidian
    obsidian_vault_path: Path = Field(
        default_factory=lambda: Path(_env("OBSIDIAN_VAULT_PATH", str(BASE_DIR / "vault")))
    )

    # Voz
    mic_enabled: bool = Field(default_factory=lambda: _env_bool("MIC_ENABLED", True))
    speech_enabled: bool = Field(default_factory=lambda: _env_bool("SPEECH_ENABLED", True))
    speech_voice: str = Field(default_factory=lambda: _env("SPEECH_VOICE", "Daniel"))
    # "off" desliga a exigência da palavra de ativação
    wake_word: str = Field(default_factory=lambda: _env("WAKE_WORD", "jarvis").lower())
    # Pré-filtro offline da palavra de ativação; sem o modelo baixado, tudo segue para o Gemini
    # Voz: auto usa o Piper quando o modelo está baixado; sapi é a voz do Windows (SPEECH_VOICE)
    speech_engine: str = Field(default_factory=lambda: _env("SPEECH_ENGINE", "auto").lower())
    piper_model_path: Path = Field(default_factory=lambda: Path(_env("PIPER_MODEL_PATH", str(BASE_DIR / "models" / "piper" / "pt_BR-faber-medium.onnx"))))
    local_wake_word: bool = Field(default_factory=lambda: _env_bool("LOCAL_WAKE_WORD", True))
    vosk_model_path: Path = Field(default_factory=lambda: Path(_env("VOSK_MODEL_PATH", str(BASE_DIR / "models" / "vosk-model-small-pt-0.3"))))
    sample_rate: int = Field(default=16000)

    # Dados do Jarvis (lembretes, histórico, caches), fora do git
    data_dir: Path = Field(default_factory=lambda: Path(_env("JARVIS_DATA_DIR", str(BASE_DIR / "data"))))

    # Cidade usada quando a pergunta sobre o clima não diz qual
    home_city: str = Field(default_factory=lambda: _env("HOME_CITY"))
    # Endereço secreto iCal do Google Agenda: só leitura
    calendar_ics_url: str = Field(default_factory=lambda: _env("GOOGLE_CALENDAR_ICS_URL"))
    # Volume (0-100) que conta como fala. Vazio: calibrado pelo ruído da sala
    speech_threshold: Optional[float] = Field(
        default_factory=lambda: float(_env("SPEECH_THRESHOLD")) if _env("SPEECH_THRESHOLD") else None
    )
    gemini_embedding_model: str = Field(default_factory=lambda: _env("GEMINI_EMBEDDING_MODEL", "gemini-embedding-001"))


config = JarvisConfig()
