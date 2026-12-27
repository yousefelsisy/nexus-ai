import { describe, it, beforeEach, afterEach, mock } from 'node:test';
import assert from 'node:assert/strict';
import { choosePort, findFreePort, waitForHealth, resolveSidecarPath, buildBackendEnv, isBackendUrl, titleBarTheme } from '../src/lib.js';
import fs from 'fs';
import net from 'net';
import path from 'path';

describe('lib.js helpers', () => {
  describe('findFreePort', () => {
    it('should return a valid port number', async () => {
      const port = await findFreePort();
      assert.ok(Number.isInteger(port));
      assert.ok(port > 0 && port < 65536);
    });

    it('should return different ports on subsequent calls', async () => {
      const port1 = await findFreePort();
      const port2 = await findFreePort();
      assert.notEqual(port1, port2);
    });
  });

  describe('waitForHealth', () => {
    it('should reject on timeout', async () => {
      const invalidUrl = 'http://127.0.0.1:9999/health';
      await assert.rejects(
        waitForHealth(invalidUrl, 500),
        /Health check timeout/
      );
    });
  });

  describe('resolveSidecarPath', () => {
    it('should return correct path for win32', () => {
      const result = resolveSidecarPath('/app/resources', true, 'win32');
      assert.equal(result, path.join('/app/resources', 'sidecar', 'nexus-backend.exe'));
    });

    it('should return correct path for linux', () => {
      const result = resolveSidecarPath('/app/resources', true, 'linux');
      assert.equal(result, path.join('/app/resources', 'sidecar', 'nexus-backend'));
    });

    it('should return correct path for darwin', () => {
      const result = resolveSidecarPath('/app/resources', true, 'darwin');
      assert.equal(result, path.join('/app/resources', 'sidecar', 'nexus-backend'));
    });

    it('should handle unpackaged paths', () => {
      const result = resolveSidecarPath('/app', false, 'linux');
      assert.equal(result, path.join('/app', 'sidecar', 'nexus-backend'));
    });
  });

  describe('buildBackendEnv', () => {
    it('should set HOST to 127.0.0.1 by default', () => {
      const env = buildBackendEnv({
        dataDir: '/data',
        frontendDist: '/dist',
        port: 8080,
        lan: false
      });
      assert.equal(env.NEXUS_HOST, '127.0.0.1');
      assert.equal(env.NEXUS_LAN, '0');
    });

    it('should set HOST to 0.0.0.0 when lan is true', () => {
      const env = buildBackendEnv({
        dataDir: '/data',
        frontendDist: '/dist',
        port: 8080,
        lan: true
      });
      assert.equal(env.NEXUS_HOST, '0.0.0.0');
      assert.equal(env.NEXUS_LAN, '1');
    });

    it('should include all required env vars', () => {
      const env = buildBackendEnv({
        dataDir: '/custom/data',
        frontendDist: '/custom/dist',
        port: 3000,
        lan: false
      });
      assert.equal(env.NEXUS_DATA_DIR, '/custom/data');
      assert.equal(env.NEXUS_FRONTEND_DIST, '/custom/dist');
      assert.equal(env.NEXUS_PORT, '3000');
      assert.equal(env.NEXUS_HOST, '127.0.0.1');
      assert.equal(env.NEXUS_LAN, '0');
    });
  });
});
describe('choosePort', () => {
  it('defaults to 8000 when free or falls back', async () => {
    const p = await choosePort(undefined);
    assert.ok(Number.isInteger(p) && p > 0);
  });
  it('honours NEXUS_PORT when free', async () => {
    const free = await findFreePort();
    assert.equal(await choosePort(String(free)), free);
  });
  it('falls back only when the preferred port is taken', async () => {
    const server = net.createServer();
    await new Promise(resolve => server.listen(0, '0.0.0.0', resolve));
    try {
      const taken = server.address().port;
      const chosen = await choosePort(String(taken));
      assert.notEqual(chosen, taken);
      assert.ok(Number.isInteger(chosen) && chosen > 0 && chosen < 65536);
    } finally {
      await new Promise(resolve => server.close(resolve));
    }
  });
  it('treats an invalid NEXUS_PORT as the 8000 default', async () => {
    for (const invalid of ['abc', '0', '-1', '65536', '8000.5']) {
      const chosen = await choosePort(invalid);
      assert.ok(Number.isInteger(chosen) && chosen > 0 && chosen < 65536);
    }
  });
});
describe('application menu bar', () => {
  it('is removed entirely while the tray menu stays', () => {
    const main = fs.readFileSync(new URL('../src/main.js', import.meta.url), 'utf8');
    assert.match(main, /Menu\.setApplicationMenu\(null\)/);
    assert.match(main, /autoHideMenuBar: true/);
    assert.match(main, /setMenuBarVisibility\(false\)/);
    // Tray context menu is separate and must keep working.
    assert.match(main, /tray\.setContextMenu\(contextMenu\)/);
  });
});
describe('isBackendUrl', () => {
  it('accepts only the exact backend origin', () => {
    assert.equal(isBackendUrl('http://127.0.0.1:8000/', 8000), true);
    assert.equal(isBackendUrl('http://127.0.0.1:8000/?view=pair', 8000), true);
    // Userinfo bypass: host is evil.example, not 127.0.0.1.
    assert.equal(isBackendUrl('http://127.0.0.1:8000@evil.example/', 8000), false);
    assert.equal(isBackendUrl('http://127.0.0.1:9999/', 8000), false);
    assert.equal(isBackendUrl('https://127.0.0.1:8000/', 8000), false);
    assert.equal(isBackendUrl('http://localhost:8000/', 8000), false);
    assert.equal(isBackendUrl('not a url', 8000), false);
  });
});

describe('titleBarTheme', () => {
  it('matches the warm light/dark surface tokens and falls back to light', () => {
    assert.deepEqual(titleBarTheme('light'), { color: '#ffffff', symbolColor: '#221d15', height: 44 });
    assert.deepEqual(titleBarTheme('dark'), { color: '#2a2119', symbolColor: '#f4ecdb', height: 44 });
    assert.deepEqual(titleBarTheme('bogus'), titleBarTheme('light'));
    const main = fs.readFileSync(new URL('../src/main.js', import.meta.url), 'utf8');
    assert.match(main, /titleBarOverlay: titleBarTheme\('light'\)/);
    assert.match(main, /setTitleBarOverlay\(titleBarTheme\(theme\)\)/);
  });
});
