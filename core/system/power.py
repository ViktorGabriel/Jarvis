"""Energia e tela do Windows: bloquear, suspender, desligar, reiniciar e brilho."""
import ctypes
import logging
import subprocess
from typing import List, Optional, Tuple

logger = logging.getLogger("Power")

NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
SHUTDOWN_DELAY_S = 60  # dá tempo de salvar o trabalho ou cancelar
BRIGHTNESS_STEP = 20

_WMI = "Get-CimInstance -Namespace root/WMI -ClassName"


def _run(args: List[str]) -> Tuple[int, str]:
    result = subprocess.run(args, capture_output=True, text=True, timeout=15, creationflags=NO_WINDOW)
    return result.returncode, (result.stdout or result.stderr).strip()


def _lock() -> bool:
    return bool(ctypes.windll.user32.LockWorkStation())


def _suspend() -> bool:
    # (hibernar=False, forçar=True, desativar eventos de despertar=False)
    return bool(ctypes.windll.powrprof.SetSuspendState(0, 1, 0))


def lock() -> bool:
    return _lock()


def suspend() -> bool:
    return _suspend()


def schedule(action: str) -> Tuple[bool, str]:
    """'shutdown' ou 'restart' em SHUTDOWN_DELAY_S segundos; 'cancel' desfaz."""
    flags = {"shutdown": ["/s", "/t", str(SHUTDOWN_DELAY_S)], "restart": ["/r", "/t", str(SHUTDOWN_DELAY_S)],
             "cancel": ["/a"]}[action]
    code, output = _run(["shutdown", *flags])
    return code == 0, output


def _powershell(script: str) -> Tuple[int, str]:
    return _run(["powershell", "-NoProfile", "-NonInteractive", "-Command", script])


def get_brightness() -> Optional[int]:
    code, output = _powershell(f"({_WMI} WmiMonitorBrightness).CurrentBrightness")
    try:
        return int(output.split()[0]) if code == 0 else None
    except (ValueError, IndexError):
        return None


def set_brightness(percent: int) -> Tuple[bool, int]:
    """Só telas de notebook aceitam brilho por software; monitores externos não."""
    percent = max(0, min(100, int(percent)))
    code, output = _powershell(
        f"{_WMI} WmiMonitorBrightnessMethods | Invoke-CimMethod -MethodName WmiSetBrightness "
        f"-Arguments @{{Timeout=1; Brightness={percent}}}"
    )
    if code != 0:
        logger.info(f"Brilho indisponível: {output[:200]}")
    return code == 0, percent
