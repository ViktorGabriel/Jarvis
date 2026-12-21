import { useState, type FormEvent } from 'react';
import type { Jarvis } from '../hooks/useJarvisSocket';

const FOCUS_MINUTES = [25, 50, 90];

// As descrições acompanham core/system/workspaces.json
const WORKSPACES = [
  { name: 'Desenvolvimento', command: 'Ativar modo desenvolvimento', detail: 'VS Code, GitHub e Spotify' },
  { name: 'Estudo', command: 'Ativar modo estudo', detail: 'Obsidian, navegador e volume em 30%' },
  { name: 'Deep work', command: 'Ativar modo deep work', detail: 'VS Code, Obsidian e 60 min de foco' },
  { name: 'Descanso', command: 'Ativar modo descanso', detail: 'Pausa a música e encerra o foco' },
];

export function ToolsPanel({ jarvis }: { jarvis: Jarvis }) {
  const { isConnected, focus, lastVaultChange, send, sendText } = jarvis;
  const [note, setNote] = useState('');

  const saveNote = (event: FormEvent) => {
    event.preventDefault();
    if (note.trim() && sendText(`Captura rápida: ${note.trim()}`)) setNote('');
  };

  return (
    <div className="flex flex-col gap-5 max-md:order-3 max-md:p-5">
      <section aria-labelledby="focus-title">
        <h2 id="focus-title" className="heading">
          Sessão de foco
        </h2>
        {focus ? (
          <button
            type="button"
            className="btn mt-2 w-full"
            onClick={() => send('DEEP_WORK_TOGGLE', { enable: false })}
          >
            Encerrar sessão
          </button>
        ) : (
          <div className="mt-2 grid grid-cols-3 gap-2">
            {FOCUS_MINUTES.map((minutes) => (
              <button
                key={minutes}
                type="button"
                className="btn tabular-nums"
                disabled={!isConnected}
                onClick={() => send('DEEP_WORK_TOGGLE', { enable: true, duration: minutes })}
              >
                {minutes} min
              </button>
            ))}
          </div>
        )}
      </section>

      <section aria-labelledby="workspace-title">
        <h2 id="workspace-title" className="heading">
          Preparar ambiente
        </h2>
        <div className="mt-2 grid grid-cols-2 gap-2">
          {WORKSPACES.map(({ name, command, detail }) => (
            <button
              key={name}
              type="button"
              className="btn px-1"
              disabled={!isConnected}
              title={detail}
              aria-description={detail}
              onClick={() => sendText(command)}
            >
              {name}
            </button>
          ))}
        </div>
      </section>

      <section aria-labelledby="vault-title">
        <h2 id="vault-title" className="heading">
          Cofre do Obsidian
        </h2>
        <form onSubmit={saveNote} className="mt-2 flex gap-2">
          <input
            className="field min-w-0 text-sm"
            aria-label="Nota rápida para a Inbox"
            placeholder="Nota rápida para a Inbox"
            value={note}
            disabled={!isConnected}
            onChange={(event) => setNote(event.target.value)}
          />
          <button type="submit" className="btn" disabled={!isConnected || !note.trim()}>
            Salvar
          </button>
        </form>
        <button
          type="button"
          className="btn mt-2 w-full"
          disabled={!isConnected}
          onClick={() => sendText('Criar daily note de hoje')}
        >
          Criar daily note de hoje
        </button>
        {lastVaultChange && (
          <p className="mt-2 truncate text-[13px] text-muted" title={lastVaultChange}>
            Última alteração: {lastVaultChange.split(/[\\/]/).pop()}
          </p>
        )}
      </section>
    </div>
  );
}
