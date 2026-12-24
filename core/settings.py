"""Configurações que o usuário muda pelo HUD, em data/settings.json.

Valem por cima do .env. Segredos (chave da API) e opções técnicas continuam só no .env.
"""
import json
import logging
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

logger = logging.getLogger("Settings")


def _text(value: Any) -> str:
    return str(value or "").strip()


def _wake_word(value: Any) -> Optional[str]:
    word = _text(value).lower()
    return word if word and " " not in word else None


def _engine(value: Any) -> Optional[str]:
    engine = _text(value).lower()
    return engine if engine in {"auto", "piper", "sapi"} else None


def _calendar(value: Any) -> Optional[str]:
    url = _text(value)
    return url if not url or url.startswith("https://") else None


def _bool(value: Any) -> Optional[bool]:
    return value if isinstance(value, bool) else None


# nome: (normalizar, mensagem quando inválido, precisa reiniciar)
FIELDS: Dict[str, tuple] = {
    "home_city": (_text, "", False),
    "wake_word": (_wake_word, "Palavra de ativação: escreva uma palavra ou off.", False),
    "local_wake_word": (_bool, "Pré-filtro local: ligado ou desligado.", True),
    "speech_engine": (_engine, "Voz: escolha auto, piper ou sapi.", True),
    "speech_voice": (_text, "", True),
    "calendar_ics_url": (_calendar, "Agenda: use o endereço https do calendário.", False),
}


class UserSettings:
    def __init__(self, path: Path):
        self.path = Path(path)

    def _saved(self) -> Dict[str, Any]:
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            return data if isinstance(data, dict) else {}
        except FileNotFoundError:
            return {}
        except (OSError, ValueError) as e:
            logger.warning(f"Configurações ignoradas, arquivo ilegível: {type(e).__name__}")
            return {}

    def apply(self, config: Any):
        """Na inicialização: o que foi salvo pelo HUD vale por cima do .env."""
        for name, value in self._saved().items():
            if name in FIELDS:
                normalized = FIELDS[name][0](value)
                if normalized is not None:
                    setattr(config, name, normalized)

    def update(self, config: Any, changes: Dict[str, Any]) -> List[str]:
        """Valida tudo antes de mudar algo: com um erro, nada é salvo. Devolve os erros."""
        accepted, errors = {}, []
        for name, value in changes.items():
            if name not in FIELDS:
                continue  # nunca chave da API nem caminhos
            normalize, error, _ = FIELDS[name]
            normalized = normalize(value)
            if normalized is None:
                errors.append(error)
            else:
                accepted[name] = normalized
        if errors:
            return errors
        saved = {**self._saved(), **accepted}
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(saved, ensure_ascii=False, indent=2), encoding="utf-8")
        for name, value in accepted.items():
            setattr(config, name, value)
        logger.info(f"Configurações alteradas: {', '.join(sorted(accepted)) or 'nenhuma'}")
        return []

    def snapshot(self, config: Any) -> Dict[str, Any]:
        return {
            "values": {name: getattr(config, name) for name in FIELDS},
            "restart": [name for name, (_, _, restart) in FIELDS.items() if restart],
        }
