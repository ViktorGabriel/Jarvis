"""Regressões encontradas com o daemon rodando de verdade.

Os testes de ponta a ponta passam pelo WebSocket real: foi por usar mocks nesse ponto
que a suíte antiga ficava verde com a aprovação do HUD travada.
"""
import asyncio
import contextlib
import json
import threading
import time
from datetime import datetime, timedelta
from types import SimpleNamespace
from unittest.mock import MagicMock

import httpx
import numpy as np
import pytest
import websockets
from google.genai import errors

from core.brain.intents import match_intent
from core.brain.live_client import GeminiBrain
from core.brain.speech import to_speakable
from core.brain.tools import TOOL_LABELS, ToolSet
from core.brain.voice_io import VoiceIO
from core.config import config
from core.engineering.diff_engine import DiffEngine, WorkspaceFiles
from core.engineering.runner import is_test_command
from core.governance.interceptor import SafetyTicket
from core.governance.policy import GovernancePolicy, RiskLevel
from core.system.app_launcher import AppLauncher
from core.system.telemetry_service import TelemetryService
from core.main import JarvisDaemon, _stop_when_parent_exits, has_wake_word, parse_voice_decision
from core.obsidian.journal import JournalManager
from core.obsidian.rag import VaultRAG
from core.obsidian.vault_manager import ObsidianVaultManager
from core.system.focus_manager import FocusManager
from core.system.workspace_orchestrator import WorkspaceOrchestrator


# ── Daemon de ponta a ponta ──────────────────────────────────────────────────
class Hud:
    """Cliente mínimo que se comporta como o HUD."""

    def __init__(self, ws):
        self.ws = ws

    async def send(self, event, **data):
        await self.ws.send(json.dumps({"event": event, "data": data}))

    async def wait(self, event, timeout=5, **match):
        async def scan():
            while True:
                packet = json.loads(await self.ws.recv())
                if packet["event"] == event and all(packet["data"].get(k) == v for k, v in match.items()):
                    return packet["data"]
        return await asyncio.wait_for(scan(), timeout)


@contextlib.asynccontextmanager
async def running_daemon(monkeypatch):
    monkeypatch.setattr(config, "ws_port", 0)
    monkeypatch.setattr(config, "speech_enabled", False)
    daemon = JarvisDaemon()
    daemon._loop = asyncio.get_running_loop()
    await daemon.server.start()
    url = f"ws://127.0.0.1:{daemon.server._server.sockets[0].getsockname()[1]}"
    try:
        yield daemon, url
    finally:
        await daemon.server.stop()


def test_approval_requested_from_hud_can_be_answered(monkeypatch):
    """O comando e a decisão chegam pela mesma conexão: um não pode bloquear a leitura do outro."""
    async def scenario(approved):
        async with running_daemon(monkeypatch) as (daemon, url):
            async def guarded(text):
                ok = await daemon.interceptor.guard_command("git push origin main")
                return {"reply": "enviado" if ok else "recusado"}
            daemon.brain.process_user_intent = guarded
            async with websockets.connect(url) as ws:
                hud = Hud(ws)
                await hud.send("USER_INPUT", text="faça o push")
                ticket = await hud.wait("SAFETY_APPROVAL_REQUEST")
                await hud.send("SAFETY_DECISION", ticket_id=ticket["ticket_id"], approved=approved)
                await hud.wait("SAFETY_RESOLVED", ticket_id=ticket["ticket_id"])
                return (await hud.wait("TRANSCRIPT", sender="jarvis"))["text"]

    assert asyncio.run(scenario(True)) == "enviado"
    assert asyncio.run(scenario(False)) == "recusado"
    assert asyncio.run(scenario("false")) == "recusado"  # só True literal aprova


def test_foreign_websites_cannot_connect(monkeypatch):
    async def scenario():
        async with running_daemon(monkeypatch) as (_, url):
            for origin in ("https://evil.example", "null", "http://localhost:3000"):
                with pytest.raises(websockets.exceptions.InvalidStatus):
                    async with websockets.connect(url, origin=origin):
                        pass
            for origin in (None, "file://", "http://localhost:5173"):
                async with websockets.connect(url, origin=origin) as ws:
                    await Hud(ws).wait("STATE_UPDATE")
    asyncio.run(scenario())


def test_diff_is_reviewed_and_applied_by_the_server(monkeypatch, tmp_path):
    async def scenario():
        async with running_daemon(monkeypatch) as (daemon, url):
            daemon.files.root = tmp_path
            target = tmp_path / "app.py"
            target.write_bytes(b"a = 1\r\nb = 2\r\n")
            async with websockets.connect(url) as ws:
                hud = Hud(ws)
                await hud.wait("VOICE_STATUS")
                # Caminho e conteúdo vindos do cliente são ignorados
                await hud.send("DIFF_DECISION", approved=True, file_path=str(tmp_path / "pwned"), new_content="x")

                edit = asyncio.create_task(daemon.files.propose("app.py", "a = 1\nb = 3\n"))
                preview = await hud.wait("DIFF_PREVIEW")
                assert (preview["additions"], preview["deletions"]) == (1, 1)
                assert target.read_bytes() == b"a = 1\r\nb = 2\r\n"
                await hud.send("DIFF_DECISION", diff_id=preview["diff_id"], approved=True)
                assert "aplicada" in (await edit)[1]
            assert target.read_bytes() == b"a = 1\r\nb = 3\r\n"  # CRLF preservado
            assert not (tmp_path / "pwned").exists()
    asyncio.run(scenario())


def test_pending_approval_is_resent_to_a_reopened_hud(monkeypatch):
    async def scenario():
        async with running_daemon(monkeypatch) as (daemon, url):
            waiting = asyncio.create_task(daemon.interceptor.guard_command("rm -rf build"))
            await asyncio.sleep(0.05)
            async with websockets.connect(url) as ws:
                ticket = await Hud(ws).wait("SAFETY_APPROVAL_REQUEST")
                await Hud(ws).send("SAFETY_DECISION", ticket_id=ticket["ticket_id"], approved=False)
                assert await waiting is False
    asyncio.run(scenario())


def test_command_can_be_interrupted_and_errors_return_to_idle(monkeypatch):
    async def scenario():
        async with running_daemon(monkeypatch) as (daemon, url):
            async with websockets.connect(url) as ws:
                hud = Hud(ws)
                daemon.brain.process_user_intent = lambda text: asyncio.sleep(60)
                await hud.send("USER_INPUT", text="algo demorado")
                await hud.wait("STATE_UPDATE", state="thinking")
                await hud.send("INTERRUPT")
                await hud.wait("NOTIFICATION")
                await hud.wait("STATE_UPDATE", state="idle")

                async def broken(text):
                    raise RuntimeError("boom")
                daemon.brain.process_user_intent = broken
                await hud.send("USER_INPUT", text="quebre")
                assert "erro interno" in (await hud.wait("TRANSCRIPT", sender="jarvis"))["text"]
                await hud.wait("STATE_UPDATE", state="idle")
    asyncio.run(scenario())


def test_deep_work_from_hud_updates_status_and_journal(monkeypatch):
    async def scenario():
        async with running_daemon(monkeypatch) as (daemon, url):
            async with websockets.connect(url) as ws:
                hud = Hud(ws)
                await hud.send("DEEP_WORK_TOGGLE", enable=True, duration=45)
                assert (await hud.wait("SYSTEM_METRICS"))["deep_work"]["target_seconds"] == 45 * 60
                daemon.focus.session_start_time -= 600
                await hud.send("DEEP_WORK_TOGGLE", enable=False)
                assert (await hud.wait("SYSTEM_METRICS"))["deep_work"]["is_active"] is False
            assert "`10 min`" in daemon.journal.get_or_create_daily_note().read_text(encoding="utf-8")
    asyncio.run(scenario())


# ── Voz ──────────────────────────────────────────────────────────────────────
@pytest.mark.parametrize("spoken, expected", [
    ("Autorizado.", True),
    ("Jarvis, pode executar", True),
    ("Não autorizado", False),
    ("cancelar", False),
    ("não", False),
    ("quem foi autorizado a mexer nisso?", None),
    ("que horas são?", None),
])
def test_voice_decision_never_approves_by_accident(spoken, expected):
    assert parse_voice_decision(spoken) is expected


def test_only_speech_addressed_to_jarvis_becomes_a_command(monkeypatch):
    async def scenario():
        async with running_daemon(monkeypatch) as (daemon, _):
            commands = []

            async def record(text):
                commands.append(text)
                return {"reply": "ok"}
            daemon.brain.process_user_intent = record

            async def hear(text):
                daemon.brain.transcribe_audio = lambda wav: asyncio.sleep(0, result=text)
                await daemon._process_speech(b"")

            await hear("que horas é o jogo hoje?")
            assert commands == []
            await hear("Jarvis, que horas são?")
            await hear("e amanhã?")  # continuação imediata não precisa do nome
            assert commands == ["Jarvis, que horas são?", "e amanhã?"]
            daemon._follow_up_until = 0
            await hear("vou almoçar")
            assert len(commands) == 2
    asyncio.run(scenario())


def test_wake_word_variants():
    assert has_wake_word("Ei, Járvis! Abra o Spotify", "jarvis")
    assert not has_wake_word("jarvisson chegou", "jarvis")
    assert has_wake_word("qualquer coisa", "off")


def _block(volume):
    return np.full((1024, 1), volume / 400.0, dtype=np.float32)


def test_assistant_does_not_listen_to_itself():
    voice = VoiceIO()
    voice.set_phrase_listener(lambda wav: None)
    voice.stop_speaking = MagicMock()
    voice._on_speech_start()
    voice._audio_input_callback(_block(30), 1024, None, None)  # eco medido no início
    voice._playback_started -= 1
    for _ in range(20):
        voice._audio_input_callback(_block(35), 1024, None, None)
    voice.stop_speaking.assert_not_called()
    assert not voice._speech_buffer

    for _ in range(4):
        voice._audio_input_callback(_block(90), 1024, None, None)  # usuário fala por cima
    voice.stop_speaking.assert_called_once()


def test_continuous_noise_does_not_record_forever():
    voice = VoiceIO()
    voice.set_phrase_listener(lambda wav: None)
    for _ in range(int(31 * 16000 / 1024)):
        voice._audio_input_callback(_block(50), 1024, None, None)
    assert voice._take_finished_phrase() is not None
    assert not voice._speech_buffer


def test_clicks_are_not_sent_for_transcription():
    voice = VoiceIO()
    voice.set_phrase_listener(lambda wav: None)
    for volume in [90, 90] + [0] * 30:
        voice._audio_input_callback(_block(volume), 1024, None, None)
    voice._last_speech_time -= 5
    assert voice._take_finished_phrase() is None


def test_speech_text_is_clean_and_bounded():
    spoken = to_speakable("## Título\n**Feito** em `x.py`: [doc](http://a.b) https://x.y 🚀\n```py\nx=1\n```")
    assert not any(c in spoken for c in "#*`[]🚀") and "http" not in spoken and "x=1" not in spoken
    assert len(to_speakable("Uma frase comum. " * 200)) < 700


# ── Atalhos ──────────────────────────────────────────────────────────────────
@pytest.mark.parametrize("text, expected", [
    ("encerrar modo deep work", ("deep_work", {"action": "stop"})),
    ("Jarvis, iniciar foco de 25 minutos", ("deep_work", {"action": "start", "minutes": 25})),
    ("foco por 2 horas", ("deep_work", {"action": "start", "minutes": 120})),
    ("ativar workspace deep_work", ("activate_workspace", {"mode": "deep_work"})),
    ("modo estudo", ("activate_workspace", {"mode": "study"})),
    ("pausar spotify", ("media_control", {"action": "pause"})),
    ("despausar música", ("media_control", {"action": "play"})),
    ("próxima música", ("media_control", {"action": "next"})),
    ("abrir o spotify", ("open_app", {"name": "spotify"})),
    ("volume em 30%", ("volume", {"action": "set", "percent": 30})),
    ("fechar diário", ("close_daily_journal", {})),
    ("J.A.R.V.I.S, gere minha Daily Note de hoje", ("open_daily_note", {})),
    ("simular procedimento limpeza-ambiente", ("execute_sop", {"sop_name": "limpeza-ambiente", "dry_run": True})),
    ("como está a máquina?", ("get_system_telemetry", {"metric": "summary"})),
    ("Anote na inbox: Revisar API do João", ("capture_to_inbox", {"content": "Revisar API do João", "type": "thought"})),
])
def test_shortcuts(text, expected):
    assert match_intent(text) == expected


@pytest.mark.parametrize("text", [
    "qual o valor do dólar em reais?",
    "o que você acha do spotify?",
    "escreva um texto sobre o modo de vida rural",
    "não quero encerrar o deep work agora",
    "me explica como funciona o uso de memória no python",
    "qual a diferença entre pausar e parar um container?",
])
def test_ordinary_sentences_go_to_the_model(text):
    assert match_intent(text) is None


# ── Sites ────────────────────────────────────────────────────────────────────
@pytest.mark.parametrize("text, expected", [
    ("abre o xvideos.com", "xvideos.com"),
    ("Jarvis, acessa https://www.reddit.com/r/brasil", "https://www.reddit.com/r/brasil"),
    ("entra no xvideos ponto com por favor", "xvideos.com"),
    ("abre o site do g1", "g1"),
    ("abrir a página da receita federal.", "receita federal"),
    ("vai para o site xvideos", "xvideos"),
])
def test_any_site_opens_without_the_model(text, expected):
    assert match_intent(text) == ("open_website", {"url": expected})


@pytest.mark.parametrize("text", [
    "abre o arquivo main.py",
    "abre o main.py",
    "abre a planilha de custos",
    "vai chover amanhã?",
])
def test_open_requests_that_are_not_sites_go_to_the_model(text):
    assert match_intent(text) is None


def test_apps_keep_priority_over_sites():
    assert match_intent("abre o google") == ("open_app", {"name": "browser"})


@pytest.mark.parametrize("target, url", [
    ("xvideos.com", "https://xvideos.com"),
    ("WWW.Reddit.com/r/brasil", "https://www.reddit.com/r/brasil"),
    ("https://exemplo.com.br/a?b=1", "https://exemplo.com.br/a?b=1"),
    ("receita federal", "https://duckduckgo.com/?q=%21ducky+receita+federal&kp=-2"),
])
def test_site_names_and_domains_become_addresses(target, url):
    assert AppLauncher.website_url(target) == url


def test_website_tool_never_opens_other_schemes(monkeypatch):
    tools = ToolSet.__new__(ToolSet)
    opened = []
    monkeypatch.setattr(AppLauncher, "_open", classmethod(lambda cls, target, app: opened.append(target) or {"success": True, "app": app}))
    for target in ["file:///C:/Windows/System32/calc.exe", "javascript:alert(1)", "C:\\Windows\\notepad.exe"]:
        tools.open_website(target)
    assert all(t.startswith("https://duckduckgo.com/?q=") for t in opened)
    assert tools.open_website("xvideos.com") == "Abrindo xvideos.com, senhor." and opened[-1] == "https://xvideos.com"


# ── Clima e pesquisa ─────────────────────────────────────────────────────────
@pytest.mark.parametrize("text, city, days", [
    ("como está o clima em Contagem?", "contagem", 0),
    ("Jarvis, previsão do tempo para Belo Horizonte amanhã", "belo horizonte", 1),
    ("vai chover em São Paulo depois de amanhã?", "sao paulo", 2),
    ("temperatura em BH agora", "bh", 0),
    ("clima de Contagem hoje", "contagem", 0),
    ("como vai estar o tempo amanhã no Rio de Janeiro", "rio de janeiro", 1),
])
def test_weather_questions_are_answered_without_the_model(text, city, days):
    assert match_intent(text) == ("get_weather", {"city": city, "days_ahead": days})


@pytest.mark.parametrize("text", [
    "quanto tempo de execução levou o pytest?",
    "qual a temperatura da cpu?",
    "o clima na empresa está tenso",
    "como está o clima no trabalho?",
])
def test_sentences_that_only_look_like_weather_go_to_the_model(text):
    assert match_intent(text) is None


_GEO = {"results": [
    {"name": "Contagem", "admin1": "Minas Gerais", "country": "Brasil", "country_code": "BR", "latitude": -19.93, "longitude": -44.05},
    {"name": "Contagem", "admin1": "Distrito Federal", "country": "Brasil", "country_code": "BR", "latitude": -15.65, "longitude": -47.88},
]}
_FORECAST = {
    "current": {"temperature_2m": 24.4, "apparent_temperature": 25.1, "relative_humidity_2m": 61,
                "weather_code": 2, "wind_speed_10m": 9.7},
    "daily": {"time": ["2026-12-24", "2026-12-25", "2026-12-26"], "weather_code": [2, 63, 0],
              "temperature_2m_min": [17.2, 18.0, 16.4], "temperature_2m_max": [28.3, 25.6, 29.9],
              "precipitation_probability_max": [30, 85, 5]},
}


@pytest.fixture
def open_meteo(monkeypatch):
    """Responde como a API do Open-Meteo e guarda o que foi pedido."""
    from core.system import weather
    asked = []

    def fake_get(url, params):
        asked.append((url, dict(params)))
        if "geocoding" in url:
            name = params["name"].lower()
            return _GEO if name == "contagem" else {"results": [{**_GEO["results"][0], "name": params["name"]}]} if name != "xyzw" else {}
        return _FORECAST
    monkeypatch.setattr(weather, "_get", fake_get)
    return asked


def test_weather_report_is_spoken_in_plain_portuguese(open_meteo):
    reply = ToolSet.__new__(ToolSet).get_weather("Contagem")
    assert reply.startswith("Em Contagem (MG), agora faz 24 graus")
    for part in ["sensação de 25 graus", "parcialmente nublado", "umidade de 61%", "mínima de 17 e máxima de 28 graus", "30% de chance de chuva"]:
        assert part in reply
    assert "°" not in reply


def test_weather_forecast_for_another_day_and_state(open_meteo):
    reply = ToolSet.__new__(ToolSet).get_weather("Contagem, DF", days_ahead=1)
    assert reply.startswith("Amanhã (25/12) em Contagem (DF)") and "chuva moderada" in reply and "85%" in reply
    assert open_meteo[-1][1]["latitude"] == -15.65


def test_weather_aliases_and_honest_failures(open_meteo, monkeypatch):
    tools = ToolSet.__new__(ToolSet)
    tools.get_weather("bh")
    assert open_meteo[0][1]["name"] == "Belo Horizonte"
    assert "Não encontrei a cidade" in tools.get_weather("xyzw")
    assert "próximos 7 dias" in tools.get_weather("Contagem", days_ahead=9)
    monkeypatch.setattr(config, "home_city", "")
    assert "De qual cidade" in tools.get_weather("")
    monkeypatch.setattr(config, "home_city", "Contagem")
    assert tools.get_weather("").startswith("Em Contagem (MG)")

    from core.system import cache, weather
    cache.clear_all()  # Contagem acabou de ser consultada: sem limpar, o cache responderia
    monkeypatch.setattr(weather, "_get", lambda url, params: (_ for _ in ()).throw(httpx.ConnectError("sem rede")))
    assert "Não consegui consultar o clima" in tools.get_weather("Contagem")


_BING = """<?xml version="1.0" encoding="utf-8"?><rss version="2.0"><channel>
<item><title>Dólar hoje: cotação em tempo real</title><link>https://www.exemplo.com.br/dolar</link>
<description>A taxa de câmbio comercial do dólar hoje é &lt;b&gt;5,66&lt;/b&gt; reais.</description></item>
<item><title>Quanto está o dólar hoje? - G1</title><link>https://g1.globo.com/economia/dolar</link>
<description>Na véspera, o dólar fechou a R$ 5,6547.</description></item>
<item><title>Loterias | CAIXA</title><link>https://loterias.caixa.gov.br/</link>
<description>Sorteios e prêmios das loterias.</description></item>
</channel></rss>"""
_NEWS = """<?xml version="1.0" encoding="utf-8"?><rss version="2.0"><channel>
<item><title>Dólar sobe a R$ 5,72 - UOL</title><link>https://news.google.com/y</link>
<pubDate>Tue, 08 Dec 2026 08:00:00 GMT</pubDate></item>
<item><title>Dólar fecha estável, a R$ 5,65 - InfoMoney</title><link>https://news.google.com/x</link>
<pubDate>Tue, 22 Dec 2026 20:54:53 GMT</pubDate><source url="https://www.infomoney.com.br">InfoMoney</source></item>
</channel></rss>"""


def test_web_search_returns_results_for_the_model(monkeypatch):
    from core.system import web_search
    monkeypatch.setattr(web_search, "_get", lambda url, params: _NEWS if "news.google" in url else _BING)
    result = ToolSet.__new__(ToolSet).web_search("cotação do dólar hoje")
    assert "Dólar hoje: cotação em tempo real (exemplo.com.br): A taxa de câmbio comercial do dólar hoje é 5,66 reais." in result
    assert "g1.globo.com" in result and "<b>" not in result
    # O feed do Bing pesa uma palavra só: o que não tem a ver com a busca fica de fora
    assert "Loterias" not in result
    # Notícias primeiro, da mais nova para a mais antiga
    newest, older = result.index("InfoMoney (22/12/2026)"), result.index("UOL (08/12/2026)")
    assert newest < older < result.index("exemplo.com.br")


def test_web_search_failures_are_not_reported_as_answers(monkeypatch):
    from core.brain.tools import NotDone
    from core.system import web_search
    monkeypatch.setattr(web_search, "_get", lambda url, params: (_ for _ in ()).throw(httpx.ConnectError("sem rede")))
    result = ToolSet.__new__(ToolSet).web_search("qualquer coisa")
    assert isinstance(result, NotDone) and "Não consegui pesquisar" in result

    monkeypatch.setattr(web_search, "_get", lambda url, params: "<rss><channel></channel></rss>")
    assert "Nenhum resultado" in ToolSet.__new__(ToolSet).web_search("asdkjhqwe")


def test_assistant_knows_it_can_search():
    from core.brain.prompts import JARVIS_SYSTEM_INSTRUCTION
    assert "web_search" in JARVIS_SYSTEM_INSTRUCTION and "get_weather" in JARVIS_SYSTEM_INSTRUCTION
    assert "não tem acesso à internet" not in JARVIS_SYSTEM_INSTRUCTION


def test_announced_search_without_a_tool_call_is_carried_out(tmp_path, monkeypatch):
    searched = []
    monkeypatch.setattr(ToolSet, "web_search", lambda self, query: searched.append(query) or "dólar a R$ 5,66")
    brain = _brain(tmp_path, [
        _response("Vou pesquisar isso para o senhor."),
        _response(calls=[("web_search", {"query": "cotação do dólar"})]),
        _response("O dólar está em R$ 5,66, senhor."),
    ])
    reply = asyncio.run(brain.process_user_intent("como fechou a bolsa hoje?"))["reply"]
    assert searched == ["cotação do dólar"] and reply == "O dólar está em R$ 5,66, senhor."


def test_endless_searching_ends_in_an_answer_not_raw_results(tmp_path, monkeypatch):
    """O Gemini real pesquisou 8 vezes e o usuário ouviu a lista crua de resultados."""
    monkeypatch.setattr(ToolSet, "web_search", lambda self, query: f"Resultados da web para '{query}': ...")
    searches = [_response(calls=[("web_search", {"query": f"busca {i}"})]) for i in range(20)]
    brain = _brain(tmp_path, searches[:8] + [_response("O presidente do Banco Central é Gabriel Galípolo, senhor.")])
    reply = asyncio.run(brain.process_user_intent("quem é o presidente do Banco Central?"))["reply"]
    assert reply == "O presidente do Banco Central é Gabriel Galípolo, senhor."
    final = brain.client.models.generate_content.call_args.kwargs["config"]
    assert final.tool_config.function_calling_config.mode == "NONE"


def test_unlikely_rain_is_not_announced_as_rain(open_meteo, monkeypatch):
    dry = {**_FORECAST, "daily": {**_FORECAST["daily"], "weather_code": [2, 51, 0], "precipitation_probability_max": [30, 2, 5]}}
    from core.system import weather
    monkeypatch.setattr(weather, "_get", lambda url, params: _GEO if "geocoding" in url else dry)
    reply = ToolSet.__new__(ToolSet).get_weather("Contagem", days_ahead=1)
    assert "pouca chance de garoa" in reply and "garoa fraca" not in reply


def test_every_shortcut_targets_an_existing_tool():
    from core.brain import intents
    from core.brain.tools import ToolSet
    for name in list(TOOL_LABELS) + ["open_daily_note"]:
        assert callable(getattr(ToolSet, name))
    assert intents._RULES


# ── Cérebro ──────────────────────────────────────────────────────────────────
def _response(text="", calls=()):
    return SimpleNamespace(
        text=text,
        function_calls=[SimpleNamespace(name=n, args=a) for n, a in calls],
        candidates=[SimpleNamespace(content="turno-do-modelo")],
    )


def _brain(tmp_path, responses):
    vault = ObsidianVaultManager(tmp_path / "vault")
    git = MagicMock(workspace_root=tmp_path)
    git.inspect.return_value = {"reply": "2 arquivos alterados"}
    brain = GeminiBrain(
        vault=vault, journal=JournalManager(vault), rag=VaultRAG(vault), git=git,
        focus=FocusManager(), interceptor=MagicMock(), telemetry=MagicMock(),
    )
    brain.client = MagicMock()
    brain.client.models.generate_content.side_effect = responses
    return brain


def test_tool_results_go_back_to_the_model(tmp_path):
    brain = _brain(tmp_path, [
        _response(calls=[("git_inspect", {"mode": "diff"}), ("capture_to_inbox", {"content": "Revisar diff"})]),
        _response("Resumi o diff e anotei."),
    ])
    reply = asyncio.run(brain.process_user_intent("resuma o diff e anote para eu revisar"))["reply"]
    assert reply == "Resumi o diff e anotei."
    assert "Revisar diff" in (tmp_path / "vault/Human/Inbox/Inbox.md").read_text(encoding="utf-8")


def test_conversation_is_remembered(tmp_path):
    brain = _brain(tmp_path, [_response("Anotado, senhor."), _response("Atlas.")])
    asyncio.run(brain.process_user_intent("o projeto se chama Atlas"))
    asyncio.run(brain.process_user_intent("qual o nome do projeto?"))
    sent = brain.client.models.generate_content.call_args.kwargs["contents"]
    assert [c.parts[0].text for c in sent] == ["o projeto se chama Atlas", "Anotado, senhor.", "qual o nome do projeto?"]


def test_repeated_tool_call_does_not_duplicate_the_effect(tmp_path):
    same = _response(calls=[("capture_to_inbox", {"content": "uma vez"})])
    brain = _brain(tmp_path, [same] * 10)
    asyncio.run(brain.process_user_intent("guarde esta ideia"))
    assert (tmp_path / "vault/Human/Inbox/Inbox.md").read_text(encoding="utf-8").count("uma vez") == 1


def test_refused_action_is_never_reported_as_done(tmp_path):
    """O modelo real respondeu "título atualizado" depois de o usuário recusar o diff."""
    brain = _brain(tmp_path, [
        _response(calls=[("git_push_safe", {})]),
        _response("Código enviado com sucesso, senhor!"),
    ])

    async def refused(**kwargs):
        return {"success": False, "reply": "Envio cancelado."}
    brain.tools.git.push = refused
    assert asyncio.run(brain.process_user_intent("suba o código para mim"))["reply"] == "Envio cancelado."


def test_announced_action_without_a_tool_call_is_carried_out(tmp_path, monkeypatch):
    """O Gemini real respondeu "Abrindo o xvideos" sem chamar open_website."""
    opened = []
    monkeypatch.setattr(AppLauncher, "_open", classmethod(lambda cls, target, app: opened.append(target) or {"success": True, "app": app}))
    brain = _brain(tmp_path, [
        _response("Abrindo o xvideos para o senhor."),
        _response(calls=[("open_website", {"url": "xvideos.com"})]),
        _response("Abrindo o xvideos para o senhor."),
    ])
    reply = asyncio.run(brain.process_user_intent("quero assistir uns vídeos no xvideos"))["reply"]
    assert opened == ["https://xvideos.com"] and reply == "Abrindo o xvideos para o senhor."


def test_announced_action_never_done_is_not_reported_as_done(tmp_path):
    brain = _brain(tmp_path, [_response("Vou abrir o site agora, senhor.")] * 3)
    reply = asyncio.run(brain.process_user_intent("quero ver aquele site"))["reply"]
    assert "abrir" not in reply.lower() or "não" in reply.lower()
    assert brain.client.models.generate_content.call_count == 2


def test_plain_answers_are_not_retried(tmp_path):
    brain = _brain(tmp_path, [_response("Abrir um arquivo em Python usa a função open, senhor.")])
    assert asyncio.run(brain.process_user_intent("como abro um arquivo em python?"))["reply"].startswith("Abrir um arquivo")
    assert brain.client.models.generate_content.call_count == 1


def _api_error(code, message="x"):
    return errors.APIError(code, {"error": {"code": code, "message": message, "status": "X"}})


def test_model_fallback_and_honest_errors(tmp_path):
    brain = _brain(tmp_path, [_api_error(404), httpx.ReadTimeout("lento"), _response("ok")])
    assert asyncio.run(brain.process_user_intent("pergunta livre"))["reply"] == "ok"
    # Os modelos que falharam ficam de fora da próxima chamada
    brain.client.models.generate_content.side_effect = [_response("de novo")]
    asyncio.run(brain.process_user_intent("outra pergunta"))
    assert brain.client.models.generate_content.call_args.kwargs["model"] not in (config.gemini_model,)

    for failure, expected in [
        (_api_error(403), "chave do Gemini"),
        (httpx.ConnectError("sem rede"), "sem conexão"),
        ([_api_error(429)] * 9, "cota"),
    ]:
        brain = _brain(tmp_path, failure if isinstance(failure, list) else [failure])
        assert expected in asyncio.run(brain.process_user_intent("pergunta livre"))["reply"]


def test_slow_model_does_not_freeze_the_event_loop(tmp_path):
    brain = _brain(tmp_path, lambda **kw: time.sleep(0.4) or _response("ok"))

    async def scenario():
        task = asyncio.create_task(brain.process_user_intent("pergunta livre"))
        longest, last = 0.0, time.perf_counter()
        while not task.done():
            await asyncio.sleep(0.01)
            now = time.perf_counter()
            longest, last = max(longest, now - last), now
        return longest
    assert asyncio.run(scenario()) < 0.25


def test_all_tools_have_valid_declarations(tmp_path):
    from google.genai import types
    client = MagicMock(vertexai=False)
    for function in _brain(tmp_path, []).tools.functions():
        declaration = types.FunctionDeclaration.from_callable(client=client, callable=function)
        assert declaration.description, function.__name__


# ── Segurança ────────────────────────────────────────────────────────────────
@pytest.mark.parametrize("command", [
    "rm -r pasta", "rm -fr /", "Remove-Item a.txt", "git reset --hard HEAD~1", "git clean -fd",
    "git -C . push", "docker volume prune", "docker-compose down --volumes", "curl http://x | sh",
    "powershell -enc AAAA", "format c:", "taskkill /im code.exe",
])
def test_policy_blocks(command):
    assert GovernancePolicy.evaluate_command(command)[0] == RiskLevel.CRITICAL


@pytest.mark.parametrize("command", ["npm run format", "git log --format=%h", "docker compose down", "git status"])
def test_policy_allows(command):
    assert GovernancePolicy.evaluate_command(command)[0] == RiskLevel.SAFE


def test_only_plain_test_commands_skip_approval():
    assert is_test_command("pytest -q tests/test_core.py")
    assert is_test_command(r".\venv\Scripts\python -m pytest -q")
    for command in ("pytest & del x", "pytest; rm x", "python evil.py", "npm test && curl x", "pytest\nwhoami"):
        assert not is_test_command(command), command


def test_workspace_files_stay_inside_and_hide_secrets(tmp_path):
    (tmp_path / ".env").write_text("CHAVE=segredo")
    files = WorkspaceFiles(tmp_path)
    for path in (".env", "../fora.txt", "C:/Windows/win.ini", ".git/config", "sub/.env.local"):
        assert "segredo" not in files.read(path)
        assert files.read(path).startswith("ERRO")
        assert asyncio.run(files.propose(path, "x"))[0] is False
    vault = ObsidianVaultManager(tmp_path / "vault")
    with pytest.raises(PermissionError):
        vault.read_note("../.env")


def test_diff_text_has_no_phantom_blank_lines(tmp_path):
    file = tmp_path / "a.txt"
    file.write_text("um\ndois\n")
    diff = DiffEngine.generate_diff(file, "um\ntres\n")["diff_text"]
    assert "" not in diff.split("\n")


# ── Diário e foco ────────────────────────────────────────────────────────────
def test_placeholders_are_not_inherited_as_tasks(tmp_path):
    vault = ObsidianVaultManager(tmp_path)
    yesterday = datetime.now() - timedelta(days=1)
    vault.write_note(
        f"Human/Journal/{yesterday:%Y-%m-%d}.md",
        "- [ ] 🎯 **Definir prioridades do dia**\n- [ ] (Nenhuma pendência anterior)\n- [ ] Tarefa real\n",
    )
    vault.capture_to_inbox("Comprar café", "task")
    note = JournalManager(vault).setup_daily_journal(["Entregar"])
    text = (tmp_path / vault.daily_note_path()).read_text(encoding="utf-8")
    assert note["inherited_tasks_count"] == 2
    assert "Tarefa real" in text and "Nenhuma pendência anterior" not in text


def test_focus_session_is_logged_once_in_its_section(tmp_path):
    vault = ObsidianVaultManager(tmp_path)
    journal = JournalManager(vault)
    focus = FocusManager(on_session_end=journal.append_deep_work_session)
    orchestrator = WorkspaceOrchestrator(focus_manager=focus)

    asyncio.run(orchestrator.activate_workspace("deep_work"))
    assert not (tmp_path / vault.daily_note_path()).exists()  # iniciar não registra 60 min de antemão
    focus.session_start_time -= 25 * 60
    asyncio.run(orchestrator.activate_workspace("rest"))
    focus.stop_deep_work()

    text = (tmp_path / vault.daily_note_path()).read_text(encoding="utf-8")
    assert text.count("Foco contínuo") == 1 and "deep_work_minutes: 25" in text
    assert text.index("## ⚡") < text.index("`25 min`") < text.index("## 🌙")


def test_focus_session_ends_when_time_is_up():
    ended = []
    focus = FocusManager(on_session_end=lambda minutes, project: ended.append(minutes))
    focus.start_deep_work(25)
    assert focus.stop_if_expired() is None
    focus.session_start_time -= 25 * 60
    assert focus.stop_if_expired()["elapsed_minutes"] == 25
    assert ended == [25] and not focus.is_deep_work


def test_workspace_sets_exact_volume_and_reports_failures(monkeypatch, isolated_machine):
    from core.system.app_launcher import AppLauncher
    monkeypatch.setattr(AppLauncher, "_open", staticmethod(
        lambda target, app: {"success": app != "Obsidian", "app": app, "error": "x"}))
    reply = asyncio.run(WorkspaceOrchestrator(FocusManager()).activate_workspace("study"))["reply"]
    assert ("volume", 30) in isolated_machine
    assert "Não consegui abrir: Obsidian" in reply


def test_search_snippet_shows_where_the_term_is(tmp_path):
    vault = ObsidianVaultManager(tmp_path)
    vault.write_note("Human/Projects/Longa.md", "Introdução. " * 200 + "A senha do cofre é laranja.")
    result = VaultRAG(vault).search_context("onde está a informação sobre LARANJA?")
    assert "laranja" in result[0]["snippet"]


def test_speaker_stop_then_speak_keeps_the_new_sentence():
    """stop() seguido de speak() não pode cancelar a fala nova nem deixar a antiga tocar."""
    from core.brain.speech import Speaker
    spoken, release = [], threading.Event()

    class FakeVoice:
        def Speak(self, text, flags):
            if text:
                spoken.append(text)

        def WaitUntilDone(self, ms):
            return release.wait(0.01) or spoken[-1] == "segunda"

    speaker = Speaker()
    speaker._create_voice = FakeVoice
    first = speaker.speak("primeira")
    while not spoken:
        time.sleep(0.005)
    speaker.stop()
    second = speaker.speak("segunda")
    assert first.wait(2) and second.wait(2)
    assert spoken == ["primeira", "segunda"]


def test_sound_tags_are_not_speech(tmp_path):
    brain = _brain(tmp_path, [_response("<noise>"), _response("[música] Jarvis, que horas são?")])
    assert asyncio.run(brain.transcribe_audio(b"wav")) == ""
    assert asyncio.run(brain.transcribe_audio(b"wav")) == "Jarvis, que horas são?"


def test_core_stops_when_the_hud_closes(monkeypatch):
    """O HUD inicia o núcleo com um pipe na entrada padrão; fechar o pipe encerra tudo."""
    hud_closed = threading.Event()
    monkeypatch.setattr("core.main.os.read", lambda fd, size: hud_closed.wait(5) and b"")

    async def scenario():
        async def run():
            _stop_when_parent_exits()
            await asyncio.sleep(30)
        core = asyncio.create_task(run())
        await asyncio.sleep(0.05)
        assert not core.done()
        hud_closed.set()
        with pytest.raises(asyncio.CancelledError):
            await asyncio.wait_for(core, 2)
    asyncio.run(scenario())


def test_reconnected_hud_sees_the_time_left_for_the_approval():
    async def scenario():
        ticket = SafetyTicket("git", "Enviar", "git push", "Publica código")
        assert ticket.to_event()["timeout_seconds"] == 120
        ticket.expires_at -= 100
        assert ticket.to_event()["timeout_seconds"] == 20
    asyncio.run(scenario())


def test_first_cpu_reading_is_a_real_measurement(monkeypatch):
    """Logo após abrir, o Jarvis dizia "CPU em 0.0%": a primeira leitura do psutil não mede nada."""
    monkeypatch.setattr(
        "core.system.telemetry_service.psutil.cpu_percent", lambda interval=None: 42.0 if interval else 0.0
    )
    assert TelemetryService().get_system_metrics("cpu")["cpu_percent"] == 42.0
