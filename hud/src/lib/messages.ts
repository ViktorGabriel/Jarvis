import type { Message } from '../types';

/**
 * Acrescenta a mensagem ou, se o id já existe, atualiza o texto: as respostas em streaming
 * chegam várias vezes com o mesmo id, cada vez mais completas. O horário é o da primeira parte.
 */
export function upsertMessage(prev: Message[], message: Message, max: number): Message[] {
  const index = prev.findIndex((m) => m.id === message.id);
  if (index === -1) return [...prev, message].slice(-max);
  const current = prev[index];
  if (current.text === message.text && current.partial === message.partial) return prev;
  const next = prev.slice();
  next[index] = { ...current, text: message.text, partial: message.partial };
  return next;
}
