'use strict';

const { contextBridge, ipcRenderer } = require('electron');

if (window.location.protocol === 'file:') {
  contextBridge.exposeInMainWorld('icarusDesktop', {
    defaults: () => ipcRenderer.invoke('icarus:defaults'),
    connect: (baseUrl, token) => ipcRenderer.invoke('icarus:connect', { baseUrl, token }),
    quit: () => ipcRenderer.send('icarus:quit'),
    onError: (callback) => {
      if (typeof callback !== 'function') return;
      ipcRenderer.on('icarus:setup-error', (_event, message) => callback(String(message || '')));
    },
  });
} else {
  // The existing dashboard keeps its bearer token in localStorage. Inject it in
  // the isolated preload before the dashboard's first script reads it. The
  // dashboard partition is in-memory, so this copy does not persist to disk.
  try {
    const bootstrap = ipcRenderer.sendSync('icarus:bootstrap');
    if (bootstrap && bootstrap.baseUrl && bootstrap.token) {
      const expected = new URL(bootstrap.baseUrl).origin;
      if (window.location.origin === expected) {
        window.localStorage.setItem('icarus-engine-token', bootstrap.token);
      }
    }
  } catch {
    // A missing bootstrap leaves the dashboard's normal token prompt in place.
  }
}
