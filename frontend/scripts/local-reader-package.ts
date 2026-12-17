import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { zipSync } from 'fflate';
import type { Plugin } from 'vite';

const packageName = 'assets/local-article-reader.zip';
export function zipReader(root: string, mode: 'production' | 'dev' | 'preview-18486', previewPort = 18486) {
  const files = ['manifest.json', 'bridge.js', 'reader.js', 'worker.js', 'connect.html', 'connect.js'];
  files.push('icon16.png', 'icon32.png', 'icon48.png', 'icon128.png');
  const entries = Object.fromEntries(files.map(name => [
    name, readFileSync(resolve(root, '..', 'extensions', 'local-reader', name)),
  ]));
  function restrictWorkbench(origins: string[]) {
    if (!origins.length) throw new Error('Missing workbench origin');
    for (const file of ['bridge.js', 'worker.js']) {
      const source = entries[file].toString('utf8');
      const marker = /\/\* workbench-origins \*\/\s*\[[^\[\]]+\]/g;
      if (source.match(marker)?.length !== 1) throw new Error('Missing origin list in ' + file);
      entries[file] = Buffer.from(source.replace(marker, JSON.stringify(origins)));
    }
  }
  if (mode === 'production') {
    const manifest = JSON.parse(entries['manifest.json'].toString('utf8'));
    const httpsOnly = (site: string) => site.startsWith('https://');
    manifest.host_permissions = manifest.host_permissions.filter(httpsOnly);
    for (const script of manifest.content_scripts) script.matches = script.matches.filter(httpsOnly);
    const sites: string[] = manifest.content_scripts.flatMap((script: { matches: string[] }) => script.matches);
    if (sites.some(site => site !== 'https://yanluai.cn/*')) throw new Error('Unexpected production origin');
    restrictWorkbench(sites.map(site => new URL(site).origin));
    entries['manifest.json'] = Buffer.from(JSON.stringify(manifest, null, 2));
  } else if (mode === 'preview-18486') {
    // Chromium match patterns cannot pin a port. Restrict both JS checks as well.
    if (!Number.isInteger(previewPort) || previewPort < 1024 || previewPort > 65535) {
      throw new Error('Invalid local preview port');
    }
    const origin = 'http://127.0.0.1:' + previewPort;
    const loopback = 'http://127.0.0.1/*';
    const manifest = JSON.parse(entries['manifest.json'].toString('utf8'));
    const workbench = new Set(manifest.content_scripts.flatMap((script: { matches: string[] }) => script.matches));
    manifest.name += '（本地体验 ' + previewPort + '）';
    manifest.host_permissions = [
      loopback, ...manifest.host_permissions.filter((site: string) => !workbench.has(site) && site.startsWith('https://')),
    ];
    for (const script of manifest.content_scripts) {
      script.matches = [loopback];
      script.include_globs = [origin + '/*'];
    }
    entries['manifest.json'] = Buffer.from(JSON.stringify(manifest, null, 2));
    restrictWorkbench([origin]);
  }
  return zipSync(entries, { level: 6 });
}

export function localReaderPackage(): Plugin {
  let root = '';
  return {
    configResolved(config) { root = config.root; },
    name: 'local-article-reader',
    generateBundle() {
      this.emitFile({ type: 'asset', fileName: packageName, source: zipReader(root, 'production') });
    },
    configureServer(server) {
      server.middlewares.use('/' + packageName, (_request, response) => {
        response.setHeader('Content-Type', 'application/zip');
        response.end(zipReader(root, 'dev'));
      });
    },
  };
}
