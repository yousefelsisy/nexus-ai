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