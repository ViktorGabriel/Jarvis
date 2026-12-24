/**
 * Onde fica o núcleo Python (core/, venv/, .env). O instalador empacota só a interface:
 * o núcleo continua na pasta do projeto, gravada em jarvis-home.json na hora do build.
 */
const fs = require('fs');
const path = require('path');

const HOME_FILE = 'jarvis-home.json';

function resolveRoot({ isPackaged, dirname, resourcesPath, env }) {
  if (env.JARVIS_HOME) return env.JARVIS_HOME;
  if (!isPackaged) return path.resolve(dirname, '../..');
  try {
    const { root } = JSON.parse(fs.readFileSync(path.join(resourcesPath, HOME_FILE), 'utf8'));
    return typeof root === 'string' && root ? root : null;
  } catch {
    return null;
  }
}

module.exports = { HOME_FILE, resolveRoot };
