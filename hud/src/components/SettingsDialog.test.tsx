import { fireEvent, render, screen } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';
import type { SettingsState } from '../types';
import { SettingsDialog } from './SettingsDialog';

const settings: SettingsState = {
  values: {
    home_city: 'Contagem', wake_word: 'jarvis', local_wake_word: true,
    speech_engine: 'auto', speech_voice: 'Daniel', calendar_ics_url: '',
  },
  restart: ['local_wake_word', 'speech_engine', 'speech_voice'],
  errors: [],
};

describe('SettingsDialog', () => {
  it('mostra os valores atuais e envia só o que mudou', () => {
    const onSave = vi.fn();
    render(<SettingsDialog settings={settings} onSave={onSave} onClose={() => {}} />);
    expect((screen.getByLabelText('Cidade padrão') as HTMLInputElement).value).toBe('Contagem');
    fireEvent.change(screen.getByLabelText('Cidade padrão'), { target: { value: 'Betim' } });
    fireEvent.click(screen.getByLabelText('Pré-filtro local da palavra de ativação'));
    fireEvent.click(screen.getByRole('button', { name: 'Salvar' }));
    expect(onSave).toHaveBeenCalledWith({ home_city: 'Betim', local_wake_word: false });
  });

  it('avisa o que só vale depois de reiniciar', () => {
    render(<SettingsDialog settings={settings} onSave={() => {}} onClose={() => {}} />);
    expect(screen.getAllByText('Vale depois de reiniciar o Jarvis')).toHaveLength(3);
  });

  it('fica aberto mostrando o erro do núcleo e fecha quando salvou', () => {
    const onClose = vi.fn();
    const { rerender } = render(<SettingsDialog settings={settings} onSave={() => {}} onClose={onClose} />);
    fireEvent.change(screen.getByLabelText('Palavra de ativação'), { target: { value: 'oi jarvis' } });
    fireEvent.click(screen.getByRole('button', { name: 'Salvar' }));
    expect(screen.getByRole('button', { name: 'Salvando' })).toBeTruthy();
    rerender(<SettingsDialog settings={{ ...settings, errors: ['Palavra de ativação: escreva uma palavra ou off.'] }} onSave={() => {}} onClose={onClose} />);
    expect(screen.getByRole('alert').textContent).toContain('escreva uma palavra ou off');
    expect(onClose).not.toHaveBeenCalled();
    fireEvent.change(screen.getByLabelText('Palavra de ativação'), { target: { value: 'sexta' } });
    fireEvent.click(screen.getByRole('button', { name: 'Salvar' }));
    rerender(<SettingsDialog settings={{ ...settings, values: { ...settings.values, wake_word: 'sexta' } }} onSave={() => {}} onClose={onClose} />);
    expect(onClose).toHaveBeenCalled();
  });

  it('sem mudanças, Salvar só fecha', () => {
    const onSave = vi.fn();
    const onClose = vi.fn();
    render(<SettingsDialog settings={settings} onSave={onSave} onClose={onClose} />);
    fireEvent.click(screen.getByRole('button', { name: 'Salvar' }));
    expect(onSave).not.toHaveBeenCalled();
    expect(onClose).toHaveBeenCalled();
  });
});
