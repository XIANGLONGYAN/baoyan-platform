import { mkdirSync, writeFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { zipReader } from './local-reader-package.ts';

const root = resolve(import.meta.dirname, '..');
const output = resolve(root, '../var/reader-preview-18486/assets');
mkdirSync(output, { recursive: true });
writeFileSync(resolve(output, 'local-article-reader.zip'), zipReader(root, 'preview-18486'));
