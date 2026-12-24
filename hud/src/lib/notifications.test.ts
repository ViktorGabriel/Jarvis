import { describe, expect, it } from 'vitest';
import { desktopNotification } from './notifications';

describe('desktopNotification', () => {
  it('avisa lembretes no Windows, sem repetir a palavra "Lembrete"', () => {
    expect(desktopNotification('NOTIFICATION', { level: 'reminder', message: 'Lembrete: ligar para o dentista' })).toEqual({
      title: 'Lembrete do Jarvis',
      body: 'ligar para o dentista',
    });
  });

  it('avisa pedidos de autorização, que expiram', () => {
    const note = desktopNotification('SAFETY_APPROVAL_REQUEST', { description: 'Apagar a pasta build' });
    expect(note).toEqual({ title: 'O Jarvis precisa da sua autorização', body: 'Apagar a pasta build' });
  });

  it('não incomoda com o resto da conversa', () => {
    expect(desktopNotification('NOTIFICATION', { level: 'info', message: 'Pasta aberta' })).toBeNull();
    expect(desktopNotification('TRANSCRIPT', { sender: 'jarvis', text: 'Olá' })).toBeNull();
  });
});
