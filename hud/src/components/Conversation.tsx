import { AlertTriangle, ArrowUp, BellRing, Info } from 'lucide-react';
import { useEffect, useRef, useState, type FormEvent, type KeyboardEvent, type RefObject } from 'react';
import type { Jarvis } from '../hooks/useJarvisSocket';
import type { Message } from '../types';
import { QuotaNotice } from './QuotaNotice';

const SUGGESTIONS = [
  'Como está o computador?',
  'O que foi alterado no projeto desde o último commit?',
  'Me ajude a planejar o dia de hoje',
  'Quais procedimentos você conhece?',
];

function MessageRow({ message }: { message: Message }) {
  const { sender, text, time, partial } = message;

  if (sender === 'info' || sender === 'warning' || sender === 'reminder') {
    const highlighted = sender !== 'info';
    const [Icon, label] = {
      info: [Info, 'Informação'],
      warning: [AlertTriangle, 'Aviso'],
      reminder: [BellRing, 'Lembrete'],
    }[sender] as [typeof Info, string];
    return (
      <li className={`flex gap-2.5 text-sm ${highlighted ? 'text-gold' : 'text-muted'}`}>
        <Icon size={16} className="mt-1 shrink-0" aria-label={label} />
        <p>
          {text} <time className="text-[13px] text-muted">{time}</time>
        </p>
      </li>
    );
  }

  const isUser = sender === 'user';
  return (
    <li className={`max-w-[68ch] ${isUser ? 'self-end' : ''}`} aria-busy={partial || undefined}>
      <p className={`mb-0.5 text-[13px] text-muted ${isUser ? 'text-right' : ''}`}>
        <span className="font-medium">{isUser ? 'Você' : 'Jarvis'}</span> <time className="tabular-nums">{time}</time>
      </p>
      <p
        className={`select-text whitespace-pre-wrap [overflow-wrap:anywhere] ${
          isUser ? 'rounded-lg rounded-tr-none bg-seam px-3.5 py-2' : ''
        }`}
      >
        {text}
        {partial && <span className="ml-0.5 inline-block h-[1em] w-[2px] translate-y-[2px] animate-pulse bg-gold motion-reduce:animate-none" aria-hidden="true" />}
      </p>
    </li>
  );
}

interface ConversationProps {
  jarvis: Jarvis;
  inputRef: RefObject<HTMLTextAreaElement>;
}

export function Conversation({ jarvis, inputRef }: ConversationProps) {
  const { isConnected, messages, quota, sendText } = jarvis;
  const [draft, setDraft] = useState('');
  const listRef = useRef<HTMLDivElement>(null);
  const atBottom = useRef(true);

  // Acompanha a conversa, a menos que a pessoa tenha rolado para reler algo
  useEffect(() => {
    const list = listRef.current;
    if (list && (atBottom.current || messages.at(-1)?.sender === 'user')) list.scrollTop = list.scrollHeight;
  }, [messages]);

  const trackScroll = () => {
    const list = listRef.current!;
    atBottom.current = list.scrollHeight - list.scrollTop - list.clientHeight < 60;
  };

  const submit = (event: FormEvent | KeyboardEvent) => {
    event.preventDefault();
    if (sendText(draft)) setDraft('');
  };

  const handleKeyDown = (event: KeyboardEvent) => {
    if (event.key === 'Enter' && !event.shiftKey && !event.nativeEvent.isComposing) submit(event);
  };

  return (
    <section aria-label="Conversa" className="flex min-h-0 flex-1 flex-col bg-plate">
      <QuotaNotice quota={quota} />
      <div
        ref={listRef}
        onScroll={trackScroll}
        role="log"
        tabIndex={0}
        aria-label="Mensagens"
        className="min-h-0 flex-1 overflow-y-auto px-7 py-6 -outline-offset-2"
      >
        {messages.length > 0 ? (
          <ul className="flex flex-col gap-5">
            {messages.map((message) => (
              <MessageRow key={message.id} message={message} />
            ))}
          </ul>
        ) : (
          <div className="flex min-h-full flex-col justify-end">
            <h1 className="font-display text-3xl font-semibold leading-tight [font-stretch:112%]">
              O que vamos fazer?
            </h1>
            <ul className="-mx-3 mt-3">
              {SUGGESTIONS.map((suggestion) => (
                <li key={suggestion}>
                  <button
                    type="button"
                    disabled={!isConnected}
                    onClick={() => sendText(suggestion)}
                    className="rounded-md px-3 py-1.5 text-left text-light transition-colors hover:bg-seam disabled:cursor-not-allowed disabled:opacity-45"
                  >
                    {suggestion}
                  </button>
                </li>
              ))}
            </ul>
          </div>
        )}
      </div>

      <form onSubmit={submit} className="flex items-end gap-2 px-7 pb-6 pt-1">
        <textarea
          ref={inputRef}
          rows={1}
          value={draft}
          onChange={(event) => setDraft(event.target.value)}
          onKeyDown={handleKeyDown}
          aria-label="Mensagem para o Jarvis"
          placeholder={isConnected ? 'Escreva um pedido' : 'Sem conexão com o núcleo'}
          className="field max-h-40 min-h-11 resize-none [field-sizing:content]"
        />
        <button
          type="submit"
          className="btn btn-gold h-11 w-11 shrink-0 px-0"
          disabled={!isConnected || !draft.trim()}
          aria-label="Enviar"
          title="Enviar (Enter)"
        >
          <ArrowUp size={20} />
        </button>
      </form>
    </section>
  );
}
