# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

`AGENTS.md` (build/test commands, style, commit conventions) and `CONTEXT.md` (the domain glossary, in Traditional Chinese) are authoritative; read `CONTEXT.md` before changing search or candidate behavior. Product/technology decisions live in `docs/adr/`; add or update a numbered ADR when changing one.

## Commands

Windows-only project (Credential Manager, `start.cmd`). Run from the repo root.

- Backend tests: `.\.venv\Scripts\python.exe -m pytest`. Run it with `LOCALAPPDATA` pointing at a temp directory (e.g. `$env:LOCALAPPDATA = "$env:TEMP\dte-test"` in a **separate terminal**, since the variable stays set for that session and `start.cmd` would then use an empty database); otherwise importing `backend.app.main` runs schema migrations against your real database.
- Single test: `.\.venv\Scripts\python.exe -m pytest tests/test_search_api.py::test_direct_results_return_immediately_with_pending_localizations -q`
- Frontend check + bundle: `cd frontend; npm run build` (`tsc -b` strict check, then Vite). This is the only frontend verification; there is no linter, formatter or frontend test runner.
- Run the app: `start.cmd` (serves `frontend/dist` from FastAPI on `127.0.0.1:8765`; it does **not** rebuild an existing `dist`).
- Frontend dev: `cd frontend; npm run dev` (Vite proxies `/api` to `127.0.0.1:8765`, so run uvicorn separately: `.\.venv\Scripts\python.exe -m uvicorn backend.app.main:app --port 8765`).

## Architecture

**Two-file backend split around protocols.** `backend/app/main.py` holds the FastAPI routes plus the `Protocol` interfaces (`TagGateway`, `AiProvider`, `TagListStore`, `SettingsStore`, `CredentialStore`, `MappingStore`, `LocalizationStore`) and in-memory `Memory*Store` doubles. `create_app(...)` takes the collaborators as arguments. `backend/app/runtime.py` has the production implementations (`DanbooruGateway`, `ConfiguredAiProvider`, `SqliteStore`, `WindowsCredentialStore`), wired together in `create_default_app()`. `SqliteStore` implements most of the store protocols at once. Tests build the app with `create_app` and hand-written fake gateways/providers; they never hit the network. When adding a method to a protocol, update the fake gateways/providers in every `tests/test_*_api.py`.

**Gotcha:** `main.py` ends with `app = create_default_app()`, so importing `backend.app.main` (which every test does) instantiates `SqliteStore()` against the real `%LOCALAPPDATA%\DanbooruTagExplorer` database, including running its migrations. `AiProvider` fakes in `tests/` must implement every protocol method (`infer_candidates`, `infer_similar_tags`, `infer_scene_tags`, `localize_tags`); a `Protocol` is not enforced at runtime, so a missing method only fails when a route calls it.

**Pure helpers live in their own modules:** `prompt_text.py` (Prompt String rendering: escaping, weights), `prompt_rules.py` (conflict hints), `png_prompt.py` (PNG text chunks and prompt parsing, standard library only). Keep new logic of that kind there rather than growing `main.py`.

**Tag lists:** several named lists, one active; each has a positive and a negative section and per-tag weights (`TagListStore`). `/api/tag-list*` always means the active list; `/api/tag-lists*` manages lists and merged export; `/api/prompts` and `/api/prompt-presets` serve Prompt Presets to the UI and to the ComfyUI node in `comfyui_node/` (see ADR 0008). Category lookups for grouped export and tag analysis go through `lookup_tags` and are cached in `tag_categories`.

**Search pipeline** (`POST /api/search`): local mapping → Danbooru autocomplete → only if both are empty, the selected AI provider infers candidates, which are then run through `verify_inferred` (`DanbooruGateway.verify_tags`) so only existing, non-deprecated Danbooru tags with posts survive. Similar-tags (AI) and scene descriptions (`POST /api/describe`, ADR 0007) go through the same verification; related-tags is Danbooru's own statistics and is deliberately kept separate from AI similarity.

**Chinese localization is a separate, lazy step.** Search/related/similar responses return candidates immediately with cached Chinese attached and a `localization_pending` list. The frontend then calls `POST /api/localizations` (serialized through a promise queue in `App.tsx`), which batches 5 tags per AI call, retries misses singly, validates that returned names match requested tags exactly, and caches into `tag_localizations`. The AI is asked for numeric indices rather than tag names, and `ConfiguredAiProvider.localize_tags` maps them back, so the model can never rewrite an English tag.

**AI provider rules (ADR 0001):** the provider is whichever one the user selected (Strata or Gemini); a failure never falls back to the other provider, and logs record only the exception type name, never the message. Gemini keys are read from Windows Credential Manager and sent in the `x-goog-api-key` header; the frontend can only learn whether a key is configured.

**Frontend** is a React app: `App.tsx` holds search, candidates and the active list's tags/negative tags/weights; `TagListPanel.tsx` is the Tag list sidebar (lists, weights, analysis hints, Prompt Presets, copy/import/export); `api.ts` has the one `request<T>()` fetch helper and `localStorage` helpers. `App.tsx` uses per-panel sequence refs (`searchSequence`, `relatedSequence`, `similarSequence`) that discard stale async responses. User actions go through `attempt()` so failures surface in the status message.

**Persistence:** one SQLite file (settings, tag lists with sections and weights, Prompt Presets, local mappings, localization and category caches). `SqliteStore._connect()` is a context manager that commits and closes; a legacy `tag_localization` table is migrated in `_initialize`. `/api/backup` exports settings, all tag lists, Prompt Presets and mappings only, never secrets or caches.
