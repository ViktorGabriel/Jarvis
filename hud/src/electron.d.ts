/** Ponte exposta por electron/preload.cjs. Ausente quando o HUD roda num navegador comum. */
interface Window {
  jarvisElectron?: {
    hide: () => void;
    togglePin: (pinned: boolean) => void;
    requestAttention: () => void;
    notify: (title: string, body: string) => void;
    onWindowShown: (callback: () => void) => () => void;
  };
}
