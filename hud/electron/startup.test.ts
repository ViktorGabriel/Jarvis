import { describe, expect, it } from 'vitest';
import startup from './startup.cjs';

describe('iniciar com o Windows', () => {
  it('no app instalado, registra o próprio executável escondido', () => {
    expect(startup.loginItemOptions(true, { isPackaged: true, execPath: 'C:\\Jarvis\\Jarvis.exe', appPath: 'x' })).toEqual({
      openAtLogin: true,
      path: 'C:\\Jarvis\\Jarvis.exe',
      args: ['--hidden'],
    });
  });

  it('em desenvolvimento, o electron.exe precisa saber qual app abrir', () => {
    const options = startup.loginItemOptions(false, { isPackaged: false, execPath: 'C:\\e\\electron.exe', appPath: 'C:\\Jarvis\\hud' });
    expect(options).toEqual({ openAtLogin: false, path: 'C:\\e\\electron.exe', args: ['C:\\Jarvis\\hud', '--hidden'] });
  });

  it('aberto pelo Windows, começa só na bandeja', () => {
    expect(startup.startsHidden(['electron.exe', '.', '--hidden'])).toBe(true);
    expect(startup.startsHidden(['Jarvis.exe'])).toBe(false);
  });
});
