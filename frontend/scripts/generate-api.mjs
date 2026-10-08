import { execFileSync } from 'node:child_process';
import { readFile, writeFile } from 'node:fs/promises';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import openapiTS, { astToString } from 'openapi-typescript';

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '../..');
const python = process.env.BAOYAN_PYTHON || path.join(root, 'backend/.venv/bin/python');
const source = `
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from baoyan.modules.xiaohongshu.api import create_app
from baoyan.modules.xiaohongshu.settings import Settings
with TemporaryDirectory() as folder:
    app = create_app(Settings(Path(folder), 'synthetic-openapi-generation-key'), enqueue=lambda _: None)
    print(json.dumps(app.openapi(), ensure_ascii=False))
`;
const schema = JSON.parse(execFileSync(python, ['-c', source], {
  cwd: root,
  env: { ...process.env, PYTHONPATH: path.join(root, 'backend/src') },
  encoding: 'utf8', maxBuffer: 8 * 1024 * 1024,
}));
const output = '// Generated from the actual Python API. Run npm run api:generate; do not edit.\n'
  + astToString(await openapiTS(schema, { alphabetize: true }));
const target = path.join(root, 'frontend/src/modules/xiaohongshu/api.generated.ts');
if (process.argv.includes('--check')) {
  if (await readFile(target, 'utf8') !== output) {
    process.stderr.write('API types are out of date. Run npm run api:generate.\n');
    process.exitCode = 1;
  } else console.log('API types match the Python API.');
} else {
  await writeFile(target, output);
  console.log('Generated frontend API types.');
}
