"""The standalone edition (ADR 0015): one fixed snapshot of the Tag Database, no network, no AI and no keys.

The seed database is made from a developer's own database by keeping only the Tag Database tables
(``SEED_TABLES``): tag lists, mappings, presets, settings and every cache are emptied, and nothing from
Windows Credential Manager is ever read. On first run the seed is copied into the user's own data folder,
which is separate from the full app's, so lists the user makes there survive later runs. A newer
version's seed with newer Tag data replaces only the Tag Database tables there (ADR 0020).
"""

from __future__ import annotations

import logging
import os
import shutil
import sqlite3
import time
from datetime import datetime
from pathlib import Path
from typing import Any, Iterator

from fastapi import FastAPI

from .constants import DEFAULT_TAG_LIST_NAME, TAG_DATABASE_MAX_AGE
from .main import create_app, serve_frontend
from .memory import MemoryCredentialStore
from .sqlite_store import SqliteStore, refold_chinese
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
# Caches worked out from the old snapshot; they fill again from the new one.
DERIVED_CACHES = ("tag_categories", "tag_stats")

logger = logging.getLogger(__name__)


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
        # A plain journal: reading a WAL file needs -shm/-wal files beside it, in the program's folder.
        vacuum.execute("PRAGMA journal_mode=DELETE")
    finally:
        vacuum.close()
    with sqlite3.connect(target) as connection:
        counts["localizations"] = connection.execute("SELECT COUNT(*) FROM tag_localizations").fetchone()[0]
    return counts


def seed_report(seed: Path, now: float | None = None) -> dict[str, Any]:
    """How fresh and how big a seed's Tag data is, for the build's check and the release notes."""
    reader = sqlite3.connect(f"{seed.resolve().as_uri()}?mode=ro", uri=True)
    try:
        synced = float(reader.execute("SELECT value FROM tag_catalog_state WHERE key = 'last_synced_at'").fetchone()[0])
        tags = reader.execute("SELECT COUNT(*) FROM tag_catalog").fetchone()[0]
        localizations = reader.execute("SELECT COUNT(*) FROM tag_localizations").fetchone()[0]
    finally:
        reader.close()
    age = (time.time() if now is None else now) - synced
    return {
        "date": datetime.fromtimestamp(synced).strftime("%Y-%m-%d"),
        "age_days": int(age // 86400),
        # Older than the full edition's own automatic update: the full app has newer data waiting.
        "stale": age > TAG_DATABASE_MAX_AGE,
        "max_age_days": TAG_DATABASE_MAX_AGE // 86400,
        "tags": tags,
        "localizations": localizations,
    }


def data_release_notes(report: dict[str, Any]) -> str:
    """The release notes' section about the bundled Tag data, in Traditional Chinese like the rest of them."""
    return (
        f"## 內附的 Tag 資料庫（{report['date']}）\n\n"
        f"- {report['tags']:,} 個 Tag：一般與 meta Tag 全部、角色與作品 Tag（貼文 100 以上），"
        "連同別名、其他語言名稱、Danbooru 的 Tag 群組頁與上下層關係。\n"
        f"- {report['localizations']:,} 個中文名稱（繁體），涵蓋所有貼文 100 以上的一般 Tag。\n"
        "- 畫師與冷門角色不在資料庫中。\n"
    )


def prepare_database(data_dir: Path, seed: Path) -> Path:
    """The user's database: the seed is copied there on first run, and later only its Tag data (ADR 0020)."""
    target = data_dir / DATABASE_NAME
    if not target.exists():
        partial = target.with_suffix(".partial")
        shutil.copyfile(seed, partial)
        partial.replace(target)
    else:
        try:
            refresh_tag_database(target, seed)
        except Exception as error:  # the old Tag data still works; never stop the program over this
            logger.error("Updating the Tag Database from the bundled one failed: %s", type(error).__name__)
    return target


def _state(connection: sqlite3.Connection, schema: str) -> dict[str, str]:
    return dict(connection.execute(f"SELECT key, value FROM {schema}.tag_catalog_state").fetchall())


def _synced_at(state: dict[str, str]) -> float | None:
    """When the snapshot was downloaded, in seconds since 1970 (stored as text by TagDatabaseService)."""
    try:
        return float(state["last_synced_at"])
    except (KeyError, ValueError):
        return None


def _columns(connection: sqlite3.Connection, schema: str, table: str) -> list[str]:
    return [row[1] for row in connection.execute(f'PRAGMA {schema}.table_info("{table}")')]


def refresh_tag_database(target: Path, seed: Path) -> bool:
    """Bring a newer seed's Tag data into the user's database; True when it did.

    Only SEED_TABLES change, in one transaction, so lists, favorites, recent tags, trigger words,
    mappings, presets and settings stay exactly as they were, and a failure leaves the old data.
    Nothing happens when the seed is not newer, e.g. an older version of the program was started.
    """
    SqliteStore(target)  # bring the user's schema up to date first
    connection = sqlite3.connect(target.resolve().as_uri(), uri=True, timeout=10)
    try:
        # immutable: the bundled seed never changes, so nothing is written beside it, even in a read-only folder.
        connection.execute("ATTACH DATABASE ? AS seed", (f"{seed.resolve().as_uri()}?mode=ro&immutable=1",))
        new, old = _state(connection, "seed"), _state(connection, "main")
        new_time, old_time = _synced_at(new), _synced_at(old)
        if new.get("ready") != "1" or new.get("format") != CATALOG_FORMAT or new_time is None:
            return False
        if old.get("format") == CATALOG_FORMAT and old_time is not None and new_time <= old_time:
            return False
        with connection:
            connection.execute("BEGIN IMMEDIATE")
            for table in sorted(SEED_TABLES - {"tag_catalog_state", "tag_localizations"}):
                columns = [name for name in _columns(connection, "main", table) if name in _columns(connection, "seed", table)]
                names = ", ".join(f'"{name}"' for name in columns)
                connection.execute(f'DELETE FROM main."{table}"')
                connection.execute(f'INSERT INTO main."{table}" ({names}) SELECT {names} FROM seed."{table}"')
            # Chinese names: the seed's win, any the user has beyond them stay.
            columns = [
                name
                for name in _columns(connection, "main", "tag_localizations")
                if name in _columns(connection, "seed", "tag_localizations")
            ]
            names = ", ".join(f'"{name}"' for name in columns)
            connection.execute(
                f"INSERT OR REPLACE INTO main.tag_localizations ({names}) SELECT {names} FROM seed.tag_localizations"
            )
            connection.executemany(
                "INSERT INTO main.tag_catalog_state(key, value) VALUES (?, ?) "
                "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                [(key, new[key]) for key in SEED_STATE_KEYS if key in new],
            )
            for table in DERIVED_CACHES:
                connection.execute(f'DELETE FROM main."{table}"')
            # A seed made before a folded column existed copies it empty; work the keys out here instead.
            refold_chinese(connection)
        logger.info("Tag Database updated from the bundled one: %s -> %s", old.get("last_synced_at"), new["last_synced_at"])
        return True
    finally:
        connection.close()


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
