const { contextBridge, ipcRenderer } = require('electron');

contextBridge.exposeInMainWorld('jarvisElectron', {
  hide: () => ipcRenderer.send('window-hide'),
  togglePin: (pinned) => ipcRenderer.send('window-toggle-pin', pinned),
  requestAttention: () => ipcRenderer.send('window-attention'),
  notify: (title, body) => ipcRenderer.send('notify', String(title), String(body)),
  onWindowShown: (callback) => {
    const handler = () => callback();
    ipcRenderer.on('window-shown', handler);
    return () => ipcRenderer.removeListener('window-shown', handler);
  },
});
