import { AlertTriangle, BellRing, Check, Copy, Info } from 'lucide-react';
import { useEffect, useState } from 'react';
import { splitLinks } from '../lib/links';
import type { Message } from '../types';

/** Links abrem no navegador padrão: o HUD não navega. */
function openLink(url: string) {
  if (window.jarvisElectron) window.jarvisElectron.openLink(url);
  else window.open(url, '_blank', 'noopener');
}

function MessageText({ text }: { text: string }) {
  return (
    <>
      {splitLinks(text).map((part, index) =>
        part.url ? (
          <a
            key={index}
            href={part.url}
            onClick={(event) => {
              event.preventDefault();
              openLink(part.url!);
            }}
            className="text-light underline decoration-edge underline-offset-2 hover:decoration-light"
          >
            {part.text}
          </a>
        ) : (
          part.text
        ),
      )}
    </>
  );
}

function CopyButton({ text }: { text: string }) {
  const [copied, setCopied] = useState(false);

  useEffect(() => {
    if (!copied) return;
    const timer = window.setTimeout(() => setCopied(false), 2000);
    return () => window.clearTimeout(timer);
  }, [copied]);

  const copy = () => {
    if (window.jarvisElectron) window.jarvisElectron.copyText(text);
    else void navigator.clipboard?.writeText(text);
    setCopied(true);
  };

  return (
    <button
      type="button"
      onClick={copy}
      aria-label={copied ? 'Copiado' : 'Copiar resposta'}
      title={copied ? 'Copiado' : 'Copiar resposta'}
      className="mt-1 grid h-7 w-7 place-items-center rounded text-muted transition-colors hover:bg-seam hover:text-ink"
    >
      {copied ? <Check size={14} className="text-leaf" aria-hidden="true" /> : <Copy size={14} aria-hidden="true" />}
    </button>
  );
}

export function MessageRow({ message }: { message: Message }) {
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
        <MessageText text={text} />
        {partial && <span className="ml-0.5 inline-block h-[1em] w-[2px] translate-y-[2px] animate-pulse bg-gold motion-reduce:animate-none" aria-hidden="true" />}
      </p>
      {!isUser && !partial && <CopyButton text={text} />}
    </li>
  );
}
