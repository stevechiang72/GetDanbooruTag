"""The SQLite database: settings, Tag lists, presets, mappings, caches and backup."""

from __future__ import annotations

import json
import os
import sqlite3
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from . import backup
from .catalog_store import CatalogStoreMixin, migrate_tag_database, migrate_tag_similarity
from .traditional import to_traditional
from .trigger_words import plan_links
from .zh_fold import fold
from .constants import DEFAULT_OPENROUTER_MODEL, DEFAULT_TAG_LIST_NAME, RECENT_TAG_LIMIT
from .errors import DuplicateListName


def application_data_dir() -> Path:
    root = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local"))
    path = root / "DanbooruTagExplorer"
    path.mkdir(parents=True, exist_ok=True)
    return path


class SqliteStore(CatalogStoreMixin):
    MIGRATIONS: list[Callable[[sqlite3.Connection], None]]

    def __init__(self, database_path: Path | None = None) -> None:
        self.database_path = database_path or application_data_dir() / "danbooru_tag_explorer.sqlite3"
        self._initialize()

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        connection = sqlite3.connect(self.database_path, timeout=10)
        connection.row_factory = sqlite3.Row
        try:
            with connection:
                yield connection
        finally:
            connection.close()

    def _initialize(self) -> None:
        with self._connect() as connection:
            # WAL lets reads proceed during a write, which matters because routes run in a thread pool.
            connection.execute("PRAGMA journal_mode=WAL")
            version = connection.execute("PRAGMA user_version").fetchone()[0]
            # Databases created before versioning report 0 but already have this schema; each step must
            # therefore be idempotent. Add later schema changes as new functions at the end of the list.
            for number, migrate in enumerate(self.MIGRATIONS[version:], start=version + 1):
                migrate(connection)
                connection.execute(f"PRAGMA user_version = {number}")

    @staticmethod
    def _migration_1_baseline(connection: sqlite3.Connection) -> None:
        connection.executescript(
            """
            CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
            -- Legacy single list; only read once to seed the default list in tag_lists.
            CREATE TABLE IF NOT EXISTS tag_list (position INTEGER PRIMARY KEY, tag TEXT NOT NULL UNIQUE);
            CREATE TABLE IF NOT EXISTS tag_lists (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL UNIQUE,
                is_active INTEGER NOT NULL DEFAULT 0
            );
            -- One position sequence per list; section is 'positive' or 'negative'. A tag lives in one section.
            CREATE TABLE IF NOT EXISTS tag_list_items (
                list_id INTEGER NOT NULL,
                position INTEGER NOT NULL,
                tag TEXT NOT NULL,
                section TEXT NOT NULL DEFAULT 'positive',
                weight REAL NOT NULL DEFAULT 1,
                PRIMARY KEY (list_id, position),
                UNIQUE (list_id, tag)
            );
            CREATE TABLE IF NOT EXISTS prompt_presets (name TEXT PRIMARY KEY, options TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS local_mapping (
                chinese_query TEXT PRIMARY KEY, tag TEXT NOT NULL, updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE IF NOT EXISTS tag_categories (tag TEXT PRIMARY KEY, category TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS tag_localizations (
                tag TEXT PRIMARY KEY,
                chinese_name TEXT NOT NULL,
                description TEXT NOT NULL,
                provider TEXT NOT NULL,
                model TEXT NOT NULL,
                updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );
            """
        )
        item_columns = {row["name"] for row in connection.execute("PRAGMA table_info(tag_list_items)")}
        if "section" not in item_columns:
            connection.execute("ALTER TABLE tag_list_items ADD COLUMN section TEXT NOT NULL DEFAULT 'positive'")
        if "weight" not in item_columns:
            connection.execute("ALTER TABLE tag_list_items ADD COLUMN weight REAL NOT NULL DEFAULT 1")
        if connection.execute("SELECT 1 FROM tag_lists LIMIT 1").fetchone() is None:
            default_id = connection.execute(
                "INSERT INTO tag_lists(name, is_active) VALUES (?, 1)", (DEFAULT_TAG_LIST_NAME,)
            ).lastrowid
            connection.execute(
                "INSERT INTO tag_list_items(list_id, position, tag) "
                "SELECT ?, position, tag FROM tag_list ORDER BY position",
                (default_id,),
            )
        legacy_table = connection.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='tag_localization'"
        ).fetchone()
        if legacy_table:
            connection.execute(
                """
                INSERT OR IGNORE INTO tag_localizations(
                    tag, chinese_name, description, provider, model, updated_at
                )
                SELECT tag, chinese_name, description, provider, model, updated_at
                FROM tag_localization
                """
            )
        # Ollama was replaced by Strata (ADR 0006); its endpoint and model do not carry over.
        connection.execute(
            "UPDATE settings SET value = 'strata' WHERE key = 'inference_provider' AND value = 'ollama'"
        )
        connection.execute("DELETE FROM settings WHERE key IN ('ollama_model', 'ollama_endpoint')")

    @staticmethod
    def _migration_3_tag_database(connection: sqlite3.Connection) -> None:
        # The local Tag Database snapshot (ADR 0011); see catalog_store.py.
        migrate_tag_database(connection)

    @staticmethod
    def _migration_4_tag_similarity(connection: sqlite3.Connection) -> None:
        # Local Similar Tags (ADR 0013): implications, tag group pages and name words.
        migrate_tag_similarity(connection)

    @staticmethod
    def _migration_5_personal_tags(connection: sqlite3.Connection) -> None:
        # Recent Tags and Favorite Tags (ADR 0016); the numbers only order them, newest highest.
        connection.execute("CREATE TABLE IF NOT EXISTS recent_tags (tag TEXT PRIMARY KEY, used_at INTEGER NOT NULL)")
        connection.execute("CREATE TABLE IF NOT EXISTS favorite_tags (tag TEXT PRIMARY KEY, added_at INTEGER NOT NULL)")

    @staticmethod
    def _migration_6_trigger_words(connection: sqlite3.Connection) -> None:
        # LoRA Trigger Words per Tag list and the tags they linked (ADR 0018); added is 1 when the link picked it.
        columns = {row[1] for row in connection.execute("PRAGMA table_info(tag_lists)")}
        if "trigger_words" not in columns:
            connection.execute("ALTER TABLE tag_lists ADD COLUMN trigger_words TEXT NOT NULL DEFAULT ''")
        connection.execute(
            "CREATE TABLE IF NOT EXISTS tag_list_trigger_links ("
            "list_id INTEGER NOT NULL, tag TEXT NOT NULL, added INTEGER NOT NULL, PRIMARY KEY (list_id, tag))"
        )

    @staticmethod
    def _migration_8_lora_presets(connection: sqlite3.Connection) -> None:
        # LoRA presets (ADR 0021): named trigger text to put into any list's trigger words.
        connection.execute("CREATE TABLE IF NOT EXISTS lora_presets (name TEXT PRIMARY KEY, text TEXT NOT NULL)")

    @staticmethod
    def _migration_9_traditional_names(connection: sqlite3.Connection) -> None:
        # Chinese names and descriptions that an AI returned in Simplified are shown in Traditional (ADR 0023).
        convert_localizations_to_traditional(connection)

    @staticmethod
    def _migration_10_example_lists(connection: sqlite3.Connection) -> None:
        # Which thumbnails each tag's examples are, so they need no Danbooru search after a restart (ADR 0022).
        connection.execute(
            "CREATE TABLE IF NOT EXISTS tag_example_lists (tag TEXT PRIMARY KEY, urls TEXT NOT NULL, saved_at REAL NOT NULL)"
        )

    @staticmethod
    def _migration_11_lan_devices(connection: sqlite3.Connection) -> None:
        # Devices paired for local network access (ADR 0024). Only a hash of each device's token is kept.
        connection.execute(
            "CREATE TABLE IF NOT EXISTS lan_devices (id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL,"
            " token_hash TEXT NOT NULL UNIQUE, created_at REAL NOT NULL)"
        )

    @staticmethod
    def _migration_12_lan_last_seen(connection: sqlite3.Connection) -> None:
        columns = [row[1] for row in connection.execute("PRAGMA table_info(lan_devices)")]
        if "last_seen" not in columns:
            connection.execute("ALTER TABLE lan_devices ADD COLUMN last_seen REAL")

    @staticmethod
    def _migration_7_chinese_fold(connection: sqlite3.Connection) -> None:
        # Traditional and Simplified compare as one (ADR 0019): a folded copy of each Chinese and other name.
        refold_chinese(connection)

    @staticmethod
    def _migration_2_tag_stats(connection: sqlite3.Connection) -> None:
        # Post counts change slowly, so analysis can reuse them across restarts (ADR 0009).
        connection.execute(
            "CREATE TABLE IF NOT EXISTS tag_stats ("
            "tag TEXT PRIMARY KEY, category TEXT NOT NULL, post_count INTEGER NOT NULL, checked_at REAL NOT NULL)"
        )

    def get_tag_stats(self, tags: list[str], *, newer_than: float) -> dict[str, dict[str, Any]]:
        """Stored Danbooru name/category/post_count for the tags that were checked after newer_than."""
        if not tags:
            return {}
        placeholders = ",".join("?" for _ in tags)
        with self._connect() as connection:
            rows = connection.execute(
                f"SELECT tag, category, post_count FROM tag_stats WHERE checked_at > ? AND tag IN ({placeholders})",
                [newer_than, *tags],
            ).fetchall()
        return {
            row["tag"]: {"name": row["tag"], "category": json.loads(row["category"]), "post_count": row["post_count"]}
            for row in rows
        }

    def save_tag_stats(self, items: list[dict[str, Any]], *, checked_at: float) -> None:
        rows = [
            (item["name"], json.dumps(item.get("category")), int(item["post_count"]), checked_at)
            for item in items
            if isinstance(item.get("name"), str) and isinstance(item.get("post_count"), int)
        ]
        if not rows:
            return
        with self._connect() as connection:
            connection.executemany(
                "INSERT INTO tag_stats(tag, category, post_count, checked_at) VALUES (?, ?, ?, ?) "
                "ON CONFLICT(tag) DO UPDATE SET category=excluded.category, post_count=excluded.post_count, "
                "checked_at=excluded.checked_at",
                rows,
            )

    def get(self) -> dict[str, str]:
        defaults = {
            "inference_provider": "strata",
            "strata_model": "qwen3.8-flash-next-coder-iq1_m",
            "strata_endpoint": "http://127.0.0.1:8080",
            "gemini_model": "gemini-2.5-flash",
            "openrouter_model": DEFAULT_OPENROUTER_MODEL,
        }
        with self._connect() as connection:
            rows = connection.execute("SELECT key, value FROM settings").fetchall()
        defaults.update({row["key"]: row["value"] for row in rows})
        return defaults

    def update(self, settings: dict[str, str]) -> dict[str, str]:
        with self._connect() as connection:
            connection.executemany(
                "INSERT INTO settings(key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                settings.items(),
            )
        return self.get()

    @staticmethod
    def _active_list_id(connection: sqlite3.Connection) -> int:
        return connection.execute("SELECT id FROM tag_lists WHERE is_active = 1").fetchone()["id"]

    def get_tags(self, section: str = "positive") -> list[str]:
        with self._connect() as connection:
            return self._tags_of(connection, self._active_list_id(connection), section)

    @staticmethod
    def _tags_of(connection: sqlite3.Connection, list_id: int, section: str = "positive") -> list[str]:
        rows = connection.execute(
            "SELECT tag FROM tag_list_items WHERE list_id = ? AND section = ? ORDER BY position",
            (list_id, section),
        ).fetchall()
        return [row["tag"] for row in rows]

    def replace_tags(self, tags: list[str], section: str = "positive") -> list[str]:
        clean = list(dict.fromkeys(tag.strip() for tag in tags if tag.strip()))
        other_section = "negative" if section == "positive" else "positive"
        with self._connect() as connection:
            list_id = self._active_list_id(connection)
            weights = {
                row["tag"]: row["weight"]
                for row in connection.execute("SELECT tag, weight FROM tag_list_items WHERE list_id = ?", (list_id,))
            }
            other = [tag for tag in self._tags_of(connection, list_id, other_section) if tag not in clean]
            positives = clean if section == "positive" else other
            negatives = clean if section == "negative" else other
            entries = [(tag, "positive") for tag in positives] + [(tag, "negative") for tag in negatives]
            connection.execute("DELETE FROM tag_list_items WHERE list_id = ?", (list_id,))
            connection.executemany(
                "INSERT INTO tag_list_items(list_id, position, tag, section, weight) VALUES (?, ?, ?, ?, ?)",
                [
                    (list_id, position, tag, entry_section, weights.get(tag, 1.0))
                    for position, (tag, entry_section) in enumerate(entries)
                ],
            )
        return clean

    def add_tag(self, tag: str, section: str = "positive") -> None:
        with self._connect() as connection:
            # BEGIN IMMEDIATE takes the write lock first, so concurrent adds cannot interleave.
            connection.execute("BEGIN IMMEDIATE")
            list_id = self._active_list_id(connection)
            existing = connection.execute(
                "SELECT section FROM tag_list_items WHERE list_id = ? AND tag = ?", (list_id, tag)
            ).fetchone()
            if existing is not None and existing["section"] == section:
                return
            position = connection.execute(
                "SELECT COALESCE(MAX(position), -1) + 1 FROM tag_list_items WHERE list_id = ?", (list_id,)
            ).fetchone()[0]
            if existing is None:
                connection.execute(
                    "INSERT INTO tag_list_items(list_id, position, tag, section) VALUES (?, ?, ?, ?)",
                    (list_id, position, tag, section),
                )
            else:
                connection.execute(
                    "UPDATE tag_list_items SET section = ?, position = ? WHERE list_id = ? AND tag = ?",
                    (section, position, list_id, tag),
                )

    def move_tag(self, tag: str, before: str | None) -> None:
        with self._connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            list_id = self._active_list_id(connection)
            rows = [
                (row["tag"], row["section"], row["weight"])
                for row in connection.execute(
                    "SELECT tag, section, weight FROM tag_list_items WHERE list_id = ? ORDER BY position", (list_id,)
                )
            ]
            sections = {name: section for name, section, _ in rows}
            if tag not in sections or before == tag or (before is not None and sections.get(before) != sections[tag]):
                return
            moved = next(row for row in rows if row[0] == tag)
            rows.remove(moved)
            # Positions are one sequence per list, so the section's end is the end of the whole list.
            index = next(i for i, row in enumerate(rows) if row[0] == before) if before is not None else len(rows)
            rows.insert(index, moved)
            connection.execute("DELETE FROM tag_list_items WHERE list_id = ?", (list_id,))
            connection.executemany(
                "INSERT INTO tag_list_items(list_id, position, tag, section, weight) VALUES (?, ?, ?, ?, ?)",
                [(list_id, position, name, section, weight) for position, (name, section, weight) in enumerate(rows)],
            )

    def replace_active(
        self,
        tags: list[str],
        negative_tags: list[str],
        weights: dict[str, float],
        trigger: tuple[str, dict[str, bool]] | None = None,
    ) -> None:
        positive = list(dict.fromkeys(tag.strip() for tag in tags if tag.strip()))
        negative = [
            tag for tag in dict.fromkeys(tag.strip() for tag in negative_tags if tag.strip()) if tag not in positive
        ]
        entries = [(tag, "positive") for tag in positive] + [(tag, "negative") for tag in negative]
        with self._connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            list_id = self._active_list_id(connection)
            connection.execute("DELETE FROM tag_list_items WHERE list_id = ?", (list_id,))
            connection.executemany(
                "INSERT INTO tag_list_items(list_id, position, tag, section, weight) VALUES (?, ?, ?, ?, ?)",
                [
                    (list_id, position, tag, section, weights.get(tag, 1.0))
                    for position, (tag, section) in enumerate(entries)
                ],
            )
            if trigger is not None:
                self._write_trigger(connection, list_id, trigger[0], trigger[1])

    @staticmethod
    def _write_trigger(connection: sqlite3.Connection, list_id: int, text: str, links: dict[str, bool]) -> None:
        connection.execute("UPDATE tag_lists SET trigger_words = ? WHERE id = ?", (text, list_id))
        connection.execute("DELETE FROM tag_list_trigger_links WHERE list_id = ?", (list_id,))
        connection.executemany(
            "INSERT INTO tag_list_trigger_links(list_id, tag, added) VALUES (?, ?, ?)",
            [(list_id, tag, int(added)) for tag, added in links.items()],
        )

    @staticmethod
    def _trigger_of(connection: sqlite3.Connection, list_id: int) -> tuple[str, dict[str, bool]]:
        row = connection.execute("SELECT trigger_words FROM tag_lists WHERE id = ?", (list_id,)).fetchone()
        links = {
            link["tag"]: bool(link["added"])
            for link in connection.execute(
                "SELECT tag, added FROM tag_list_trigger_links WHERE list_id = ? ORDER BY rowid", (list_id,)
            )
        }
        return (row["trigger_words"] if row else ""), links

    def get_trigger_of(self, list_id: int) -> tuple[str, dict[str, bool]]:
        with self._connect() as connection:
            return self._trigger_of(connection, list_id)

    def set_trigger(self, text: str, tags: list[str] | None) -> None:
        with self._connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            list_id = self._active_list_id(connection)
            links = self._trigger_of(connection, list_id)[1]
            if tags is None:
                self._write_trigger(connection, list_id, text, links)
                return
            positive = self._tags_of(connection, list_id)
            negative = self._tags_of(connection, list_id, "negative")
            new_links, add, remove = plan_links(links, positive, negative, tags)
            connection.executemany(
                "DELETE FROM tag_list_items WHERE list_id = ? AND tag = ?", [(list_id, tag) for tag in remove]
            )
            position = connection.execute(
                "SELECT COALESCE(MAX(position), -1) + 1 FROM tag_list_items WHERE list_id = ?", (list_id,)
            ).fetchone()[0]
            connection.executemany(
                "INSERT INTO tag_list_items(list_id, position, tag, section) VALUES (?, ?, ?, 'positive')",
                [(list_id, position + index, tag) for index, tag in enumerate(add)],
            )
            self._write_trigger(connection, list_id, text, new_links)

    def remove_tag(self, tag: str) -> None:
        with self._connect() as connection:
            connection.execute(
                "DELETE FROM tag_list_items WHERE list_id = ? AND tag = ?", (self._active_list_id(connection), tag)
            )

    def get_weights(self) -> dict[str, float]:
        return self.get_weights_of(self.get_active_id())

    def get_weights_of(self, list_id: int) -> dict[str, float]:
        with self._connect() as connection:
            return self._weights_of(connection, list_id)

    @staticmethod
    def _weights_of(connection: sqlite3.Connection, list_id: int) -> dict[str, float]:
        rows = connection.execute(
            "SELECT tag, weight FROM tag_list_items WHERE list_id = ? AND weight != 1 ORDER BY position",
            (list_id,),
        ).fetchall()
        return {row["tag"]: row["weight"] for row in rows}

    def set_weights(self, weights: dict[str, float]) -> None:
        with self._connect() as connection:
            list_id = self._active_list_id(connection)
            connection.execute("UPDATE tag_list_items SET weight = 1 WHERE list_id = ?", (list_id,))
            connection.executemany(
                "UPDATE tag_list_items SET weight = ? WHERE list_id = ? AND tag = ?",
                [(weight, list_id, tag) for tag, weight in weights.items() if weight != 1.0],
            )

    def list_lists(self) -> list[dict[str, Any]]:
        with self._connect() as connection:
            rows = connection.execute(
                "SELECT l.id, l.name, COUNT(i.tag) AS count FROM tag_lists l "
                "LEFT JOIN tag_list_items i ON i.list_id = l.id AND i.section = 'positive' "
                "GROUP BY l.id ORDER BY l.id"
            ).fetchall()
        return [dict(row) for row in rows]

    def get_active_id(self) -> int:
        with self._connect() as connection:
            return self._active_list_id(connection)

    def get_tags_of(self, list_id: int, section: str = "positive") -> list[str]:
        with self._connect() as connection:
            return self._tags_of(connection, list_id, section)

    def list_presets(self) -> dict[str, dict[str, Any]]:
        with self._connect() as connection:
            rows = connection.execute("SELECT name, options FROM prompt_presets ORDER BY name").fetchall()
        return {row["name"]: json.loads(row["options"]) for row in rows}

    def save_preset(self, name: str, options: dict[str, Any]) -> None:
        with self._connect() as connection:
            connection.execute(
                "INSERT INTO prompt_presets(name, options) VALUES (?, ?) "
                "ON CONFLICT(name) DO UPDATE SET options=excluded.options",
                (name, json.dumps(options, ensure_ascii=False)),
            )

    def delete_preset(self, name: str) -> None:
        with self._connect() as connection:
            connection.execute("DELETE FROM prompt_presets WHERE name = ?", (name,))

    def list_lora_presets(self) -> dict[str, str]:
        with self._connect() as connection:
            rows = connection.execute("SELECT name, text FROM lora_presets ORDER BY name").fetchall()
        return {row["name"]: row["text"] for row in rows}

    def save_lora_preset(self, name: str, text: str) -> None:
        with self._connect() as connection:
            connection.execute(
                "INSERT INTO lora_presets(name, text) VALUES (?, ?) ON CONFLICT(name) DO UPDATE SET text = excluded.text",
                (name, text),
            )

    def delete_lora_preset(self, name: str) -> None:
        with self._connect() as connection:
            connection.execute("DELETE FROM lora_presets WHERE name = ?", (name,))

    def create_list(self, name: str) -> int:
        try:
            with self._connect() as connection:
                connection.execute("UPDATE tag_lists SET is_active = 0")
                created = connection.execute("INSERT INTO tag_lists(name, is_active) VALUES (?, 1)", (name,)).lastrowid
                assert created is not None
                return created
        except sqlite3.IntegrityError:
            raise DuplicateListName(name) from None

    def duplicate_list(self, list_id: int, name: str) -> int:
        try:
            with self._connect() as connection:
                connection.execute("BEGIN IMMEDIATE")
                trigger = connection.execute("SELECT trigger_words FROM tag_lists WHERE id = ?", (list_id,)).fetchone()
                if trigger is None:
                    raise KeyError(list_id)
                connection.execute("UPDATE tag_lists SET is_active = 0")
                created = connection.execute(
                    "INSERT INTO tag_lists(name, is_active, trigger_words) VALUES (?, 1, ?)",
                    (name, trigger["trigger_words"]),
                ).lastrowid
                assert created is not None
                connection.execute(
                    "INSERT INTO tag_list_items(list_id, position, tag, section, weight) "
                    "SELECT ?, position, tag, section, weight FROM tag_list_items WHERE list_id = ? ORDER BY position",
                    (created, list_id),
                )
                connection.execute(
                    "INSERT INTO tag_list_trigger_links(list_id, tag, added) "
                    "SELECT ?, tag, added FROM tag_list_trigger_links WHERE list_id = ? ORDER BY rowid",
                    (created, list_id),
                )
                return created
        except sqlite3.IntegrityError:
            raise DuplicateListName(name) from None

    def rename_list(self, list_id: int, name: str) -> None:
        try:
            with self._connect() as connection:
                connection.execute("UPDATE tag_lists SET name = ? WHERE id = ?", (name, list_id))
        except sqlite3.IntegrityError:
            raise DuplicateListName(name) from None

    def delete_list(self, list_id: int) -> None:
        with self._connect() as connection:
            connection.execute("DELETE FROM tag_list_items WHERE list_id = ?", (list_id,))
            connection.execute("DELETE FROM tag_list_trigger_links WHERE list_id = ?", (list_id,))
            connection.execute("DELETE FROM tag_lists WHERE id = ?", (list_id,))
            if connection.execute("SELECT 1 FROM tag_lists WHERE is_active = 1").fetchone() is None:
                connection.execute("UPDATE tag_lists SET is_active = 1 WHERE id = (SELECT MIN(id) FROM tag_lists)")

    def set_active(self, list_id: int) -> None:
        with self._connect() as connection:
            connection.execute("UPDATE tag_lists SET is_active = (id = ?)", (list_id,))

    def get_mapping(self, query: str) -> str | None:
        with self._connect() as connection:
            row = connection.execute("SELECT tag FROM local_mapping WHERE chinese_query = ?", (query,)).fetchone()
        return row["tag"] if row else None

    def set_mapping(self, query: str, tag: str) -> None:
        with self._connect() as connection:
            connection.execute(
                "INSERT INTO local_mapping(chinese_query, tag) VALUES (?, ?) "
                "ON CONFLICT(chinese_query) DO UPDATE SET tag=excluded.tag, updated_at=CURRENT_TIMESTAMP",
                (query, tag),
            )

    def get_localizations(self, tags: list[str]) -> dict[str, dict[str, str]]:
        if not tags:
            return {}
        placeholders = ",".join("?" for _ in tags)
        with self._connect() as connection:
            rows = connection.execute(
                f"SELECT tag, chinese_name, description FROM tag_localizations WHERE tag IN ({placeholders})",
                tags,
            ).fetchall()
        return {
            row["tag"]: {
                "chinese_name": row["chinese_name"],
                "description": row["description"],
            }
            for row in rows
        }

    def save_localizations(
        self,
        items: list[dict[str, str]],
        *,
        provider: str,
        model: str,
    ) -> None:
        rows = [
            (
                item["name"],
                item["chinese_name"],
                fold(item["chinese_name"]),
                item.get("description", ""),
                provider,
                model,
            )
            for item in items
            if isinstance(item.get("name"), str) and isinstance(item.get("chinese_name"), str)
        ]
        if not rows:
            return
        with self._connect() as connection:
            connection.executemany(
                """
                INSERT INTO tag_localizations(tag, chinese_name, chinese_key, description, provider, model)
                VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(tag) DO UPDATE SET
                    chinese_name=excluded.chinese_name,
                    chinese_key=excluded.chinese_key,
                    description=excluded.description,
                    provider=excluded.provider,
                    model=excluded.model,
                    updated_at=CURRENT_TIMESTAMP
                """,
                rows,
            )

    def get_categories(self, tags: list[str]) -> dict[str, str]:
        if not tags:
            return {}
        placeholders = ",".join("?" for _ in tags)
        with self._connect() as connection:
            rows = connection.execute(
                f"SELECT tag, category FROM tag_categories WHERE tag IN ({placeholders})", tags
            ).fetchall()
        return {row["tag"]: row["category"] for row in rows}

    def save_categories(self, categories: dict[str, str]) -> None:
        if not categories:
            return
        with self._connect() as connection:
            connection.executemany(
                "INSERT INTO tag_categories(tag, category) VALUES (?, ?) "
                "ON CONFLICT(tag) DO UPDATE SET category=excluded.category",
                categories.items(),
            )

    def recent_tags(self) -> list[str]:
        with self._connect() as connection:
            rows = connection.execute("SELECT tag FROM recent_tags ORDER BY used_at DESC").fetchall()
        return [row["tag"] for row in rows]

    def record_recent(self, tag: str) -> None:
        with self._connect() as connection:
            connection.execute(
                "INSERT INTO recent_tags(tag, used_at) VALUES (?, (SELECT COALESCE(MAX(used_at), 0) + 1 FROM recent_tags)) "
                "ON CONFLICT(tag) DO UPDATE SET used_at = excluded.used_at",
                (tag,),
            )
            connection.execute(
                "DELETE FROM recent_tags WHERE tag NOT IN (SELECT tag FROM recent_tags ORDER BY used_at DESC LIMIT ?)",
                (RECENT_TAG_LIMIT,),
            )

    def clear_recent(self) -> None:
        with self._connect() as connection:
            connection.execute("DELETE FROM recent_tags")

    def favorite_tags(self) -> list[str]:
        with self._connect() as connection:
            return self._favorites(connection)

    @staticmethod
    def _favorites(connection: sqlite3.Connection) -> list[str]:
        rows = connection.execute("SELECT tag FROM favorite_tags ORDER BY added_at DESC").fetchall()
        return [row["tag"] for row in rows]

    def set_favorite(self, tag: str, favorite: bool) -> None:
        with self._connect() as connection:
            if favorite:
                connection.execute(
                    "INSERT OR IGNORE INTO favorite_tags(tag, added_at) "
                    "VALUES (?, (SELECT COALESCE(MAX(added_at), 0) + 1 FROM favorite_tags))",
                    (tag,),
                )
            else:
                connection.execute("DELETE FROM favorite_tags WHERE tag = ?", (tag,))

    def saved_example_urls(self, tag: str, newer_than: float) -> list[str] | None:
        with self._connect() as connection:
            row = connection.execute(
                "SELECT urls FROM tag_example_lists WHERE tag = ? AND saved_at >= ?", (tag, newer_than)
            ).fetchone()
        return [str(url) for url in json.loads(row["urls"])] if row else None

    def add_lan_device(self, name: str, token_hash: str, created_at: float) -> int:
        with self._connect() as connection:
            cursor = connection.execute(
                "INSERT INTO lan_devices(name, token_hash, created_at) VALUES (?, ?, ?)", (name, token_hash, created_at)
            )
            return int(cursor.lastrowid or 0)

    def has_lan_device(self, token_hash: str) -> bool:
        with self._connect() as connection:
            return connection.execute("SELECT 1 FROM lan_devices WHERE token_hash = ?", (token_hash,)).fetchone() is not None

    def touch_lan_device(self, token_hash: str, at: float) -> None:
        with self._connect() as connection:
            connection.execute("UPDATE lan_devices SET last_seen = ? WHERE token_hash = ?", (at, token_hash))

    def list_lan_devices(self) -> list[dict[str, Any]]:
        with self._connect() as connection:
            rows = connection.execute("SELECT id, name, created_at, last_seen FROM lan_devices ORDER BY id").fetchall()
        return [dict(row) for row in rows]

    def remove_lan_device(self, device_id: int) -> bool:
        with self._connect() as connection:
            return connection.execute("DELETE FROM lan_devices WHERE id = ?", (device_id,)).rowcount > 0

    def save_example_urls(self, tag: str, urls: list[str], saved_at: float, older_than: float) -> None:
        with self._connect() as connection:
            connection.execute("DELETE FROM tag_example_lists WHERE saved_at < ?", (older_than,))
            connection.execute(
                "INSERT INTO tag_example_lists(tag, urls, saved_at) VALUES (?, ?, ?) "
                "ON CONFLICT(tag) DO UPDATE SET urls = excluded.urls, saved_at = excluded.saved_at",
                (tag, json.dumps(urls), saved_at),
            )

    def export_backup(self) -> dict[str, Any]:
        with self._connect() as connection:
            mappings = connection.execute("SELECT chinese_query, tag FROM local_mapping ORDER BY chinese_query").fetchall()
            tag_lists = [
                {
                    "name": row["name"],
                    "tags": self._tags_of(connection, row["id"]),
                    "negative_tags": self._tags_of(connection, row["id"], "negative"),
                    "weights": self._weights_of(connection, row["id"]),
                    "trigger_words": row["trigger_words"],
                    "trigger_links": self._trigger_of(connection, row["id"])[1],
                    "active": bool(row["is_active"]),
                }
                for row in connection.execute(
                    "SELECT id, name, is_active, trigger_words FROM tag_lists ORDER BY id"
                ).fetchall()
            ]
            active_tags = self._tags_of(connection, self._active_list_id(connection))
            presets = connection.execute("SELECT name, options FROM prompt_presets ORDER BY name").fetchall()
            lora_presets = connection.execute("SELECT name, text FROM lora_presets ORDER BY name").fetchall()
            favorites = self._favorites(connection)
        return {
            "version": backup.BACKUP_VERSION,
            "settings": self.get(),
            "tag_list": active_tags,
            "tag_lists": tag_lists,
            "prompt_presets": [{"name": row["name"], "options": json.loads(row["options"])} for row in presets],
            "lora_presets": [{"name": row["name"], "text": row["text"]} for row in lora_presets],
            "local_mappings": [dict(row) for row in mappings],
            "favorite_tags": favorites,
        }

    def restore_backup(self, data: Any, *, apply: bool) -> dict[str, Any]:
        """Merge a backup into this database (add-only); with apply=False only report what would change."""
        plan = backup.plan_restore(self.export_backup(), data)
        if apply:
            additions = plan["additions"]
            with self._connect() as connection:
                connection.executemany(
                    "INSERT INTO local_mapping(chinese_query, tag) VALUES (?, ?)", additions["mappings"].items()
                )
                for name, content in additions["tag_lists"].items():
                    # The plan only lets an existing list through when it is empty, so reuse it as is.
                    existing = connection.execute("SELECT id FROM tag_lists WHERE name = ?", (name,)).fetchone()
                    list_id = (
                        existing["id"]
                        if existing
                        else connection.execute("INSERT INTO tag_lists(name, is_active) VALUES (?, 0)", (name,)).lastrowid
                    )
                    entries = [(tag, "positive") for tag in content["tags"]] + [
                        (tag, "negative") for tag in content["negative_tags"]
                    ]
                    connection.executemany(
                        "INSERT INTO tag_list_items(list_id, position, tag, section, weight) VALUES (?, ?, ?, ?, ?)",
                        [
                            (list_id, position, tag, section, content["weights"].get(tag, 1.0))
                            for position, (tag, section) in enumerate(entries)
                        ],
                    )
                    assert list_id is not None
                    self._write_trigger(connection, list_id, content["trigger_words"], content["trigger_links"])
                connection.executemany(
                    "INSERT INTO prompt_presets(name, options) VALUES (?, ?)",
                    [(name, json.dumps(options, ensure_ascii=False)) for name, options in additions["prompt_presets"].items()],
                )
                connection.executemany(
                    "INSERT INTO lora_presets(name, text) VALUES (?, ?)", additions["lora_presets"].items()
                )
                # Restored favorites go behind the current ones, keeping their own newest-first order.
                oldest = connection.execute("SELECT COALESCE(MIN(added_at), 1) FROM favorite_tags").fetchone()[0]
                connection.executemany(
                    "INSERT OR IGNORE INTO favorite_tags(tag, added_at) VALUES (?, ?)",
                    [(tag, oldest - 1 - index) for index, tag in enumerate(additions["favorite_tags"])],
                )
        return plan["summary"]


def refold_chinese(connection: sqlite3.Connection) -> None:
    """(Re)compute the folded Chinese keys (ADR 0019); also used after Tag data is copied in from elsewhere."""
    connection.create_function("zh_fold", 1, fold, deterministic=True)
    for table, column, source in (
        ("tag_localizations", "chinese_key", "chinese_name"),
        ("tag_catalog_other_names", "name_key", "other_name"),
    ):
        columns = {row[1] for row in connection.execute(f"PRAGMA main.table_info({table})")}
        if column not in columns:
            connection.execute(f"ALTER TABLE main.{table} ADD COLUMN {column} TEXT NOT NULL DEFAULT ''")
        connection.execute(f"UPDATE main.{table} SET {column} = zh_fold({source})")
        connection.execute(f"CREATE INDEX IF NOT EXISTS main.{table}_by_{column} ON {table}({column})")


SqliteStore.MIGRATIONS = [
    SqliteStore._migration_1_baseline,
    SqliteStore._migration_2_tag_stats,
    SqliteStore._migration_3_tag_database,
    SqliteStore._migration_4_tag_similarity,
    SqliteStore._migration_5_personal_tags,
    SqliteStore._migration_6_trigger_words,
    SqliteStore._migration_7_chinese_fold,
    SqliteStore._migration_8_lora_presets,
    SqliteStore._migration_9_traditional_names,
    SqliteStore._migration_10_example_lists,
    SqliteStore._migration_11_lan_devices,
    SqliteStore._migration_12_lan_last_seen,
]


def convert_localizations_to_traditional(connection: sqlite3.Connection) -> int:
    """Rewrite Simplified Chinese names and descriptions in Traditional, with their folded keys; returns rows changed."""
    rows = connection.execute("SELECT tag, chinese_name, description FROM tag_localizations").fetchall()
    changed = []
    for tag, name, description in rows:
        new_name, new_description = to_traditional(name), to_traditional(description)
        if (new_name, new_description) != (name, description):
            changed.append((new_name, fold(new_name), new_description, tag))
    connection.executemany(
        "UPDATE tag_localizations SET chinese_name = ?, chinese_key = ?, description = ? WHERE tag = ?", changed
    )
    return len(changed)
