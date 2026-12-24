import { describe, expect, it } from 'vitest';
import type { Message } from '../types';
import { upsertMessage } from './messages';

const msg = (id: string, text: string, extra: Partial<Message> = {}): Message => ({
  id, sender: 'jarvis', text, time: '10:00', ...extra,
});

describe('upsertMessage', () => {
  it('acrescenta mensagens novas e respeita o limite', () => {
    const list = upsertMessage([msg('a', 'um'), msg('b', 'dois')], msg('c', 'três'), 2);
    expect(list.map((m) => m.id)).toEqual(['b', 'c']);
  });

  it('atualiza o texto de uma resposta em streaming sem mudar o horário', () => {
    const first = [msg('r', 'Bom', { partial: true, time: '09:59' })];
    const next = upsertMessage(first, msg('r', 'Bom dia, senhor.', { time: '10:00' }), 10);
    expect(next).toEqual([{ ...first[0], text: 'Bom dia, senhor.', partial: undefined }]);
  });

  it('devolve a mesma lista quando nada mudou, para não renderizar à toa', () => {
    const list = [msg('r', 'igual')];
    expect(upsertMessage(list, msg('r', 'igual'), 10)).toBe(list);
  });
});
