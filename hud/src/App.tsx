import { Pin, Settings } from 'lucide-react';
import { useEffect, useRef, useState } from 'react';
import { ApprovalDialog } from './components/ApprovalDialog';
import { Conversation } from './components/Conversation';
import { DiffDialog } from './components/DiffDialog';
import { SettingsDialog } from './components/SettingsDialog';
import { StatusPanel } from './components/StatusPanel';
import { TelemetryBar } from './components/TelemetryBar';
import { ToolsPanel } from './components/ToolsPanel';
import { WeatherPanel } from './components/WeatherPanel';
import { useJarvisSocket } from './hooks/useJarvisSocket';

export function App() {
  const jarvis = useJarvisSocket();
  const { agentState, approval, diff, send } = jarvis;
  const [isPinned, setIsPinned] = useState(false);
  const [showSettings, setShowSettings] = useState(false);
  const inputRef = useRef<HTMLTextAreaElement>(null);

  useEffect(() => window.jarvisElectron?.onWindowShown(() => inputRef.current?.focus()), []);

  // Esc interrompe o que está em andamento; parado, esconde a janela. Os diálogos tratam o próprio Esc.
  useEffect(() => {
    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.key !== 'Escape' || event.defaultPrevented || agentState === 'awaiting_approval') return;
      if (agentState === 'thinking' || agentState === 'speaking') send('INTERRUPT');
      else window.jarvisElectron?.hide();
    };
    window.addEventListener('keydown', handleKeyDown);
    return () => window.removeEventListener('keydown', handleKeyDown);
  }, [agentState, send]);

  const togglePin = () => {
    window.jarvisElectron?.togglePin(!isPinned);
    setIsPinned(!isPinned);
  };

  return (
    <div className="flex h-full select-none flex-col">
      <header className="drag flex h-10 shrink-0 items-center gap-3 pl-5 pr-[150px]">
        <p className="font-display text-[15px] font-semibold [font-stretch:118%]">Jarvis</p>
        {window.jarvisElectron && <p className="text-[13px] text-muted">Ctrl+Shift+J mostra ou esconde</p>}
        <button
          type="button"
          aria-label="Configurações"
          title="Configurações"
          disabled={!jarvis.settings}
          onClick={() => setShowSettings(true)}
          className="ml-auto grid h-8 w-8 place-items-center rounded text-muted transition-colors hover:bg-seam disabled:opacity-45"
        >
          <Settings size={16} />
        </button>
        {window.jarvisElectron && (
          <>
            <button
              type="button"
              aria-pressed={isPinned}
              aria-label="Manter sobre as outras janelas"
              title="Manter sobre as outras janelas"
              onClick={togglePin}
              className={`grid h-8 w-8 place-items-center rounded transition-colors hover:bg-seam ${
                isPinned ? 'text-gold' : 'text-muted'
              }`}
            >
              <Pin size={16} fill={isPinned ? 'currentColor' : 'none'} />
            </button>
          </>
        )}
      </header>

      <main className="flex min-h-0 flex-1 max-md:flex-col max-md:overflow-y-auto">
        <div className="flex w-[19.5rem] shrink-0 flex-col gap-6 overflow-y-auto px-5 pb-5 pt-2 max-md:contents">
          <StatusPanel jarvis={jarvis} />
          <WeatherPanel weather={jarvis.weather} />
          <ToolsPanel jarvis={jarvis} />
        </div>
        <div className="flex min-h-0 min-w-0 flex-1 flex-col max-md:order-2 max-md:min-h-[calc(100%-7.5rem)]">
          <Conversation jarvis={jarvis} inputRef={inputRef} />
        </div>
      </main>

      <TelemetryBar hardware={jarvis.hardware} />

      {showSettings && jarvis.settings && !approval && (
        <SettingsDialog settings={jarvis.settings} onSave={jarvis.saveSettings} onClose={() => setShowSettings(false)} />
      )}

      {approval ? (
        <ApprovalDialog
          key={approval.ticket_id}
          request={approval}
          micEnabled={jarvis.voice.mic_enabled}
          onDecide={jarvis.decideApproval}
        />
      ) : (
        diff && <DiffDialog key={diff.diff_id} diff={diff} onDecide={jarvis.decideDiff} />
      )}
    </div>
  );
}
