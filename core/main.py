import asyncio
import logging
import os
import re
import sys
import threading
import time
import uuid
from datetime import datetime
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Any, Optional

# Permite rodar como `python core/main.py`
ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from core.config import config
from core.api.streaming import ReplyStreamer
from core.brain.wake_word import load_filter
from core.settings import UserSettings
from core.api.protocol import AgentState, EventType
from core.api.server import JarvisServer
from core.brain.intents import normalize
from core.brain.live_client import GeminiBrain
from core.brain.voice_io import VoiceIO
from core.engineering.diff_engine import WorkspaceFiles
from core.engineering.docker_manager import DockerManager
from core.engineering.git_assistant import GitAssistant
from core.log_safety import RedactSecrets
from core.governance.interceptor import SafetyInterceptor
from core.obsidian.journal import JournalManager
from core.obsidian.rag import VaultRAG
from core.obsidian.sop_manager import SOPManager
from core.obsidian.vault_manager import ObsidianVaultManager
from core.obsidian.watcher import ObsidianWatcher
from core.system import weather
from core.system.audio_controller import AudioFeedback
from core.system.focus_manager import FocusManager
from core.system.telemetry_service import TelemetryService
from core.system.workspace_orchestrator import WorkspaceOrchestrator

logger = logging.getLogger("JarvisCore")

# Depois de uma resposta, dá para continuar a conversa sem repetir a palavra de ativação
FOLLOW_UP_SECONDS = 15.0
METRICS_INTERVAL_S = 2.0
WEATHER_REFRESH_S = 600.0  # o mesmo tempo do cache da previsão

# A frase inteira precisa ser a decisão: "não autorizado" e "quem autorizou?" não aprovam nada
_APPROVE = re.compile(
    r"^(?:sim )?(?:autorizado|autorizo|autorizar|aprovado|aprovo|aprovar|confirmado|confirmo|confirmar"
    r"|pode executar|pode rodar)$"
)
_REJECT = re.compile(r"\b(?:nao|cancelar?|cancele|cancelado|abortar?|aborte|recusar?|recuso|negado|parar?|pare)\b")


def parse_voice_decision(text: str) -> Optional[bool]:
    """Interpreta a resposta falada a um pedido de aprovação. None = não foi uma decisão."""
    spoken = normalize(text)
    if _REJECT.search(spoken):
        return False
    return True if _APPROVE.match(spoken) else None


def has_wake_word(text: str, wake_word: str) -> bool:
    if wake_word == "off":
        return True
    # A transcrição às vezes troca o nome por um parecido
    similar = {"járvis", "jarves", "jarvi", "jarbas", "djarvis"} if wake_word == "jarvis" else set()
    spoken = re.sub(r"[^\w\s]", "", text.lower()).split()
    return any(word == wake_word or word in similar for word in spoken)


class JarvisDaemon:
    def __init__(self):
        self.settings = UserSettings(config.data_dir / "settings.json")
        self.settings.apply(config)  # antes de tudo: o que foi salvo pelo HUD vale por cima do .env
        self.server = JarvisServer(host=config.ws_host, port=config.ws_port)
        self.server.on_message_callback = self.handle_hud_message
        self.server.on_connect_callback = self._sync_client

        self.interceptor = SafetyInterceptor(broadcast_fn=self.server.broadcast)
        self.files = WorkspaceFiles(ROOT_DIR, broadcast_fn=self.server.broadcast)

        self.vault = ObsidianVaultManager()
        self.journal = JournalManager(self.vault, git_workspace_path=ROOT_DIR)
        self.rag = VaultRAG(self.vault)
        self.sop_manager = SOPManager(vault=self.vault, interceptor=self.interceptor, workspace_root=ROOT_DIR)
        self.watcher = ObsidianWatcher(vault_path=self.vault.vault_path, on_change=self._on_obsidian_change)

        self.git = GitAssistant(workspace_root=ROOT_DIR, interceptor=self.interceptor)
        self.docker = DockerManager(workspace_root=ROOT_DIR, interceptor=self.interceptor)

        self.focus = FocusManager(on_session_end=self.journal.append_deep_work_session)
        self.telemetry = TelemetryService()
        self.orchestrator = WorkspaceOrchestrator(focus_manager=self.focus, workspace_root=ROOT_DIR)

        self.brain = GeminiBrain(
            vault=self.vault,
            journal=self.journal,
            rag=self.rag,
            git=self.git,
            focus=self.focus,
            interceptor=self.interceptor,
            orchestrator=self.orchestrator,
            docker=self.docker,
            sop_manager=self.sop_manager,
            telemetry=self.telemetry,
            files=self.files,
            status_fn=lambda label: self.server.update_state(AgentState.THINKING, label),
        )

        self.voice_io = VoiceIO(sample_rate=config.sample_rate, voice_name=config.speech_voice)
        self.wake_filter = load_filter(config.vosk_model_path, config.wake_word) if config.local_wake_word else None
        self.voice_io.set_volume_listener(self._on_audio_volume)
        self.voice_io.set_phrase_listener(self._on_speech_phrase)
        self.speech_enabled = config.speech_enabled

        self._loop: Optional[asyncio.AbstractEventLoop] = None
        self._command_lock = asyncio.Lock()
        self._command_task: Optional[asyncio.Task] = None
        self._follow_up_until: float = 0.0
        self._weather: Optional[dict] = None  # clima da cidade padrão, para o painel do HUD
        self._weather_at: float = 0.0
        self._weather_task: Optional[asyncio.Task] = None
        self._volume_active = False

    async def _notify(self, message: str, level: str = "info"):
        await self.server.broadcast(EventType.NOTIFICATION, {"message": message, "level": level})

    # ── Callbacks vindos de outras threads ───────────────────────────────────
    def _submit(self, coro):
        if self._loop and self._loop.is_running():
            asyncio.run_coroutine_threadsafe(coro, self._loop)
        else:
            coro.close()

    def _on_obsidian_change(self, change_type: str, rel_path: str):
        self._submit(self.server.broadcast(EventType.OBSIDIAN_UPDATE, {"type": change_type, "path": rel_path}))

    def _on_audio_volume(self, volume: float):
        active = volume > 2.0
        # Envia também o zero final, senão o medidor do HUD congela no último valor
        if active or self._volume_active:
            level = round(volume, 1) if active else 0
            self._submit(self.server.broadcast(EventType.AUDIO_METRICS, {"volume": level}))
        self._volume_active = active

    def _on_speech_phrase(self, wav_bytes: bytes):
        self._submit(self._process_speech(wav_bytes))

    # ── Voz ──────────────────────────────────────────────────────────────────
    async def _process_speech(self, wav_bytes: bytes):
        """Transcreve uma frase e decide se ela era para o assistente."""
        in_follow_up = time.time() < self._follow_up_until
        wake_filter = getattr(self, "wake_filter", None)
        expecting_anything = in_follow_up or self.interceptor.pending_tickets or self.brain.tools.dictation.active
        if wake_filter and not expecting_anything:
            if not await asyncio.to_thread(wake_filter.might_contain, wav_bytes):
                return  # sem "Jarvis": nem sai do computador
        if self.server.state == AgentState.IDLE:
            await self.server.update_state(AgentState.LISTENING, "Transcrevendo")
        try:
            text = await self.brain.transcribe_audio(wav_bytes)
        finally:
            if self.server.state == AgentState.LISTENING:
                await self.server.update_state(AgentState.IDLE)
        if not text:
            return

        if self.interceptor.pending_tickets:
            decision = parse_voice_decision(text)
            if decision is not None:
                logger.info(f"Decisão por voz: {'aprovado' if decision else 'recusado'}")
                self.interceptor.resolve_latest(decision)
            return

        dictating = self.brain.tools.dictation.active  # no ditado, toda frase é para anotar
        if not (in_follow_up or dictating) and not has_wake_word(text, config.wake_word):
            return

        await self.server.broadcast(EventType.TRANSCRIPT, {
            "id": f"user_{uuid.uuid4().hex[:10]}", "sender": "user", "text": text,
        })
        await self.handle_user_text(text)

    async def _say(self, reply: str):
        if not self.speech_enabled:
            return
        await self.server.update_state(AgentState.SPEAKING)
        done = self.voice_io.speak(reply)
        while not done.is_set():
            await asyncio.sleep(0.05)

    def _voice_status(self) -> dict:
        return {
            "mic_enabled": self.voice_io.is_recording,
            "speech_enabled": self.speech_enabled,
            "wake_word": None if config.wake_word == "off" else config.wake_word,
        }

    async def _toggle_mic(self, enable: bool):
        if enable:
            if not await asyncio.to_thread(self.voice_io.start_listening):
                await self._notify("Não consegui acessar o microfone. Verifique se há um conectado.", "warning")
        else:
            await asyncio.to_thread(self.voice_io.stop_listening)
        await self.server.broadcast(EventType.VOICE_STATUS, self._voice_status())

    # ── Comandos ─────────────────────────────────────────────────────────────
    async def handle_user_text(self, text: str):
        text = text.strip()
        if not text:
            return
        self.voice_io.stop_speaking()
        async with self._command_lock:
            self._command_task = asyncio.current_task()
            await self.server.update_state(AgentState.THINKING, "Processando")
            try:
                streamer = ReplyStreamer(
                    f"jarvis_{uuid.uuid4().hex[:10]}", self.server.broadcast,
                    self.voice_io.speak if self.speech_enabled else None,
                )
                result = {"reply": "Sim, senhor?"}  # só chamou pelo nome
                if normalize(text) or self.brain.tools.dictation.active:
                    self.brain.stream_fn = streamer.feed
                    try:
                        result = await self.brain.process_user_intent(text)
                    finally:
                        self.brain.stream_fn = None
                if result.get("silent"):
                    streamer.speak = None
                await streamer.finish(result["reply"])
                if streamer.speaking:
                    await self.server.update_state(AgentState.SPEAKING)
                    await streamer.wait_spoken()
            except asyncio.CancelledError:
                self.voice_io.stop_speaking()
                await self._notify("Comando interrompido.")
            except Exception:
                logger.exception("Falha ao processar comando")
                await self._send_reply(
                    "Encontrei um erro interno ao processar isso, senhor. O detalhe está em logs/jarvis.log."
                )
            finally:
                self._command_task = None
                self._follow_up_until = time.time() + FOLLOW_UP_SECONDS
                await self.server.update_state(AgentState.IDLE)

    async def _send_reply(self, reply: str):
        await self.server.broadcast(EventType.TRANSCRIPT, {
            "id": f"jarvis_{uuid.uuid4().hex[:10]}", "sender": "jarvis", "text": reply,
        })

    async def handle_hud_message(self, message: dict):
        event = message.get("event")
        data = message.get("data") or {}

        if event == EventType.USER_INPUT.value:
            await self.handle_user_text(str(data.get("text") or ""))

        elif event == EventType.INTERRUPT.value:
            if self.server.state == AgentState.SPEAKING:
                self.voice_io.stop_speaking()
            elif self._command_task:
                self._command_task.cancel()

        elif event == EventType.SAFETY_DECISION.value:
            self.interceptor.resolve_ticket(str(data.get("ticket_id")), data.get("approved") is True)

        elif event == EventType.DIFF_DECISION.value:
            # Do HUD vêm só o id e a decisão: caminho e conteúdo ficam no servidor
            self.files.resolve_diff(str(data.get("diff_id")), data.get("approved") is True)

        elif event == EventType.DEEP_WORK_TOGGLE.value:
            if data.get("enable", True):
                self.focus.start_deep_work(data.get("duration", 60))
                AudioFeedback.play_activation()
            else:
                self.focus.stop_deep_work()
                AudioFeedback.play_success()
            await self._broadcast_metrics()

        elif event == EventType.MIC_TOGGLE.value:
            await self._toggle_mic(data.get("enable") is True)

        elif event == EventType.SPEECH_TOGGLE.value:
            self.speech_enabled = data.get("enable") is True
            if not self.speech_enabled:
                self.voice_io.stop_speaking()
            await self.server.broadcast(EventType.VOICE_STATUS, self._voice_status())

        elif event == EventType.SETTINGS_UPDATE.value:
            await self._update_settings(data.get("changes") or {})

    async def _update_settings(self, changes: dict):
        old_word, old_city = config.wake_word, config.home_city
        errors = await asyncio.to_thread(self.settings.update, config, changes) if isinstance(changes, dict) else []
        if config.wake_word != old_word:
            if config.local_wake_word:
                self.wake_filter = await asyncio.to_thread(load_filter, config.vosk_model_path, config.wake_word)
            await self.server.broadcast(EventType.VOICE_STATUS, self._voice_status())
        if config.home_city != old_city:
            self._weather_at = 0.0  # a próxima volta do laço busca o clima da cidade nova
        await self.server.broadcast(EventType.SETTINGS, {**self.settings.snapshot(config), "errors": errors})

    # ── Sincronização com o HUD ──────────────────────────────────────────────
    async def _sync_client(self, ws: Any):
        """Um HUD recém-aberto precisa ver o que já estava pendente."""
        await self.server.send_to(ws, EventType.VOICE_STATUS, self._voice_status())
        await self.server.send_to(ws, EventType.HISTORY, {"messages": self.brain.history.as_messages()})
        await self.server.send_to(ws, EventType.WEATHER, {"weather": self._weather})
        await self.server.send_to(ws, EventType.SETTINGS, {**self.settings.snapshot(config), "errors": []})
        for ticket in list(self.interceptor.pending_tickets.values()):
            await self.server.send_to(ws, EventType.SAFETY_APPROVAL_REQUEST, ticket.to_event())
        for entry in list(self.files.pending.values()):
            await self.server.send_to(ws, EventType.DIFF_PREVIEW, entry["event"])

    async def _broadcast_metrics(self) -> dict:
        metrics = {
            "hardware": await asyncio.to_thread(self.telemetry.get_system_metrics, "summary"),
            "deep_work": self.focus.get_deep_work_status(),
            "quota": self.brain.quota_status(),
        }
        await self.server.broadcast(EventType.SYSTEM_METRICS, metrics)
        return metrics

    async def _refresh_weather(self, now: Optional[float] = None):
        """Clima da cidade padrão para o painel do HUD, renovado a cada 10 minutos."""
        now = time.time() if now is None else now
        if not config.home_city:
            if self._weather is not None or not self._weather_at:
                self._weather, self._weather_at = None, now
                await self.server.broadcast(EventType.WEATHER, {"weather": None})
            return
        if self._weather_at and now - self._weather_at < WEATHER_REFRESH_S:
            return
        self._weather_at = now
        self._weather = await asyncio.to_thread(weather.snapshot, config.home_city)
        await self.server.broadcast(EventType.WEATHER, {"weather": self._weather})

    async def _announce_due_reminders(self, when: datetime):
        for reminder in await asyncio.to_thread(self.brain.tools.reminders.pop_due, when):
            AudioFeedback.play_alert()
            await self._notify(f"Lembrete: {reminder.text}", "reminder")
            await self._say(f"Senhor, lembrete: {reminder.text}.")

    async def _metrics_loop(self):
        while True:
            try:
                await self._announce_due_reminders(datetime.now())
                if self._weather_task is None or self._weather_task.done():
                    self._weather_task = asyncio.create_task(self._refresh_weather())  # rede: fora do laço
                finished = self.focus.stop_if_expired()
                if finished:
                    AudioFeedback.play_success()
                    await self._notify(
                        f"Sessão de foco concluída: {finished['elapsed_minutes']} minutos registrados na Daily Note."
                    )
                alert = (await self._broadcast_metrics())["hardware"].get("alert")
                if alert and alert.get("should_notify"):
                    AudioFeedback.play_alert()
                    await self._notify(alert["message"], "warning")
            except Exception:
                logger.exception("Falha ao coletar métricas")
            await asyncio.sleep(METRICS_INTERVAL_S)

    async def run(self):
        self._loop = asyncio.get_running_loop()
        await self.server.start()
        try:
            self.watcher.start()
            if config.mic_enabled:
                await self._toggle_mic(True)
            await asyncio.to_thread(self.journal.get_or_create_daily_note)
            AudioFeedback.play_activation()
            logger.info("J.A.R.V.I.S. pronto.")
            await self._metrics_loop()
        finally:
            self.focus.stop_deep_work()  # registra no diário a sessão que estava aberta
            self.voice_io.stop_speaking()
            if self.voice_io.is_recording:
                self.voice_io.stop_listening()
            self.watcher.stop()
            await self.server.stop()


def configure_logging():
    # O console do Windows usa cp1252 e falharia com acentos e símbolos
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    log_dir = ROOT_DIR / "logs"
    log_dir.mkdir(exist_ok=True)
    handlers = [
        logging.StreamHandler(),
        RotatingFileHandler(log_dir / "jarvis.log", maxBytes=1_000_000, backupCount=3, encoding="utf-8"),
    ]
    for handler in handlers:
        handler.addFilter(RedactSecrets())
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] [%(name)s] %(message)s",
        handlers=handlers,
    )
    # O HUD testa a porta antes de iniciar o núcleo, e isso não é um erro
    logging.getLogger("websockets.server").setLevel(logging.CRITICAL)
    for noisy in ("httpx", "google_genai", "comtypes"):
        logging.getLogger(noisy).setLevel(logging.WARNING)


def _stop_when_parent_exits():
    """Iniciado pelo HUD: encerra quando ele fecha a entrada padrão, inclusive se ele cair."""
    loop, main_task = asyncio.get_running_loop(), asyncio.current_task()

    def wait():
        while os.read(0, 1024):
            pass
        loop.call_soon_threadsafe(main_task.cancel)

    threading.Thread(target=wait, daemon=True).start()


async def main() -> int:
    if os.getenv("JARVIS_PARENT_PIPE") == "1":
        _stop_when_parent_exits()
    try:
        await JarvisDaemon().run()
    except asyncio.CancelledError:
        logger.info("Encerrando J.A.R.V.I.S.")
    except OSError as e:
        if e.errno in (10048, 98):  # endereço em uso (Windows, Linux)
            logger.error(f"A porta {config.ws_port} já está em uso. O J.A.R.V.I.S. provavelmente já está rodando.")
            return 1
        raise
    return 0


if __name__ == "__main__":
    configure_logging()
    try:
        sys.exit(asyncio.run(main()))
    except KeyboardInterrupt:
        pass
