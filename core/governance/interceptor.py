import asyncio
import logging
import time
import uuid
from typing import Dict, Optional, Callable, Any
from core.governance.policy import GovernancePolicy, RiskLevel
from core.api.protocol import EventType

logger = logging.getLogger("SafetyInterceptor")

APPROVAL_TIMEOUT_S = 120.0


class SafetyTicket:
    def __init__(self, action_type: str, description: str, command: str, risk_reason: str):
        self.id = uuid.uuid4().hex[:8]
        self.action_type = action_type
        self.description = description
        self.command = command
        self.risk_reason = risk_reason
        self.expires_at = time.monotonic() + APPROVAL_TIMEOUT_S
        self.future: asyncio.Future[bool] = asyncio.get_running_loop().create_future()

    def to_event(self) -> dict:
        return {
            "ticket_id": self.id,
            "action_type": self.action_type,
            "description": self.description,
            "command": self.command,
            "risk_reason": self.risk_reason,
            "timeout_seconds": max(0, round(self.expires_at - time.monotonic())),
        }


class SafetyInterceptor:
    def __init__(self, broadcast_fn: Optional[Callable[[EventType, dict], Any]] = None):
        self.pending_tickets: Dict[str, SafetyTicket] = {}
        self.broadcast_fn = broadcast_fn

    async def guard_command(
        self,
        command: str,
        description: str = "",
        force_approval: bool = False,
        custom_reason: str = "",
    ) -> bool:
        """Libera comandos seguros e segura os demais até o usuário decidir no HUD."""
        risk, reason = GovernancePolicy.evaluate_command(command)
        if risk == RiskLevel.SAFE and not force_approval:
            return True

        if not custom_reason and risk == RiskLevel.SAFE:
            custom_reason = "Esta operação precisa da sua confirmação."

        ticket = SafetyTicket(
            action_type="command_execution",
            description=description or "Execução de comando restrito no terminal",
            command=command,
            risk_reason=custom_reason or reason,
        )
        self.pending_tickets[ticket.id] = ticket
        approved = False
        outcome = "cancelled"

        try:
            if self.broadcast_fn:
                await self.broadcast_fn(EventType.SAFETY_APPROVAL_REQUEST, ticket.to_event())
            approved = await asyncio.wait_for(ticket.future, timeout=APPROVAL_TIMEOUT_S)
            outcome = "approved" if approved else "rejected"
        except asyncio.TimeoutError:
            logger.warning(f"Tempo esgotado para o ticket [{ticket.id}]. Operação bloqueada.")
            outcome = "timeout"
        finally:
            self.pending_tickets.pop(ticket.id, None)
            # Avisa o HUD para fechar o modal, mesmo quando a decisão veio por voz ou timeout
            if self.broadcast_fn:
                await self.broadcast_fn(EventType.SAFETY_RESOLVED, {
                    "ticket_id": ticket.id,
                    "outcome": outcome,
                })
        return approved

    def resolve_ticket(self, ticket_id: str, approved: bool) -> bool:
        ticket = self.pending_tickets.get(ticket_id)
        if not ticket or ticket.future.done():
            return False
        # Só `True` literal autoriza: qualquer outro valor vindo da rede é recusa
        ticket.future.set_result(approved is True)
        return True

    def resolve_latest(self, approved: bool) -> bool:
        """Decide o ticket mais recente (usado pela confirmação por voz)."""
        if not self.pending_tickets:
            return False
        return self.resolve_ticket(list(self.pending_tickets)[-1], approved)
