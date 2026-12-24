import { render, screen } from '@testing-library/react';
import { describe, expect, it } from 'vitest';
import { QuotaNotice } from './QuotaNotice';

describe('QuotaNotice', () => {
  it('não aparece sem falta de cota ou depois da hora de voltar', () => {
    const { container, rerender } = render(<QuotaNotice quota={null} />);
    expect(container.innerHTML).toBe("");
    rerender(<QuotaNotice quota={{ retry_at: Date.now() - 1000, daily: false }} />);
    expect(container.innerHTML).toBe('');
  });

  it('diz quando a cota diária renova e o que continua funcionando', () => {
    const retry = new Date(Date.now() + 3 * 3600_000);
    render(<QuotaNotice quota={{ retry_at: retry.getTime(), daily: true }} />);
    const at = retry.toLocaleTimeString('pt-BR', { hour: '2-digit', minute: '2-digit' });
    const status = screen.getByRole('status');
    expect(status.textContent).toContain(`Cota diária do Gemini esgotada. Renova às ${at}.`);
    expect(status.textContent).toContain('lembretes continuam funcionando');
  });
});
