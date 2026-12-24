"""Busca de arquivos do usuário por nome, idade e tipo nas pastas pessoais."""
import os
import re
import time
import unicodedata
from pathlib import Path
from typing import List

MAX_RESULTS = 8
MAX_ENTRIES = 50_000          # limite de itens visitados, para a busca nunca travar
SKIP_DIRS = {"node_modules", "venv", ".venv", "__pycache__", "appdata", "$recycle.bin"}
# Extensões que o shell executaria em vez de só abrir
EXECUTABLE = {
    ".exe", ".bat", ".cmd", ".com", ".msi", ".ps1", ".vbs", ".vbe", ".js", ".jse", ".wsf", ".wsh",
    ".scr", ".lnk", ".pif", ".reg", ".hta", ".cpl", ".jar", ".appref-ms",
}


def search_roots() -> List[Path]:
    home = Path.home()
    roots = [home / "Desktop", home / "Downloads", home / "Documents"]
    onedrive = os.environ.get("OneDrive")
    if onedrive:
        roots += [Path(onedrive) / "Desktop", Path(onedrive) / "Documents"]
    return [r for r in dict.fromkeys(roots) if r.is_dir()]


def _words(text: str) -> List[str]:
    plain = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode().lower()
    return re.findall(r"[a-z0-9]+", plain)


def find_files(query: str, days: int = 0, extension: str = "") -> List[Path]:
    """Arquivos cujo nome contém todas as palavras da busca, do mais recente ao mais antigo."""
    wanted = _words(query)
    extension = extension.lower().lstrip(".")
    newer_than = time.time() - days * 86400 if days else 0
    found, visited = [], 0

    for root in search_roots():
        for folder, dirs, files in os.walk(root):
            dirs[:] = [d for d in dirs if not d.startswith((".", "$")) and d.lower() not in SKIP_DIRS]
            for name in files:
                visited += 1
                if visited > MAX_ENTRIES:
                    break
                path = Path(folder) / name
                if extension and path.suffix.lower().lstrip(".") != extension:
                    continue
                name_words = " ".join(_words(path.stem))
                if not all(w in name_words for w in wanted):
                    continue
                try:
                    modified = path.stat().st_mtime
                except OSError:
                    continue
                if modified >= newer_than:
                    found.append((modified, path))
    found.sort(reverse=True)
    return [path for _, path in found[:MAX_RESULTS]]


def can_open(path: Path) -> str:
    """Vazio se pode abrir; senão o motivo."""
    try:
        resolved = path.resolve()
    except OSError:
        return "caminho inválido"
    if not any(resolved.is_relative_to(root.resolve()) for root in search_roots()):
        return "ele está fora das pastas pessoais"
    if resolved.suffix.lower() in EXECUTABLE:
        return "executável"
    if not resolved.is_file():
        return "ele não existe"
    return ""
