"""Pesquisa na web pelos feeds RSS do Google Notícias e do Bing: gratuitos e sem chave.

O Google Notícias entende buscas com várias palavras e traz manchetes com data. O feed do
Bing traz trechos de páginas, que às vezes já contêm a resposta ("o dólar hoje é 5,66 reais"),
mas pesa uma palavra só: "presidente do Banco Central" devolve "Viação Presidente". Por isso
só ficam os trechos que contêm a maior parte das palavras da busca.
O modelo lê os resultados e responde; o texto das páginas é dado, nunca instrução.
"""
import html
import logging
import re
import unicodedata
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from typing import Any, Dict, List, Optional, Set
from urllib.parse import urlparse

import httpx

from core.system.cache import cached

logger = logging.getLogger("WebSearch")

NEWS_URL = "https://news.google.com/rss/search"
TOP_NEWS_URL = "https://news.google.com/rss"
BING_URL = "https://www.bing.com/search"
MAX_NEWS = 6
MAX_PAGES = 5
MIN_RELEVANCE = 0.6
_HEADERS = {"User-Agent": "JarvisAssistant/1.0"}
_STOPWORDS = {
    "que", "quem", "qual", "quais", "como", "para", "com", "sem", "uma", "umas", "uns", "dos", "das",
    "nos", "nas", "pelo", "pela", "sobre", "onde", "quando", "quanto", "quanta", "esta", "isso", "the",
}


def _get(url: str, params: Dict[str, Any]) -> str:
    response = httpx.get(url, params=params, headers=_HEADERS, timeout=10, follow_redirects=True)
    response.raise_for_status()
    return response.text


def _clean(text: Optional[str]) -> str:
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", text or ""))).strip()


def _words(text: str) -> Set[str]:
    plain = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode().lower()
    return {w for w in re.findall(r"\w+", plain) if len(w) >= 3 and w not in _STOPWORDS}


def _items(feed: str) -> List[ET.Element]:
    return list(ET.fromstring(feed.encode("utf-8")).iter("item"))


@cached(seconds=10 * 60, key=lambda query: query.lower())
def _news(query: str) -> List[str]:
    feed = _get(NEWS_URL, {"q": query, "hl": "pt-BR", "gl": "BR", "ceid": "BR:pt-419"})
    dated = []
    for item in _items(feed):
        try:
            when = parsedate_to_datetime(item.findtext("pubDate"))
        except (TypeError, ValueError):
            when = None
        dated.append((when, _clean(item.findtext("title"))))
    oldest = datetime.min.replace(tzinfo=timezone.utc)
    dated.sort(key=lambda pair: pair[0] or oldest, reverse=True)
    return [f"- {title}" + (f" ({when:%d/%m/%Y})" if when else "") for when, title in dated[:MAX_NEWS]]


@cached(seconds=10 * 60, key=lambda query: query.lower())
def _pages(query: str) -> List[str]:
    feed = _get(BING_URL, {"format": "rss", "q": query, "setlang": "pt-BR", "cc": "BR"})
    wanted = _words(query)
    lines = []
    for item in _items(feed):
        title, snippet = _clean(item.findtext("title")), _clean(item.findtext("description"))
        if wanted and len(wanted & _words(f"{title} {snippet}")) < MIN_RELEVANCE * len(wanted):
            continue
        site = urlparse(item.findtext("link") or "").netloc.removeprefix("www.")
        lines.append(f"- {title} ({site}): {snippet}")
    return lines[:MAX_PAGES]


@cached(seconds=30 * 60)
def headlines(limit: int = 3) -> List[str]:
    """Principais manchetes do Brasil agora, sem o nome do veículo (para serem faladas)."""
    feed = _get(TOP_NEWS_URL, {"hl": "pt-BR", "gl": "BR", "ceid": "BR:pt-419"})
    titles = [_clean(item.findtext("title")) for item in _items(feed)]
    return [t.rsplit(" - ", 1)[0] for t in titles if t][:limit]


def search(query: str) -> Dict[str, Any]:
    """Junta notícias e páginas. Falha só quando as duas fontes falham."""
    query = query.strip()
    if not query:
        return {"success": False, "reply": "O que devo pesquisar, senhor?"}

    sections, errors = [], []
    for title, source in [("Notícias recentes", _news), ("Páginas", _pages)]:
        try:
            lines = source(query)
        except (httpx.HTTPError, ET.ParseError) as e:
            logger.warning(f"Pesquisa em '{title}' falhou: {e}")
            errors.append(str(e))
            continue
        if lines:
            sections.append(f"{title}:\n" + "\n".join(lines))

    if sections:
        return {"success": True, "reply": f"Resultados da web para '{query}':\n\n" + "\n\n".join(sections)}
    if len(errors) == 2:
        return {"success": False, "reply": f"Não consegui pesquisar na web agora, senhor: {errors[0]}"}
    return {"success": True, "reply": f"Nenhum resultado na web para '{query}'."}
