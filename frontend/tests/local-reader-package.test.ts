import assert from 'node:assert/strict';
import { resolve } from 'node:path';
import test from 'node:test';
import { strFromU8, unzipSync } from 'fflate';
import { zipReader } from '../scripts/local-reader-package.ts';

const root = resolve(import.meta.dirname, '..');

function checkOrigin(archive: Uint8Array, origin: string) {
  const files = unzipSync(archive);
  const manifest = JSON.parse(strFromU8(files['manifest.json']));
  assert.ok(manifest.content_scripts.length);
  for (const script of manifest.content_scripts) {
    assert.deepEqual(script.include_globs ?? script.matches, [origin + '/*']);
  }
  for (const file of ['bridge.js', 'worker.js']) {
    const match = strFromU8(files[file]).match(/const origins = (?:new Set\()?(\[[^\]]+\])/);
    assert.ok(match, file);
    assert.deepEqual(JSON.parse(match[1]), [origin]);
  }
  return manifest;
}

test('release reader only connects to the deployed workbench', () => {
  const manifest = checkOrigin(zipReader(root, 'production'), 'https://yanluai.cn');
  assert.ok(manifest.host_permissions.every((site: string) => site.startsWith('https://')));
});

test('preview reader targets exactly the selected port, including the default', () => {
  for (const port of [undefined, 18539, 65535]) {
    const manifest = checkOrigin(zipReader(root, 'preview-18486', port), 'http://127.0.0.1:' + (port ?? 18486));
    assert.ok(!manifest.host_permissions.includes('https://yanluai.cn/*'));
  }
});

test('invalid preview ports cannot silently fall back to a different workbench', () => {
  for (const port of [0, 1023, 65536, NaN, 18539.5]) {
    assert.throws(() => zipReader(root, 'preview-18486', port), /Invalid local preview port/);
  }
});
