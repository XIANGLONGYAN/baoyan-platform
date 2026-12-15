# Workspace Kit

An experimental web workspace for organizing information, personal records, documents, and assisted workflows.

Built with React, TypeScript, FastAPI, and SQLite. External integrations and model providers require separate configuration.

## Development

Use the versions and dependencies recorded in the lockfiles and [CI workflow](.github/workflows/deploy.yml). Configure a local environment from `.env.example`; keep credentials and runtime data outside Git.

From the repository root:

```bash
uv sync --project backend --extra api --extra model --extra message-sources --frozen
```

Build the frontend:

```bash
cd frontend
npm ci
npm run test:unit
npm run api:check
npm run typecheck
npm run build
```

Return to the repository root and start the application:

```bash
uv run --project backend --extra api --extra model --extra message-sources --frozen --env-file .env baoyan-web serve
```

The local application listens on `http://127.0.0.1:18080`. Background workflows also require a worker in a separate terminal:

```bash
uv run --project backend --extra api --extra model --extra message-sources --frozen --env-file .env baoyan-xhs-worker
```

See [frontend development](frontend/README.md) for development mode and integration setup. A production deployment requires its own configuration and private data; cloning this repository does not provide them.

## Repository layout

| Directory | Purpose |
| --- | --- |
| `frontend/` | Web interface and generated API types |
| `backend/` | Application APIs, accounts, business modules, and tests |
| `scripts/` | Development, validation, and deployment utilities |
| `docs/` | Architecture, component documentation, and project records |

API contracts come from the backend's FastAPI/Pydantic definitions. Regenerate frontend types when those definitions change.

## Collaboration and checks

See the [engineering handbook](docs/engineering.md) for isolated previews, test groups, risk classification and release verification.

Start feature branches from the current `main`, and submit changes through pull requests. See [contribution guidelines](CONTRIBUTING.md) and [agent instructions](AGENTS.md).

Check the [current handoff](docs/project-state.md), [module index](backend/src/baoyan/modules/README.md) and [acceptance scenarios](docs/roadmap.md) before changing a workflow. Record which steps were tested with fixtures and which ran against live services.

Run backend checks from the repository root:

```bash
uv run --project backend --extra api --extra model --extra message-sources --extra mentor-import --frozen pytest -q
```

Frontend changes require `npm run api:check`, `npm run typecheck`, and `npm run build`, plus relevant interaction checks. Local fixtures and automated tests do not establish that external services or production data are available.

Maintainers can find current implementation and handoff records in [project status](docs/project-state.md), [product context](docs/product-context.md), and [architecture](docs/architecture.md).
