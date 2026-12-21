import asyncio
import json
import logging
from pathlib import Path
from typing import Any, Dict, Optional

from core.config import BASE_DIR, config
from core.system.app_launcher import AppLauncher
from core.system.audio_controller import AudioFeedback
from core.system.focus_manager import FocusManager

logger = logging.getLogger("WorkspaceOrchestrator")

CONFIG_FILE = Path(__file__).resolve().parent / "workspaces.json"

# Sinônimos naturais (já normalizados: minúsculos e sem acento)
MODE_ALIASES = {
    "dev": "dev",
    "desenvolvimento": "dev",
    "programacao": "dev",
    "programar": "dev",
    "codar": "dev",
    "codigo": "dev",
    "study": "study",
    "estudo": "study",
    "estudos": "study",
    "estudar": "study",
    "pesquisa": "study",
    "deep_work": "deep_work",
    "deep work": "deep_work",
    "foco": "deep_work",
    "foco total": "deep_work",
    "foco profundo": "deep_work",
    "rest": "rest",
    "descanso": "rest",
    "descansar": "rest",
    "pausa": "rest",
}


class WorkspaceOrchestrator:
    def __init__(self, focus_manager: FocusManager, workspace_root: Path = BASE_DIR):
        self.focus_manager = focus_manager
        self.workspace_root = workspace_root
        self.profiles = self._load_profiles()

    @staticmethod
    def _load_profiles() -> Dict[str, Any]:
        try:
            return json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as e:
            logger.error(f"Erro ao carregar workspaces.json: {e}")
            return {}

    async def _launch(self, app_name: str, profile: Dict[str, Any]) -> Dict[str, Any]:
        name = app_name.lower().strip()
        if name == "vscode":
            return await asyncio.to_thread(AppLauncher.launch_vscode, str(self.workspace_root))
        if name == "obsidian":
            return await asyncio.to_thread(AppLauncher.launch_obsidian, str(config.obsidian_vault_path))
        if name == "terminal":
            return await asyncio.to_thread(AppLauncher.launch_terminal)
        if name == "browser":
            result = {"success": True, "app": "Navegador"}
            for url in profile.get("urls", ["https://google.com"]):
                result = await asyncio.to_thread(AppLauncher.launch_browser, url)
            return result
        if name == "spotify":
            was_running = await asyncio.to_thread(AppLauncher.is_running, "spotify.exe")
            result = await asyncio.to_thread(AppLauncher.launch_spotify)
            if result["success"] and profile.get("spotify_action") == "play":
                # Recém-aberto, o Spotify ignora a tecla de mídia até terminar de carregar
                await asyncio.sleep(0.5 if was_running else 5.0)
                await asyncio.to_thread(AppLauncher.media_play)
            return result
        return {"success": False, "app": app_name, "error": "aplicativo desconhecido"}

    async def activate_workspace(self, mode: str) -> Dict[str, Any]:
        """Prepara o ambiente do modo escolhido: aplicativos, foco e volume."""
        key = mode.lower().strip()
        key = MODE_ALIASES.get(key, key)
        profile = self.profiles.get(key)
        if not profile:
            return {
                "success": False,
                "reply": f"Não conheço o modo '{mode}', senhor. Os disponíveis são: {', '.join(self.profiles)}.",
            }

        AudioFeedback.play_activation()

        if profile.get("deep_work"):
            self.focus_manager.start_deep_work(
                profile.get("deep_work_minutes", 60), profile.get("name", "Deep Work")
            )
        elif profile.get("stop_deep_work"):
            self.focus_manager.stop_deep_work()

        if profile.get("volume_level") is not None:
            await asyncio.to_thread(AppLauncher.set_volume, profile["volume_level"])
        if profile.get("pause_media"):
            await asyncio.to_thread(AppLauncher.media_pause)

        results = await asyncio.gather(*(self._launch(app, profile) for app in profile.get("apps", [])))
        failed = [r["app"] for r in results if not r.get("success")]

        reply = profile.get("speech_reply", f"Modo {profile.get('name', key)} ativado, senhor.")
        if failed:
            reply += f" Não consegui abrir: {', '.join(failed)}."
        logger.info(f"Workspace '{key}' ativado. Falhas: {failed or 'nenhuma'}")

        return {
            "success": True,
            "mode": key,
            "name": profile.get("name"),
            "reply": reply,
            "failed": failed,
            "results": results,
        }
