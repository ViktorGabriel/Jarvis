"""Quando a cota do Gemini volta: lido do erro 429 que a própria API devolve.

A cota por minuto traz o tempo de espera (RetryInfo). A diária renova à meia-noite do
horário do Pacífico. O Windows não traz o banco de fusos que o zoneinfo usa, por isso o
horário de verão dos EUA é calculado aqui.
"""
import re
from datetime import datetime, timedelta, timezone
from typing import Any, Tuple

DEFAULT_WAIT_S = 60.0
_DELAY = re.compile(r"^(\d+(?:\.\d+)?)s$")


def _nth_sunday(year: int, month: int, n: int) -> datetime:
    first = datetime(year, month, 1)
    return first + timedelta(days=(6 - first.weekday()) % 7 + 7 * (n - 1))


def _pacific_offset(utc: datetime) -> timedelta:
    """UTC-7 do 2º domingo de março ao 1º de novembro (às 2h locais); UTC-8 no resto do ano."""
    year = utc.year
    dst_start = _nth_sunday(year, 3, 2).replace(hour=10, tzinfo=timezone.utc)  # 2h PST
    dst_end = _nth_sunday(year, 11, 1).replace(hour=9, tzinfo=timezone.utc)    # 2h PDT
    return timedelta(hours=-7) if dst_start <= utc < dst_end else timedelta(hours=-8)


def next_pacific_midnight(utc: datetime) -> datetime:
    local = utc + _pacific_offset(utc)
    midnight = (local + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
    # O deslocamento da meia-noite pode ser outro se o horário de verão mudou no meio
    guess = midnight - _pacific_offset(utc)
    return midnight - _pacific_offset(guess)


def retry_after(error: Any, now: float) -> Tuple[float, bool]:
    """(instante em que vale tentar de novo, se é a cota diária)."""
    details = ((getattr(error, "details", None) or {}).get("error") or {}).get("details") or []
    daily, wait = False, DEFAULT_WAIT_S
    for item in details:
        kind = str(item.get("@type", ""))
        if kind.endswith("QuotaFailure"):
            daily = any("PerDay" in str(v.get("quotaId", "")) for v in item.get("violations") or [])
        elif kind.endswith("RetryInfo"):
            match = _DELAY.match(str(item.get("retryDelay", "")))
            if match:
                wait = float(match[1])
    if daily:
        reset = next_pacific_midnight(datetime.fromtimestamp(now, tz=timezone.utc))
        return reset.timestamp(), True
    return now + wait, False


def describe(retry_at: float, daily: bool, now: float) -> str:
    tail = "os atalhos locais continuam funcionando."
    if daily:
        return f"A cota diária do Gemini acabou, senhor. Ela renova às {datetime.fromtimestamp(retry_at):%H:%M}; {tail}"
    minutes = max(1, round((retry_at - now) / 60))
    when = "1 minuto" if minutes == 1 else f"{minutes} minutos"
    return f"A cota do Gemini acabou por agora, senhor. Volta em cerca de {when}; {tail}"
