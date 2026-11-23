import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { zipSync } from 'fflate';
import type { Plugin } from 'vite';

const packageName = 'assets/local-article-reader.zip';
function zipReader(root: string, production: boolean) {
  const files = ['manifest.json', 'bridge.js', 'reader.js', 'worker.js'];
  const entries = Object.fromEntries(files.map(name => [
    name, readFileSync(resolve(root, '..', 'extensions', 'local-reader', name)),
  ]));
  if (production) {
    const manifest = JSON.parse(entries['manifest.json'].toString('utf8'));
    const httpsOnly = (site: string) => site.startsWith('https://');
    manifest.host_permissions = manifest.host_permissions.filter(httpsOnly);
    for (const script of manifest.content_scripts) script.matches = script.matches.filter(httpsOnly);
    entries['manifest.json'] = Buffer.from(JSON.stringify(manifest, null, 2));
  }
  return zipSync(entries, { level: 6 });
}

export function localReaderPackage(): Plugin {
  let root = '';
  return {
    configResolved(config) { root = config.root; },
    name: 'local-article-reader',
    generateBundle() {
      this.emitFile({ type: 'asset', fileName: packageName, source: zipReader(root, true) });
    },
    configureServer(server) {
      server.middlewares.use('/' + packageName, (_request, response) => {
        response.setHeader('Content-Type', 'application/zip');
        response.end(zipReader(root, false));
      });
    },
  };
}
