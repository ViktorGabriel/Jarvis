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
    r"\brm\b.*\s--(?:recursive|force)\b",
    r"\b(?:Format-Volume|Clear-Disk|Initialize-Disk|Remove-Partition)\b",
    r"\bdd\s+if=",
    r"\bcipher\s+/w",
    r"\b(?:vssadmin|wbadmin)\s+delete\b",  # apaga cópias de sombra e backups
    r"\bbcdedit\b",
]

# Publicam algo fora do computador
PUBLISH_PATTERNS = [
    r"\bnpm\s+publish\b",
    r"\btwine\s+upload\b",
    r"\bdocker\s+push\b",
]

# Desligam proteções do Windows ou garantem execução automática
SECURITY_PATTERNS = [
    r"\bSet-MpPreference\b.*-Disable",
    r"\bnetsh\s+(?:advfirewall|firewall)\b.*\b(?:off|disable)\b",
    r"\bschtasks\s+/create\b",
    r"\btakeown\b",
]

ADMIN_COMMAND_PATTERNS = [
    r"\bsudo\b",
    r"\brunas\b",
    r"\bSet-ExecutionPolicy\b",
    r"\bnet\s+(?:user|localgroup)\b",
    r"-Verb\s+RunAs\b",
]

# Baixar e executar de imediato, ou esconder o conteúdo do comando
REMOTE_CODE_PATTERNS = [
    r"\b(?:curl|wget|iwr|irm|Invoke-WebRequest|Invoke-RestMethod)\b.*\|",
    r"\b(?:iex|Invoke-Expression)\b",
    r"\bpowershell\b.*\s-e(?:nc|ncodedcommand)?\s",
    r"\bcertutil\b.*-urlcache",
    r"\bbitsadmin\b.*/transfer",
    r"\bmshta\b",
]


def _matches(patterns, command: str) -> bool:
    return any(re.search(p, command, re.IGNORECASE) for p in patterns)


class GovernancePolicy:
    @staticmethod
    def evaluate_command(command: str) -> Tuple[RiskLevel, str]:
        if re.search(r"\bgit\b.*\bpush\b", command, re.IGNORECASE):
            return RiskLevel.CRITICAL, "Publica código no repositório remoto (git push)."
        if _matches(PUBLISH_PATTERNS, command):
            return RiskLevel.CRITICAL, "Publica um pacote ou imagem fora deste computador."
        if _matches(SECURITY_PATTERNS, command):
            return RiskLevel.CRITICAL, "Mexe nas proteções do Windows ou na inicialização automática."
        if _matches(ADMIN_COMMAND_PATTERNS, command):
            return RiskLevel.CRITICAL, "Executa com privilégios de administrador."
        if _matches(REMOTE_CODE_PATTERNS, command):
            return RiskLevel.CRITICAL, "Executa código baixado da internet ou ofuscado."
        if _matches(DESTRUCTIVE_COMMAND_PATTERNS, command):
            return RiskLevel.CRITICAL, "Pode apagar dados ou encerrar processos."
        return RiskLevel.SAFE, "Comando classificado como seguro para execução autônoma."
