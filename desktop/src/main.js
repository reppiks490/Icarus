'use strict';

const fs = require('node:fs');
const path = require('node:path');
const {
  app,
  BrowserWindow,
  dialog,
  ipcMain,
  Menu,
  safeStorage,
  session,
  shell,
} = require('electron');
const { normalizeEngineUrl, isAllowedNavigation, isExternalWebUrl } = require('./security');
const { verifyEngineConnection } = require('./engine');

const APP_NAME = 'ICARUS';
const DEFAULT_ENGINE_URL = 'http://127.0.0.1:8791';
const DASHBOARD_PARTITION = 'icarus-dashboard';
const DEV = process.argv.includes('--dev');

const state = {
  baseUrl: '',
  token: '',
  savedToken: '',
  warning: '',
  info: null,
};

let setupWindow = null;
let dashboardWindow = null;
let quitting = false;

if (!app.requestSingleInstanceLock()) {
  app.quit();
} else {
  app.on('second-instance', () => {
    const window = dashboardWindow || setupWindow;
    if (!window) return;
    if (window.isMinimized()) window.restore();
    window.focus();
  });
}

function settingsPath() {
  return path.join(app.getPath('userData'), 'connection.json');
}

function secureStoreAvailable() {
  if (!safeStorage.isEncryptionAvailable()) return false;
  if (process.platform === 'linux' && typeof safeStorage.getSelectedStorageBackend === 'function') {
    try {
      // Electron's basic_text backend is obfuscation, not operating-system
      // encryption. Do not claim secure storage when no keyring is present.
      if (safeStorage.getSelectedStorageBackend() === 'basic_text') return false;
    } catch {
      return false;
    }
  }
  return true;
}

function readSettings() {
  let raw;
  try {
    raw = JSON.parse(fs.readFileSync(settingsPath(), 'utf8'));
  } catch {
    return { baseUrl: '', token: '', warning: '' };
  }
  if (!raw || typeof raw !== 'object' || raw.version !== 1) {
    return { baseUrl: '', token: '', warning: '' };
  }

  let baseUrl = '';
  let warning = '';
  if (typeof raw.baseUrl === 'string' && raw.baseUrl) {
    try {
      baseUrl = normalizeEngineUrl(raw.baseUrl);
    } catch {
      warning = 'The saved engine URL is no longer valid. Enter it again.';
    }
  }

  let token = '';
  if (typeof raw.token === 'string' && raw.token) {
    if (!secureStoreAvailable()) {
      warning = 'The operating system secure store is unavailable, so the saved token cannot be opened. Enter it again.';
    } else {
      try {
        token = safeStorage.decryptString(Buffer.from(raw.token, 'base64'));
      } catch {
        warning = 'The saved token could not be decrypted. Enter it again.';
      }
    }
  }
  return { baseUrl, token, warning };
}

function writeSettings(baseUrl, token) {
  if (!secureStoreAvailable()) {
    return {
      persisted: false,
      warning: 'This operating system has no available secure store. The token will be kept for this session only.',
    };
  }

  let encryptedToken;
  try {
    encryptedToken = safeStorage.encryptString(token).toString('base64');
  } catch {
    return {
      persisted: false,
      warning: 'The token could not be encrypted by the operating system. It will be kept for this session only.',
    };
  }
  const payload = { version: 1, baseUrl, token: encryptedToken };
  const target = settingsPath();
  const temporary = target + '.tmp';
  try {
    fs.mkdirSync(path.dirname(target), { recursive: true });
    fs.writeFileSync(temporary, JSON.stringify(payload, null, 2), { mode: 0o600 });
    fs.renameSync(temporary, target);
    return { persisted: true, warning: '' };
  } catch {
    try {
      fs.rmSync(temporary, { force: true });
    } catch {
      /* best effort */
    }
    return {
      persisted: false,
      warning: 'The connection could not be saved securely. The token will be kept for this session only.',
    };
  }
}

function buildMenu() {
  const hasConnection = Boolean(state.baseUrl && state.token);
  return Menu.buildFromTemplate([
    {
      label: APP_NAME,
      submenu: [
        {
          label: 'About ICARUS Desktop',
          click: () => {
            void dialog.showMessageBox({
              type: 'info',
              title: 'About ICARUS Desktop',
              message: 'ICARUS Desktop',
              detail: 'Paper trading and research console. No broker execution or production decision authority is provided by this shell.',
              buttons: ['Close'],
            });
          },
        },
        { type: 'separator' },
        { role: 'quit' },
      ],
    },
    {
      label: 'Connection',
      submenu: [
        {
          label: 'Reconnect',
          accelerator: 'CmdOrCtrl+Shift+R',
          enabled: hasConnection,
          click: () => {
            if (dashboardWindow) dashboardWindow.reload();
          },
        },
        {
          label: 'Switch engine / token…',
          enabled: Boolean(setupWindow || dashboardWindow),
          click: () => {
            void disconnect();
          },
        },
        {
          label: 'Open dashboard in browser',
          enabled: hasConnection,
          click: () => {
            void shell.openExternal(state.baseUrl + '/');
          },
        },
        { type: 'separator' },
        {
          label: state.info
            ? `Connected · ${state.info.assetCount} asset${state.info.assetCount === 1 ? '' : 's'} · ${state.info.warm ? 'warm' : 'warming'}`
            : 'Not connected',
          enabled: false,
        },
      ],
    },
    {
      label: 'View',
      submenu: [
        { role: 'reload' },
        ...(DEV ? [{ role: 'toggleDevTools' }] : []),
        { type: 'separator' },
        { role: 'resetZoom' },
        { role: 'zoomIn' },
        { role: 'zoomOut' },
        { type: 'separator' },
        { role: 'togglefullscreen' },
      ],
    },
  ]);
}

function refreshMenu() {
  Menu.setApplicationMenu(buildMenu());
}

function createSetupWindow(error = '') {
  if (setupWindow) {
    setupWindow.show();
    setupWindow.focus();
    if (error) setupWindow.webContents.send('icarus:setup-error', error);
    return setupWindow;
  }

  setupWindow = new BrowserWindow({
    width: 900,
    height: 720,
    minWidth: 720,
    minHeight: 620,
    show: false,
    title: 'ICARUS · Connect',
    backgroundColor: '#07090f',
    icon: path.join(__dirname, '..', 'assets', 'icon.png'),
    webPreferences: {
      preload: path.join(__dirname, 'preload.js'),
      contextIsolation: true,
      nodeIntegration: false,
      sandbox: true,
      spellcheck: false,
    },
  });

  setupWindow.loadFile(path.join(__dirname, 'setup.html'));
  setupWindow.once('ready-to-show', () => setupWindow.show());
  setupWindow.on('closed', () => {
    setupWindow = null;
    if (!dashboardWindow && !quitting) app.quit();
  });
  if (error) {
    setupWindow.webContents.once('did-finish-load', () => {
      setupWindow.webContents.send('icarus:setup-error', error);
    });
  }
  return setupWindow;
}

function createDashboardWindow() {
  if (dashboardWindow) {
    dashboardWindow.show();
    dashboardWindow.focus();
    return dashboardWindow;
  }
  if (!state.baseUrl || !state.token) {
    createSetupWindow('Connect to an engine before opening the dashboard.');
    return null;
  }

  const dashboardSession = session.fromPartition(DASHBOARD_PARTITION);
  dashboardSession.setPermissionRequestHandler((_contents, _permission, callback) => callback(false));
  dashboardSession.setPermissionCheckHandler(() => false);

  dashboardWindow = new BrowserWindow({
    width: 1500,
    height: 950,
    minWidth: 980,
    minHeight: 640,
    show: false,
    title: APP_NAME,
    backgroundColor: '#0d0d0d',
    icon: path.join(__dirname, '..', 'assets', 'icon.png'),
    webPreferences: {
      preload: path.join(__dirname, 'preload.js'),
      contextIsolation: true,
      nodeIntegration: false,
      sandbox: true,
      spellcheck: false,
      partition: DASHBOARD_PARTITION,
    },
  });

  dashboardWindow.once('ready-to-show', () => {
    dashboardWindow.show();
    if (setupWindow) setupWindow.close();
  });
  dashboardWindow.on('closed', () => {
    dashboardWindow = null;
  });
  dashboardWindow.on('unresponsive', () => {
    void dialog.showMessageBox(dashboardWindow, {
      type: 'warning',
      title: 'ICARUS Desktop',
      message: 'The dashboard is not responding.',
      detail: 'Wait a moment, or reconnect from the Connection menu.',
      buttons: ['Keep waiting', 'Reconnect'],
      defaultId: 0,
      cancelId: 0,
    }).then((result) => {
      if (result.response === 1 && dashboardWindow) dashboardWindow.reload();
    });
  });
  dashboardWindow.webContents.on('did-fail-load', (_event, code, description, _url, isMainFrame) => {
    if (!isMainFrame || code === -3) return;
    const failed = dashboardWindow;
    createSetupWindow(`The engine page could not be loaded: ${description || 'unknown error'}.`);
    dashboardWindow = null;
    if (failed && !failed.isDestroyed()) failed.destroy();
  });

  void dashboardWindow.loadURL(state.baseUrl + '/');
  return dashboardWindow;
}

async function connect({ baseUrl, token }) {
  let normalized;
  try {
    normalized = normalizeEngineUrl(baseUrl);
  } catch (error) {
    return { ok: false, error: error.message };
  }

  let candidate = typeof token === 'string' ? token.trim() : '';
  if (!candidate) candidate = state.savedToken;
  if (!candidate) return { ok: false, error: 'Enter the owner or viewer access token.' };

  let info;
  try {
    info = await verifyEngineConnection(normalized, candidate);
  } catch (error) {
    return { ok: false, error: error.message || String(error) };
  }

  const saved = writeSettings(normalized, candidate);
  state.baseUrl = normalized;
  state.token = candidate;
  state.savedToken = saved.persisted ? candidate : '';
  state.warning = saved.warning;
  state.info = info;
  refreshMenu();
  createDashboardWindow();
  return {
    ok: true,
    role: info.role,
    warm: info.warm,
    assetCount: info.assetCount,
    warning: saved.warning,
  };
}

async function disconnect() {
  state.token = '';
  state.savedToken = '';
  state.info = null;
  state.warning = '';
  try {
    fs.rmSync(settingsPath(), { force: true });
  } catch {
    /* best effort */
  }
  try {
    await session.fromPartition(DASHBOARD_PARTITION).clearStorageData();
  } catch {
    /* best effort */
  }
  // Create the setup window before destroying the last window so the
  // window-all-closed path cannot quit the app during a connection switch.
  createSetupWindow();
  if (dashboardWindow && !dashboardWindow.isDestroyed()) dashboardWindow.destroy();
  dashboardWindow = null;
  refreshMenu();
}

function installSecurityPolicy() {
  app.on('web-contents-created', (_event, contents) => {
    contents.on('will-attach-webview', (event) => event.preventDefault());
    contents.setWindowOpenHandler(({ url }) => {
      if (isExternalWebUrl(url)) void shell.openExternal(url);
      return { action: 'deny' };
    });
    const guardNavigation = (event, url) => {
      const current = contents.getURL();
      if (current.startsWith('file:')) {
        if (url === current) return;
        event.preventDefault();
        return;
      }
      if (!isAllowedNavigation(url, state.baseUrl)) {
        event.preventDefault();
        if (isExternalWebUrl(url)) void shell.openExternal(url);
      }
    };
    contents.on('will-navigate', guardNavigation);
    contents.on('will-redirect', guardNavigation);
  });
}

ipcMain.handle('icarus:defaults', () => ({
  baseUrl: state.baseUrl || DEFAULT_ENGINE_URL,
  hasSavedToken: Boolean(state.savedToken),
  warning: state.warning,
  secureStore: secureStoreAvailable(),
}));

ipcMain.handle('icarus:connect', (_event, payload) => {
  const values = payload && typeof payload === 'object' ? payload : {};
  return connect({ baseUrl: values.baseUrl, token: values.token });
});

ipcMain.on('icarus:quit', () => app.quit());

ipcMain.on('icarus:bootstrap', (event) => {
  if (!state.token) {
    event.returnValue = null;
    return;
  }
  event.returnValue = { baseUrl: state.baseUrl, token: state.token };
});

app.on('before-quit', () => {
  quitting = true;
});

app.on('window-all-closed', () => {
  if (process.platform !== 'darwin') app.quit();
});

app.on('activate', () => {
  if (dashboardWindow) {
    dashboardWindow.show();
    return;
  }
  if (!setupWindow) createSetupWindow();
});

async function boot() {
  app.setAppUserModelId('com.reppiks490.icarus.desktop');
  installSecurityPolicy();

  const saved = readSettings();
  state.baseUrl = saved.baseUrl;
  state.token = saved.token;
  state.savedToken = saved.token;
  state.warning = saved.warning;
  refreshMenu();

  if (!state.baseUrl || !state.token) {
    createSetupWindow(saved.warning);
    return;
  }

  try {
    state.info = await verifyEngineConnection(state.baseUrl, state.token);
    refreshMenu();
    createDashboardWindow();
  } catch (error) {
    state.warning = error && error.message ? String(error.message) : 'The saved engine could not be reached.';
    createSetupWindow(state.warning);
  }
}

app.whenReady().then(boot).catch((error) => {
  void dialog.showErrorBox('ICARUS Desktop could not start', error && error.message ? error.message : String(error));
  app.quit();
});
