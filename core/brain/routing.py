"""Quais pedidos merecem o modelo mais forte (e mais lento) do Gemini.

O Flash-Lite responde em menos de 1 s, o que importa num assistente de voz. O modelo
mais forte leva uns 10 s: só vale para pedidos que pedem raciocínio ou texto longo.
"""
import re

from core.brain.intents import normalize

LONG_REQUEST_WORDS = 30  # pedidos longos costumam trazer contexto que pede raciocínio

_DEMANDING = re.compile(
    r"\b("
    r"planej\w*|plano de|organiz\w* (o |a |meu |minha )?(dia|semana|mes|rotina|estudos?)|"
    r"analis\w*|analise|compar\w*|estrateg\w*|"
    r"passo a passo|em detalhes|detalhadamente|pros e contras|vantagens e desvantagens|"
    r"refator\w*|depur\w*|debug\w*|code review|revis\w* (d[oa] |esse |este |meu |o |a )?codigo|"
    r"(escrev|redij|redig|elabor)\w* (um |uma )?(e-?mail|e mail|texto|carta|mensagem|artigo|relatorio|proposta|post)"
    r")\b"
)


def is_complex(text: str) -> bool:
    plain = normalize(text)
    return len(plain.split()) >= LONG_REQUEST_WORDS or bool(_DEMANDING.search(plain))
