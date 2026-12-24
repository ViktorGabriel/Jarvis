import fs from 'fs';
import os from 'os';
import path from 'path';
import { describe, expect, it } from 'vitest';
import home from './home.cjs';

describe('pasta do núcleo', () => {
  it('em desenvolvimento, é a pasta acima do hud', () => {
    const dirname = path.resolve('/Jarvis/hud/electron');
    expect(home.resolveRoot({ isPackaged: false, dirname, env: {} })).toBe(path.resolve('/Jarvis'));
  });

  it('instalado, lê o caminho gravado no build', () => {
    const resources = fs.mkdtempSync(path.join(os.tmpdir(), 'jarvis-'));
    fs.writeFileSync(path.join(resources, 'jarvis-home.json'), JSON.stringify({ root: 'D:\\Projetos\\Jarvis' }));
    expect(home.resolveRoot({ isPackaged: true, dirname: 'x', resourcesPath: resources, env: {} })).toBe('D:\\Projetos\\Jarvis');
  });

  it('JARVIS_HOME vence, e sem arquivo o instalado avisa em vez de adivinhar', () => {
    expect(home.resolveRoot({ isPackaged: true, dirname: 'x', resourcesPath: 'nao-existe', env: { JARVIS_HOME: 'E:\\J' } })).toBe('E:\\J');
    expect(home.resolveRoot({ isPackaged: true, dirname: 'x', resourcesPath: 'nao-existe', env: {} })).toBeNull();
  });
});
