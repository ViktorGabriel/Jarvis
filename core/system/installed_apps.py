"""Programas instalados, achados pelos atalhos do menu Iniciar.

Todo instalador do Windows cria um atalho em uma das duas pastas do menu Iniciar.
Abrir o atalho pelo shell é o mesmo que clicar nele, com os argumentos certos.
"""
import difflib
import logging
import os
import re
import unicodedata
from pathlib import Path
from typing import Dict, List, Optional

logger = logging.getLogger("InstalledApps")

# Utilitários do Windows que não têm atalho próprio ou têm nome em inglês
WINDOWS_TOOLS = {
    "calculadora": ("calc.exe", "Calculadora"),
    "bloco de notas": ("notepad.exe", "Bloco de Notas"),
    "paint": ("mspaint.exe", "Paint"),
    "explorador de arquivos": ("explorer.exe", "Explorador de Arquivos"),
    "explorer": ("explorer.exe", "Explorador de Arquivos"),
    "gerenciador de tarefas": ("taskmgr.exe", "Gerenciador de Tarefas"),
    "configuracoes": ("ms-settings:", "Configurações"),
    "painel de controle": ("control.exe", "Painel de Controle"),
    "prompt de comando": ("cmd.exe", "Prompt de Comando"),
    "ferramenta de captura": ("ms-screenclip:", "Ferramenta de Captura"),
}
_SKIP = re.compile(r"uninstall|desinstal|remove|readme|leia-?me|help|ajuda|documenta|manual", re.IGNORECASE)
_ARTICLE = re.compile(r"^(?:o|a|os|as|um|uma) ")

_cache: Optional[Dict[str, Path]] = None


def normalize(name: str) -> str:
    plain = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode().lower()
    plain = re.sub(r"[^\w\s]", " ", plain)
    return _ARTICLE.sub("", re.sub(r"\s+", " ", plain).strip())


def start_menu_dirs() -> List[Path]:
    return [
        Path(os.environ.get("PROGRAMDATA", r"C:\ProgramData")) / "Microsoft/Windows/Start Menu/Programs",
        Path(os.environ.get("APPDATA", "")) / "Microsoft/Windows/Start Menu/Programs",
    ]


def clear_cache():
    global _cache
    _cache = None


def index_apps() -> Dict[str, Path]:
    """Nome normalizado -> atalho. O atalho do usuário vence o compartilhado de mesmo nome."""
    global _cache
    if _cache is None:
        found: Dict[str, Path] = {}
        for folder in start_menu_dirs():
            try:
                shortcuts = list(folder.rglob("*.lnk")) if folder.is_dir() else []
            except OSError as e:  # pasta sem permissão de leitura
                logger.warning(f"Menu Iniciar ilegível em {folder}: {e}")
                continue
            for shortcut in shortcuts:
                if not _SKIP.search(shortcut.stem):
                    found[normalize(shortcut.stem)] = shortcut
        _cache = found
    return _cache


def _best_match(wanted: str, apps: Dict[str, Path]) -> Optional[Path]:
    if wanted in apps:
        return apps[wanted]
    # "steam" acha "steam client"; o nome mais curto é o mais provável
    containing = sorted((n for n in apps if re.search(rf"\b{re.escape(wanted)}\b", n)), key=len)
    if containing:
        return apps[containing[0]]
    close = difflib.get_close_matches(wanted, list(apps), n=1, cutoff=0.8)
    return apps[close[0]] if close else None


def find_app(name: str) -> Optional[Path]:
    wanted = normalize(name)
    if not wanted:
        return None
    found = _best_match(wanted, index_apps())
    if found is None:
        clear_cache()  # instalado depois do primeiro uso
        found = _best_match(wanted, index_apps())
    return found


def windows_tool(name: str):
    """(alvo, nome de exibição) de um utilitário do Windows, ou None."""
    return WINDOWS_TOOLS.get(normalize(name))
