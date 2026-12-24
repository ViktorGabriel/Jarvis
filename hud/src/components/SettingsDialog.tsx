import { useEffect, useState, type FormEvent, type ReactNode } from 'react';
import type { SettingsState, SettingsValues } from '../types';
import { Modal } from './Modal';

interface SettingsDialogProps {
  settings: SettingsState;
  onSave: (changes: Partial<SettingsValues>) => void;
  onClose: () => void;
}

interface FieldProps {
  id: string;
  label: string;
  hint?: string;
  restart: boolean;
  children: ReactNode;
}

function Field({ id, label, hint, restart, children }: FieldProps) {
  return (
    <div>
      <label htmlFor={id} className="text-sm font-medium">
        {label}
      </label>
      <div className="mt-1">{children}</div>
      {(hint || restart) && (
        <p id={`${id}-hint`} className="mt-1 text-[13px] text-muted">
          {hint}
          {hint && restart && ' '}
          {restart && <span className="text-gold">Vale depois de reiniciar o Jarvis</span>}
        </p>
      )}
    </div>
  );
}

/** Opções do dia a dia. Chave da API e caminhos continuam no .env. */
export function SettingsDialog({ settings, onSave, onClose }: SettingsDialogProps) {
  const [draft, setDraft] = useState<SettingsValues>(settings.values);
  const [saving, setSaving] = useState(false);
  const [errors, setErrors] = useState<string[]>([]);
  const restart = new Set(settings.restart);

  // A resposta do núcleo chega como um novo estado de configurações
  useEffect(() => {
    if (!saving) return;
    setSaving(false);
    if (settings.errors.length) setErrors(settings.errors);
    else onClose();
  }, [settings]);

  const set = <K extends keyof SettingsValues>(name: K, value: SettingsValues[K]) =>
    setDraft((prev) => ({ ...prev, [name]: value }));

  const submit = (event: FormEvent) => {
    event.preventDefault();
    const changes = Object.fromEntries(
      Object.entries(draft).filter(([name, value]) => settings.values[name as keyof SettingsValues] !== value),
    ) as Partial<SettingsValues>;
    if (!Object.keys(changes).length) return onClose();
    setErrors([]);
    setSaving(true);
    onSave(changes);
  };

  const describedBy = (id: string) => `${id}-hint`;

  return (
    <Modal labelledBy="settings-title" onDismiss={onClose} className="w-[min(32rem,calc(100vw-2rem))]">
      <form onSubmit={submit} className="flex flex-col gap-4 p-6">
        <h2 id="settings-title" className="font-display text-xl font-semibold [font-stretch:112%]">
          Configurações
        </h2>

        {errors.length > 0 && (
          <ul role="alert" className="rounded-md border border-coral px-3 py-2 text-sm text-coral">
            {errors.map((error) => (
              <li key={error}>{error}</li>
            ))}
          </ul>
        )}

        <Field id="home_city" label="Cidade padrão" hint="Usada no clima e no resumo do dia." restart={restart.has('home_city')}>
          <input
            id="home_city"
            className="field"
            aria-describedby={describedBy('home_city')}
            value={draft.home_city}
            onChange={(event) => set('home_city', event.target.value)}
          />
        </Field>

        <Field id="wake_word" label="Palavra de ativação" hint="Uma palavra; off atende a qualquer frase." restart={restart.has('wake_word')}>
          <input
            id="wake_word"
            className="field"
            aria-describedby={describedBy('wake_word')}
            value={draft.wake_word}
            onChange={(event) => set('wake_word', event.target.value)}
          />
        </Field>

        <div>
          <label className="flex items-center gap-2 text-sm font-medium">
            <input
              type="checkbox"
              className="h-4 w-4 accent-[#e9b44c]"
              aria-describedby="local_wake_word-hint"
              checked={draft.local_wake_word}
              onChange={(event) => set('local_wake_word', event.target.checked)}
            />
            Pré-filtro local da palavra de ativação
          </label>
          <p id="local_wake_word-hint" className="mt-1 text-[13px] text-muted">
            Frases sem a palavra nem saem do computador.{' '}
            {restart.has('local_wake_word') && <span className="text-gold">Vale depois de reiniciar o Jarvis</span>}
          </p>
        </div>

        <div className="grid grid-cols-2 gap-3 max-sm:grid-cols-1">
          <Field id="speech_engine" label="Voz" restart={restart.has('speech_engine')}>
            <select
              id="speech_engine"
              className="field"
              aria-describedby={describedBy('speech_engine')}
              value={draft.speech_engine}
              onChange={(event) => set('speech_engine', event.target.value as SettingsValues['speech_engine'])}
            >
              <option value="auto">Automática</option>
              <option value="piper">Neural (Piper)</option>
              <option value="sapi">Windows</option>
            </select>
          </Field>
          <Field id="speech_voice" label="Voz do Windows" restart={restart.has('speech_voice')}>
            <input
              id="speech_voice"
              className="field"
              aria-describedby={describedBy('speech_voice')}
              value={draft.speech_voice}
              onChange={(event) => set('speech_voice', event.target.value)}
            />
          </Field>
        </div>

        <Field
          id="calendar_ics_url"
          label="Agenda do Google"
          hint="Endereço secreto no formato iCal, nas configurações da agenda."
          restart={restart.has('calendar_ics_url')}
        >
          <input
            id="calendar_ics_url"
            type="url"
            className="field"
            aria-describedby={describedBy('calendar_ics_url')}
            placeholder="https://calendar.google.com/calendar/ical/..."
            value={draft.calendar_ics_url}
            onChange={(event) => set('calendar_ics_url', event.target.value)}
          />
        </Field>

        <div className="mt-2 flex justify-end gap-2">
          <button type="button" className="btn" onClick={onClose}>
            Cancelar
          </button>
          <button type="submit" className="btn btn-gold" disabled={saving}>
            {saving ? 'Salvando' : 'Salvar'}
          </button>
        </div>
      </form>
    </Modal>
  );
}
