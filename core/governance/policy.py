import re
from enum import Enum
from typing import Tuple


class RiskLevel(str, Enum):
    SAFE = "safe"                   # Ação totalmente autônoma
    CRITICAL = "critical"           # Travamento preventivo: exige autorização no HUD


DESTRUCTIVE_COMMAND_PATTERNS = [
    r"\brm\s+(?:-\S+\s+)*-\w*[rf]",
    r"\b(?:del|erase|rmdir|rd)\b",
    r"\bformat\s+[a-z]:",
    r"\b(?:mkfs|diskpart)\b",
    r"\bdrop\s+(?:database|table)\b",
    r"\bRemove-Item\b",
    r"\bri\s+.*-(?:r|fo)",
    r"\bgit\s+(?:reset\s+.*--hard|clean\b.*-\w*f|checkout\s+--|restore\b|branch\s+-D)",
    r"\bdocker(?:\s+|-)compose\b.*\bdown\b.*(?:\s-v\b|--volumes)",
    r"\bdocker\s+(?:system|volume|image|container|builder|network)\s+prune",
    r"\bdocker\s+volume\s+rm",
    r"\bdocker\s+rm\b.*(?:\s-\w*f|--force)",
    r"\b(?:shutdown|taskkill|Stop-Process|Stop-Computer|Restart-Computer)\b",
    r"\breg\s+(?:delete|add|import)\b",
    r"\bshutil\.rmtree\b|\bos\.(?:remove|unlink|rmdir)\b",
]

ADMIN_COMMAND_PATTERNS = [
    r"\bsudo\b",
    r"\brunas\b",
    r"\bSet-ExecutionPolicy\b",
    r"\bnet\s+(?:user|localgroup)\b",
]

# Baixar e executar de imediato, ou esconder o conteúdo do comando
REMOTE_CODE_PATTERNS = [
    r"\b(?:curl|wget|iwr|irm|Invoke-WebRequest|Invoke-RestMethod)\b.*\|",
    r"\b(?:iex|Invoke-Expression)\b",
    r"\bpowershell\b.*\s-e(?:nc|ncodedcommand)?\s",
]


def _matches(patterns, command: str) -> bool:
    return any(re.search(p, command, re.IGNORECASE) for p in patterns)


class GovernancePolicy:
    @staticmethod
    def evaluate_command(command: str) -> Tuple[RiskLevel, str]:
        if re.search(r"\bgit\b.*\bpush\b", command, re.IGNORECASE):
            return RiskLevel.CRITICAL, "Publica código no repositório remoto (git push)."
        if _matches(ADMIN_COMMAND_PATTERNS, command):
            return RiskLevel.CRITICAL, "Executa com privilégios de administrador."
        if _matches(REMOTE_CODE_PATTERNS, command):
            return RiskLevel.CRITICAL, "Executa código baixado da internet ou ofuscado."
        if _matches(DESTRUCTIVE_COMMAND_PATTERNS, command):
            return RiskLevel.CRITICAL, "Pode apagar dados ou encerrar processos."
        return RiskLevel.SAFE, "Comando classificado como seguro para execução autônoma."
