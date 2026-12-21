import { useEffect, useState } from 'react';

/** Contagem regressiva local, para o relógio não depender do intervalo de atualização do servidor. */
export function useSecondsUntil(timestamp: number | undefined): number {
  const [, tick] = useState(0);
  const running = timestamp !== undefined;

  useEffect(() => {
    if (!running) return;
    const interval = window.setInterval(() => tick((n) => n + 1), 1000);
    return () => window.clearInterval(interval);
  }, [running]);

  return running ? Math.max(0, Math.round((timestamp - Date.now()) / 1000)) : 0;
}
