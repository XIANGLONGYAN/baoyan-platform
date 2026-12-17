import { mkdirSync, writeFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { zipReader } from './local-reader-package.ts';

const root = resolve(import.meta.dirname, '..');
const port = Number(process.argv[2] ?? 18486);
const archive = zipReader(root, 'preview-18486', port);
const output = resolve(root, '../var/reader-preview-' + port + '/assets');
mkdirSync(output, { recursive: true });
writeFileSync(resolve(output, 'local-article-reader.zip'), archive);
