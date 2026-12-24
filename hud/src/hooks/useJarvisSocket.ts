import { useCallback, useEffect, useRef, useState } from 'react';
import type {
  AgentState,
  ApprovalRequest,
  DiffPreview,
  FocusSession,
  HardwareMetrics,
  Message,
  QuotaStatus,
  SettingsState,
  SettingsValues,
  WeatherSnapshot,
  VoiceStatus,
} from '../types';
import { upsertMessage } from '../lib/messages';
import { desktopNotification } from '../lib/notifications';

const RECONNECT_MS = 2000;
const MAX_MESSAGES = 300;

// O Electron informa a porta configurada no .env pela query string
const port = new URLSearchParams(window.location.search).get('port') || '8765';
const SOCKET_URL = `ws://127.0.0.1:${port}`;

const newMessage = (sender: Message['sender'], text: string, id: string = crypto.randomUUID()): Message => ({
  id,
  sender,
  text,
  time: new Date().toLocaleTimeString('pt-BR', { hour: '2-digit', minute: '2-digit' }),
});

export function useJarvisSocket() {
  const [isConnected, setIsConnected] = useState(false);
  const [wasConnected, setWasConnected] = useState(false);
  const [serverState, setServerState] = useState<AgentState>('idle');
  const [detail, setDetail] = useState('');
  const [hardware, setHardware] = useState<HardwareMetrics | null>(null);
  const [focus, setFocus] = useState<FocusSession | null>(null);
  const [quota, setQuota] = useState<QuotaStatus | null>(null);
  const [weather, setWeather] = useState<WeatherSnapshot | null>(null);
  const [settings, setSettings] = useState<SettingsState | null>(null);
  const [voice, setVoice] = useState<VoiceStatus>({ mic_enabled: false, speech_enabled: false, wake_word: null });
  const [approvals, setApprovals] = useState<ApprovalRequest[]>([]);
  const [diffs, setDiffs] = useState<DiffPreview[]>([]);
  const [messages, setMessages] = useState<Message[]>([]);
  const [lastVaultChange, setLastVaultChange] = useState<string | null>(null);

  const socketRef = useRef<WebSocket | null>(null);
  // O volume chega várias vezes por segundo: vai direto ao reator, sem renderizar o React
  const volumeListener = useRef<(volume: number) => void>(() => {});

  const addMessage = useCallback((message: Message) => {
    setMessages((prev) => upsertMessage(prev, message, MAX_MESSAGES));
  }, []);

  useEffect(() => {
    let closed = false;
    let retry: number | undefined;

    const handleEvent = (event: string, data: any) => {
      switch (event) {
        case 'STATE_UPDATE':
          setServerState(data.state);
          setDetail(data.detail ?? '');
          break;
        case 'AUDIO_METRICS':
          volumeListener.current(data.volume);
          break;
        case 'TRANSCRIPT':
          addMessage({ ...newMessage(data.sender, data.text, data.id), partial: data.partial === true });
          break;
        case 'NOTIFICATION':
          addMessage(newMessage(data.level, data.message));
          break;
        case 'HISTORY':
          // Conversa anterior: só preenche a tela vazia, para não embaralhar uma conversa em andamento
          setMessages((prev) => (prev.length ? prev : (data.messages as Message[]).slice(-MAX_MESSAGES)));
          break;
        case 'SETTINGS':
          setSettings(data);
          break;
        case 'WEATHER':
          setWeather(data.weather ?? null);
          break;
        case 'SYSTEM_METRICS':
          setHardware(data.hardware);
          setQuota(data.quota ?? null);
          setFocus(
            data.deep_work.is_active
              ? {
                  endsAt: Date.now() + data.deep_work.remaining_seconds * 1000,
                  targetSeconds: data.deep_work.target_seconds,
                }
              : null,
          );
          break;
        case 'VOICE_STATUS':
          setVoice(data);
          break;
        case 'SAFETY_APPROVAL_REQUEST':
          setApprovals((prev) => [
            ...prev.filter((a) => a.ticket_id !== data.ticket_id),
            { ...data, expiresAt: Date.now() + data.timeout_seconds * 1000 },
          ]);
          window.jarvisElectron?.requestAttention();
          break;
        case 'SAFETY_RESOLVED':
          setApprovals((prev) => prev.filter((a) => a.ticket_id !== data.ticket_id));
          break;
        case 'DIFF_PREVIEW':
          setDiffs((prev) => [...prev.filter((d) => d.diff_id !== data.diff_id), data]);
          window.jarvisElectron?.requestAttention();
          break;
        case 'DIFF_RESOLVED':
          setDiffs((prev) => prev.filter((d) => d.diff_id !== data.diff_id));
          break;
        case 'OBSIDIAN_UPDATE':
          setLastVaultChange(data.path);
          break;
      }
    };

    const connect = () => {
      const socket = new WebSocket(SOCKET_URL);
      socketRef.current = socket;
      socket.onopen = () => {
        if (closed) return;
        setIsConnected(true);
        setWasConnected(true);
      };
      socket.onmessage = ({ data: raw }) => {
        if (closed) return;
        const { event, data } = JSON.parse(raw);
        handleEvent(event, data);
        const note = desktopNotification(event, data);
        if (note) window.jarvisElectron?.notify(note.title, note.body);
      };
      socket.onclose = () => {
        if (closed) return;
        // O que estava pendente é reenviado pelo servidor quando a conexão volta
        setIsConnected(false);
        setServerState('idle');
        setDetail('');
        setHardware(null);
        setFocus(null);
        setQuota(null);
        setApprovals([]);
        setDiffs([]);
        volumeListener.current(0);
        retry = window.setTimeout(connect, RECONNECT_MS);
      };
    };

    connect();
    return () => {
      closed = true;
      window.clearTimeout(retry);
      socketRef.current?.close();
    };
  }, [addMessage]);

  const send = useCallback((event: string, data: object = {}): boolean => {
    if (socketRef.current?.readyState !== WebSocket.OPEN) return false;
    socketRef.current.send(JSON.stringify({ event, data }));
    return true;
  }, []);

  const sendText = useCallback(
    (text: string): boolean => {
      const trimmed = text.trim();
      if (!trimmed || !send('USER_INPUT', { text: trimmed })) return false;
      addMessage(newMessage('user', trimmed));
      return true;
    },
    [addMessage, send],
  );

  const decideApproval = useCallback(
    (ticketId: string, approved: boolean) => {
      send('SAFETY_DECISION', { ticket_id: ticketId, approved });
      setApprovals((prev) => prev.filter((a) => a.ticket_id !== ticketId));
    },
    [send],
  );

  const decideDiff = useCallback(
    (diffId: string, approved: boolean) => {
      send('DIFF_DECISION', { diff_id: diffId, approved });
      setDiffs((prev) => prev.filter((d) => d.diff_id !== diffId));
    },
    [send],
  );

  const approval = approvals[0] ?? null;
  const diff = diffs[0] ?? null;
  // O servidor continua "pensando" enquanto espera a decisão; quem sabe que há algo pendente é o HUD
  const agentState: AgentState = approval || diff ? 'awaiting_approval' : serverState;

  return {
    isConnected,
    /** Falso só na abertura, enquanto o núcleo ainda está subindo */
    wasConnected,
    agentState,
    detail,
    hardware,
    focus,
    quota,
    weather,
    settings,
    saveSettings: (changes: Partial<SettingsValues>) => send('SETTINGS_UPDATE', { changes }),
    voice,
    approval,
    diff,
    messages,
    lastVaultChange,
    volumeListener,
    send,
    sendText,
    decideApproval,
    decideDiff,
  };
}

export type Jarvis = ReturnType<typeof useJarvisSocket>;
