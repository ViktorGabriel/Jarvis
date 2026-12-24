"""Clima e previsão do tempo pelo Open-Meteo: gratuito e sem chave.

As respostas são lidas em voz alta, por isso saem em frases e com "graus" por extenso.
"""
import logging
import unicodedata
from datetime import date
from typing import Any, Dict, Optional

import httpx

from core.system.cache import cached

logger = logging.getLogger("Weather")

GEOCODING_URL = "https://geocoding-api.open-meteo.com/v1/search"
FORECAST_URL = "https://api.open-meteo.com/v1/forecast"
FORECAST_DAYS = 7
UNLIKELY_RAIN = 20  # % abaixo da qual garoa e chuva viram "pouca chance"

# Apelidos falados com frequência
ALIASES = {
    "bh": "Belo Horizonte", "beaga": "Belo Horizonte", "sp": "São Paulo", "sampa": "São Paulo",
    "rj": "Rio de Janeiro", "rio": "Rio de Janeiro", "bsb": "Brasília", "poa": "Porto Alegre",
}

STATES = {
    "Acre": "AC", "Alagoas": "AL", "Amapá": "AP", "Amazonas": "AM", "Bahia": "BA", "Ceará": "CE",
    "Distrito Federal": "DF", "Espírito Santo": "ES", "Goiás": "GO", "Maranhão": "MA",
    "Mato Grosso": "MT", "Mato Grosso do Sul": "MS", "Minas Gerais": "MG", "Pará": "PA",
    "Paraíba": "PB", "Paraná": "PR", "Pernambuco": "PE", "Piauí": "PI", "Rio de Janeiro": "RJ",
    "Rio Grande do Norte": "RN", "Rio Grande do Sul": "RS", "Rondônia": "RO", "Roraima": "RR",
    "Santa Catarina": "SC", "São Paulo": "SP", "Sergipe": "SE", "Tocantins": "TO",
}

# Códigos WMO usados pelo Open-Meteo
CONDITIONS = {
    0: "céu limpo", 1: "céu quase limpo", 2: "parcialmente nublado", 3: "nublado",
    45: "neblina", 48: "neblina", 51: "garoa fraca", 53: "garoa", 55: "garoa forte",
    56: "garoa congelante", 57: "garoa congelante", 61: "chuva fraca", 63: "chuva moderada",
    65: "chuva forte", 66: "chuva congelante", 67: "chuva congelante", 71: "neve fraca",
    73: "neve", 75: "neve forte", 77: "neve", 80: "pancadas de chuva fracas", 81: "pancadas de chuva",
    82: "pancadas de chuva fortes", 85: "pancadas de neve", 86: "pancadas de neve",
    95: "trovoadas", 96: "trovoadas com granizo", 99: "trovoadas com granizo",
}
WEEKDAYS = ["na segunda-feira", "na terça-feira", "na quarta-feira", "na quinta-feira",
            "na sexta-feira", "no sábado", "no domingo"]


def _get(url: str, params: Dict[str, Any]) -> Dict[str, Any]:
    response = httpx.get(url, params=params, timeout=10)
    response.raise_for_status()
    return response.json()


def _plain(text: str) -> str:
    return unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode().lower().strip()


def _region(place: Dict[str, Any]) -> str:
    """Sigla do estado no Brasil; país no exterior."""
    if place.get("country_code") == "BR":
        return STATES.get(place.get("admin1", ""), place.get("admin1", ""))
    return place.get("country") or place.get("admin1", "")


@cached(seconds=24 * 3600, key=lambda query: _plain(query))
def _find_city(query: str) -> Optional[Dict[str, Any]]:
    """Primeiro resultado (o mais populoso). Com "Cidade, UF" ou "Cidade, País", filtra por eles."""
    name, _, region = query.partition(",")
    name = ALIASES.get(_plain(name), name.strip())
    places = _get(GEOCODING_URL, {"name": name, "count": 10, "language": "pt", "format": "json"}).get("results") or []
    if region.strip():
        wanted = _plain(region)
        places = [
            p for p in places
            if wanted in {_plain(p.get("admin1", "")), _plain(p.get("country", "")),
                          _plain(p.get("country_code", "")), _plain(_region(p))}
        ]
    return places[0] if places else None


@cached(seconds=10 * 60)  # o Open-Meteo atualiza a cada 15 min
def _forecast(latitude: float, longitude: float) -> Dict[str, Any]:
    return _get(FORECAST_URL, {
        "latitude": latitude,
        "longitude": longitude,
        "current": "temperature_2m,apparent_temperature,relative_humidity_2m,weather_code,wind_speed_10m",
        "daily": "weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max",
        "timezone": "auto",
        "forecast_days": FORECAST_DAYS,
    })


def _degrees(value: float) -> str:
    return f"{round(value)} graus"


def _day_label(index: int, day: date) -> str:
    if index == 1:
        return f"Amanhã ({day:%d/%m})"
    if index == 2:
        return f"Depois de amanhã ({day:%d/%m})"
    return f"{WEEKDAYS[day.weekday()].capitalize()} ({day:%d/%m})"


def snapshot(city: str) -> Optional[Dict[str, Any]]:
    """Clima de agora em dados, para o painel do HUD. None se não der para consultar."""
    try:
        place = _find_city(city)
        if not place:
            return None
        data = _forecast(place["latitude"], place["longitude"])
        now, daily = data["current"], data["daily"]
        return {
            "city": f"{place['name']} ({_region(place)})",
            "temperature": round(now["temperature_2m"]),
            "feels_like": round(now["apparent_temperature"]),
            "condition": CONDITIONS.get(now["weather_code"], "tempo variável"),
            "low": round(daily["temperature_2m_min"][0]),
            "high": round(daily["temperature_2m_max"][0]),
            "rain": daily["precipitation_probability_max"][0],
        }
    except (httpx.HTTPError, ValueError, KeyError, IndexError, TypeError) as e:
        logger.warning(f"Clima do painel indisponível: {type(e).__name__}")
        return None


def report(city: str, days_ahead: int = 0) -> str:
    """Clima agora e a previsão do dia pedido (0 = hoje), em uma ou duas frases."""
    days_ahead = max(0, int(days_ahead))
    if days_ahead >= FORECAST_DAYS:
        return f"Só tenho previsão para os próximos {FORECAST_DAYS} dias, senhor."
    try:
        place = _find_city(city)
        if not place:
            return f"Não encontrei a cidade '{city}', senhor. Pode dizer o estado ou o país junto?"
        data = _forecast(place["latitude"], place["longitude"])
    except (httpx.HTTPError, ValueError) as e:
        logger.warning(f"Open-Meteo indisponível: {e}")
        return f"Não consegui consultar o clima agora, senhor: {e}"

    where = f"{place['name']} ({_region(place)})"
    daily = data["daily"]
    rain = daily["precipitation_probability_max"][days_ahead]
    rain_text = f", com {rain}% de chance de chuva" if rain is not None else ""
    low, high = round(daily["temperature_2m_min"][days_ahead]), round(daily["temperature_2m_max"][days_ahead])
    code = daily["weather_code"][days_ahead]
    condition = CONDITIONS.get(code, "tempo variável")
    # O código do dia marca o pior momento: com chance mínima, "garoa fraca" engana
    if rain is not None and rain < UNLIKELY_RAIN and 51 <= code <= 82:
        condition = "pouca chance de garoa" if code <= 57 else "pouca chance de chuva"

    if days_ahead:
        day = date.fromisoformat(daily["time"][days_ahead])
        return (f"{_day_label(days_ahead, day)} em {where}: {condition}, "
                f"mínima de {low} e máxima de {high} graus{rain_text}.")

    now = data["current"]
    return (
        f"Em {where}, agora faz {_degrees(now['temperature_2m'])}, "
        f"com sensação de {_degrees(now['apparent_temperature'])}, "
        f"{CONDITIONS.get(now['weather_code'], 'tempo variável')}, umidade de {now['relative_humidity_2m']}% "
        f"e vento de {round(now['wind_speed_10m'])} km/h. "
        f"Hoje, mínima de {low} e máxima de {high} graus{rain_text}."
    )
