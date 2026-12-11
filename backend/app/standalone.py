"""The standalone edition (ADR 0015): one fixed snapshot of the Tag Database, no network, no AI and no keys.

The seed database is made from a developer's own database by keeping only the Tag Database tables
(``SEED_TABLES``): tag lists, mappings, presets, settings and every cache are emptied, and nothing from
Windows Credential Manager is ever read. On first run the seed is copied into the user's own data folder,
which is separate from the full app's, so lists the user makes there survive later runs.
"""

from __future__ import annotations

import os
import shutil
import sqlite3
from pathlib import Path
from typing import Any, Iterator

from fastapi import FastAPI

from .constants import DEFAULT_TAG_LIST_NAME
from .main import create_app, serve_frontend
from .memory import MemoryCredentialStore
from .sqlite_store import SqliteStore
from .tag_database import CATALOG_FORMAT, AiGate, LocalTagGateway, TagDatabaseService

DATA_DIR_NAME = "DanbooruTagExplorerStandalone"
DATABASE_NAME = "danbooru_tag_explorer.sqlite3"

# The only tables whose rows go into the seed; everything else (lists, mappings, presets, settings,
# caches, translation bookkeeping) is emptied, so a new table is private until it is added here.
SEED_TABLES = frozenset({
    "tag_catalog",
    "tag_catalog_aliases",
    "tag_catalog_other_names",
    "tag_catalog_implications",
    "tag_catalog_group_members",
    "tag_catalog_tokens",
    "tag_catalog_state",
    "tag_localizations",
})
# Catalog state the edition needs; sync bookkeeping such as a paused translation is dropped.
SEED_STATE_KEYS = ("generation", "ready", "last_synced_at", "format")


class NoAiProvider:
    """The AI provider of the standalone edition: it never answers, so nothing is ever sent anywhere."""

    def infer_candidates(self, query: str) -> list[dict[str, Any]]:
        return []

    def infer_scene_tags(self, text: str) -> list[dict[str, Any]]:
        return []

    def localize_tags(self, tags: list[str]) -> list[dict[str, Any]]:
        return []

    def check_connection(self) -> None:
        raise RuntimeError("The standalone edition has no AI provider")

    def forget_localization_misses(self, tags: list[str]) -> None:
        return None


class NoDownloader:
    """The snapshot is fixed: the worker that would call this never starts in the standalone edition."""

    def _offline(self) -> Iterator[Any]:
        raise RuntimeError("The standalone edition never downloads")

    def tag_pages(self, categories: str, min_posts: int) -> Iterator[list[dict[str, Any]]]:
        return self._offline()

    def alias_pages(self, categories: str) -> Iterator[list[tuple[str, str]]]:
        return self._offline()

    def other_name_pages(self, categories: str, min_posts: int) -> Iterator[list[tuple[str, list[str]]]]:
        return self._offline()

    def implication_pages(self, categories: str) -> Iterator[list[tuple[str, str]]]:
        return self._offline()

    def tag_group_pages(self) -> Iterator[list[tuple[str, str]]]:
        return self._offline()


def standalone_data_dir() -> Path:
    """%LOCALAPPDATA%\\DanbooruTagExplorerStandalone, apart from the full app's folder."""
    root = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local"))
    path = root / DATA_DIR_NAME
    path.mkdir(parents=True, exist_ok=True)
    return path


def build_seed(source: Path, target: Path) -> dict[str, int]:
    """Copy a complete Tag Database into target, keeping only SEED_TABLES; the source is opened read-only."""
    if target.exists():
        target.unlink()
    target.parent.mkdir(parents=True, exist_ok=True)
    reader = sqlite3.connect(f"{source.resolve().as_uri()}?mode=ro", uri=True)
    writer = sqlite3.connect(target)
    try:
        state = dict(reader.execute("SELECT key, value FROM tag_catalog_state").fetchall())
        if state.get("ready") != "1" or state.get("format") != CATALOG_FORMAT:
            raise ValueError("The source Tag Database is not completely downloaded with the current format")
        reader.backup(writer)
        with writer:
            tables = [
                row[0]
                for row in writer.execute("SELECT name FROM sqlite_master WHERE type = 'table'")
                if not row[0].startswith("sqlite_")
            ]
            for table in tables:
                if table not in SEED_TABLES:
                    writer.execute(f'DELETE FROM "{table}"')
            writer.execute(
                f"DELETE FROM tag_catalog_state WHERE key NOT IN ({','.join('?' for _ in SEED_STATE_KEYS)})",
                SEED_STATE_KEYS,
            )
            writer.execute("DELETE FROM sqlite_sequence")
            # Every app needs one active list; the developer's lists are gone, so start with an empty default.
            writer.execute("INSERT INTO tag_lists(name, is_active) VALUES (?, 1)", (DEFAULT_TAG_LIST_NAME,))
    finally:
        reader.close()
        writer.close()
    # Opening it once runs any pending migration, then the file is compacted.
    store = SqliteStore(target)
    counts = store.catalog_counts()
    vacuum = sqlite3.connect(target)
    try:
        vacuum.execute("VACUUM")
    finally:
        vacuum.close()
    with sqlite3.connect(target) as connection:
        counts["localizations"] = connection.execute("SELECT COUNT(*) FROM tag_localizations").fetchone()[0]
    return counts


def prepare_database(data_dir: Path, seed: Path) -> Path:
    """The user's database: the seed is copied there on first run only, never over an existing one."""
    target = data_dir / DATABASE_NAME
    if not target.exists():
        partial = target.with_suffix(".partial")
        shutil.copyfile(seed, partial)
        partial.replace(target)
    return target


def create_standalone_app(database_path: Path, frontend_dir: Path) -> FastAPI:
    """The offline app: the local snapshot only, no Danbooru, no AI, no Credential Manager, no worker."""
    store = SqliteStore(database_path)
    no_ai = NoAiProvider()
    service = TagDatabaseService(store, NoDownloader(), no_ai, AiGate())
    app = create_app(
        danbooru_gateway=LocalTagGateway(store),
        ai_provider=no_ai,
        tag_database_service=service,
        tag_list_store=store,
        settings_store=store,
        credential_store=MemoryCredentialStore(),
        mapping_store=store,
        localization_store=store,
        category_store=store,
        preset_store=store,
        backup_store=store,
        personal_tag_store=store,
        standalone=True,
    )
    serve_frontend(app, frontend_dir)
    return app
