import { useSecondsUntil } from '../hooks/useSecondsUntil';
import type { ApprovalRequest } from '../types';
import { Modal } from './Modal';

interface ApprovalDialogProps {
  request: ApprovalRequest;
  micEnabled: boolean;
  onDecide: (ticketId: string, approved: boolean) => void;
}

export function ApprovalDialog({ request, micEnabled, onDecide }: ApprovalDialogProps) {
  const secondsLeft = useSecondsUntil(request.expiresAt);
  const decide = (approved: boolean) => onDecide(request.ticket_id, approved);

  return (
    <Modal
      labelledBy="approval-title"
      onDismiss={() => decide(false)}
      className="w-[min(38rem,calc(100vw-3rem))] border-t-4 border-red"
    >
      <div className="px-7 py-6">
        <h2 id="approval-title" className="font-display text-2xl font-semibold leading-tight">
          Autorizar esta ação?
        </h2>
        <p className="mt-2 [overflow-wrap:anywhere]">{request.description}</p>
        <pre
          tabIndex={0}
          aria-label="Comando"
          className="mt-4 max-h-48 select-text overflow-auto whitespace-pre-wrap rounded-md bg-hull px-4 py-3 font-code text-sm leading-relaxed [overflow-wrap:anywhere]"
        >
          {request.command}
        </pre>
        <p className="mt-4 text-sm text-coral">{request.risk_reason}</p>

        <div className="mt-6 flex flex-wrap items-center justify-end gap-3">
          <p className="mr-auto text-sm tabular-nums text-muted">
            Recusado automaticamente em {secondsLeft} s
            {micEnabled && <span className="block">Por voz: “autorizado” ou “cancelar”</span>}
          </p>
          <button type="button" className="btn h-10 px-5" onClick={() => decide(false)}>
            Recusar
          </button>
          <button type="button" className="btn btn-red h-10 px-5" onClick={() => decide(true)}>
            Autorizar
          </button>
        </div>
      </div>
    </Modal>
  );
}
