"""Ferramentas que o Gemini pode acionar.

A docstring e as anotações de tipo de cada método viram a declaração enviada ao modelo:
escreva-as para ele. Todo método devolve um texto com o resultado real da ação.
"""
import asyncio
import inspect
import logging
import re
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional
from urllib.parse import quote

from core.config import config
from core.engineering.runner import TestAndLintRunner, is_test_command
from core.obsidian.dictation import Dictation
from core.obsidian.memory import LongTermMemory
from core.system import agenda, file_finder, installed_apps, power, quotes, reminders, screen, weather
from core.system.reminders import ReminderStore
from core.system import web_search as web
from core.system.app_launcher import AppLauncher
from core.system.audio_controller import AudioFeedback
from core.system.clipboard_manager import ClipboardManager

logger = logging.getLogger("ToolSet")

# Só leem: rodam sempre, mesmo depois de conteúdo externo entrar na conversa
READ_ONLY_TOOLS = {
    "get_weather", "web_search", "get_exchange_rate", "get_agenda", "look_at_screen", "morning_briefing",
    "list_reminders", "find_files", "get_clipboard_content", "search_notes", "read_note", "read_workspace_file",
    "git_inspect", "docker_inspect_services", "check_service_health", "list_available_sops", "get_system_telemetry",
}
# Trazem texto que o usuário não escreveu (páginas, tela, convites da agenda): pode haver instruções
# plantadas ali. Depois delas, no mesmo pedido, qualquer ação pede confirmação no HUD.
UNTRUSTED_SOURCES = {"web_search", "look_at_screen", "get_clipboard_content", "get_agenda", "morning_briefing"}


def needs_care(tool: str) -> bool:
    """Ferramenta com efeito no computador ou nos dados. Uma ferramenta nova cai aqui até ser classificada."""
    return tool not in READ_ONLY_TOOLS

WEEKDAYS = ["segunda-feira", "terça-feira", "quarta-feira", "quinta-feira", "sexta-feira", "sábado", "domingo"]
MONTHS = ["janeiro", "fevereiro", "março", "abril", "maio", "junho", "julho", "agosto", "setembro",
          "outubro", "novembro", "dezembro"]
_PRIORITY = re.compile(r"^\s*-\s*\[ \]\s*🎯\s*\*\*(.+?)\*\*", re.MULTILINE)
# Respostas de clima e agenda que significam "não deu": ficam fora do resumo
_UNAVAILABLE = ("Não ", "Ainda não", "Só tenho", "De qual")


def now() -> datetime:
    return reminders.now()


def _join(items: List[str]) -> str:
    return items[0] if len(items) == 1 else ", ".join(items[:-1]) + " e " + items[-1]

# Ferramentas expostas ao modelo e o texto mostrado no HUD enquanto cada uma roda
TOOL_LABELS = {
    "activate_workspace": "Preparando o workspace",
    "open_app": "Abrindo aplicativo",
    "open_website": "Abrindo site",
    "get_weather": "Consultando o clima",
    "web_search": "Pesquisando na web",
    "get_exchange_rate": "Consultando a cotação",
    "get_agenda": "Lendo a agenda",
    "look_at_screen": "Olhando a tela",
    "morning_briefing": "Preparando o resumo do dia",
    "start_dictation": "Começando o ditado",
    "create_calendar_event": "Preparando o evento",
    "play_music": "Procurando no Spotify",
    "media_control": "Controlando a música",
    "volume": "Ajustando o volume",
    "computer_power": "Controlando o computador",
    "set_brightness": "Ajustando o brilho",
    "deep_work": "Atualizando a sessão de foco",
    "set_reminder": "Criando lembrete",
    "list_reminders": "Lendo os lembretes",
    "cancel_reminder": "Cancelando lembrete",
    "find_files": "Procurando arquivos",
    "open_file": "Abrindo arquivo",
    "get_clipboard_content": "Lendo a área de transferência",
    "set_clipboard_content": "Copiando para a área de transferência",
    "capture_to_inbox": "Anotando na Inbox do Obsidian",
    "search_notes": "Buscando nas notas do Obsidian",
    "read_note": "Lendo nota do Obsidian",
    "remember_fact": "Guardando na memória",
    "forget_fact": "Apagando da memória",
    "create_project_note": "Criando nota no Obsidian",
    "setup_daily_journal": "Montando a Daily Note",
    "close_daily_journal": "Fechando a Daily Note",
    "read_workspace_file": "Lendo arquivo do projeto",
    "propose_file_edit": "Aguardando revisão do diff",
    "git_inspect": "Inspecionando o git",
    "git_smart_commit": "Preparando commit no git",
    "git_push_safe": "Preparando push no git",
    "run_workspace_tests": "Rodando a suíte de testes",
    "docker_inspect_services": "Consultando containers Docker",
    "docker_manage_service": "Gerenciando serviço Docker",
    "docker_destructive_operation": "Operação crítica no Docker",
    "check_service_health": "Verificando serviço",
    "list_available_sops": "Listando procedimentos",
    "execute_sop": "Executando procedimento",
    "get_system_telemetry": "Lendo telemetria",
}


class NotDone(str):
    """Resultado de uma ação crítica que não aconteceu (recusada ou com falha).

    O modelo às vezes narra como feita uma ação que o usuário recusou. Por isso este
    texto vai direto ao usuário, no lugar da resposta do modelo.
    """


def _outcome(result: Dict[str, Any]) -> str:
    return result["reply"] if result.get("success") else NotDone(result["reply"])


class ToolSet:
    def __init__(self, vault, journal, rag, git, focus, interceptor, orchestrator, docker, sop_manager, telemetry, files):
        self.vault = vault
        self.journal = journal
        self.rag = rag
        self.git = git
        self.focus = focus
        self.interceptor = interceptor
        self.orchestrator = orchestrator
        self.docker = docker
        self.sop_manager = sop_manager
        self.telemetry = telemetry
        self.files = files
        self.reminders = ReminderStore(config.data_dir / "reminders.json")
        self.memory = LongTermMemory(vault)
        self.dictation = Dictation(vault)
        self.semantic = None  # ligado pelo cérebro, que tem o cliente do Gemini
        # O cérebro liga aqui a visão do Gemini: (png, pergunta) -> descrição
        self.vision = None

    def functions(self) -> List[Callable]:
        return [getattr(self, name) for name in TOOL_LABELS]

    async def call(self, name: str, args: Optional[Dict[str, Any]]) -> str:
        """Executa a ferramenta. Erros viram texto, para o modelo poder reagir a eles."""
        if name not in TOOL_LABELS:
            return f"ERRO: a ferramenta '{name}' não existe."
        method = getattr(self, name)
        try:
            if inspect.iscoroutinefunction(method):
                return await method(**(args or {}))
            # Git, docker e disco podem demorar: não bloqueiam o event loop
            return await asyncio.to_thread(method, **(args or {}))
        except Exception as e:
            logger.exception(f"Falha na ferramenta '{name}'")
            return NotDone(f"Não consegui concluir a ação '{TOOL_LABELS[name].lower()}', senhor: {e}")

    # ── Computador ───────────────────────────────────────────────────────────
    async def activate_workspace(self, mode: str) -> str:
        """Prepara um ambiente de trabalho completo, abrindo aplicativos e ajustando foco e volume.

        Args:
            mode: 'dev' (programação), 'study' (estudo), 'deep_work' (foco total) ou 'rest' (descanso).
        """
        return (await self.orchestrator.activate_workspace(mode))["reply"]

    def open_app(self, name: str) -> str:
        """Abre qualquer programa instalado no computador.

        Args:
            name: Nome do programa como o usuário disse, como 'discord', 'calculadora' ou 'steam'. Para estes use o identificador: 'spotify', 'obsidian', 'vscode', 'browser' ou 'terminal'.
        """
        launchers: Dict[str, Callable[[], Dict[str, Any]]] = {
            "spotify": AppLauncher.launch_spotify,
            "obsidian": lambda: AppLauncher.launch_obsidian(str(config.obsidian_vault_path)),
            "vscode": lambda: AppLauncher.launch_vscode(str(self.git.workspace_root)),
            "browser": AppLauncher.launch_browser,
            "terminal": AppLauncher.launch_terminal,
        }
        launcher = launchers.get(name.lower().strip())
        if not launcher:
            tool = installed_apps.windows_tool(name)
            shortcut = None if tool else installed_apps.find_app(name)
            if tool:
                target, label = tool
            elif shortcut:
                target, label = str(shortcut), shortcut.stem
            else:
                return f"Não encontrei o programa '{name}' no menu Iniciar, senhor."
            launcher = lambda: AppLauncher._open(target, label)  # noqa: E731
        result = launcher()
        app = result.get("app", name)
        if not result.get("success"):
            return f"Não consegui abrir o {app}, senhor: {result.get('error', 'erro desconhecido')}."
        AudioFeedback.play_activation()
        return f"{app} aberto, senhor."

    def open_website(self, url: str) -> str:
        """Abre qualquer site no navegador padrão, seja qual for o conteúdo.

        Args:
            url: Endereço (https://...), domínio (exemplo.com) ou, se o endereço for desconhecido, o nome do site.
        """
        address = AppLauncher.website_url(url)
        if not address:
            return "Qual site devo abrir, senhor?"
        result = AppLauncher.launch_browser(address)
        return f"Abrindo {url.strip()}, senhor." if result["success"] else f"Não consegui abrir {url}: {result['error']}."

    def get_weather(self, city: str = "", days_ahead: int = 0) -> str:
        """Clima atual e previsão do tempo de uma cidade, com temperatura, condição e chance de chuva.

        Args:
            city: Nome da cidade. Junte o estado ou o país quando houver ambiguidade, como 'Contagem, MG' ou 'Paris, França'. Vazio usa a cidade padrão do usuário.
            days_ahead: 0 para hoje, 1 para amanhã, até 6.
        """
        city = city.strip() or config.home_city
        if not city:
            return "De qual cidade, senhor?"
        return weather.report(city, int(days_ahead))

    def start_dictation(self) -> str:
        """Começa o modo ditado: tudo o que o usuário disser em seguida vai para uma nota do Obsidian, até ele dizer 'parar ditado'."""
        path = self.dictation.start()
        title = path.rsplit("/", 1)[-1][:-3]
        return f"Pode falar, senhor. Vou anotar tudo em '{title}' até o senhor dizer 'parar ditado'."

    async def morning_briefing(self) -> str:
        """Resumo do dia: clima, agenda, prioridades da Daily Note, lembretes de hoje e manchetes. Use quando o usuário der bom dia ou pedir o resumo do dia."""
        moment = now()
        greeting = "Bom dia" if moment.hour < 12 else "Boa tarde" if moment.hour < 18 else "Boa noite"
        parts = [f"{greeting}, senhor. Hoje é {WEEKDAYS[moment.weekday()]}, {moment.day} de {MONTHS[moment.month - 1]}."]

        async def optional(func, *args):
            try:
                return await asyncio.to_thread(func, *args)
            except Exception as e:  # cada parte é opcional: uma fonte fora do ar não estraga o resumo
                logger.warning(f"Resumo do dia sem {getattr(func, '__name__', func)}: {type(e).__name__}")
                return None

        async def nothing():
            return None

        city, calendar = config.home_city, config.calendar_ics_url
        forecast, day, news = await asyncio.gather(
            optional(weather.report, city) if city else nothing(),
            optional(agenda.describe_day, calendar, 0) if calendar else nothing(),
            optional(web.headlines, 3),
        )
        parts += [text for text in (forecast, day) if text and not text.startswith(_UNAVAILABLE)]

        note = self.vault.read_note(f"Human/Journal/{moment:%Y-%m-%d}.md") or ""
        priorities = [p.strip() for p in _PRIORITY.findall(note) if "definir prioridades" not in p.lower()]
        if priorities:
            label = "Sua prioridade" if len(priorities) == 1 else "Suas prioridades"
            parts.append(f"{label}: {_join(priorities)}.")
        else:
            parts.append("Ainda não há prioridades na Daily Note de hoje.")

        today = sorted((r for r in self.reminders.pending() if r.due_at.date() == moment.date()), key=lambda r: r.due_at)
        if today:
            label = "Lembrete de hoje" if len(today) == 1 else "Lembretes de hoje"
            parts.append(f"{label}: " + "; ".join(f"às {r.due_at:%H:%M}, {r.text}" for r in today) + ".")

        if news:
            parts.append("Nas manchetes: " + "; ".join(news) + ".")
        return " ".join(parts)

    async def look_at_screen(self, question: str = "") -> str:
        """Captura a tela do usuário e descreve o que aparece. Use só quando ele pedir para olhar a tela ou perguntar sobre algo que está nela.

        Args:
            question: O que ele quer saber sobre a tela, ou vazio para uma descrição geral.
        """
        vision = getattr(self, "vision", None)
        if not vision:
            return "Para ver a tela eu preciso do Gemini, senhor. Configure GEMINI_API_KEY no arquivo .env."
        try:
            png = await asyncio.to_thread(screen.capture_png)
        except OSError as e:
            return f"Não consegui capturar a tela, senhor: {e}"
        return await vision(png, question.strip())

    def get_agenda(self, days_ahead: int = 0) -> str:
        """Compromissos do Google Agenda do usuário em um dia.

        Args:
            days_ahead: 0 para hoje, 1 para amanhã, e assim por diante.
        """
        return agenda.describe_day(config.calendar_ics_url, int(days_ahead))

    def create_calendar_event(self, title: str, start: str, duration_minutes: int = 60, details: str = "") -> str:
        """Abre o Google Agenda com um evento novo preenchido; o usuário confere e salva.

        Args:
            title: Título do evento.
            start: Início em ISO, como '2026-12-28T15:30', ou só a data '2026-12-28' para o dia todo. Calcule a data a partir de "Agora".
            duration_minutes: Duração em minutos.
            details: Descrição opcional.
        """
        url = agenda.new_event_url(title, start, duration_minutes, details)
        if not url:
            return f"Não entendi a data '{start}', senhor. Diga o dia e a hora."
        result = AppLauncher.launch_browser(url)
        if not result["success"]:
            return f"Não consegui abrir o Google Agenda: {result['error']}."
        moment = datetime.fromisoformat(start.strip().replace(" ", "T"))
        when = f"em {moment:%d/%m}" + ("" if len(start.strip()) == 10 else f" às {moment:%H:%M}")
        return f"Abri o Google Agenda com '{title.strip()}' {when} preenchido. É só salvar, senhor."

    def get_exchange_rate(self, currency: str, amount: float = 1) -> str:
        """Cotação atual de uma moeda em reais e, se pedido, a conversão de um valor. Mais rápido que web_search para moedas.

        Args:
            currency: 'dólar', 'euro', 'libra', 'bitcoin', 'ethereum', 'iene', 'peso argentino' ou 'dólar canadense'.
            amount: Quantia a converter para reais. 1 para só a cotação.
        """
        return quotes.describe(currency, float(amount or 1))

    def web_search(self, query: str) -> str:
        """Pesquisa na internet e devolve trechos de páginas e manchetes recentes. Use para notícias, cotações, resultados, preços, horários e qualquer fato atual ou que você não saiba com certeza.

        Args:
            query: Termos da busca, em português, como se digitados no Google.
        """
        return _outcome(web.search(query))

    def play_music(self, query: str) -> str:
        """Procura uma música, artista, álbum ou playlist no Spotify e abre o resultado.

        Args:
            query: O que tocar, como 'Tempo Perdido' ou 'Legião Urbana'.
        """
        query = query.strip()
        if not query:
            return "O que devo tocar, senhor?"
        result = AppLauncher._open(f"spotify:search:{quote(query)}", "Spotify")
        if not result["success"]:
            return f"Não consegui abrir o Spotify, senhor: {result.get('error', 'erro desconhecido')}."
        return f"Abri a busca por {query} no Spotify, senhor."

    def media_control(self, action: str) -> str:
        """Controla a reprodução de música.

        Args:
            action: 'play', 'pause', 'next' ou 'previous'.
        """
        actions = {
            "play": (AppLauncher.media_play, "Reprodução retomada, senhor."),
            "pause": (AppLauncher.media_pause, "Música pausada, senhor."),
            "next": (AppLauncher.media_next, "Próxima faixa, senhor."),
            "previous": (AppLauncher.media_previous, "Voltando à faixa anterior, senhor."),
        }
        if action not in actions:
            return f"Ação de mídia inválida: {action}."
        run, reply = actions[action]
        return reply if run() else "Não consegui controlar a reprodução, senhor."

    def volume(self, action: str, percent: int = 50) -> str:
        """Ajusta o volume do computador.

        Args:
            action: 'up', 'down' ou 'set'.
            percent: Volume de 0 a 100, usado apenas com 'set'.
        """
        if action == "set":
            percent = max(0, min(100, int(percent)))
            if AppLauncher.set_volume(percent):
                return f"Volume em {percent}%, senhor."
            return "Não consegui ajustar o volume, senhor."
        step = {"up": AppLauncher.volume_up, "down": AppLauncher.volume_down}.get(action)
        if not step:
            return f"Ação de volume inválida: {action}."
        for _ in range(4):
            step()
        return "Volume aumentado, senhor." if action == "up" else "Volume reduzido, senhor."

    def deep_work(self, action: str, minutes: int = 60, project: str = "Geral") -> str:
        """Inicia ou encerra uma sessão cronometrada de foco (Deep Work).

        Args:
            action: 'start' ou 'stop'.
            minutes: Duração da sessão em minutos, usada apenas com 'start'.
            project: Nome do projeto ou assunto da sessão.
        """
        if action == "start":
            session = self.focus.start_deep_work(int(minutes), project)
            AudioFeedback.play_activation()
            return f"Sessão de foco de {session['duration_minutes']} minutos iniciada, senhor."
        session = self.focus.stop_deep_work()
        if session["status"] == "inactive":
            return "Não há sessão de foco em andamento, senhor."
        AudioFeedback.play_success()
        elapsed = session["elapsed_minutes"]
        if elapsed < 1:
            return "Sessão de foco encerrada, senhor. Durou menos de um minuto, então não registrei no diário."
        return f"Sessão de foco encerrada, senhor. Registrei {elapsed} minuto{'s' if elapsed > 1 else ''} na Daily Note."

    async def computer_power(self, action: str) -> str:
        """Bloqueia a tela, suspende, desliga ou reinicia o computador. Suspender, desligar e reiniciar pedem confirmação no HUD.

        Args:
            action: 'lock' (bloquear), 'sleep' (suspender), 'shutdown' (desligar em 60 s), 'restart' (reiniciar em 60 s) ou 'cancel' (cancelar o desligamento).
        """
        if action == "lock":
            return "Tela bloqueada, senhor." if await asyncio.to_thread(power.lock) else NotDone(
                "Não consegui bloquear a tela, senhor.")
        if action == "cancel":
            done, _ = await asyncio.to_thread(power.schedule, "cancel")
            return "Desligamento cancelado, senhor." if done else "Não havia desligamento agendado, senhor."

        labels = {"sleep": "suspender", "shutdown": "desligar", "restart": "reiniciar"}
        if action not in labels:
            return f"Ação de energia inválida: {action}."
        command = {"sleep": "suspender o computador", "shutdown": "shutdown /s /t 60",
                   "restart": "shutdown /r /t 60"}[action]
        allowed = await self.interceptor.guard_command(
            command, description=f"O assistente quer {labels[action]} o computador.", force_approval=True,
            custom_reason="Programas abertos podem perder trabalho não salvo.",
        )
        if not allowed:
            return NotDone(f"Tudo bem, senhor. Não vou {labels[action]} o computador.")
        if action == "sleep":
            return "Suspendendo o computador, senhor." if await asyncio.to_thread(power.suspend) else NotDone(
                "Não consegui suspender o computador, senhor.")
        done, output = await asyncio.to_thread(power.schedule, action)
        if not done:
            return NotDone(f"Não consegui {labels[action]} o computador, senhor: {output}")
        verb = "desligar" if action == "shutdown" else "reiniciar"
        return f"O computador vai {verb} em {power.SHUTDOWN_DELAY_S} segundos, senhor. Diga 'cancela o desligamento' para desfazer."

    def set_brightness(self, action: str, percent: int = 50) -> str:
        """Ajusta o brilho da tela do notebook.

        Args:
            action: 'set' (valor exato), 'up' (aumentar) ou 'down' (diminuir).
            percent: Brilho de 0 a 100, usado apenas com 'set'.
        """
        if action in ("up", "down"):
            current = power.get_brightness()
            if current is None:
                return "Não consigo ajustar o brilho desta tela, senhor. Monitores externos só mudam pelos botões do monitor."
            step = power.BRIGHTNESS_STEP if action == "up" else -power.BRIGHTNESS_STEP
            percent = current + step
        elif action != "set":
            return f"Ação de brilho inválida: {action}."
        done, value = power.set_brightness(percent)
        if not done:
            return "Não consigo ajustar o brilho desta tela, senhor. Monitores externos só mudam pelos botões do monitor."
        return f"Brilho em {value}%, senhor."

    def find_files(self, query: str, days: int = 0, extension: str = "") -> str:
        """Procura arquivos do usuário pelo nome na Área de Trabalho, Downloads e Documentos.

        Args:
            query: Palavras do nome do arquivo, como 'contrato aluguel'.
            days: Só arquivos alterados nos últimos N dias. 0 para qualquer data.
            extension: Só este tipo, como 'pdf' ou 'docx'. Vazio para qualquer tipo.
        """
        files = file_finder.find_files(query, int(days or 0), extension)
        if not files:
            return f"Nenhum arquivo com '{query}' no nome nas pastas pessoais, senhor."
        lines = [f"- {p.name} ({datetime.fromtimestamp(p.stat().st_mtime):%d/%m/%Y}) em {p.parent}" for p in files]
        return "Encontrei:\n" + "\n".join(lines)

    def open_file(self, path: str) -> str:
        """Abre um arquivo encontrado por find_files no programa padrão dele. Nunca executa programas.

        Args:
            path: Caminho completo do arquivo.
        """
        target = Path(path)
        problem = file_finder.can_open(target)
        if problem == "executável":
            return NotDone("Por segurança, não abro programas nem scripts, senhor. Só documentos, imagens e mídia.")
        if problem:
            return NotDone(f"Não posso abrir esse arquivo, senhor: {problem}.")
        result = AppLauncher._open(str(target), target.name)
        return f"Abrindo {target.name}, senhor." if result["success"] else NotDone(
            f"Não consegui abrir {target.name}: {result.get('error')}.")

    # ── Lembretes ────────────────────────────────────────────────────────────
    def set_reminder(self, text: str, minutes: float = 0, at: str = "") -> str:
        """Cria um lembrete ou timer. O Jarvis avisa por voz e no HUD na hora, mesmo depois de reiniciar.

        Args:
            text: O que lembrar, como 'tirar o café do fogo'. Para timer, 'Timer de 5 minutos'.
            minutes: Daqui a quantos minutos. Use este ou 'at'.
            at: Horário 'HH:MM' (hoje, ou amanhã se já passou) ou data e hora ISO 'AAAA-MM-DDTHH:MM'.
        """
        current = reminders.now()
        when = reminders.parse_when(minutes=minutes, at=at, now=current)
        if not text.strip() or when is None:
            return "Quando devo lembrar, senhor? Diga em quantos minutos ou a que horas."
        self.reminders.add(text, when)
        moment = reminders.describe(when, current)
        return f"Combinado, senhor. {moment[0].upper()}{moment[1:]} eu lembro: {text.strip()}."

    def list_reminders(self) -> str:
        """Lista os lembretes e timers pendentes."""
        pending = self.reminders.pending()
        if not pending:
            return "Não há lembretes pendentes, senhor."
        current = reminders.now()
        return "Lembretes:\n" + "\n".join(f"- {reminders.describe(r.due_at, current)}: {r.text}" for r in pending)

    def cancel_reminder(self, query: str = "") -> str:
        """Cancela um lembrete ou timer.

        Args:
            query: Parte do texto do lembrete. Vazio cancela o próximo a vencer.
        """
        removed = self.reminders.cancel(query)
        if not removed:
            return f"Não há lembrete com '{query}', senhor." if query else "Não há lembretes pendentes, senhor."
        return "Lembrete cancelado: " + ", ".join(r.text for r in removed) + "."

    def get_system_telemetry(self, metric: str = "summary") -> str:
        """Lê o uso atual de hardware do computador.

        Args:
            metric: 'summary', 'cpu', 'memory', 'disk' ou 'top_processes'.
        """
        return self.telemetry.get_system_metrics(metric)["reply"]

    def get_clipboard_content(self) -> str:
        """Lê o texto que o usuário copiou. Use quando ele disser 'analisa isso' ou 'o que copiei'."""
        return ClipboardManager.get_text() or "A área de transferência está vazia ou não contém texto."

    def set_clipboard_content(self, text: str) -> str:
        """Copia um texto para a área de transferência. Use para entregar código ou dados convertidos.

        Args:
            text: Conteúdo a copiar.
        """
        if ClipboardManager.set_text(text):
            return f"{len(text)} caracteres copiados para a área de transferência."
        return "Falha ao escrever na área de transferência."

    # ── Obsidian ─────────────────────────────────────────────────────────────
    def capture_to_inbox(self, content: str, type: str = "thought", tags: Optional[List[str]] = None) -> str:
        """Registra uma nota rápida, tarefa, ideia ou lembrete na Inbox do Obsidian.

        Args:
            content: Texto da nota.
            type: 'task' (afazer), 'thought' (ideia) ou 'reference' (link ou consulta).
            tags: Tags inferidas do conteúdo, como 'backend' ou 'ideia'.
        """
        return self.vault.capture_to_inbox(content=content, entry_type=type, tags=tags)["reply"]

    def search_notes(self, query: str) -> str:
        """Busca notas no Obsidian pelo sentido e por palavras-chave.

        Args:
            query: O assunto procurado, em palavras ou numa frase.
        """
        lines, seen = [], set()
        semantic = getattr(self, "semantic", None)
        if semantic:
            try:
                for path, _ in semantic.search(query, limit=6):
                    content = re.sub(r"\A---\n.*?\n---\n", "", self.rag.vault.read_note(path) or "", flags=re.DOTALL)
                    lines.append(f"- {path}: {' '.join(content.split())[:250]}")
                    seen.add(path)
            except Exception as e:  # sem cota ou sem rede: a busca por palavras continua valendo
                logger.warning(f"Busca semântica indisponível: {type(e).__name__}: {str(e)[:120]}")
        for result in self.rag.search_context(query, limit=6):
            if result["path"] not in seen:
                lines.append(f"- {result['path']}: {result['snippet'][:250]}")
        return "\n".join(lines[:6]) or "Nenhuma nota encontrada."

    def remember_fact(self, fact: str) -> str:
        """Guarda para sempre um fato sobre o usuário ou uma preferência dele. Use quando ele pedir para lembrar de algo.

        Args:
            fact: O fato em uma frase, como 'Meu time é o Atlético Mineiro'.
        """
        return "Vou lembrar disso, senhor." if self.memory.remember(fact) else "Eu já sabia disso, senhor."

    def forget_fact(self, query: str) -> str:
        """Apaga da memória os fatos que contêm um texto.

        Args:
            query: Parte do fato a esquecer.
        """
        removed = self.memory.forget(query)
        if not removed:
            return f"Não encontrei nada sobre '{query}' na minha memória, senhor."
        return "Esqueci: " + "; ".join(removed) + "."

    def read_note(self, path: str) -> str:
        """Lê uma nota inteira do Obsidian.

        Args:
            path: Caminho relativo ao cofre, como devolvido por search_notes.
        """
        content = self.vault.read_note(path)
        return content[:20_000] if content is not None else f"A nota '{path}' não existe."

    def create_project_note(
        self, title: str, summary: str, tags: List[str], related_notes: Optional[List[str]] = None
    ) -> str:
        """Cria uma nota nova em Human/Projects no Obsidian.

        Args:
            title: Título da nota.
            summary: Conteúdo em Markdown.
            tags: Tags da nota.
            related_notes: Títulos de notas para conectar com bi-links.
        """
        clean_title = "".join(c for c in title if c not in '\\/*?:"<>|').strip()
        if not clean_title:
            return "O título da nota ficou vazio depois de remover caracteres inválidos."
        if self.vault.read_note(f"Human/Projects/{clean_title}.md") is not None:
            return f"Já existe uma nota chamada '{clean_title}'. Escolha outro título."
        path = self.vault.create_atomic_project_note(clean_title, summary, tags, related_notes)
        return f"Nota criada: {path.name}"

    def open_daily_note(self) -> str:
        """Garante que a Daily Note de hoje existe (usada apenas pelos atalhos)."""
        return f"Daily Note de hoje pronta no Obsidian, senhor: {self.journal.get_or_create_daily_note().stem}."

    def setup_daily_journal(self, priorities: List[str], time_blocks: Optional[List[str]] = None) -> str:
        """Planeja o dia na Daily Note, herdando pendências de ontem e da Inbox.

        Args:
            priorities: De 1 a 3 prioridades do dia.
            time_blocks: Blocos no formato '09:00 - 11:00 | descrição da atividade'.
        """
        blocks = []
        for block in time_blocks or []:
            time_range, _, task = block.partition("|")
            blocks.append({"time": time_range.strip(), "task": task.strip()})
        return self.journal.setup_daily_journal(priorities=priorities, time_blocks=blocks or None)["reply"]

    def close_daily_journal(self, reflection: Optional[str] = None, energy_rating: Optional[int] = None) -> str:
        """Fecha o dia na Daily Note: conta tarefas e commits e registra a reflexão.

        Args:
            reflection: Resumo do dia ditado pelo usuário.
            energy_rating: Nota de energia ou foco, de 1 a 5.
        """
        rating = int(energy_rating) if energy_rating is not None else None
        return self.journal.close_daily_journal(reflection=reflection, energy_rating=rating)["reply"]

    # ── Engenharia ───────────────────────────────────────────────────────────
    def read_workspace_file(self, path: str) -> str:
        """Lê um arquivo de texto do projeto. Sempre leia antes de propor uma edição.

        Args:
            path: Caminho relativo à raiz do projeto.
        """
        return self.files.read(path)

    async def propose_file_edit(self, path: str, new_content: str) -> str:
        """Propõe criar ou alterar um arquivo do projeto. O usuário revisa o diff antes de gravar.

        Args:
            path: Caminho relativo à raiz do projeto.
            new_content: Conteúdo completo do arquivo após a mudança, não apenas o trecho alterado.
        """
        applied, message = await self.files.propose(path, new_content)
        return message if applied else NotDone(message)

    def git_inspect(self, mode: str = "status") -> str:
        """Inspeciona o repositório Git do projeto.

        Args:
            mode: 'status' (arquivos alterados), 'diff' (mudanças no código) ou 'recent_commits'.
        """
        return self.git.inspect(mode)["reply"]

    async def git_smart_commit(self, message: str, stage_all: bool = True) -> str:
        """Cria um commit. O usuário confirma no HUD antes.

        Args:
            message: Mensagem no padrão Conventional Commits, escrita a partir do diff real.
            stage_all: True para incluir todas as alterações.
        """
        return _outcome(await self.git.commit(message=message, stage_all=bool(stage_all), require_approval=True))

    async def git_push_safe(self, remote: str = "origin", branch: Optional[str] = None) -> str:
        """Envia os commits ao repositório remoto. O usuário confirma no HUD antes.

        Args:
            remote: Nome do remoto.
            branch: Nome da branch.
        """
        return _outcome(await self.git.push(remote=remote, branch=branch))

    async def run_workspace_tests(self, command: Optional[str] = None) -> str:
        """Roda os testes do projeto e resume o resultado.

        Args:
            command: Comando de teste. Omita para detectar automaticamente.
        """
        if command and not is_test_command(command):
            allowed = await self.interceptor.guard_command(
                command,
                description="O assistente quer rodar este comando para testar o projeto.",
                force_approval=True,
                custom_reason="Não é um comando de teste conhecido.",
            )
            if not allowed:
                return NotDone("Execução cancelada, senhor. O comando não rodou.")
        result = await TestAndLintRunner.run_tests_with_summary(cmd=command, cwd=self.git.workspace_root)
        if result["success"]:
            return result["reply"]
        return f"{result['reply']}\n{result['output'][-1500:]}"

    def docker_inspect_services(self, all: bool = False) -> str:
        """Lista containers Docker.

        Args:
            all: True para incluir os parados.
        """
        return self.docker.inspect_services(all_containers=bool(all))["reply"]

    def docker_manage_service(
        self, action: str, target: Optional[str] = None, compose_file: Optional[str] = None
    ) -> str:
        """Inicia, para ou reinicia containers Docker.

        Args:
            action: 'start', 'stop' ou 'restart'.
            target: Nome do container ou serviço, ou 'all'.
            compose_file: Caminho do docker-compose.yml.
        """
        return self.docker.manage_service(action=action, target=target, compose_file=compose_file)["reply"]

    async def docker_destructive_operation(self, action: str, target: Optional[str] = None) -> str:
        """Operação do Docker que apaga dados. O usuário confirma no HUD antes.

        Args:
            action: 'down_volumes', 'prune_system' ou 'remove_container'.
            target: Container a remover, obrigatório em 'remove_container'.
        """
        return _outcome(await self.docker.destructive_operation(action=action, target=target))

    def check_service_health(
        self, target: str = "postgres", port: Optional[int] = None, endpoint: Optional[str] = None
    ) -> str:
        """Verifica se um serviço local responde por TCP ou HTTP.

        Args:
            target: 'postgres', 'redis', 'api' ou 'custom'.
            port: Porta TCP.
            endpoint: Rota HTTP, como '/health'.
        """
        return self.docker.check_health(target=target, port=int(port) if port else None, endpoint=endpoint)["reply"]

    def list_available_sops(self, category: Optional[str] = None, query: Optional[str] = None) -> str:
        """Lista os procedimentos (SOPs) e workflows salvos no cofre.

        Args:
            category: Filtra por categoria.
            query: Filtra por termo.
        """
        result = self.sop_manager.list_sops(category=category, query=query)
        ids = ", ".join(s["id"] for s in result.get("sops", []))
        return f"{result['reply']} Identificadores: {ids}." if ids else result["reply"]

    async def execute_sop(self, sop_name: str, dry_run: bool = False) -> str:
        """Executa um procedimento do cofre passo a passo e registra a auditoria.

        Args:
            sop_name: Identificador do procedimento.
            dry_run: True para apenas simular.
        """
        return _outcome(await self.sop_manager.execute_sop(sop_name, dry_run=bool(dry_run)))
