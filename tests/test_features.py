"""Testes das melhorias: cada seção protege uma funcionalidade contra regressões."""
import io
import logging
import re
from pathlib import Path

import pytest

from core.config import config

ROOT = Path(__file__).resolve().parent.parent


# ── Dependências ─────────────────────────────────────────────────────────────
def _requirements(path: Path):
    lines = [l.split("#")[0].strip() for l in path.read_text(encoding="utf-8").splitlines()]
    return [l for l in lines if l and not l.startswith("-r")]


def test_runtime_dependencies_are_pinned():
    """Uma versão nova de biblioteca não pode quebrar o Jarvis sem ninguém mudar nada."""
    for line in _requirements(ROOT / "core/requirements.txt"):
        assert re.fullmatch(r"[A-Za-z0-9_.\-\[\]]+==[\w.]+", line), f"versão não fixada: {line}"


def test_test_tools_stay_out_of_the_runtime():
    runtime = {l.split("==")[0].lower() for l in _requirements(ROOT / "core/requirements.txt")}
    assert "pytest" not in runtime
    dev = (ROOT / "requirements-dev.txt").read_text(encoding="utf-8")
    assert "pytest==" in dev and "-r core/requirements.txt" in dev
    assert "-r requirements-dev.txt" in (ROOT / "requirements.txt").read_text(encoding="utf-8")


def test_start_script_reinstalls_when_requirements_change():
    """Antes, o start.bat só instalava se um import falhasse: dependências novas nunca chegavam."""
    script = (ROOT / "start.bat").read_text(encoding="utf-8")
    assert "fc /b core\\requirements.txt venv\\requirements.installed" in script
    assert "copy /y core\\requirements.txt venv\\requirements.installed" in script


# ── Modelos ──────────────────────────────────────────────────────────────────
def test_fallback_models_come_from_the_env(monkeypatch):
    from core.config import JarvisConfig
    monkeypatch.setenv("GEMINI_FALLBACK_MODELS", " modelo-a, modelo-b ,,")
    assert JarvisConfig().gemini_fallback_models == ["modelo-a", "modelo-b"]
    monkeypatch.delenv("GEMINI_FALLBACK_MODELS")
    assert JarvisConfig().gemini_fallback_models  # sem variável, há uma lista padrão


def test_brain_tries_the_configured_models_in_order(monkeypatch, tmp_path):
    import asyncio
    from types import SimpleNamespace
    from unittest.mock import MagicMock
    from google.genai import errors
    from core.brain.live_client import GeminiBrain

    monkeypatch.setattr(config, "gemini_model", "principal")
    monkeypatch.setattr(config, "gemini_fallback_models", ["reserva-1", "reserva-2"])
    brain = GeminiBrain.__new__(GeminiBrain)
    brain._cooldown = {}
    tried = []

    def generate(model, contents, config):
        tried.append(model)
        if model != "reserva-2":
            raise errors.APIError(503, {"error": {"code": 503, "message": "x", "status": "X"}})
        return SimpleNamespace(text="ok")
    brain.client = MagicMock()
    brain.client.models.generate_content.side_effect = generate
    assert asyncio.run(brain._generate([], None)).text == "ok"
    assert tried == ["principal", "reserva-1", "reserva-2"]


# ── Logs ─────────────────────────────────────────────────────────────────────
def test_logs_never_contain_the_api_key(monkeypatch):
    from core.log_safety import RedactSecrets
    key = "AIzaSyD" + "x" * 32
    monkeypatch.setattr(config, "gemini_api_key", key)
    out = io.StringIO()
    handler = logging.StreamHandler(out)
    handler.addFilter(RedactSecrets())
    log = logging.getLogger("teste-segredos")
    log.addHandler(handler)
    try:
        log.warning("falhou com a chave %s", key)
        log.warning("GET https://generativelanguage.googleapis.com/v1/models?key=abc123&alt=json")
        log.warning("outra chave AIzaSy" + "B" * 33)
        try:
            raise RuntimeError(f"erro com {key}")
        except RuntimeError:
            log.exception("com traceback")
    finally:
        log.removeHandler(handler)
    text = out.getvalue()
    assert key not in text and "abc123" not in text and "AIzaSy" + "B" * 33 not in text
    assert text.count("[oculto]") >= 4


def test_core_logging_uses_the_redaction_filter(monkeypatch, tmp_path):
    from core import main
    from core.log_safety import RedactSecrets
    monkeypatch.setattr(main, "ROOT_DIR", tmp_path)
    root = logging.getLogger()
    before = list(root.handlers)
    monkeypatch.setattr(root, "handlers", [])
    try:
        main.configure_logging()
        assert root.handlers and all(any(isinstance(f, RedactSecrets) for f in h.filters) for h in root.handlers)
    finally:
        for h in root.handlers:
            h.close()
        root.handlers = before
