import { describe, it, beforeEach, afterEach, mock } from 'node:test';
import assert from 'node:assert/strict';
import { choosePort, findFreePort, waitForHealth, resolveSidecarPath, buildBackendEnv } from '../src/lib.js';
import fs from 'fs';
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
});
