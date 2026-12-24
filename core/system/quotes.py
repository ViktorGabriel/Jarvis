"""Cotações de moedas em reais pela AwesomeAPI: gratuita, sem chave e atualizada no dia."""
import logging
import unicodedata
from typing import Any, Dict, Optional, Tuple

import httpx

from core.system.cache import cached

logger = logging.getLogger("Quotes")

API_URL = "https://economia.awesomeapi.com.br/json/last"

# Nome falado -> código. Singular e plural, porque "100 dólares" é tão comum quanto "o dólar"
CURRENCIES = {
    "dolar": "USD", "dolares": "USD", "dolar americano": "USD", "usd": "USD",
    "euro": "EUR", "euros": "EUR", "eur": "EUR",
    "libra": "GBP", "libras": "GBP", "gbp": "GBP",
    "bitcoin": "BTC", "bitcoins": "BTC", "btc": "BTC",
    "ethereum": "ETH", "eth": "ETH",
    "iene": "JPY", "ienes": "JPY", "jpy": "JPY",
    "peso argentino": "ARS", "pesos argentinos": "ARS", "ars": "ARS",
    "dolar canadense": "CAD", "dolares canadenses": "CAD", "cad": "CAD",
}
NAMES = {
    "USD": ("dólar", "dólares"), "EUR": ("euro", "euros"), "GBP": ("libra", "libras"),
    "BTC": ("bitcoin", "bitcoins"), "ETH": ("ethereum", "ethereum"), "JPY": ("iene", "ienes"),
    "ARS": ("peso argentino", "pesos argentinos"), "CAD": ("dólar canadense", "dólares canadenses"),
}
FEMININE = {"GBP"}


def _get(url: str) -> Dict[str, Any]:
    response = httpx.get(url, timeout=10)
    response.raise_for_status()
    return response.json()


def _plain(text: str) -> str:
    return unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode().lower().strip()


def code_for(currency: str) -> Optional[str]:
    return CURRENCIES.get(_plain(currency))


def brl(value: float) -> str:
    """R$ 1.234,56"""
    return "R$ " + f"{value:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


def _number(value: float) -> str:
    return f"{value:g}".replace(".", ",")


@cached(seconds=60)
def rate(code: str) -> Tuple[float, float]:
    """(cotação de compra em reais, variação percentual do dia)."""
    data = _get(f"{API_URL}/{code}-BRL")[f"{code}BRL"]
    return float(data["bid"]), float(data["pctChange"])


def describe(currency: str, amount: float = 1) -> str:
    code = code_for(currency)
    if not code:
        return f"Não conheço a moeda '{currency}', senhor. Conheço dólar, euro, libra, bitcoin, ethereum, iene e peso argentino."
    try:
        value, change = rate(code)
    except (httpx.HTTPError, KeyError, ValueError) as e:
        logger.warning(f"Cotação indisponível: {e}")
        return f"Não consegui consultar a cotação agora, senhor: {e}"

    singular, plural = NAMES[code]
    article = "A" if code in FEMININE else "O"
    trend = f"alta de {abs(change):.2f}%".replace(".", ",") if change >= 0 else f"queda de {abs(change):.2f}%".replace(".", ",")
    sentence = f"{article} {singular} está em {brl(value)}, {trend} hoje."
    if amount and float(amount) != 1:
        amount = float(amount)
        return f"{_number(amount)} {plural} são {brl(amount * value)}. {sentence}"
    return sentence
