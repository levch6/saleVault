# Development

## Setup

```bash
just setup        # Python deps (uv), Playwright Chromium, Node deps (pnpm), git hooks
just dev          # API on :8000 with auto-reload + Vite on http://localhost:5173 (proxies /api)
```

`just dev` stops both servers on Ctrl+C or when either one crashes. API docs (OpenAPI) are at http://localhost:8000/api/docs.

### Editor

`.editorconfig` carries the basic rules for any editor. For VS Code, `.vscode/extensions.json` recommends the extensions and `.vscode/settings.json` makes the editor agree with the hooks: ruff formats and fixes Python on save and mypy (from `backend/.venv`, run in `backend/`) reports type errors instead of Pylance; Biome formats the frontend with `frontend/biome.json` and the project's own binary; the TypeScript 7 native language service (the "TypeScript 7" extension) uses the project's `typescript` package; generated files open read-only. In WSL, open the repository root through the WSL extension after `just setup`. Launch and task configurations stay personal (`.gitignore` keeps them out).

## Repository layout

```
backend/                  Python package `salevault`
  src/salevault/
    scraper/              transports, site adapters, segmentation, run lifecycle, reports
      sites/              shop adapters and their configs (the only shop-specific code)
    db/                   SQLAlchemy models, Alembic migrations, runs, finalization, maintenance
    domain/               pure functions: discount math, records
    catalog/              read side: filters, list, facets, detail, favorites, settings
    api/                  FastAPI app, routers, run launcher
    cli.py                Typer CLI
  demo/                   invented catalog with drawn pictures: `just demo`, browser tests, screenshots
  scripts/                fixtures, synthetic data, benchmarks, icons, commit message check
  tests/                  unit/, integration/, e2e/ (browser), live/ (hits real shops, run by hand)
frontend/                 Vite + React SPA
  src/api/                generated API types, client, TanStack Query hooks
  src/routes/             file-based routes (TanStack Router)
  src/components/         ui/ (shadcn/ui) and feature components
  src/lib/                URL search state, formatting, sizes
docs/                     this documentation
justfile                  every project command
```

## Checks

```bash
just check        # lint + test; run before every commit
just lint         # ruff (with security rules), mypy --strict, Biome, tsc, knip, typos, zizmor, ASCII Markdown
just test         # pytest + Vitest with their coverage floors (offline)
just e2e          # build the UI and drive it in headless Chromium over the demo catalog
just fmt          # auto-format and safe fixes
```

Git hooks (installed by `just setup`, or `just hooks`) run quick checks on the staged files, scan the staged changes for secrets (gitleaks), lint workflow changes (actionlint), refuse anything under `.notes/` or `data/` and data-shaped files anywhere (`.jsonl`, `.db`, `.sqlite`, `.gz`; keep exports under `data/`), and check the commit message. gitleaks and actionlint are pinned to commit SHAs of their official hook repositories and built by prek on the first `just hooks` (about a minute, network needed once); Dependabot proposes new pins monthly; `just hooks-update` moves them by hand to releases older than 7 days. If a hook rewrites files, stage them and commit again. Do not bypass hooks with `--no-verify`; fix what they report.

knip reports unused files, exports and dependencies of the frontend (`frontend/knip.jsonc`). The coverage floors are in `backend/pyproject.toml` (`fail_under`) and `frontend/vite.config.ts` (`thresholds`), a little below what the tests reach: raise them when coverage grows, do not lower them to get a change in.

CI (`.github/workflows/check.yml`) runs two jobs on every push to `main` and on pull requests: `just check` with the UI build, and `just e2e`. They never touch the network beyond installing packages and Chromium.

CodeQL (GitHub's default setup) analyzes the Python, TypeScript and workflow code on every push. The repository allows only GitHub's own actions plus `astral-sh/setup-uv`, `pnpm/action-setup`, `extractions/setup-just` and `extractions/setup-crate` (which `setup-just` calls), pinned to commit SHAs: a new third-party action needs an entry in the repository's Actions settings.

`main` is protected by a repository ruleset: it cannot be deleted or force-pushed, history stays linear, and changes from anyone but the maintainer arrive as pull requests that are squash-merged once the `lint, test and build` and `browser tests` checks pass on an up-to-date branch.

## Tests

| Kind | Where | Notes |
|---|---|---|
| Backend unit | `backend/tests/unit/` | adapters, segmentation, runner, CLI, reports |
| Backend integration | `backend/tests/integration/` | real SQLite in a temp dir: migrations, runs, finalization, API |
| Browser | `backend/tests/e2e/` | `just e2e`: Playwright over the demo catalog, on a desktop and a phone-sized screen; accessibility of every page with axe, in light and dark |
| Live | `backend/tests/live/` | `cd backend && uv run pytest -m live`; hits the real shops, run by hand only |
| Frontend | `frontend/src/**/*.test.ts(x)` | Vitest + Testing Library in jsdom |

- Test data must not contain shop content. Build fixtures from archived raw responses with `backend/scripts/make_fixture.py`, which keeps structure, ids and prices and replaces names, brands, categories, URLs, image names and EANs with placeholders.
- Frontend helpers live in `frontend/src/test/utils.tsx`: `renderWithClient`, `mockApi` (stubs `fetch` and records calls) and data builders. Seed the query cache instead of mounting a router.
- A browser test fails on any console error or warning and on any request that leaves the demo server. All of them share one demo, so a test that changes something (sizes, runs) puts it back or does not depend on the rest.
- CLI tests assert on output with terminal styling removed: Typer forces colors when `GITHUB_ACTIONS` is set.

## Demo catalog

`just demo` serves the app on http://localhost:8000 with an invented catalog: about 1,200 items with placeholder brands and drawn pictures, five earlier runs per shop, favorites and saved sizes. It is built through the real pipeline (staging, merge, price history) into a temporary folder in a few seconds and deleted on exit. **Refresh** there runs a pretended scrape with real progress, cancel and resume; no shop is contacted.

`just screenshots` takes the README pictures from it, light and dark, into `.github/assets/`. Run it after a visible change of the UI and look at the result before committing: every picture is around 150 KB and stays in the history.

## API types

The frontend types come from the FastAPI OpenAPI schema:

```bash
just gen-api
```

`openapi-typescript` needs the classic TypeScript compiler API, which TypeScript 7 no longer ships, so the recipe runs it through `pnpm dlx` with a pinned TypeScript 5.9. The generated `frontend/src/api/schema.d.ts` and `frontend/src/routeTree.gen.ts` are committed and never edited by hand.

## Database migrations

```bash
cd backend && uv run alembic revision --autogenerate -m "describe the change"
```

Review the generated file in `src/salevault/db/migrations/versions/`. Migrations ship inside the package and run automatically on start; after any applied migration the database runs `ANALYZE`, because SQLite plans queries badly for indexes without statistics.

## Performance work

```bash
cd backend
uv run python scripts/make_synthetic_db.py <data-dir> [--items 200000]   # synthetic catalog through the real pipeline
uv run python scripts/bench_api.py <data-dir> [--runs 20]                # p50 / p95 per API case
```

`bench_api.py` writes settings (saved sizes), so point it at a synthetic database or a copy of yours, never at `data/` directly. See [architecture](../concepts/architecture.md#performance) for the design rules to keep.

## Conventions

- Everything in the repository is in English. Product data stays as the shops serve it (Ukrainian).
- Markdown is plain ASCII: no emoji, typographic quotes, arrows or long dashes.
- Commits: one line in Conventional Commits form, `type(scope): summary`, lowercase and imperative, at most 100 characters, no body. Types: `feat`, `fix`, `docs`, `refactor`, `test`, `chore`, `build`, `perf`. The commit-msg hook enforces it.
- Money is stored as integer minor units (`*_minor`); the API returns whole hryvnias.
- Shop-specific logic lives only in `scraper/sites/`. The core, database, API and UI stay shop-agnostic.
- External data is validated with Pydantic. On a schema mismatch the run fails loudly and the raw response is kept.

## Coding agents

`AGENTS.md` is the brief for AI coding agents (Codex, Cursor, Copilot, Gemini CLI and others read it directly; `CLAUDE.md` imports it for Claude Code and adds that tool's specifics). Keep it in sync when commands, conventions or gotchas change.

Repeatable procedures are skills in `.agents/skills/` (the open Agent Skills format: a folder with a `SKILL.md`): `add-a-shop`, `check-the-ui` and `merge-dependabot-prs`. `.claude/skills/` holds symlinks to them, so there is one copy. TanStack ships skills for its router in the npm packages; they are approved in `frontend/pnpm-workspace.yaml`, pnpm links them into `frontend/.claude/skills/` on install, and the root skill folders link `react-router`, `router-plugin` and `router-query` from there. On a fresh clone those three links resolve only after `pnpm install` (part of `just setup`).

### Symbolic links on Windows

The nine skill links in `.agents/skills/` and `.claude/skills/` are symbolic links. Git creates them on Linux, macOS and in WSL. A checkout on Windows without symlink support (Git's default there) writes each link as a small text file holding the target path; the app works, but the agents' skills silently disappear. `just setup` warns about it, and `just links` checks it at any time.

- Recommended: clone and work inside WSL, as the rest of the setup assumes.
- Native Windows checkout: turn on Developer Mode (Settings, System, For developers), then either clone with `git clone -c core.symlinks=true ...`, or in an existing checkout run `git config core.symlinks true` and `just relink`. `just relink` checks out only the link paths again, so other local changes stay.

## Dependency updates

Dependabot opens grouped pull requests monthly (Python, frontend, GitHub Actions, git hooks, Docker base images; releases younger than 7 days are skipped). They all touch lock files, so merge them one at a time: bring the pull request onto the current `main` with `gh pr update-branch <number> --rebase`, wait for a green CI, then squash-merge with a one-line subject. `@dependabot rebase` is for conflicts only: on an older pull request it may pick newer versions than the reviewed ones, or close the pull request and open another.
