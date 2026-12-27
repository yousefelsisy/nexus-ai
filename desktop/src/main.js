import { app, BrowserWindow, Tray, Menu, nativeImage, ipcMain, dialog } from 'electron';
import { join } from 'path';
import { spawn } from 'child_process';
import fs from 'fs';
import { fileURLToPath } from 'url';
import { dirname } from 'path';
const __dirname = dirname(fileURLToPath(import.meta.url));
import { choosePort, waitForHealth, resolveSidecarPath, buildBackendEnv, isBackendUrl, titleBarTheme } from './lib.js';

let mainWindow = null;
let tray = null;
let backendProcess = null;
let backendPort = null;
let isQuitting = false;
// Background running: close window -> tray, backend+queue keep running.
// Only explicit Quit (tray) stops everything. Settings persisted in userData.
let settings = { closeToTray: true, startOnLogin: false };
function settingsPath(){ return join(app.getPath('userData'), 'settings.json'); }
function loadSettings(){ try { settings = { ...settings, ...JSON.parse(fs.readFileSync(settingsPath(),'utf8')) }; } catch {} }
function saveSettings(){ try { fs.writeFileSync(settingsPath(), JSON.stringify(settings,null,2)); } catch {}
  try { app.setLoginItemSettings({ openAtLogin: !!settings.startOnLogin }); } catch {} }

const gotTheLock = app.requestSingleInstanceLock();

if (!gotTheLock) {
  app.quit();
} else {
  app.on('second-instance', () => {
    if (mainWindow) {
      if (mainWindow.isMinimized()) mainWindow.restore();
      mainWindow.show(); mainWindow.focus();
    }
  });
}

function createDataDirs() {
  const userDataPath = app.getPath('userData');
  const dataDir = join(userDataPath, 'data');
  const logsDir = join(userDataPath, 'logs');
  fs.mkdirSync(join(userDataPath, 'tmp'), { recursive: true });

  if (!fs.existsSync(dataDir)) {
    fs.mkdirSync(dataDir, { recursive: true });
  }
  if (!fs.existsSync(logsDir)) {
    fs.mkdirSync(logsDir, { recursive: true });
  }

  return { dataDir, logsDir };
}

function getSidecarPath() {
  const isPackaged = app.isPackaged;
  const resourcesPath = isPackaged
    ? process.resourcesPath
    : join(__dirname, '..');
  const platform = process.platform;

  return resolveSidecarPath(resourcesPath, isPackaged, platform);
}

function spawnBackend(dataDir, frontendDist) {
  return new Promise((resolve, reject) => {
    const sidecarPath = getSidecarPath();

    if (!fs.existsSync(sidecarPath)) {
      reject(new Error(`Sidecar not found at ${sidecarPath}`));
      return;
    }

    const lan = process.env.NEXUS_LAN === '1';

    choosePort(process.env.NEXUS_PORT).then(port => {
      console.log(`NEXUS backend port: ${port} (host: ${lan ? '0.0.0.0' : '127.0.0.1'})`);
      backendPort = port;

      const env = buildBackendEnv({
        dataDir,
        frontendDist,
        port,
        lan
      });

      const logFile = join(app.getPath('userData'), 'logs', 'backend.log');
      const logStream = fs.createWriteStream(logFile, { flags: 'a' });

      backendProcess = spawn(sidecarPath, [], {
        env: {
          // Allowlisted parent env only: shell secrets must not leak
          // into the backend that AI tools run under.
          PATH: process.env.PATH, HOME: process.env.HOME, USERPROFILE: process.env.USERPROFILE,
          SystemRoot: process.env.SystemRoot, LANG: process.env.LANG,
          ...env, TMPDIR: join(app.getPath('userData'), 'tmp'), TEMP: join(app.getPath('userData'), 'tmp'), TMP: join(app.getPath('userData'), 'tmp') },
        stdio: ['ignore', 'pipe', 'pipe'],
        detached: false
      });

      let healthCheckStarted = false;
      const startHealthCheck = (actualPort) => {
        if (healthCheckStarted) return;
        healthCheckStarted = true;
        backendPort = actualPort;
        if (actualPort !== port) {
          console.log(`NEXUS backend port: ${actualPort} (fallback; ${port} was taken)`);
        }
        waitForHealth(`http://127.0.0.1:${actualPort}/health`, 30000)
          .then(() => resolve(actualPort))
          .catch(reject);
      };
      // If the sidecar never announces a port, probe the chosen one so
      // startup still fails with the health-check timeout, not a hang.
      const readyFallback = setTimeout(() => startHealthCheck(port), 30000);
      readyFallback.unref?.();

      let stdoutBuffer = '';
      backendProcess.stdout.on('data', (data) => {
        const output = data.toString();
        logStream.write(`[stdout] ${output}`);
        // READY is printed before uvicorn binds; only health check resolves.
        // Follow the announced port: if the preferred port was taken in
        // the race after choosePort(), the sidecar falls back and the
        // shell must health-check (and open) that actual port.
        stdoutBuffer += output;
        const match = stdoutBuffer.match(/NEXUS_BACKEND_READY (?:host=\S+ )?port=(\d+)/);
        if (match) {
          clearTimeout(readyFallback);
          startHealthCheck(parseInt(match[1], 10));
        }
        if (stdoutBuffer.length > 8192) stdoutBuffer = stdoutBuffer.slice(-4096);
      });

      backendProcess.stderr.on('data', (data) => {
        logStream.write(`[stderr] ${data.toString()}`);
      });

      backendProcess.on('error', (err) => {
        logStream.write(`[error] ${err.message}\n`);
        reject(err);
      });

      backendProcess.on('close', (code) => {
        logStream.write(`[close] exit code ${code}\n`);
        logStream.end();
        if (!isQuitting && mainWindow) {
          dialog.showErrorBox('Backend stopped', 'The backend process exited unexpectedly.');
        }
      });

    }).catch(reject);
  });
}

function createWindow() {
  mainWindow = new BrowserWindow({
    width: 1280,
    height: 800,
    title: 'NEXUS AI',
    backgroundColor: '#f7f4ee',
    // Themed title bar: window controls sit on the app surface color
    // and follow the in-app light/dark choice (renderer IPC below).
    // macOS keeps its traffic lights inset instead of an overlay.
    ...(process.platform === 'darwin'
      ? { titleBarStyle: 'hiddenInset', trafficLightPosition: { x: 14, y: 14 } }
      : { titleBarStyle: 'hidden', titleBarOverlay: titleBarTheme('light') }),
    // No File/Edit/View menu bar: the app UI carries every action,
    // and keyboard shortcuts are handled by the renderer itself.
    autoHideMenuBar: true,
    webPreferences: {
      nodeIntegration: false,
      contextIsolation: true,
      sandbox: true,
      preload: join(__dirname, 'preload.cjs')
    },
    show: false
  });
  mainWindow.setMenuBarVisibility(false);
  ipcMain.removeHandler('nexus:set-title-bar-theme');
  ipcMain.handle('nexus:set-title-bar-theme', (event, theme) => {
    if (!mainWindow || event.sender !== mainWindow.webContents) return false;
    if (theme !== 'light' && theme !== 'dark') return false;
    try {
      mainWindow.setBackgroundColor(theme === 'dark' ? '#1d1712' : '#f7f4ee');
      if (process.platform !== 'darwin') {
        mainWindow.setTitleBarOverlay(titleBarTheme(theme));
      }
      return true;
    } catch { return false; }
  });

  // The window may only ever show the local backend UI.
  mainWindow.webContents.on('will-navigate', (event, url) => {
    if (!isBackendUrl(url, backendPort)) event.preventDefault();
  });
  mainWindow.webContents.setWindowOpenHandler(() => ({ action: 'deny' }));
  mainWindow.webContents.session.setPermissionRequestHandler((_wc, _perm, cb) => cb(false));

  mainWindow.once('ready-to-show', () => {
    mainWindow.show();
  });

  mainWindow.on('close', (event) => {
    if (!isQuitting && settings.closeToTray) {
      event.preventDefault();
      mainWindow.hide(); // backend + tasks keep running in background
    }
  });

  mainWindow.on('closed', () => {
    mainWindow = null;
  });

  return mainWindow;
}

function createTray() {
  const iconPath = join(__dirname, '..', 'build', 'icon.png');
  let icon;

  try {
    icon = nativeImage.createFromPath(iconPath);
    if (icon.isEmpty()) {
      throw new Error('Icon is empty');
    }
  } catch {
    icon = nativeImage.createEmpty();
    icon.resize({ width: 16, height: 16 });
  }

  tray = new Tray(icon.resize({ width: 16, height: 16 }));

  const rebuildMenu = () => Menu.buildFromTemplate([
    { label: 'Open NEXUS AI', click: () => { if (mainWindow) { mainWindow.show(); mainWindow.focus(); } } },
    { label: backendProcess ? `Running in background (port ${backendPort})` : 'Backend stopped', enabled: false },
    { label: 'Pair a phone', click: () => { if (mainWindow) { mainWindow.show(); mainWindow.focus(); mainWindow.loadURL(`http://127.0.0.1:${backendPort}/?view=pair`); } } },
    { type: 'separator' },
    { label: 'Close to tray and keep working', type: 'checkbox', checked: settings.closeToTray,
      click: (i) => { settings.closeToTray = i.checked; saveSettings(); } },
    { label: 'Start on login', type: 'checkbox', checked: settings.startOnLogin,
      click: (i) => { settings.startOnLogin = i.checked; saveSettings(); } },
    { type: 'separator' },
    { label: 'Quit NEXUS AI', click: () => { isQuitting = true; app.quit(); } }
  ]);
  const contextMenu = rebuildMenu();

  tray.setToolTip('NEXUS AI');
  tray.setContextMenu(contextMenu);

  tray.on('double-click', () => {
    if (mainWindow) {
      mainWindow.show();
      mainWindow.focus();
    }
  });
}

async function initAutoUpdater() {
  if (!process.env.NEXUS_UPDATE_URL || !process.env.NEXUS_UPDATE_URL.startsWith('https://')) {
    console.log('Auto-updater disabled (NEXUS_UPDATE_URL not set)');
    return;
  }

  try {
    const { autoUpdater } = await import('electron-updater');
    autoUpdater.setFeedURL({ provider: 'generic', url: process.env.NEXUS_UPDATE_URL });
    autoUpdater.autoDownload = false;
    autoUpdater.checkForUpdatesAndNotify();
  } catch (err) {
    console.error('Failed to initialize auto-updater:', err);
  }
}

async function startup() {
  // Remove Electron's default File/Edit/View application menu entirely.
  // The tray context menu is separate (Menu.buildFromTemplate in
  // createTray) and renderer keyboard shortcuts keep working.
  Menu.setApplicationMenu(null);
  loadSettings(); saveSettings();
  const { dataDir, logsDir } = createDataDirs();
  const frontendDist = app.isPackaged ? join(process.resourcesPath, 'frontend-dist') : join(__dirname, '..', '..', 'frontend', 'dist');

  try {
    await spawnBackend(dataDir, frontendDist);
  } catch (err) {
    console.error('Failed to start backend:', err);
    dialog.showErrorBox('Startup failed', `Could not start backend: ${err.message}`);
    app.quit();
    return;
  }

  createWindow();
  createTray();
  await initAutoUpdater();

  const url = `http://127.0.0.1:${backendPort}/`;
  mainWindow.webContents.on('console-message', (e, level, message) => console.log('[renderer]', level, message));
  mainWindow.webContents.on('did-finish-load', () => console.log('[renderer] did-finish-load', mainWindow.webContents.getURL()));
  mainWindow.webContents.on('did-fail-load', (e, code, desc) => console.error('[renderer] did-fail-load', code, desc));
  mainWindow.loadURL(url).catch(err => {
    console.error('Failed to load frontend:', err);
  });
}

app.whenReady().then(startup);

app.on('window-all-closed', () => {
  // Keep running in tray/background; only explicit Quit stops the app.
  if (!settings.closeToTray && process.platform !== 'darwin') app.quit();
});

app.on('activate', () => {
  if (mainWindow === null) {
    startup();
  } else {
    mainWindow.show();
  }
});

app.on('before-quit', () => {
  isQuitting = true;
  if (backendProcess) {
    backendProcess.kill('SIGTERM');
    backendProcess = null;
  }
});

app.on('will-quit', () => {
  if (tray) {
    tray.destroy();
  }
});