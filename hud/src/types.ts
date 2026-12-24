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
}
