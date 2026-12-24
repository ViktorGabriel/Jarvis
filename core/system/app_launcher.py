import ctypes
import logging
import os
import re
import shutil
import subprocess
from pathlib import Path
from typing import Any, Dict, Optional
from urllib.parse import quote, quote_plus

import psutil

logger = logging.getLogger("AppLauncher")

# Teclas virtuais de mídia do Windows
VK_VOLUME_DOWN = 0xAE
VK_VOLUME_UP = 0xAF
VK_MEDIA_NEXT_TRACK = 0xB0
VK_MEDIA_PREV_TRACK = 0xB1
VK_MEDIA_PLAY_PAUSE = 0xB3

NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)

# Domínio com caminho opcional: "xvideos.com", "www.reddit.com/r/brasil"
DOMAIN = re.compile(r"^((?:[a-z0-9-]+\.)+[a-z]{2,24})(/\S*)?$", re.IGNORECASE)


def _com_initialize():
    """O pycaw usa COM, que precisa ser inicializado em cada thread."""
    import comtypes
    try:
        comtypes.CoInitialize()
    except OSError:
        pass


class AppLauncher:
    # ── Mídia e volume ───────────────────────────────────────────────────────
    @staticmethod
    def _send_key(vk_code: int) -> bool:
        try:
            ctypes.windll.user32.keybd_event(vk_code, 0, 0, 0)
            ctypes.windll.user32.keybd_event(vk_code, 0, 2, 0)  # key up
            return True
        except Exception as e:
            logger.error(f"Erro ao enviar tecla virtual: {e}")
            return False

    @staticmethod
    def is_spotify_playing() -> Optional[bool]:
        """True/False conforme o áudio do Spotify; None se não der para saber."""
        try:
            from pycaw.pycaw import AudioUtilities
            _com_initialize()
            return any(
                s.Process and s.Process.name().lower() == "spotify.exe" and s.State == 1
                for s in AudioUtilities.GetAllSessions()
            )
        except Exception as e:
            logger.debug(f"Estado de reprodução indisponível: {e}")
            return None

    @classmethod
    def media_play_pause(cls) -> bool:
        return cls._send_key(VK_MEDIA_PLAY_PAUSE)

    @classmethod
    def media_play(cls) -> bool:
        """A tecla de mídia só alterna; checar antes evita pausar o que já está tocando."""
        return True if cls.is_spotify_playing() else cls.media_play_pause()

    @classmethod
    def media_pause(cls) -> bool:
        return True if cls.is_spotify_playing() is False else cls.media_play_pause()

    @classmethod
    def media_next(cls) -> bool:
        return cls._send_key(VK_MEDIA_NEXT_TRACK)

    @classmethod
    def media_previous(cls) -> bool:
        return cls._send_key(VK_MEDIA_PREV_TRACK)

    @classmethod
    def volume_up(cls) -> bool:
        return cls._send_key(VK_VOLUME_UP)

    @classmethod
    def volume_down(cls) -> bool:
        return cls._send_key(VK_VOLUME_DOWN)

    @staticmethod
    def set_volume(percent: int) -> bool:
        """Ajusta o volume principal do Windows para um valor exato (0-100)."""
        try:
            from pycaw.pycaw import AudioUtilities
            _com_initialize()
            level = max(0, min(100, int(percent))) / 100
            AudioUtilities.GetSpeakers().EndpointVolume.SetMasterVolumeLevelScalar(level, None)
            return True
        except Exception as e:
            logger.error(f"Erro ao ajustar volume: {e}")
            return False

    # ── Aplicativos ──────────────────────────────────────────────────────────
    @staticmethod
    def _open(target: str, app: str) -> Dict[str, Any]:
        """Abre URI, URL ou executável pelo shell do Windows, sem passar pelo cmd.exe."""
        try:
            os.startfile(target)
            return {"success": True, "app": app}
        except OSError as e:
            logger.warning(f"Não foi possível abrir {app}: {e}")
            return {"success": False, "app": app, "error": str(e)}

    @staticmethod
    def is_running(process_name: str) -> bool:
        name = process_name.lower()
        return any((p.info["name"] or "").lower() == name for p in psutil.process_iter(["name"]))

    @classmethod
    def launch_spotify(cls) -> Dict[str, Any]:
        result = cls._open("spotify:", "Spotify")
        if not result["success"]:
            exe = Path(os.environ.get("APPDATA", "")) / "Spotify" / "Spotify.exe"
            if exe.exists():
                return cls._open(str(exe), "Spotify")
        return result

    @classmethod
    def launch_obsidian(cls, vault_path: Optional[str] = None) -> Dict[str, Any]:
        uri = f"obsidian://open?path={quote(str(vault_path), safe='')}" if vault_path else "obsidian:"
        return cls._open(uri, "Obsidian")

    @classmethod
    def launch_vscode(cls, path_to_open: Optional[str] = None) -> Dict[str, Any]:
        code = shutil.which("code")
        if not code:
            return {"success": False, "app": "VS Code", "error": "comando 'code' não encontrado no PATH"}
        try:
            subprocess.Popen([code, path_to_open or "."], creationflags=NO_WINDOW)
            return {"success": True, "app": "VS Code"}
        except OSError as e:
            return {"success": False, "app": "VS Code", "error": str(e)}

    @staticmethod
    def website_url(target: str) -> Optional[str]:
        """Endereço de um site pedido por endereço, domínio ou só pelo nome.

        Sem domínio, o DuckDuckGo leva direto ao primeiro resultado, com a busca segura
        desligada: o usuário escolhe o que abre no próprio navegador.
        """
        target = target.strip().strip(".")
        if not target:
            return None
        if target.lower().startswith(("http://", "https://")):
            return target
        domain = DOMAIN.match(target)
        if domain:
            return f"https://{domain[1].lower()}{domain[2] or ''}"
        return f"https://duckduckgo.com/?q={quote_plus('!ducky ' + target)}&kp=-2"

    @classmethod
    def launch_browser(cls, url: Optional[str] = None) -> Dict[str, Any]:
        target = url or "https://google.com"
        # startfile também executa programas: só aceitamos endereços web
        if not target.lower().startswith(("http://", "https://")):
            return {"success": False, "app": "Navegador", "error": "endereço inválido"}
        return cls._open(target, "Navegador")

    @classmethod
    def launch_terminal(cls) -> Dict[str, Any]:
        result = cls._open("wt.exe", "Terminal")
        return result if result["success"] else cls._open("powershell.exe", "PowerShell")
