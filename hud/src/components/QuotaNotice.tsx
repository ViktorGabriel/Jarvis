import { Clock } from 'lucide-react';
import { useEffect, useState } from 'react';
import type { QuotaStatus } from '../types';

/** Avisa que o Gemini está sem cota e quando volta; some sozinho na hora certa. */
export function QuotaNotice({ quota }: { quota: QuotaStatus | null }) {
  const [now, setNow] = useState(Date.now());

  useEffect(() => {
    if (!quota) return;
    const timer = window.setInterval(() => setNow(Date.now()), 15_000);
    return () => window.clearInterval(timer);
  }, [quota]);

  if (!quota || quota.retry_at <= now) return null;

  const at = new Date(quota.retry_at).toLocaleTimeString('pt-BR', { hour: '2-digit', minute: '2-digit' });
  const headline = quota.daily ? `Cota diária do Gemini esgotada. Renova às ${at}.` : `Cota do Gemini esgotada. Volta às ${at}.`;

  return (
    <p role="status" className="mx-7 mt-4 flex gap-2.5 rounded-md bg-seam px-3.5 py-2.5 text-sm text-gold">
      <Clock size={16} className="mt-0.5 shrink-0" aria-hidden="true" />
      <span>
        {headline}{' '}
        <span className="text-light">Clima, cotações, apps, música e lembretes continuam funcionando.</span>
      </span>
    </p>
  );
}
