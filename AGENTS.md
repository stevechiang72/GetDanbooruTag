# Repository Guidelines

## Project Structure & Module Organization

- `backend/app/main.py` defines FastAPI request models, API routes, protocols, and in-memory test doubles.
- `backend/app/runtime.py` contains production adapters for Danbooru, AI providers, SQLite, and Windows Credential Manager.
- `backend/app/prompt_text.py`, `prompt_rules.py` and `png_prompt.py` are pure helpers (Prompt String rendering, conflict hints, PNG prompt parsing).
- `comfyui_node/` is a standard-library-only ComfyUI custom node; see its README and ADR 0008.
- `frontend/src/` holds the React/TypeScript UI; `App.tsx` contains the search workflow, `TagListPanel.tsx` the Tag list sidebar, `api.ts` the fetch helper, and `styles.css` the shared styling. Vite emits deployable files to `frontend/dist/`.
- `tests/` contains pytest API and persistence tests named by feature, such as `test_search_api.py`.
- `docs/adr/` records architectural decisions. Update or add a numbered ADR when changing a documented product or technology choice.

## Build, Test, and Development Commands

Run commands from the repository root unless noted otherwise.

- `start.cmd` bootstraps `.venv` and `frontend/node_modules` when absent, builds the UI when `dist` is absent, then serves the app at `http://127.0.0.1:8765`.
- `py -3 -m venv .venv` and `.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt` create a development environment with runtime and test dependencies.
- `.\.venv\Scripts\python.exe -m pytest` runs the complete backend suite. Set `$env:LOCALAPPDATA` to a temporary directory first, in a separate terminal from the one you use for `start.cmd`, so the tests do not migrate your real database.
- `cd frontend; npm ci; npm run build` performs strict TypeScript checking and creates the production bundle.
- `cd frontend; npm run dev` starts Vite for frontend-only development. Run the FastAPI service separately when exercising API calls.

After frontend changes, rerun `npm run build`; `start.cmd` does not rebuild an existing `dist` directory.

## Coding Style & Naming Conventions

Use four spaces, type hints, `snake_case` functions, and `PascalCase` classes for Python. Keep I/O behind the existing protocols so routes remain testable with in-memory doubles. For TypeScript, use two spaces, strict types, double quotes, semicolons, `camelCase` functions/variables, and `PascalCase` components/types. Preserve user-facing Traditional Chinese text as UTF-8. No formatter or linter is configured; match adjacent code.

## Testing Guidelines

Use pytest and FastAPI `TestClient`. Name files `test_<feature>.py` and tests `test_<behavior>()`. Add focused tests for success, failure, caching, and credential-redaction paths affected by a change. There is no numeric coverage threshold; all tests and the frontend build must pass before review.

## Commit & Pull Request Guidelines

History uses Conventional Commit-style subjects, for example `feat: add localized Danbooru tag search` and `docs: record product decisions`. Keep commits focused and imperative. Pull requests should summarize behavior, list verification commands, link relevant issues or ADRs, and include screenshots for visible UI changes. Never commit API keys, local databases, `.venv`, `node_modules`, or generated `frontend/dist`; secrets belong in Windows Credential Manager.
