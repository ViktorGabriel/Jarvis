import { act, fireEvent, render, screen } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { MessageRow } from './MessageRow';

const reply = { id: 'r', sender: 'jarvis' as const, text: 'Documentação em https://docs.python.org/3/ senhor.', time: '10:00' };

afterEach(() => {
  delete window.jarvisElectron;
  vi.useRealTimers();
});

describe('MessageRow', () => {
  it('abre links no navegador padrão, não dentro do HUD', () => {
    const openLink = vi.fn();
    window.jarvisElectron = { openLink } as any;
    render(<ul><MessageRow message={reply} /></ul>);
    const link = screen.getByRole('link', { name: 'https://docs.python.org/3/' });
    expect(fireEvent.click(link)).toBe(false); // navegação cancelada
    expect(openLink).toHaveBeenCalledWith('https://docs.python.org/3/');
  });

  it('copia a resposta e confirma por um instante', () => {
    vi.useFakeTimers();
    const copyText = vi.fn();
    window.jarvisElectron = { copyText } as any;
    render(<ul><MessageRow message={reply} /></ul>);
    fireEvent.click(screen.getByRole('button', { name: 'Copiar resposta' }));
    expect(copyText).toHaveBeenCalledWith(reply.text);
    expect(screen.getByRole('button', { name: 'Copiado' })).toBeTruthy();
    act(() => vi.advanceTimersByTime(2000));
    expect(screen.getByRole('button', { name: 'Copiar resposta' })).toBeTruthy();
  });

  it('sem botão de copiar enquanto a resposta ainda chega, nem nas mensagens do usuário', () => {
    const { rerender } = render(<ul><MessageRow message={{ ...reply, partial: true }} /></ul>);
    expect(screen.queryByRole('button')).toBeNull();
    rerender(<ul><MessageRow message={{ ...reply, sender: 'user' }} /></ul>);
    expect(screen.queryByRole('button')).toBeNull();
  });
});
