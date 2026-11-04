import { configuration, response } from '../resume-api.js';
import { storageReady } from '../platform/store.js';
export function GET() { const config = configuration(); return response(200, { ready: !!config.key && storageReady() && process.env.DEMO_MODE!=='true', provider: config.provider, requested_model: config.model }); }
