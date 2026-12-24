export type AgentState = 'idle' | 'listening' | 'thinking' | 'speaking' | 'awaiting_approval' | 'error';

export interface ProcessInfo {
  pid: number;
  name: string;
  cpu_percent: number;
  memory_mb: number;
}

export interface TelemetryAlert {
  type: 'memory' | 'cpu' | 'disk';
  level: 'warning' | 'critical';
  message: string;
}

export interface HardwareMetrics {
  cpu_percent: number;
  ram_used_gb: number;
  ram_total_gb: number;
  ram_percent: number;
  disk_free_gb: number;
  disk_percent: number;
  top_processes: ProcessInfo[];
  alert: TelemetryAlert | null;
}

/** Cota do Gemini esgotada: quando volta (ms desde 1970) e se é a diária */
export interface QuotaStatus {
  retry_at: number;
  daily: boolean;
}

/** Clima de agora na cidade padrão, enviado pelo núcleo */
export interface WeatherSnapshot {
  city: string;
  temperature: number;
  feels_like: number;
  condition: string;
  low: number;
  high: number;
  rain: number;
}

/** Opções editáveis pelo HUD (data/settings.json, por cima do .env) */
export interface SettingsValues {
  home_city: string;
  wake_word: string;
  local_wake_word: boolean;
  speech_engine: 'auto' | 'piper' | 'sapi';
  speech_voice: string;
  calendar_ics_url: string;
}

export interface SettingsState {
  values: SettingsValues;
  /** Opções que só valem depois de reiniciar */
  restart: (keyof SettingsValues)[];
  errors: string[];
}

export interface FocusSession {
  endsAt: number;
  targetSeconds: number;
}

export interface VoiceStatus {
  mic_enabled: boolean;
  speech_enabled: boolean;
  wake_word: string | null;
}

export interface ApprovalRequest {
  ticket_id: string;
  action_type: string;
  description: string;
  command: string;
  risk_reason: string;
  /** Calculado na chegada do pedido */
  expiresAt: number;
}

export interface DiffPreview {
  diff_id: string;
  file_path: string;
  file_name: string;
  diff_text: string;
  additions: number;
  deletions: number;
  is_new_file: boolean;
}

export interface Message {
  id: string;
  sender: 'user' | 'jarvis' | 'info' | 'warning' | 'reminder';
  text: string;
  time: string;
  /** Resposta ainda chegando em streaming */
  partial?: boolean;
}
