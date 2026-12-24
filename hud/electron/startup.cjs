/** Iniciar com o Windows: aberto no login, o Jarvis fica só na bandeja até ser chamado. */
const HIDDEN_FLAG = '--hidden';

function loginItemOptions(enabled, { isPackaged, execPath, appPath }) {
  return {
    openAtLogin: enabled,
    path: execPath,
    // Em desenvolvimento o executável é o electron.exe, que precisa da pasta do app
    args: isPackaged ? [HIDDEN_FLAG] : [appPath, HIDDEN_FLAG],
  };
}

function startsHidden(argv) {
  return argv.includes(HIDDEN_FLAG);
}

module.exports = { loginItemOptions, startsHidden };
