export interface DesktopNotification {
  title: string;
  body: string;
}

/**
 * O que merece uma notificação do Windows: o que tem hora para acontecer. O processo
 * principal só a mostra quando a janela não está em foco.
 */
export function desktopNotification(event: string, data: any): DesktopNotification | null {
  if (event === 'NOTIFICATION' && data.level === 'reminder') {
    return { title: 'Lembrete do Jarvis', body: String(data.message).replace(/^Lembrete:\s*/i, '') };
  }
  if (event === 'SAFETY_APPROVAL_REQUEST') {
    return { title: 'O Jarvis precisa da sua autorização', body: String(data.description) };
  }
  return null;
}
