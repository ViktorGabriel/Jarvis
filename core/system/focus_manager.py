import time
from datetime import datetime
from typing import Any, Callable, Dict, Optional


class FocusManager:
    def __init__(self, on_session_end: Optional[Callable[[int, str], None]] = None):
        """`on_session_end(minutos, projeto)` registra a sessão, seja qual for a forma de encerrar."""
        self.on_session_end = on_session_end
        self.is_deep_work: bool = False
        self.session_start_time: Optional[float] = None
        self.target_duration_seconds: int = 0
        self.project_name: str = "Geral"

    def start_deep_work(self, minutes: int = 60, project: str = "Geral") -> Dict[str, Any]:
        minutes = max(1, min(600, int(minutes)))
        if self.is_deep_work:
            self.stop_deep_work()
        self.is_deep_work = True
        self.session_start_time = time.time()
        self.target_duration_seconds = minutes * 60
        self.project_name = project
        return {
            "status": "active",
            "project": project,
            "duration_minutes": minutes,
            "start_time": datetime.now().strftime("%H:%M:%S"),
        }

    def stop_deep_work(self) -> Dict[str, Any]:
        if not self.is_deep_work or not self.session_start_time:
            return {"status": "inactive", "elapsed_minutes": 0}

        elapsed_min = int((time.time() - self.session_start_time) // 60)
        self.is_deep_work = False
        self.session_start_time = None
        if elapsed_min >= 1 and self.on_session_end:
            self.on_session_end(elapsed_min, self.project_name)
        return {
            "status": "stopped",
            "project": self.project_name,
            "elapsed_minutes": elapsed_min,
        }

    def stop_if_expired(self) -> Optional[Dict[str, Any]]:
        """Encerra a sessão quando o tempo planejado acaba."""
        status = self.get_deep_work_status()
        if status["is_active"] and status["remaining_seconds"] <= 0:
            return self.stop_deep_work()
        return None

    def get_deep_work_status(self) -> Dict[str, Any]:
        if not self.is_deep_work or not self.session_start_time:
            return {"is_active": False, "elapsed_seconds": 0, "remaining_seconds": 0, "target_seconds": 0}

        elapsed = int(time.time() - self.session_start_time)
        return {
            "is_active": True,
            "project": self.project_name,
            "elapsed_seconds": elapsed,
            "remaining_seconds": max(0, self.target_duration_seconds - elapsed),
            "target_seconds": self.target_duration_seconds,
        }
