"""Isola a suíte do computador: nada de cofre real, apps, clipboard, sons ou API."""
import pyperclip
import pytest

from core.config import config
from core.system.app_launcher import AppLauncher
from core.system import cache, quotes, weather, web_search
from core.system.audio_controller import AudioFeedback


@pytest.fixture(autouse=True)
def isolated_machine(monkeypatch, tmp_path):
    monkeypatch.setattr(config, "obsidian_vault_path", tmp_path / "config_vault")
    monkeypatch.setattr(config, "data_dir", tmp_path / "data")
    monkeypatch.setattr(config, "gemini_api_key", "")
    monkeypatch.setattr(config, "speech_threshold", None)  # calibração automática, seja qual for o .env
    monkeypatch.setattr(config, "local_wake_word", False)  # o daemon dos testes não carrega o Vosk
    monkeypatch.setattr(config, "speech_engine", "sapi")  # nem o Piper

    # Nenhum teste depende da internet: quem precisa de uma API simula a resposta
    def offline(*args, **kwargs):
        raise RuntimeError("rede bloqueada nos testes: simule a resposta da API")
    for module in (weather, web_search, quotes):
        monkeypatch.setattr(module, "_get", offline)
    cache.clear_all()  # um teste não vê o que outro consultou

    clipboard = {"text": ""}
    monkeypatch.setattr(pyperclip, "copy", lambda text: clipboard.update(text=text))
    monkeypatch.setattr(pyperclip, "paste", lambda: clipboard["text"])

    for sound in ("play_activation", "play_alert", "play_success"):
        monkeypatch.setattr(AudioFeedback, sound, staticmethod(lambda: None))

    calls = []
    monkeypatch.setattr(AppLauncher, "_send_key", staticmethod(lambda vk: calls.append(("key", vk)) or True))
    monkeypatch.setattr(AppLauncher, "_open", staticmethod(
        lambda target, app: calls.append(("open", target)) or {"success": True, "app": app}))
    monkeypatch.setattr(AppLauncher, "set_volume", staticmethod(lambda p: calls.append(("volume", p)) or True))
    monkeypatch.setattr(AppLauncher, "is_spotify_playing", staticmethod(lambda: None))
    monkeypatch.setattr(AppLauncher, "is_running", staticmethod(lambda name: True))
    monkeypatch.setattr(AppLauncher, "launch_vscode", classmethod(
        lambda cls, path=None: calls.append(("open", "vscode")) or {"success": True, "app": "VS Code"}))
    return calls
