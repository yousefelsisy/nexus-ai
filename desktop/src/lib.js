import net from 'net';
import fs from 'fs';
import path from 'path';
import { fileURLToPath } from 'url';

const __dirname = path.dirname(fileURLToPath(import.meta.url));

export function findFreePort() {
  return new Promise((resolve, reject) => {
    const server = net.createServer();
    server.unref();
    server.on('error', reject);
    server.listen(0, () => {
      const port = server.address().port;
      server.close(() => resolve(port));
    });
  });
}

export function waitForHealth(url, timeoutMs = 30000) {
  const start = Date.now();
  return new Promise((resolve, reject) => {
    const attempt = () => {
      fetch(url)
        .then(res => {
          if (res.ok) {
            resolve();
          } else {
            scheduleRetry();
          }
        })
        .catch(() => scheduleRetry());
    };

    const scheduleRetry = () => {
      if (Date.now() - start >= timeoutMs) {
        reject(new Error(`Health check timeout after ${timeoutMs}ms`));
        return;
      }
      setTimeout(attempt, 500);
    };

    attempt();
  });
}

export function resolveSidecarPath(resourcesPath, isPackaged, platform) {
  const binaryName = platform === 'win32' ? 'nexus-backend.exe' : 'nexus-backend';
  if (isPackaged) {
    return path.join(resourcesPath, 'sidecar', binaryName);
  }
  return path.join(resourcesPath, 'sidecar', binaryName);
}

export function buildBackendEnv({ dataDir, frontendDist, port, lan }) {
  const host = lan ? '0.0.0.0' : '127.0.0.1';
  return {
    NEXUS_DATA_DIR: dataDir,
    NEXUS_FRONTEND_DIST: frontendDist,
    NEXUS_PORT: String(port),
    NEXUS_HOST: host,
    NEXUS_LAN: lan ? '1' : '0'
  };
}
// The window may only ever show the local backend UI. Parse the URL
// and compare host+port exactly: a string prefix check is bypassed by
// http://127.0.0.1:8000@evil.example/ (userinfo, host is evil.example).
export function isBackendUrl(url, backendPort) {
  try {
    const parsed = new URL(url);
    return parsed.protocol === 'http:'
      && parsed.hostname === '127.0.0.1'
      && parsed.port === String(backendPort)
      && !parsed.username && !parsed.password;
  } catch {
    return false;
  }
}

export function tryPort(port, host = '0.0.0.0') {
  return new Promise(resolve => {
    const server = net.createServer();
    server.unref();
    server.on('error', () => resolve(false));
    try {
      server.listen(port, host, () => server.close(() => resolve(true)));
    } catch {
      resolve(false);
    }
  });
}

// Stable port so a paired phone's saved address survives restarts:
// NEXUS_PORT if set, else 8000, free port only if that is taken.
export async function choosePort(envPort) {
  const parsed = Number(envPort);
  const preferred = Number.isInteger(parsed) && parsed >= 1 && parsed <= 65535
    ? parsed
    : 8000;
  if (await tryPort(preferred)) return preferred;
  return findFreePort();
}

// Title-bar overlay colors match the warm frontend theme tokens
// (--surface / --text in frontend/src/App.css). Unknown input falls
// back to light so a bad IPC payload can never blank the controls.
export function titleBarTheme(theme) {
  return theme === 'dark'
    ? { color: '#2a2119', symbolColor: '#f4ecdb', height: 44 }
    : { color: '#ffffff', symbolColor: '#221d15', height: 44 };
}
