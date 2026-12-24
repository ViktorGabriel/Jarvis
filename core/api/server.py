import asyncio
import json
import logging
from typing import Any, Awaitable, Callable, Optional, Set
import websockets
from core.api.protocol import EventType, AgentState

logger = logging.getLogger("JarvisServer")

# WebSockets ignoram a same-origin policy: sem esta lista, qualquer site aberto no
# navegador conseguiria se conectar ao daemon local e enviar comandos.
# None = cliente nativo, que não envia o cabeçalho Origin.
ALLOWED_ORIGINS = [None, "file://", "http://localhost:5173", "http://127.0.0.1:5173"]


class JarvisServer:
    def __init__(self, host: str = "127.0.0.1", port: int = 8765):
        self.host = host
        self.port = port
        self.clients: Set[Any] = set()
        self.state: AgentState = AgentState.IDLE
        self.state_detail: str = ""
        self.on_message_callback: Optional[Callable[[dict], Awaitable[None]]] = None
        self.on_connect_callback: Optional[Callable[[Any], Awaitable[None]]] = None
        self._server = None
        self._tasks: Set[asyncio.Task] = set()

    async def register(self, ws: Any):
        self.clients.add(ws)
        logger.info(f"HUD conectado: {getattr(ws, 'remote_address', 'local')}")
        await self.send_to(ws, EventType.STATE_UPDATE, {
            "state": self.state.value,
            "detail": self.state_detail,
        })
        if self.on_connect_callback:
            await self.on_connect_callback(ws)

    async def unregister(self, ws: Any):
        if ws in self.clients:
            self.clients.remove(ws)
            logger.info(f"HUD desconectado: {getattr(ws, 'remote_address', 'local')}")

    async def broadcast(self, event_type: EventType, data: dict):
        for ws in list(self.clients):
            await self.send_to(ws, event_type, data)

    async def send_to(self, ws: Any, event_type: EventType, data: dict):
        try:
            await ws.send(json.dumps({"event": event_type.value, "data": data}))
        except websockets.exceptions.ConnectionClosed:
            await self.unregister(ws)

    async def update_state(self, new_state: AgentState, detail: str = ""):
        self.state = new_state
        self.state_detail = detail
        await self.broadcast(EventType.STATE_UPDATE, {
            "state": new_state.value,
            "detail": detail,
        })

    async def _run_callback(self, payload: dict):
        try:
            if self.on_message_callback:
                await self.on_message_callback(payload)
        except Exception:
            logger.exception(f"Erro processando evento do HUD: {payload.get('event')}")

    async def _handler(self, ws: Any):
        try:
            await self.register(ws)
            async for raw_message in ws:
                try:
                    payload = json.loads(raw_message)
                except json.JSONDecodeError:
                    logger.warning("Mensagem inválida do HUD ignorada (não é JSON).")
                    continue
                if not isinstance(payload, dict) or not self.on_message_callback:
                    continue
                # Cada mensagem roda em sua própria task. Se o loop de leitura esperasse o
                # comando terminar, a decisão de aprovação que ele aguarda nunca seria lida.
                task = asyncio.create_task(self._run_callback(payload))
                self._tasks.add(task)
                task.add_done_callback(self._tasks.discard)
        except websockets.exceptions.ConnectionClosed:
            pass
        finally:
            await self.unregister(ws)

    async def start(self):
        self._server = await websockets.serve(
            self._handler, self.host, self.port, origins=ALLOWED_ORIGINS
        )
        logger.info(f"Servidor J.A.R.V.I.S WebSocket ouvindo em ws://{self.host}:{self.port}")

    async def stop(self):
        for task in list(self._tasks):
            task.cancel()
        if self._server:
            self._server.close()
            await self._server.wait_closed()
            self._server = None
            logger.info("Servidor J.A.R.V.I.S WebSocket encerrado.")
