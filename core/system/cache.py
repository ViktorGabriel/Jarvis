"""Cache em memória com validade para as consultas a APIs externas.

Perguntar o clima ou o dólar duas vezes seguidas não precisa ir à internet de novo:
responde na hora e poupa as APIs gratuitas. Falhas nunca ficam guardadas.
"""
import functools
import threading
import time
from typing import Any, Callable, Dict, List, Optional, Tuple

_clock = time.monotonic
_caches: List[Dict] = []
_lock = threading.Lock()


def cached(seconds: float, key: Optional[Callable[..., Any]] = None):
    """Guarda o resultado por `seconds`. `key` normaliza os argumentos ("Contagem" e "contagem")."""
    def decorator(func):
        store: Dict[Any, Tuple[float, Any]] = {}
        _caches.append(store)

        @functools.wraps(func)
        def wrapper(*args, **kwargs):
            k = key(*args, **kwargs) if key else (args, tuple(sorted(kwargs.items())))
            now = _clock()
            with _lock:
                hit = store.get(k)
                if hit and hit[0] > now:
                    return hit[1]
            value = func(*args, **kwargs)  # se falhar, a exceção sobe e nada é guardado
            with _lock:
                store[k] = (now + seconds, value)
            return value
        return wrapper
    return decorator


def clear_all():
    with _lock:
        for store in _caches:
            store.clear()
