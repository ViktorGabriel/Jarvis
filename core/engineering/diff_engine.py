import asyncio
import difflib
import logging
import uuid
from pathlib import Path
from typing import Any, Callable, Dict, Optional, Tuple

from core.api.protocol import EventType

logger = logging.getLogger("DiffEngine")

DIFF_TIMEOUT_S = 300.0


class DiffEngine:
    @staticmethod
    def generate_diff(file_path: Path, new_content: str) -> Dict[str, Any]:
        """Gera o diff unificado entre o arquivo existente e o novo conteúdo proposto."""
        is_new = not file_path.is_file()
        old_content = "" if is_new else file_path.read_text(encoding="utf-8")

        diff = list(difflib.unified_diff(
            old_content.splitlines(),
            new_content.splitlines(),
            fromfile=f"a/{file_path.name}",
            tofile=f"b/{file_path.name}",
            lineterm="",
        ))
        body = diff[2:]  # sem os cabeçalhos ---/+++

        return {
            "file_path": str(file_path),
            "file_name": file_path.name,
            "diff_text": "\n".join(diff),
            "additions": sum(1 for line in body if line.startswith("+")),
            "deletions": sum(1 for line in body if line.startswith("-")),
            "is_new_file": is_new,
        }

    @staticmethod
    def apply_diff(file_path: Path, new_content: str) -> bool:
        """Grava o conteúdo aprovado, mantendo o estilo de quebra de linha do arquivo original."""
        try:
            crlf = file_path.is_file() and b"\r\n" in file_path.read_bytes()
            text = new_content.replace("\r\n", "\n")
            file_path.parent.mkdir(parents=True, exist_ok=True)
            file_path.write_bytes((text.replace("\n", "\r\n") if crlf else text).encode("utf-8"))
            return True
        except OSError as e:
            logger.error(f"Falha ao gravar {file_path}: {e}")
            return False


class WorkspaceFiles:
    """Leitura e edição revisada de arquivos, restritas ao workspace."""

    # Segredos e metadados que nunca devem ser enviados ao modelo nem editados por ele
    BLOCKED_DIRS = {".git", "node_modules", "venv", ".venv", "__pycache__"}
    MAX_READ_CHARS = 30_000

    def __init__(self, root: Path, broadcast_fn: Optional[Callable[[EventType, dict], Any]] = None):
        self.root = Path(root).resolve()
        self.broadcast_fn = broadcast_fn
        self.pending: Dict[str, Dict[str, Any]] = {}

    def resolve(self, relative_path: str) -> Path:
        path = (self.root / relative_path).resolve()
        if not path.is_relative_to(self.root) or path == self.root:
            raise PermissionError("Caminho fora do workspace.")
        parts = [p.lower() for p in path.relative_to(self.root).parts]
        is_env = parts[-1].startswith(".env") and parts[-1] != ".env.example"
        if is_env or parts[-1].endswith((".pem", ".key")) or self.BLOCKED_DIRS & set(parts):
            raise PermissionError("Arquivo protegido.")
        return path

    def read(self, relative_path: str) -> str:
        try:
            text = self.resolve(relative_path).read_text(encoding="utf-8")
        except FileNotFoundError:
            return f"ERRO: '{relative_path}' não existe no workspace."
        except (OSError, UnicodeDecodeError) as e:
            return f"ERRO: não foi possível ler '{relative_path}': {e}"
        if len(text) > self.MAX_READ_CHARS:
            return text[:self.MAX_READ_CHARS] + "\n[... arquivo truncado]"
        return text

    async def propose(self, relative_path: str, new_content: str) -> Tuple[bool, str]:
        """Mostra o diff no HUD e só grava depois da aprovação. Devolve (gravou, mensagem)."""
        try:
            path = self.resolve(relative_path)
            preview = DiffEngine.generate_diff(path, new_content)
        except (OSError, UnicodeDecodeError) as e:
            return False, f"Não foi possível preparar a alteração em '{relative_path}': {e}"
        if not preview["additions"] and not preview["deletions"]:
            return True, f"'{relative_path}' já está com esse conteúdo."

        before = path.read_bytes() if path.is_file() else None
        diff_id = uuid.uuid4().hex[:8]
        event = {**preview, "diff_id": diff_id, "file_path": path.relative_to(self.root).as_posix()}
        future: asyncio.Future[bool] = asyncio.get_running_loop().create_future()
        self.pending[diff_id] = {"future": future, "event": event}
        approved = False
        try:
            if self.broadcast_fn:
                await self.broadcast_fn(EventType.DIFF_PREVIEW, event)
            approved = await asyncio.wait_for(future, timeout=DIFF_TIMEOUT_S)
        except asyncio.TimeoutError:
            pass
        finally:
            self.pending.pop(diff_id, None)
            if self.broadcast_fn:
                await self.broadcast_fn(EventType.DIFF_RESOLVED, {"diff_id": diff_id})

        if not approved:
            return False, f"Alteração em '{relative_path}' descartada, senhor. Nada foi gravado."
        if (path.read_bytes() if path.is_file() else None) != before:
            return False, f"'{relative_path}' mudou no disco durante a revisão. Nada foi gravado; gere a alteração de novo."
        if DiffEngine.apply_diff(path, new_content):
            return True, f"Alteração aplicada em '{relative_path}'."
        return False, f"Falha ao gravar '{relative_path}'."

    def resolve_diff(self, diff_id: str, approved: bool) -> bool:
        entry = self.pending.get(diff_id)
        if not entry or entry["future"].done():
            return False
        entry["future"].set_result(approved is True)
        return True
