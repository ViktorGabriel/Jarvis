import { Mic, MicOff, Square, Volume2, VolumeX } from 'lucide-react';
import type { Jarvis } from '../hooks/useJarvisSocket';
import { useSecondsUntil } from '../hooks/useSecondsUntil';
import { Reactor } from './Reactor';

const TITLES = {
  idle: 'Pronto',
  listening: 'Ouvindo',
  thinking: 'Trabalhando',
  speaking: 'Falando',
  awaiting_approval: 'Aguardando você',
  error: 'Algo deu errado',
};

function hint({ isConnected, wasConnected, agentState, detail, voice }: Jarvis): string {
  if (!isConnected) return `${wasConnected ? 'Reconectando' : 'Conectando'} ao núcleo. Se demorar, veja logs/jarvis.log.`;
  if (agentState === 'awaiting_approval') return 'Nada acontece até você decidir.';
  if (detail) return detail;
  if (agentState === 'speaking') return 'Aperte Esc para interromper.';
  if (!voice.mic_enabled) return 'Microfone desligado. Escreva seu pedido.';
  if (!voice.wake_word) return 'Pode falar ou escrever seu pedido.';
  return `Diga “${voice.wake_word[0].toUpperCase()}${voice.wake_word.slice(1)}” e o pedido, ou escreva.`;
}

const clock = (seconds: number) => `${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, '0')}`;

export function StatusPanel({ jarvis }: { jarvis: Jarvis }) {
  const { isConnected, wasConnected, agentState, focus, voice, volumeListener, send } = jarvis;
  const secondsLeft = useSecondsUntil(focus?.endsAt);
  const busy = agentState === 'thinking' || agentState === 'speaking';
  const titleColor =
    agentState === 'awaiting_approval' || agentState === 'error' || (wasConnected && !isConnected)
      ? 'text-coral'
      : agentState === 'thinking'
        ? 'text-gold'
        : 'text-ink';

  return (
    <section aria-label="Estado do Jarvis" className="flex flex-col items-center gap-3 max-md:order-1 max-md:grid max-md:grid-cols-[6rem_1fr_auto] max-md:px-5 max-md:pb-4">
      <div className="relative w-[min(14rem,30vh)] max-md:w-24">
        <Reactor
          state={agentState}
          isConnected={isConnected}
          focusLeft={focus ? secondsLeft / focus.targetSeconds : null}
          volumeListener={volumeListener}
        />
        {focus && (
          <p
            role="timer"
            aria-label="Tempo de foco restante"
            className="absolute inset-0 grid place-items-center font-display text-2xl font-semibold tabular-nums text-gold max-md:text-xs"
          >
            {clock(secondsLeft)}
          </p>
        )}
      </div>

      <div className="text-center max-md:text-left" role="status">
        <p className={`font-display text-2xl font-semibold leading-tight [font-stretch:112%] ${titleColor}`}>
          {isConnected ? TITLES[agentState] : wasConnected ? 'Sem conexão' : 'Iniciando'}
        </p>
        <p className="mt-1 line-clamp-2 min-h-10 max-w-64 text-balance text-sm leading-snug text-muted">{hint(jarvis)}</p>
      </div>

      <div className="flex gap-2">
        <button
          type="button"
          className="btn w-11 px-0"
          disabled={!isConnected}
          aria-pressed={voice.mic_enabled}
          aria-label="Microfone"
          title={voice.mic_enabled ? 'Desligar microfone' : 'Ligar microfone'}
          onClick={() => send('MIC_TOGGLE', { enable: !voice.mic_enabled })}
        >
          {voice.mic_enabled ? <Mic size={18} className="text-light" /> : <MicOff size={18} className="text-muted" />}
        </button>
        <button
          type="button"
          className="btn w-11 px-0"
          disabled={!isConnected}
          aria-pressed={voice.speech_enabled}
          aria-label="Respostas em voz alta"
          title={voice.speech_enabled ? 'Silenciar respostas' : 'Ouvir respostas em voz alta'}
          onClick={() => send('SPEECH_TOGGLE', { enable: !voice.speech_enabled })}
        >
          {voice.speech_enabled ? (
            <Volume2 size={18} className="text-light" />
          ) : (
            <VolumeX size={18} className="text-muted" />
          )}
        </button>
        <button type="button" className="btn" disabled={!busy} onClick={() => send('INTERRUPT')}>
          <Square size={14} aria-hidden="true" />
          <span className="max-md:sr-only">Interromper</span>
        </button>
      </div>
    </section>
  );
}
