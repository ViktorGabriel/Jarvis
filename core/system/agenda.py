"""Agenda do Google pelo endereço secreto no formato iCal: só leitura, sem login nem OAuth.

Criar eventos não precisa de permissão de escrita: o Jarvis abre a página do Google Agenda
já preenchida e o usuário só confere e salva.

Horários com TZID são tratados como do fuso do computador (o Windows não traz o banco de
fusos); os em UTC ("Z") são convertidos. Recorrências: diária, semanal (com dias), mensal e
anual, com INTERVAL, COUNT, UNTIL e EXDATE, que cobrem o que o Google Agenda gera.
"""
import logging
import re
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from typing import Dict, List, Optional, Set, Union
from urllib.parse import urlencode

import httpx

from core.system.cache import cached

logger = logging.getLogger("Agenda")

WEEKDAYS = {"MO": 0, "TU": 1, "WE": 2, "TH": 3, "FR": 4, "SA": 5, "SU": 6}
MAX_EXPANSION = 5000  # ocorrências contadas ao aplicar COUNT


def today() -> date:
    return date.today()


def _get(url: str) -> str:
    response = httpx.get(url, timeout=15, follow_redirects=True)
    response.raise_for_status()
    return response.text


@dataclass
class Event:
    title: str
    start: datetime
    end: Optional[datetime] = None
    all_day: bool = False
    location: str = ""
    rule: Dict[str, str] = field(default_factory=dict)
    exdates: Set[date] = field(default_factory=set)


# ── Leitura do iCal ──────────────────────────────────────────────────────────
def _unescape(value: str) -> str:
    return re.sub(r"\\([\\,;nN])", lambda m: "\n" if m[1] in "nN" else m[1], value)


def _when(value: str, params: str) -> Union[date, datetime]:
    value = value.strip()
    if "VALUE=DATE" in params.upper() and "T" not in value:
        return datetime.strptime(value[:8], "%Y%m%d").date()
    moment = datetime.strptime(value[:15], "%Y%m%dT%H%M%S")
    if value.endswith("Z"):
        return moment.replace(tzinfo=timezone.utc).astimezone().replace(tzinfo=None)
    return moment


def parse_ics(text: str) -> List[Event]:
    lines = re.sub(r"\r?\n[ \t]", "", text).splitlines()
    events: List[Event] = []
    current: Optional[Dict] = None
    for line in lines:
        if line == "BEGIN:VEVENT":
            current = {"exdates": set()}
            continue
        if current is None:
            continue
        if line == "END:VEVENT":
            if "start" in current:
                events.append(_event(current))
            current = None
            continue
        name_params, _, value = line.partition(":")
        name, _, params = name_params.partition(";")
        name = name.upper()
        try:
            if name in ("DTSTART", "DTEND"):
                current[name.lower()[2:]] = _when(value, params)
            elif name == "EXDATE":
                for item in value.split(","):
                    moment = _when(item, params)
                    current["exdates"].add(moment if isinstance(moment, date) and not isinstance(moment, datetime) else moment.date())
            elif name == "RRULE":
                current["rule"] = dict(part.split("=", 1) for part in value.split(";") if "=" in part)
            elif name in ("SUMMARY", "LOCATION"):
                current[name.lower()] = _unescape(value).strip()
        except ValueError:
            logger.debug(f"Linha do iCal ignorada: {name}")
    return events


def _event(raw: Dict) -> Event:
    start = raw["start"]
    all_day = not isinstance(start, datetime)
    end = raw.get("end")
    if all_day:
        start = datetime.combine(start, datetime.min.time())
        end = datetime.combine(end, datetime.min.time()) if end else start + timedelta(days=1)
    return Event(
        title=raw.get("summary") or "(sem título)", start=start, end=end, all_day=all_day,
        location=raw.get("location", ""), rule=raw.get("rule", {}), exdates=raw["exdates"],
    )


# ── Ocorrências ──────────────────────────────────────────────────────────────
def _months_between(a: date, b: date) -> int:
    return (b.year - a.year) * 12 + b.month - a.month


def _candidate(event: Event, day: date) -> bool:
    """O dia segue o padrão da recorrência (sem olhar COUNT, UNTIL nem exceções)."""
    first = event.start.date()
    if day < first:
        return False
    rule = event.rule
    interval = max(1, int(rule.get("INTERVAL", "1") or 1))
    freq = rule.get("FREQ", "")
    if freq == "DAILY":
        return (day - first).days % interval == 0
    if freq == "WEEKLY":
        days = {WEEKDAYS[d[-2:]] for d in rule.get("BYDAY", "").split(",") if d[-2:] in WEEKDAYS} or {first.weekday()}
        week = ((day - timedelta(days=day.weekday())) - (first - timedelta(days=first.weekday()))).days // 7
        return day.weekday() in days and week % interval == 0
    if freq == "MONTHLY":
        return day.day == first.day and _months_between(first, day) % interval == 0
    if freq == "YEARLY":
        return (day.month, day.day) == (first.month, first.day) and (day.year - first.year) % interval == 0
    return day == first


def _occurs(event: Event, day: date) -> bool:
    if not event.rule:
        if event.all_day:
            end = event.end or event.start + timedelta(days=1)  # sem DTEND, o dia inteiro dura um dia
            return event.start.date() <= day < end.date()
        return event.start.date() == day
    if day in event.exdates or not _candidate(event, day):
        return False
    until = event.rule.get("UNTIL")
    if until:
        try:
            if day > datetime.strptime(until[:8], "%Y%m%d").date():
                return False
        except ValueError:
            pass
    count = event.rule.get("COUNT")
    if count and count.isdigit():
        # As exceções também contam para o COUNT: é como o padrão define
        seen, current = 0, event.start.date()
        while current <= day and seen < MAX_EXPANSION:
            if _candidate(event, current):
                seen += 1
                if seen > int(count):
                    return False
            current += timedelta(days=1)
    return True


def events_on(events: List[Event], day: date) -> List[Event]:
    found = []
    for event in events:
        if _occurs(event, day):
            start = datetime.combine(day, event.start.time())
            found.append(Event(event.title, start, None, event.all_day, event.location))
    return sorted(found, key=lambda e: (not e.all_day, e.start, e.title))


# ── Respostas ────────────────────────────────────────────────────────────────
@cached(seconds=5 * 60)
def _feed(url: str) -> List[Event]:
    return parse_ics(_get(url))


def _day_label(days_ahead: int, day: date) -> str:
    return {0: "Hoje", 1: "Amanhã", 2: "Depois de amanhã"}.get(days_ahead, f"Em {day:%d/%m}")


def describe_day(url: str, days_ahead: int = 0) -> str:
    if not url:
        return ("Ainda não tenho acesso à sua agenda, senhor. No Google Agenda, abra Configurações, escolha a "
                "agenda, copie o 'Endereço secreto no formato iCal' e coloque em GOOGLE_CALENDAR_ICS_URL no arquivo .env.")
    try:
        events = _feed(url)
    except httpx.HTTPStatusError as e:
        logger.warning(f"Agenda indisponível: HTTP {e.response.status_code}")  # o endereço é secreto: nunca no log
        return f"Não consegui ler a sua agenda, senhor: o Google respondeu {e.response.status_code}. O endereço secreto pode ter mudado."
    except httpx.HTTPError as e:
        logger.warning(f"Agenda indisponível: {type(e).__name__}")
        return "Não consegui ler a sua agenda agora, senhor. Verifique a internet."

    day = today() + timedelta(days=max(0, int(days_ahead)))
    label = _day_label(days_ahead, day)
    items = events_on(events, day)
    if not items:
        return f"{label} a agenda está livre, senhor."
    parts = []
    for event in items:
        when = "o dia todo" if event.all_day else f"{event.start:%H:%M}"
        place = f" ({event.location})" if event.location else ""
        parts.append(f"{when}, {event.title}{place}")
    noun = "compromisso" if len(items) == 1 else "compromissos"
    return f"{label} o senhor tem {len(items)} {noun}: " + "; ".join(parts) + "."


def new_event_url(title: str, start: str, duration_minutes: int = 60, details: str = "") -> Optional[str]:
    """Página do Google Agenda com o evento preenchido, ou None se a data não for entendida."""
    text = start.strip().replace(" ", "T")
    try:
        if len(text) == 10:
            first = datetime.strptime(text, "%Y-%m-%d").date()
            dates = f"{first:%Y%m%d}/{first + timedelta(days=1):%Y%m%d}"
        else:
            begin = datetime.fromisoformat(text).replace(tzinfo=None)
            end = begin + timedelta(minutes=max(5, int(duration_minutes or 60)))
            dates = f"{begin:%Y%m%dT%H%M%S}/{end:%Y%m%dT%H%M%S}"
    except ValueError:
        return None
    query = {"action": "TEMPLATE", "text": title.strip(), "dates": dates}
    if details.strip():
        query["details"] = details.strip()
    return "https://calendar.google.com/calendar/render?" + urlencode(query)
