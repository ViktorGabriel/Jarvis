"""Atalhos determinísticos: comandos frequentes resolvidos na hora, sem chamar o Gemini.

As expressões são ancoradas à frase inteira de propósito. Procurar palavras soltas fazia
"qual o valor do dólar" virar teste de microfone ("alo" dentro de "valor") e "encerrar
modo deep work" iniciar uma sessão. Na dúvida, a frase deve seguir para o modelo.
"""
import asyncio
import inspect
import re
import unicodedata
from typing import Any, Callable, List, Optional, Tuple

from core.system.app_launcher import DOMAIN
from core.system.installed_apps import WINDOWS_TOOLS
from core.system.quotes import CURRENCIES
from core.system.workspace_orchestrator import MODE_ALIASES


def normalize(text: str, address: bool = False) -> str:
    """Minúsculas, sem acentos nem pontuação, e sem o vocativo ("Jarvis, ...").

    Com address=True, mantém os sinais de um endereço web e junta o "ponto" falado.
    """
    text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode().lower()
    text = re.sub(r"\bj\.\s?a\.\s?r\.\s?v\.\s?i\.\s?s\b\.?", "jarvis", text)
    if address:
        text = re.sub(r"\s+ponto\s+", ".", text)
    text = re.sub(r"[^\w\s./:?=&%#+~-]" if address else r"[^\w\s-]", " ", text)
    text = re.sub(r"\s+", " ", text).strip()
    text = re.sub(r"^(?:(?:ei|oi|ola|hey|ok) )?jarvis\b ?", "", text)
    return re.sub(r" ?\b(?:por favor|jarvis)$", "", text).strip()


_START = r"(?:ativar?|ative|iniciar?|inicie|comecar?|comece|abrir?|abra|definir|mudar para|entrar (?:no|em))"
_STOP = r"(?:parar?|pare|encerrar?|encerre|finalizar?|finalize|terminar?|termine|desativar?|desative|cancelar?|cancele|sair d[oe])"
_FOCUS = r"(?:deep work|foco(?: total| profundo| tatico)?)"
_OPEN = r"(?:abrir?|abra|abre|iniciar?|inicie)"
_MACHINE = r"(?:maquina|sistema|hardware|computador|pc)"
_DEVICE = r"(?:computador|pc|notebook|maquina)"

_APPS = {
    "spotify": "spotify", "musica": "spotify",
    "obsidian": "obsidian", "cofre": "obsidian",
    "vs code": "vscode", "vscode": "vscode", "codigo": "vscode",
    "navegador": "browser", "chrome": "browser", "edge": "browser", "google": "browser",
    "terminal": "terminal", "powershell": "terminal",
}

# (nome da ferramenta, argumentos) ou None quando a regra não se aplica
Action = Tuple[str, dict]


def _workspace(match: re.Match) -> Optional[Action]:
    mode = MODE_ALIASES.get(match[1].strip())
    return ("activate_workspace", {"mode": mode}) if mode else None


def _timed_focus(match: re.Match) -> Action:
    minutes = int(match[1]) * (60 if match[2].startswith("h") else 1)
    return "deep_work", {"action": "start", "minutes": minutes}


def _run_sop(match: re.Match) -> Action:
    return "execute_sop", {
        "sop_name": match[2],
        "dry_run": match[1].startswith("simul") or bool(match[3]),
    }


def _fixed(name: str, **args) -> Callable[[re.Match], Action]:
    return lambda match: (name, args)


_RULES: List[Tuple[re.Pattern, Callable[[re.Match], Optional[Action]]]] = [
    (re.compile(rf"^(?:{pattern})$"), action) for pattern, action in [
        # Foco: encerrar vem antes de iniciar
        (rf"{_STOP} (?:[oa] )?(?:minha )?(?:sessao de )?(?:modo (?:de )?)?{_FOCUS}",
         _fixed("deep_work", action="stop")),
        (rf"(?:{_START} )?(?:uma |o )?(?:sessao de )?(?:modo (?:de )?)?{_FOCUS}"
         r" (?:de |por )?(\d{1,3}) ?(min|minutos?|h|horas?)", _timed_focus),
        (rf"{_START} (?:uma |o )?(?:sessao de )?deep work", _fixed("deep_work", action="start", minutes=60)),

        # Workspaces
        (r"hora de codar|vamos programar", _fixed("activate_workspace", mode="dev")),
        (r"hora de estudar", _fixed("activate_workspace", mode="study")),
        (r"foco (?:total|profundo)", _fixed("activate_workspace", mode="deep_work")),
        (r"hora de (?:descansar|relaxar)|encerrar expediente", _fixed("activate_workspace", mode="rest")),
        (rf"(?:{_START} )?(?:o )?(?:workspace|modo) (?:de )?([\w ]+)", _workspace),

        # Diário
        (r"(?:fechar?|feche|encerrar?|encerre|finalizar?|finalize) (?:o )?(?:meu )?(?:dia|diario)"
         r"|retrospectiva (?:do dia|noturna)", _fixed("close_daily_journal")),
        (r"(?:(?:gerar?|gere|criar?|crie|abrir?|abra|sincronizar?|sincronize|atualizar?|atualize) )?"
         r"(?:[oa] )?(?:minha |meu )?(?:daily note|diario|agenda do dia)(?: de hoje| do dia)?",
         _fixed("open_daily_note")),

        # Infraestrutura
        (r"como estao os containers|status dos containers|(?:verificar?|listar?) (?:os )?containers"
         r"|status do docker|o docker (?:ta|esta) rodando", _fixed("docker_inspect_services")),
        (r"status do (?:postgres|banco(?: de dados)?)", _fixed("check_service_health", target="postgres")),
        (r"status do redis", _fixed("check_service_health", target="redis")),

        # SOPs
        (r"quais (?:procedimentos|sops|workflows)(?: (?:voce|vc) conhece)?"
         r"|listar (?:sops|workflows|procedimentos)|o que (?:voce|vc) pode automatizar",
         _fixed("list_available_sops")),
        (r"(simular?|simule|executar?|execute|rodar?|rode|iniciar?|inicie) (?:o )?"
         r"(?:procedimento|sop|workflow) ([\w-]+)( em (?:dry run|simulacao))?", _run_sop),

        # Mídia e volume
        (r"pausar?|(?:pausar?|pause|parar?|pare) (?:[oa] )?(?:musica|spotify)",
         _fixed("media_control", action="pause")),
        (r"(?:despausar?|despause|retomar?|retome|continuar?|tocar?|toque|toca|play) (?:[oa] )?(?:musica|spotify)",
         _fixed("media_control", action="play")),
        (r"(?:(?:pular?|pule|passar?|passe|ir) (?:para )?(?:a )?)?proxima (?:musica|faixa)"
         r"|(?:pular?|pule|passar?|passe) (?:a |de )?(?:musica|faixa)", _fixed("media_control", action="next")),
        (r"(?:voltar? (?:para )?(?:a )?)?(?:musica|faixa) anterior|voltar? (?:a )?musica",
         _fixed("media_control", action="previous")),
        (r"(?:aumentar?|aumente|subir?|suba) (?:o )?(?:volume|som)|mais alto", _fixed("volume", action="up")),
        (r"(?:abaixar?|abaixe|baixar?|diminuir?|diminua) (?:o )?(?:volume|som)|mais baixo",
         _fixed("volume", action="down")),
        (r"(?:(?:colocar?|coloque|definir?|ajustar?) )?(?:o )?volume (?:em |para |a |no )?(\d{1,3})(?: por cento)?",
         lambda m: ("volume", {"action": "set", "percent": int(m[1])})),

        (rf"{_OPEN} (?:[oa] |uma )?({'|'.join(_APPS)})", lambda m: ("open_app", {"name": _APPS[m[1]]})),
        (rf"{_OPEN} (?:[oa] )?({'|'.join(WINDOWS_TOOLS)})", lambda m: ("open_app", {"name": m[1]})),

        # Energia e tela (suspender, desligar e reiniciar ainda pedem confirmação)
        (rf"(?:bloquear?|bloqueie|bloqueia|trancar?|tranca) (?:a tela|[oa] {_DEVICE})",
         _fixed("computer_power", action="lock")),
        (rf"(?:desligar?|desligue|desliga) [oa] {_DEVICE}", _fixed("computer_power", action="shutdown")),
        (rf"(?:reiniciar?|reinicie|reinicia) [oa] {_DEVICE}", _fixed("computer_power", action="restart")),
        (rf"(?:suspender?|suspenda|suspende|hibernar?|hiberna) [oa] {_DEVICE}", _fixed("computer_power", action="sleep")),
        (r"(?:cancelar?|cancele|cancela) (?:o )?desligamento", _fixed("computer_power", action="cancel")),
        (r"(?:(?:colocar?|coloque|ajustar?|ajuste|definir?) )?(?:o )?brilho (?:da tela )?(?:em |para |no )?(\d{1,3})(?: por cento)?",
         lambda m: ("set_brightness", {"action": "set", "percent": int(m[1])})),
        (r"(?:aumentar?|aumente|aumenta|subir?|suba|sobe) (?:o )?brilho(?: da tela)?", _fixed("set_brightness", action="up")),
        (r"(?:diminuir?|diminua|diminui|abaixar?|abaixe|abaixa|baixar?|baixa) (?:o )?brilho(?: da tela)?",
         _fixed("set_brightness", action="down")),

        # Git e testes
        (r"git status|status do git|verificar git|o que foi alterado|quais arquivos foram modificados",
         _fixed("git_inspect", mode="status")),
        (r"(?:rodar?|rode|executar?|execute) (?:os )?(?:testes|pytest)", _fixed("run_workspace_tests")),

        # Telemetria
        (rf"(?:status|saude|telemetria) d[oa] {_MACHINE}|como (?:esta|ta) [oa] {_MACHINE}|como estao os recursos",
         _fixed("get_system_telemetry", metric="summary")),
        (r"(?:uso|carga) d[eo] (?:cpu|processador)|como esta a cpu", _fixed("get_system_telemetry", metric="cpu")),
        (r"uso d[ea] (?:ram|memoria)|quant[oa] (?:de )?(?:ram|memoria)(?: (?:livre|em uso|tem|temos))?",
         _fixed("get_system_telemetry", metric="memory")),
        (r"espaco (?:em|no) disco|armazenamento livre|disco livre|quanto de disco(?: livre)?(?: (?:tem|temos))?",
         _fixed("get_system_telemetry", metric="disk")),
        (r"o que (?:esta|ta) (?:pesando|consumindo (?:memoria|cpu))|processos mais pesados|top processos",
         _fixed("get_system_telemetry", metric="top_processes")),
    ]
]

# Sites: "abre o xvideos.com", "entra no site do g1", "acessa https://...".
# Sem domínio nem a palavra "site", a frase segue para o modelo ("abre a calculadora").
_SITE = re.compile(
    r"^(?:abrir?|abra|abre|acessar?|acesse|acessa|entrar?|entre|entra|ir|va|vai)"
    r" (?:(?:n[oa]|em|para|pro|pra|ao?) )?(?:[oa] |um |uma )?(?:(site|pagina)(?: d[oa]| de)? )?(.+)$"
)
# Nomes de arquivo parecem domínios ("main.py"); só viram site com a palavra "site"
_FILE_EXTENSIONS = {
    "py", "js", "ts", "tsx", "jsx", "md", "txt", "json", "yml", "yaml", "toml", "ini", "env",
    "bat", "ps1", "exe", "log", "csv", "pdf", "png", "jpg", "html", "css", "cjs", "mjs",
}


def _website(text: str) -> Optional[Action]:
    match = _SITE.match(normalize(text, address=True))
    if not match:
        return None
    said_site, target = match[1], match[2].strip(" ./")
    is_address = target.startswith(("http://", "https://")) or (
        bool(DOMAIN.match(target)) and target.split("/")[0].rsplit(".", 1)[-1] not in _FILE_EXTENSIONS
    )
    return ("open_website", {"url": target}) if target and (said_site or is_address) else None


# Clima: "como está o clima em Contagem", "vai chover em BH amanhã".
# Exige a cidade e fica longe de "tempo de execução" e "temperatura da cpu".
_DAY = r"(hoje|agora|amanha|depois de amanha)"
_HOW = r"(?:como (?:esta|ta|vai estar|vai ficar|fica|sera) )"
_WEATHER = re.compile(
    r"^(?:"
    rf"{_HOW}?(?:o )?clima|(?:qual (?:e |sera )?)?(?:a )?previsao(?: do tempo)?|{_HOW}o tempo"
    rf"|(?:qual (?:e |esta )?)?(?:a )?temperatura|vai chover|(?:esta|ta) chovendo|chove"
    rf")(?: {_DAY})? (em|no|na|para|pra|de|do|da) ([a-z][a-z -]*?)(?: {_DAY})?$"
)
_DAYS_AHEAD = {"hoje": 0, "agora": 0, "amanha": 1, "depois de amanha": 2}
# Lugares que não são cidade: "o clima no trabalho" segue para o modelo
_NOT_CITIES = {
    "trabalho", "empresa", "escritorio", "casa", "reuniao", "time", "equipe", "sala", "aqui",
    "faculdade", "escola", "familia", "projeto", "cpu", "processador", "maquina", "pc", "computador",
}


_SCREEN_LOOK = re.compile(
    r"^(?:o que (?:tem|ha|aparece|esta aparecendo) n[ao] (?:minha )?tela"
    r"|(?:olha|olhe|veja|ve|da uma olhada n)a? (?:a )?(?:minha )?tela"
    r"|o que (?:voce )?(?:ve|esta vendo) n[ao] (?:minha )?tela)$"
)
_SCREEN_READ = re.compile(r"^(?:le|leia|ler) o que (?:esta|tem|aparece) n[ao] (?:minha )?tela$")


_BRIEFING = re.compile(
    r"^(?:bom dia|(?:me )?(?:da|de|faz|faca)? ?(?:o |um )?resumo (?:do dia|da manha|de hoje)"
    r"|como (?:esta|vai ser|e) (?:o )?meu dia(?: hoje)?)$"
)


def _screen(command: str) -> Optional[Action]:
    if _SCREEN_LOOK.match(command):
        return "look_at_screen", {"question": ""}
    if _SCREEN_READ.match(command):
        return "look_at_screen", {"question": "leia o texto que aparece"}
    return None


_AGENDA_DAY = r"(hoje|amanha|depois de amanha)"
_AGENDA_RULES = [
    re.compile(rf"^(?:qual (?:e )?)?(?:a )?(?:minha )?agenda (?:de |pra |para )?{_AGENDA_DAY}$"),
    re.compile(rf"^(?:o que )?(?:eu )?tenho (?:pra |para )?{_AGENDA_DAY}$"),
    re.compile(rf"^(?:eu )?tenho (?:algum |alguma )?(?:compromisso|reuniao|evento)s? (?:pra |para )?{_AGENDA_DAY}$"),
    re.compile(rf"^(?:quais (?:sao )?)?(?:os )?meus compromissos (?:de |pra |para )?{_AGENDA_DAY}$"),
]
_AGENDA_DAYS = {"hoje": 0, "amanha": 1, "depois de amanha": 2}


def _agenda(command: str) -> Optional[Action]:
    for rule in _AGENDA_RULES:
        match = rule.match(command)
        if match:
            return "get_agenda", {"days_ahead": _AGENDA_DAYS[match[1]]}
    return None


def _weather(command: str) -> Optional[Action]:
    match = _WEATHER.match(command)
    if not match:
        return None
    preposition, city = match[2], match[3].strip()
    city_words = city.split()
    if (
        not city or len(city_words) > 4 or city_words[-1] in _NOT_CITIES or city_words[0] in _NOT_CITIES
        or (preposition in ("de", "do", "da") and "temperatura" in command)
    ):
        return None
    days = _DAYS_AHEAD[match[1] or match[4] or "hoje"]
    return "get_weather", {"city": city, "days_ahead": days}


# Música pelo nome: "toca Legião Urbana", "coloca Coldplay no Spotify".
# "coloca"/"bota" são genéricos demais: só valem com "música" ou "no spotify".
_MUSIC = re.compile(
    r"^(?:(?P<play>tocar?|toque|toca)|(?P<put>colocar?|coloque|coloca|botar?|bote|bota)) "
    r"(?:(?:[oa]|uma|um|umas|uns) )?(?P<kind>(?:musicas?|cancao|album|disco|playlist)(?: d[eoa]s?)? )?"
    r"(?P<query>.+?)(?P<where> no spotify)?$"
)
_NOT_MUSIC = re.compile(r"\b(?:volume|som|inbox|nota|arquivo|alarme|lembrete|timer)\b")


def _music(command: str) -> Optional[Action]:
    match = _MUSIC.match(command)
    if not match or _NOT_MUSIC.search(match["query"]):
        return None
    if match["put"] and not (match["kind"] or match["where"]):
        return None
    return "play_music", {"query": match["query"].strip()}


# Lembretes: "me lembra em 20 minutos de X", "me lembra de X às 9h30", "timer de 5 minutos"
_REMIND = r"(?:me )?(?:lembra|lembre|lembrar)(?: me)?"
_DELAY = r"(?:em|daqui a|daqui) (?P<n>\d{1,4}) (?P<unit>segundos?|min|minutos?|h|horas?)"
_CLOCK_AT = r"as (?P<hour>\d{1,2})(?: ?h| horas?)?(?: ?(?:e )?(?P<minute>\d{2})(?: minutos)?)?"
_REMINDER_RULES = [
    re.compile(rf"^{_REMIND} {_DELAY} (?:de |que )?(?P<text>.+)$"),
    re.compile(rf"^{_REMIND} (?:de |que )?(?P<text>.+?) {_DELAY}$"),
    re.compile(rf"^{_REMIND} {_CLOCK_AT} (?:de |que )?(?P<text>.+)$"),
    re.compile(rf"^{_REMIND} (?:de |que )?(?P<text>.+?) {_CLOCK_AT}$"),
]
_TIMER = re.compile(
    r"^(?:(?:criar?|crie|cria|iniciar?|inicie|inicia|colocar?|coloque|coloca|botar?|bote|bota) (?:um )?)?"
    r"(?:timer|temporizador|cronometro) de (?P<n>\d{1,4}) (?P<unit>segundos?|min|minutos?|h|horas?)$"
)
_LIST_REMINDERS = re.compile(
    r"^(?:quais (?:sao )?(?:os )?(?:meus )?lembretes|(?:meus|os) lembretes|listar? (?:os |meus )?lembretes"
    r"|tenho (?:algum )?lembretes?)$"
)
_CANCEL_REMINDER = re.compile(
    r"^(?:cancelar?|cancele|cancela|apagar?|apague|apaga) (?:o |um )?(?:lembrete|timer|temporizador|alarme)"
    r"(?: (?:de|do|da|para|pra) (?P<query>.+))?$"
)


def _minutes(match: re.Match) -> float:
    n, unit = int(match["n"]), match["unit"]
    return n * 60 if unit.startswith("h") else n / 60 if unit.startswith("s") else n


def _reminder(command: str) -> Optional[Action]:
    timer = _TIMER.match(command)
    if timer:
        unit = timer["unit"]
        label = "hora" if unit.startswith("h") else "segundo" if unit.startswith("s") else "minuto"
        n = int(timer["n"])
        return "set_reminder", {"text": f"Timer de {n} {label}{'s' if n > 1 else ''}", "minutes": _minutes(timer)}
    if _LIST_REMINDERS.match(command):
        return "list_reminders", {}
    cancel = _CANCEL_REMINDER.match(command)
    if cancel:
        return "cancel_reminder", {"query": (cancel["query"] or "").strip()}
    for rule in _REMINDER_RULES:
        match = rule.match(command)
        if match:
            text = match["text"].strip()
            if "n" in match.groupdict() and match["n"]:
                return "set_reminder", {"text": text, "minutes": _minutes(match)}
            hour, minute = int(match["hour"]), int(match["minute"] or 0)
            if hour <= 23 and minute <= 59:
                return "set_reminder", {"text": text, "at": f"{hour:02d}:{minute:02d}"}
    return None


# Memória: "lembra que meu time é o Galo". Lê o texto original para guardar acentos e maiúsculas.
# "me lembra que..." é pedido de lembrete, não de memória.
_VOCATIVE = r"^(?:(?:ei|oi|ok)\s+)?(?:jarvis[,:]?\s+)?"
_REMEMBER = re.compile(
    _VOCATIVE + r"(?:lembr[ae](?:-se)?|guard[ae]|memoriz[ae])\s+(?:de\s+)?que\s+(.+?)[.!]?$", re.IGNORECASE
)
_FORGET = re.compile(_VOCATIVE + r"esque[cç][ae](?:-se)?\s+(?:de\s+)?que\s+(.+?)[.!]?$", re.IGNORECASE)


def _memory(text: str) -> Optional[Action]:
    text = text.strip()
    remember = _REMEMBER.match(text)
    if remember:
        return "remember_fact", {"fact": remember[1].strip()}
    forget = _FORGET.match(text)
    return ("forget_fact", {"query": forget[1].strip()}) if forget else None


# Cotações: "cotação do dólar", "quanto está o bitcoin?", "quanto é 100 dólares em reais?"
_CURRENCY = "|".join(sorted(CURRENCIES, key=len, reverse=True))
_QUOTE_RULES = [
    re.compile(rf"^(?:qual (?:e |a |o )?)?(?:a |o )?(?:cotacao|valor|preco) d[oae] (?P<cur>{_CURRENCY})(?: hoje| agora)?$"),
    re.compile(rf"^quanto (?:esta|ta|custa|vale) (?:o |a |um |uma )?(?P<cur>{_CURRENCY})(?: hoje| agora)?$"),
    re.compile(rf"^(?:o |a )?(?P<cur>{_CURRENCY}) hoje$"),
    re.compile(rf"^quanto (?:e|da|sao|vale|valem|fica|ficam) (?P<n>\d+(?: \d+)?) (?P<cur>{_CURRENCY}) em reais$"),
]


def _quote(command: str) -> Optional[Action]:
    for rule in _QUOTE_RULES:
        match = rule.match(command)
        if match:
            args = {"currency": match["cur"]}
            if "n" in match.groupdict():
                args["amount"] = float(match["n"].replace(" ", "."))  # "2,5" vira "2 5" na normalização
            return "get_exchange_rate", args
    return None


_MIC_CHECK = re.compile(
    r"^(?:alo|testando|teste de (?:microfone|audio|som)"
    r"|(?:(?:voce|vc) )?(?:(?:esta|ta|consegue) )?me (?:ouve|ouvindo|ouvir|escuta|escutando|escutar))$"
)

# Lê o texto original para preservar maiúsculas e acentos da nota
_INBOX = re.compile(
    r"^(?:jarvis[,:]?\s+)?(?:(?:anote|anota|salve|salva|adicionar?|adicione)\s+(?:na\s+|a\s+|no\s+)?(?:minha\s+)?"
    r"(?:inbox|caixa de entrada)|criar nota de pensamento rápido|captura rápida)[:,\s]+(.+)",
    re.IGNORECASE | re.DOTALL,
)
_TASK = re.compile(r"(?:tarefa|fazer|comprar|corrigir|implementar|ligar|enviar)\b", re.IGNORECASE)


_CLEAR_HISTORY = re.compile(
    r"^(?:(?:apagar?|apague|apaga|limpar?|limpe|limpa|zerar?|zere|zera) (?:o |a |meu |nosso )?"
    r"(?:historico|conversa)(?: da conversa| das conversas| de conversa)?"
    r"|(?:esquecer?|esqueca|esquece) (?:a |nossa |a nossa |essa |esta )?conversa)$"
)


_START_DICTATION = re.compile(
    r"^(?:(?:comecar?|comece|comeca|iniciar?|inicie|inicia|abrir?|abre|ativar?|ativa|ligar?|liga) (?:o |um |modo )?ditado"
    r"|modo ditado|vou ditar|quero ditar)$"
)
_END_DICTATION = re.compile(
    r"^(?:(?:parar?|pare|para|encerrar?|encerra|encerre|terminar?|termina|termine|finalizar?|finaliza|desligar?|desliga)"
    r" (?:o )?ditado|fim do ditado|acabou o ditado)$"
)


def ends_dictation(text: str) -> bool:
    return bool(_END_DICTATION.match(normalize(text)))


def wants_history_cleared(text: str) -> bool:
    return bool(_CLEAR_HISTORY.match(normalize(text)))


def match_intent(text: str) -> Optional[Action]:
    """Ferramenta e argumentos correspondentes à frase, ou None se ela deve ir para o modelo."""
    if wants_history_cleared(text):
        return "clear_history", {}  # resolvido pelo cérebro, dono do histórico
    inbox = _INBOX.match(text.strip())
    if inbox:
        content = inbox[1].strip()
        return "capture_to_inbox", {"content": content, "type": "task" if _TASK.match(content) else "thought"}

    command = normalize(text)
    for pattern, action in _RULES:
        match = pattern.match(command)
        found = action(match) if match else None
        if found:
            return found
    if _START_DICTATION.match(command):
        return "start_dictation", {}
    if _BRIEFING.match(command):
        return "morning_briefing", {}
    return (_reminder(command) or _memory(text) or _agenda(command) or _screen(command) or _weather(command)
            or _quote(command)
            or _music(command) or _website(text))


async def route(text: str, tools: Any) -> Optional[str]:
    """Executa o atalho correspondente e devolve a resposta; None se não houver atalho."""
    if _MIC_CHECK.match(normalize(text)):
        return "Perfeitamente, senhor. Áudio nítido. Como posso ajudá-lo?"
    intent = match_intent(text)
    if not intent:
        return None
    name, args = intent
    method = getattr(tools, name)
    if inspect.iscoroutinefunction(method):
        return await method(**args)
    return await asyncio.to_thread(method, **args)
