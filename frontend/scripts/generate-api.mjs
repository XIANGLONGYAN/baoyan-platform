import { execFileSync } from 'node:child_process';
import { mkdir, mkdtemp, rm, readFile, writeFile } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import openapiTS, { astToString } from 'openapi-typescript';

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '../..');
const python = process.env.BAOYAN_PYTHON || path.join(root, process.platform === 'win32' ? 'backend/.venv/Scripts/python.exe' : 'backend/.venv/bin/python');
const sources = { 'mentor-library': `
import json
from pathlib import Path
from fastapi import FastAPI
from baoyan.modules.mentor_matching.library.api import create_router
from baoyan.modules.mentor_matching.library.repository import Library
from baoyan.modules.mentor_matching.library.recommendations import Recommendations
from baoyan.modules.profile_intake.store import ProfileStore
app = FastAPI()
app.include_router(create_router(Library(Path('unused')), lambda: 'schema-only', lambda: None, ProfileStore(Path('unused-profile.sqlite3')), Recommendations(Path('unused-jobs.sqlite3')), lambda _: None))
print(json.dumps(app.openapi(), ensure_ascii=False))
`, 'daily-checkin': `
import json
from pathlib import Path
from fastapi import FastAPI
from baoyan.modules.daily_checkin.api import create_router
from baoyan.modules.daily_checkin.store import CheckinStore
app = FastAPI()
app.include_router(create_router(CheckinStore(Path('unused.sqlite3')), lambda: 'schema-only'))
print(json.dumps(app.openapi(), ensure_ascii=False))
`, 'information-search': `
import json
from pathlib import Path
from fastapi import FastAPI
from baoyan.modules.information_search.api import create_router
from baoyan.modules.mentor_matching.discovery import DiscoveryStore
app = FastAPI()
app.include_router(create_router(Path('unused.sqlite3'), DiscoveryStore(Path('unused-discovery.sqlite3')), lambda: 'schema-only', collection_enabled=False))
print(json.dumps(app.openapi(), ensure_ascii=False))
`, 'information-messages': `
import json
from pathlib import Path
from fastapi import FastAPI
from baoyan.modules.message_sources.api import create_router
app = FastAPI()
app.include_router(create_router(Path('unused.sqlite3'), lambda: 'schema-only'))
print(json.dumps(app.openapi(), ensure_ascii=False))
`, 'information-library': `
import json
from pathlib import Path
from fastapi import FastAPI
from baoyan.modules.xiaohongshu.library.api import create_router
from baoyan.modules.xiaohongshu.library.store import LibraryStore
from baoyan.modules.xiaohongshu.store import TaskStore
from baoyan.modules.official_notices.store import NoticeStore
from tempfile import TemporaryDirectory
with TemporaryDirectory() as folder:
    app = FastAPI()
    app.include_router(create_router(LibraryStore(Path(folder)/'library.sqlite3'), TaskStore(Path(folder)/'tasks.sqlite3'), NoticeStore(Path(folder)/'notices.sqlite3'), lambda: 'schema-only'))
    print(json.dumps(app.openapi(), ensure_ascii=False))
`, xiaohongshu: `
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from baoyan.modules.xiaohongshu.api import create_app
from baoyan.modules.xiaohongshu.settings import Settings
with TemporaryDirectory() as folder:
    app = create_app(Settings(Path(folder), 'synthetic-openapi-generation-key'), enqueue=lambda _: None)
    print(json.dumps(app.openapi(), ensure_ascii=False))
`, accounts: `
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from fastapi import FastAPI
from baoyan.accounts import Accounts, AccountSettings
with TemporaryDirectory() as folder:
    accounts = Accounts(AccountSettings(Path(folder)))
    app = FastAPI()
    app.include_router(accounts.router)
    print(json.dumps(app.openapi(), ensure_ascii=False))
`, 'profile-intake': `
import json
from pathlib import Path
from fastapi import FastAPI
from baoyan.modules.profile_intake.api import create_router
from baoyan.modules.profile_intake.store import ProfileStore
app = FastAPI()
app.include_router(create_router(ProfileStore(Path('unused.sqlite3')), lambda: 'schema-only'))
print(json.dumps(app.openapi(), ensure_ascii=False))
`, 'mentor-matching': `
import json
from pathlib import Path
from fastapi import FastAPI
from baoyan.modules.mentor_matching.api import create_router
from baoyan.modules.profile_intake.store import ProfileStore
app = FastAPI()
app.include_router(create_router(ProfileStore(Path('unused.sqlite3')), lambda: 'schema-only', internal_secret=lambda: 'synthetic-schema-only'))
print(json.dumps(app.openapi(), ensure_ascii=False))
`, materials: `
import json
from pathlib import Path
from fastapi import FastAPI
from baoyan.modules.materials.api import create_router
from baoyan.modules.materials.store import MaterialStore
from baoyan.modules.profile_intake.store import ProfileStore
app = FastAPI()
app.include_router(create_router(MaterialStore(Path('unused')), ProfileStore(Path('unused.sqlite3')), lambda: 'schema-only'))
print(json.dumps(app.openapi(), ensure_ascii=False))
`, 'resume-review': `
import json
from pathlib import Path
from fastapi import FastAPI
from baoyan.modules.materials.revision.api import create_router
from baoyan.modules.materials.revision.store import RevisionStore
from baoyan.modules.materials.store import MaterialStore
from baoyan.modules.profile_intake.store import ProfileStore
app = FastAPI()
app.include_router(create_router(RevisionStore(Path('unused.sqlite3')), MaterialStore(Path('unused')), ProfileStore(Path('unused-profile.sqlite3')), lambda: 'schema-only', lambda _: None))
print(json.dumps(app.openapi(), ensure_ascii=False))
`, 'mentor-outreach': `
import json
from pathlib import Path
from fastapi import FastAPI
from baoyan.modules.mentor_matching.outreach.api import create_router
from baoyan.modules.mentor_matching.outreach.store import OutreachStore
from baoyan.modules.mentor_matching.discovery import DiscoveryStore
from baoyan.modules.profile_intake.store import ProfileStore
from baoyan.modules.materials.store import MaterialStore
from baoyan.modules.applications.store import ApplicationStore
app = FastAPI()
app.include_router(create_router(OutreachStore(Path('unused.sqlite3')), DiscoveryStore(Path('unused-discovery.sqlite3')), ProfileStore(Path('unused-profile.sqlite3')), MaterialStore(Path('unused')), ApplicationStore(Path('unused-application.sqlite3')), lambda: 'schema-only', lambda _: None))
print(json.dumps(app.openapi(), ensure_ascii=False))
`, 'mentor-intents': `
import json
from pathlib import Path
from fastapi import FastAPI
from baoyan.modules.mentor_matching.intents.api import create_router
from baoyan.modules.mentor_matching.intents.store import IntentStore
app = FastAPI()
app.include_router(create_router(IntentStore(Path('unused.sqlite3')), None, None, None, None, lambda: 'schema-only', lambda _: None))
print(json.dumps(app.openapi(), ensure_ascii=False))
`, 'mentor-discovery': `
import json
from pathlib import Path
from fastapi import FastAPI
from baoyan.modules.mentor_matching.discovery_api import create_router
from baoyan.modules.mentor_matching.discovery import DiscoveryStore
from baoyan.modules.profile_intake.store import ProfileStore
app = FastAPI()
app.include_router(create_router(DiscoveryStore(Path('unused.sqlite3')), ProfileStore(Path('unused-profile.sqlite3')), lambda: 'schema-only', lambda _: None))
print(json.dumps(app.openapi(), ensure_ascii=False))
`, interview: `
import json
from pathlib import Path
from fastapi import FastAPI
from baoyan.modules.interview.api import create_router
from baoyan.modules.interview.store import InterviewStore
from baoyan.modules.materials.store import MaterialStore
from baoyan.modules.profile_intake.store import ProfileStore
app = FastAPI()
app.include_router(create_router(InterviewStore(Path('unused.sqlite3')), ProfileStore(Path('unused-profile.sqlite3')), MaterialStore(Path('unused')), lambda: 'schema-only', lambda _: None))
print(json.dumps(app.openapi(), ensure_ascii=False))
`, applications: `
import json
from pathlib import Path
from fastapi import FastAPI
from baoyan.modules.applications.api import create_router
from baoyan.modules.applications.subscription import create_router as subscription_router
from baoyan.modules.applications.store import ApplicationStore
from baoyan.modules.materials.store import MaterialStore
from baoyan.modules.profile_intake.store import ProfileStore
app = FastAPI()
app.include_router(subscription_router(ApplicationStore(Path('unused.sqlite3')), lambda: 'schema-only', lambda: 'schema-only'))
app.include_router(create_router(ApplicationStore(Path('unused.sqlite3')), ProfileStore(Path('unused-profile.sqlite3')), MaterialStore(Path('unused')), lambda: 'schema-only'))
print(json.dumps(app.openapi(), ensure_ascii=False))
`, notices: `
import json
from pathlib import Path
from fastapi import FastAPI
from baoyan.modules.official_notices.api import create_router
from baoyan.modules.official_notices.store import NoticeStore
from baoyan.modules.applications.store import ApplicationStore
from baoyan.modules.profile_intake.store import ProfileStore
app = FastAPI()
app.include_router(create_router(NoticeStore(Path('unused.sqlite3')), ProfileStore(Path('unused-profile.sqlite3')), ApplicationStore(Path('unused-app.sqlite3')), lambda: 'schema-only', lambda _: None))
print(json.dumps(app.openapi(), ensure_ascii=False))
`, reading: `
import json
from pathlib import Path
from fastapi import FastAPI
from baoyan.modules.reading.api import create_router
from baoyan.modules.reading.store import ReadingStore
from baoyan.modules.materials.store import MaterialStore
from baoyan.modules.xiaohongshu.store import TaskStore
app = FastAPI()
app.include_router(create_router(ReadingStore(Path('unused')), MaterialStore(Path('unused-materials')), TaskStore(Path('unused-tasks.sqlite3')), lambda: 'schema-only', lambda _: None))
print(json.dumps(app.openapi(), ensure_ascii=False))
` };
for (const [module, source] of Object.entries(sources)) {
const generationDir = await mkdtemp(path.join(tmpdir(), 'baoyan-openapi-'));
let schema;
try {
schema = JSON.parse(execFileSync(python, ['-c', source], {
  cwd: generationDir,
  env: { ...process.env, PYTHONPATH: path.join(root, 'backend/src'), PYTHONIOENCODING: 'utf-8' },
  encoding: 'utf8', maxBuffer: 8 * 1024 * 1024,
}));
} finally {
  await rm(generationDir, { recursive: true, force: true });
}
const output = '// Generated from the actual Python API. Run npm run api:generate; do not edit.\n'
  + astToString(await openapiTS(schema, { alphabetize: true }));
const target = path.join(root, `frontend/src/modules/${module}/api.generated.ts`);
if (process.argv.includes('--check')) {
  if ((await readFile(target, 'utf8')).replace(/\r\n/g, '\n') !== output) {
    process.stderr.write('API types are out of date. Run npm run api:generate.\n');
    process.exitCode = 1;
  } else console.log('API types match the Python API.');
} else {
  await mkdir(path.dirname(target), { recursive: true });
  await writeFile(target, output);
  console.log(`Generated ${module} API types.`);
}

}
