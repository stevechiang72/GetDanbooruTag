# Repository Guidelines

## Project Structure & Module Organization

- `backend/app/main.py` assembles the app (`create_app`, `create_default_app`); `routes/` has one module per API area, `models.py` the request/response bodies, `protocols.py` the collaborator interfaces, `memory.py` the in-memory test doubles and `exporter.py` the list-to-string export logic.
- `sqlite_store.py`, `danbooru.py`, `ai.py`, `cache.py` and `credentials.py` contain the production adapters (SQLite, Danbooru, AI providers, caching, Windows Credential Manager); `runtime.py` re-exports them.
- `backend/app/prompt_text.py`, `prompt_rules.py`, `png_prompt.py` and `backup.py` are pure helpers (Prompt String rendering, conflict hints, PNG prompt parsing, backup merge planning).
- `comfyui_node/` is a standard-library-only ComfyUI custom node; see its README and ADR 0008.
- `backend/app/standalone.py`, `standalone/` and `build_standalone.cmd` make the offline standalone Windows edition (ADR 0015): no network, no AI, no keys, a fixed Tag Database seeded from the developer's own by allowlist.
- `frontend/src/` holds the React/TypeScript UI; `App.tsx` wires the page together from the `use*.ts` hooks (search, place, active list, my tags, candidate info, shortcuts; the tray's `useTrayChecks.ts`), `CandidateList.tsx` the candidate cards, `SettingsModal.tsx` settings and backup, `TagListPanel.tsx` the Tag list sidebar, `api.ts` the fetch helper, and `styles.css` the shared styling. Vite emits deployable files to `frontend/dist/`.
- `tests/` contains pytest API and persistence tests named by feature, such as `test_search_api.py`.
- `docs/adr/` records architectural decisions. Update or add a numbered ADR when changing a documented product or technology choice.

## Build, Test, and Development Commands

Run commands from the repository root unless noted otherwise.

- `start.cmd` bootstraps `.venv` and `frontend/node_modules` when absent, builds the UI when `dist` is absent or older than `frontend/src`, then serves the app at `http://127.0.0.1:8766` (`python -m backend.app.serve`; it listens on every interface only when local network access is on, ADR 0024).
- `py -3 -m venv .venv` and `.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt` create a development environment with runtime and test dependencies.
- `.\.venv\Scripts\python.exe -m pytest` runs the complete backend suite. `tests/conftest.py` redirects `LOCALAPPDATA` to a temporary directory, so the tests never touch your real database. `.\.venv\Scripts\ruff.exe check .` flags unused and undefined names and `.\.venv\Scripts\mypy.exe` type-checks `backend/`.
- `cd frontend; npm ci; npm run build` performs strict TypeScript checking and creates the production bundle; `npm test` runs the vitest unit tests. `npm run test:e2e` builds and runs the browser tests in `frontend/e2e/*.e2e.ts` (Playwright, using the installed Google Chrome) against `tests/e2e_server.py`, a throwaway app on a temporary database: the offline edition for `tray.e2e.ts`, and the full edition with a scripted AI and made-up example pictures for `full.e2e.ts`; nothing reaches Danbooru or an AI. Run it after changing the tray or other UI flows.
- `cd frontend; npm run dev` starts Vite for frontend-only development. Run the FastAPI service separately when exercising API calls.

- `build_standalone.cmd` builds the standalone edition into `dist-standalone\` (exe folder and zip); it needs a complete local Tag Database and installs `requirements-standalone.txt` (PyInstaller, pywebview).

After frontend changes, rerun `npm run build`; `start.cmd` does not rebuild an existing `dist` directory.

## Coding Style & Naming Conventions

Use four spaces, type hints, `snake_case` functions, and `PascalCase` classes for Python. Keep I/O behind the existing protocols so routes remain testable with in-memory doubles. For TypeScript, use two spaces, strict types, double quotes, semicolons, `camelCase` functions/variables, and `PascalCase` components/types. Preserve user-facing Traditional Chinese text as UTF-8. No formatter or linter is configured; match adjacent code.

## Testing Guidelines

Use pytest and FastAPI `TestClient`; share fakes through `tests/fakes.py`. Name files `test_<feature>.py` and tests `test_<behavior>()`. Add focused tests for success, failure, caching, and credential-redaction paths affected by a change. There is no numeric coverage threshold; all Python tests, ruff, mypy, the frontend tests and the frontend build must pass before review.

## Commit & Pull Request Guidelines

History uses Conventional Commit-style subjects, for example `feat: add localized Danbooru tag search` and `docs: record product decisions`. Keep commits focused and imperative. Pull requests should summarize behavior, list verification commands, link relevant issues or ADRs, and include screenshots for visible UI changes. Never commit API keys, local databases (including the standalone seed), `.venv`, `node_modules`, generated `frontend/dist`, or the standalone build outputs `build/` and `dist-standalone/`; secrets belong in Windows Credential Manager.
