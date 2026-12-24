const { app, BrowserWindow, Menu, Notification, Tray, clipboard, globalShortcut, ipcMain, session, shell } = require('electron');
const { spawn } = require('child_process');
const fs = require('fs');
const net = require('net');
const path = require('path');
const { resolveRoot } = require('./home.cjs');
const { loginItemOptions, startsHidden } = require('./startup.cjs');

const ROOT = resolveRoot({ isPackaged: app.isPackaged, dirname: __dirname, resourcesPath: process.resourcesPath, env: process.env });
const ICON = path.join(__dirname, '../public/icon.png');
const IS_DEV = process.env.JARVIS_DEV === '1';
const DEV_URL = 'http://127.0.0.1:5173';
const MAX_RESTARTS = 3;
const TOGGLE_SHORTCUT = 'CommandOrControl+Shift+J';

let mainWindow = null;
let tray = null;
let core = null;
let isQuitting = false;
let restarts = 0;

/** Mesma porta que o núcleo Python lê do .env. */
function readPort() {
  if (process.env.WS_PORT) return Number(process.env.WS_PORT);
  if (!ROOT) return 8765;
  try {
    const match = fs.readFileSync(path.join(ROOT, '.env'), 'utf8').match(/^\s*WS_PORT\s*=\s*["']?(\d+)/m);
    if (match) return Number(match[1]);
  } catch {
    // sem .env: vale o padrão
  }
  return 8765;
}

const PORT = readPort();

// ── Núcleo Python ─────────────────────────────────────────────────────────────
function isCoreRunning() {
  return new Promise((resolve) => {
    const socket = net.connect({ host: '127.0.0.1', port: PORT });
    socket.setTimeout(1000);
    socket.once('connect', () => { socket.destroy(); resolve(true); });
    socket.once('timeout', () => { socket.destroy(); resolve(false); });
    socket.once('error', () => resolve(false));
  });
}

/** Sobe o núcleo junto com o HUD, a menos que ele já esteja rodando em outro terminal. */
async function startCore() {
  if (isQuitting || (await isCoreRunning())) return;
  if (!ROOT) {
    console.error('[HUD] Pasta do Jarvis desconhecida: defina JARVIS_HOME ou reinstale a partir do projeto.');
    return;
  }
  const python = path.join(ROOT, 'venv/Scripts/python.exe');
  if (!fs.existsSync(python)) {
    console.error('[HUD] venv não encontrado. Rode o start.bat para preparar o ambiente.');
    return;
  }
  // O núcleo encerra sozinho quando esta entrada fecha, mesmo que o HUD caia
  core = spawn(python, ['core/main.py'], {
    cwd: ROOT,
    env: { ...process.env, JARVIS_PARENT_PIPE: '1' },
    stdio: ['pipe', 'ignore', 'ignore'],
    windowsHide: true,
  });
  core.on('error', (error) => console.error('[HUD] Falha ao iniciar o núcleo:', error.message));
  core.on('exit', (code) => {
    core = null;
    if (isQuitting) return;
    console.error(`[HUD] O núcleo encerrou (código ${code}). Veja logs/jarvis.log.`);
    if (restarts++ < MAX_RESTARTS) setTimeout(startCore, 2000);
  });
}

// ── Janela ────────────────────────────────────────────────────────────────────
function showWindow() {
  if (!mainWindow) return;
  if (mainWindow.isMinimized()) mainWindow.restore();
  mainWindow.show();
  mainWindow.focus();
  mainWindow.webContents.send('window-shown');
}

function toggleWindow() {
  // Visível atrás de outras janelas: o atalho traz para a frente em vez de esconder
  if (mainWindow?.isVisible() && mainWindow.isFocused()) mainWindow.hide();
  else showWindow();
}

function createWindow() {
  mainWindow = new BrowserWindow({
    title: 'Jarvis',
    icon: ICON,
    width: 1180,
    height: 860,
    minWidth: 480,
    minHeight: 560,
    show: false,
    backgroundColor: '#16222c',
    titleBarStyle: 'hidden',
    titleBarOverlay: { color: '#16222c', symbolColor: '#9cb1be', height: 40 },
    webPreferences: {
      nodeIntegration: false,
      contextIsolation: true,
      sandbox: true,
      preload: path.join(__dirname, 'preload.cjs'),
    },
  });

  // Aberto junto com o Windows, espera na bandeja
  if (!startsHidden(process.argv)) mainWindow.once('ready-to-show', showWindow);
  mainWindow.on('close', (event) => {
    if (isQuitting) return;
    event.preventDefault();
    mainWindow.hide();
  });

  // O HUD não navega nem abre janelas
  mainWindow.webContents.setWindowOpenHandler(() => ({ action: 'deny' }));
  mainWindow.webContents.on('will-navigate', (event) => event.preventDefault());

  mainWindow.webContents.on('before-input-event', (event, input) => {
    if (input.type !== 'keyDown') return;
    if (input.key === 'F11') {
      mainWindow.setFullScreen(!mainWindow.isFullScreen());
      event.preventDefault();
    } else if (IS_DEV && input.key === 'F12') {
      mainWindow.webContents.toggleDevTools();
    }
  });

  if (IS_DEV) mainWindow.loadURL(`${DEV_URL}/?port=${PORT}`);
  else mainWindow.loadFile(path.join(__dirname, '../dist/index.html'), { query: { port: String(PORT) } });
}

function startupOptions(enabled) {
  return loginItemOptions(enabled, { isPackaged: app.isPackaged, execPath: process.execPath, appPath: app.getAppPath() });
}

function createTray() {
  tray = new Tray(ICON);
  tray.setToolTip('Jarvis');
  // Mesmos path e args ao consultar: o Windows guarda uma entrada por combinação
  const { openAtLogin } = app.getLoginItemSettings(startupOptions(true));
  tray.setContextMenu(Menu.buildFromTemplate([
    { label: 'Abrir Jarvis', click: showWindow },
    {
      label: 'Iniciar com o Windows',
      type: 'checkbox',
      checked: openAtLogin,
      click: (item) => app.setLoginItemSettings(startupOptions(item.checked)),
    },
    { type: 'separator' },
    { label: 'Sair', click: () => app.quit() },
  ]));
  tray.on('click', showWindow);
}

// ── Ciclo de vida ─────────────────────────────────────────────────────────────
if (!app.requestSingleInstanceLock()) {
  app.quit();
} else {
  app.on('second-instance', showWindow);

  // Sem isto o Windows não mostra as notificações do app
  app.setAppUserModelId('com.jarvis.hud');

  app.whenReady().then(() => {
    Menu.setApplicationMenu(null);
    session.defaultSession.setPermissionRequestHandler((_contents, _permission, callback) => callback(false));
    startCore();
    createWindow();
    createTray();
    if (!globalShortcut.register(TOGGLE_SHORTCUT, toggleWindow)) {
      console.warn(`[HUD] ${TOGGLE_SHORTCUT} já está em uso por outro programa.`);
    }
  });

  app.on('before-quit', () => {
    isQuitting = true;
    core?.stdin.end();
  });
  app.on('will-quit', () => globalShortcut.unregisterAll());
}

ipcMain.on('window-hide', () => mainWindow?.hide());
ipcMain.on('window-toggle-pin', (_event, pinned) => mainWindow?.setAlwaysOnTop(pinned === true));
// Um pedido de aprovação expira em dois minutos: a janela precisa aparecer, sem roubar o teclado
ipcMain.on('window-attention', () => {
  if (!mainWindow || mainWindow.isFocused()) return;
  mainWindow.showInactive();
  mainWindow.moveTop();
  mainWindow.flashFrame(true);
});
// Lembretes e pedidos de autorização com a janela escondida ou atrás de outras
ipcMain.on('notify', (_event, title, body) => {
  if (!Notification.isSupported() || mainWindow?.isFocused()) return;
  const notification = new Notification({ title: String(title).slice(0, 120), body: String(body).slice(0, 300), icon: ICON });
  notification.on('click', showWindow);
  notification.show();
});

// Links das respostas abrem no navegador padrão; só http(s), nunca file: ou programas
ipcMain.on('open-link', (_event, url) => {
  try {
    const { protocol } = new URL(String(url));
    if (protocol === 'http:' || protocol === 'https:') shell.openExternal(String(url));
  } catch {
    // não é uma URL
  }
});
ipcMain.on('copy-text', (_event, text) => clipboard.writeText(String(text)));
