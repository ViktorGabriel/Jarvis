"""Mantém segredos fora dos logs: a chave do Gemini aparece em erros e URLs da API."""
import logging
import re

from core.config import config

MASK = "[oculto]"
_PATTERNS = [
    re.compile(r"AIza[0-9A-Za-z_\-]{35}"),           # formato das chaves do Google
    re.compile(r"(?<=[?&]key=)[^&\s'\"]+"),           # ?key=... em URLs
    re.compile(r"(?<=/private-)[0-9a-fA-F]+"),      # endereço secreto do Google Agenda
]
_FORMATTER = logging.Formatter()


def redact(text: str) -> str:
    if config.gemini_api_key:
        text = text.replace(config.gemini_api_key, MASK)
    for pattern in _PATTERNS:
        text = pattern.sub(MASK, text)
    return text


class RedactSecrets(logging.Filter):
    """Reescreve a mensagem e o traceback do registro antes de ir para o console ou arquivo."""

    def filter(self, record: logging.LogRecord) -> bool:
        record.msg, record.args = redact(record.getMessage()), None
        if record.exc_info and not record.exc_text:
            record.exc_text = _FORMATTER.formatException(record.exc_info)
        if record.exc_text:
            record.exc_text = redact(record.exc_text)
        return True
