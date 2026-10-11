from __future__ import annotations

import json
import os
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import httpx
import keyring

# Same value as DEFAULT_TAG_LIST_NAME in main.py; importing it here would be circular.
DEFAULT_TAG_LIST_NAME = "預設"
SCENE_TAG_LIMIT = 30


def application_data_dir() -> Path:
    root = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local"))
    path = root / "DanbooruTagExplorer"
    path.mkdir(parents=True, exist_ok=True)
    return path


class SqliteStore:
    def __init__(self, database_path: Path | None = None) -> None:
        self.database_path = database_path or application_data_dir() / "danbooru_tag_explorer.sqlite3"
        self._initialize()

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        connection = sqlite3.connect(self.database_path)
        connection.row_factory = sqlite3.Row
        try:
            with connection:
                yield connection
        finally:
            connection.close()

    def _initialize(self) -> None:
        with self._connect() as connection:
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

    def get(self) -> dict[str, str]:
        defaults = {
            "inference_provider": "strata",
            "strata_model": "qwen3.8-flash-next-coder-iq1_m",
            "strata_endpoint": "http://127.0.0.1:8080",
            "gemini_model": "gemini-2.5-flash",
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

    def get_weights(self) -> dict[str, float]:
        return self.get_weights_of(self.get_active_id())

    def get_weights_of(self, list_id: int) -> dict[str, float]:
        with self._connect() as connection:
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

    def create_list(self, name: str) -> int:
        with self._connect() as connection:
            connection.execute("UPDATE tag_lists SET is_active = 0")
            return connection.execute("INSERT INTO tag_lists(name, is_active) VALUES (?, 1)", (name,)).lastrowid

    def rename_list(self, list_id: int, name: str) -> None:
        with self._connect() as connection:
            connection.execute("UPDATE tag_lists SET name = ? WHERE id = ?", (name, list_id))

    def delete_list(self, list_id: int) -> None:
        with self._connect() as connection:
            connection.execute("DELETE FROM tag_list_items WHERE list_id = ?", (list_id,))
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
                INSERT INTO tag_localizations(tag, chinese_name, description, provider, model)
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(tag) DO UPDATE SET
                    chinese_name=excluded.chinese_name,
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

    def export_backup(self) -> dict[str, Any]:
        with self._connect() as connection:
            mappings = connection.execute("SELECT chinese_query, tag FROM local_mapping ORDER BY chinese_query").fetchall()
        with self._connect() as connection:
            tag_lists = [
                {
                    "name": row["name"],
                    "tags": self._tags_of(connection, row["id"]),
                    "negative_tags": self._tags_of(connection, row["id"], "negative"),
                    "weights": self.get_weights_of(row["id"]),
                    "active": bool(row["is_active"]),
                }
                for row in connection.execute("SELECT id, name, is_active FROM tag_lists ORDER BY id").fetchall()
            ]
        return {
            "version": 1,
            "settings": self.get(),
            "tag_list": self.get_tags(),
            "tag_lists": tag_lists,
            "prompt_presets": [{"name": name, "options": options} for name, options in self.list_presets().items()],
            "local_mappings": [dict(row) for row in mappings],
        }


class WindowsCredentialStore:
    service_name = "Danbooru Tag Explorer"

    def set(self, name: str, value: str) -> None:
        keyring.set_password(self.service_name, name, value)

    def is_configured(self, name: str) -> bool:
        return bool(keyring.get_password(self.service_name, name))

    def get_secret(self, name: str) -> str | None:
        return keyring.get_password(self.service_name, name)


class DanbooruGateway:
    base_url = "https://danbooru.donmai.us"

    def __init__(self, client: httpx.Client | None = None) -> None:
        self._client = client or httpx.Client(
            headers={"User-Agent": "DanbooruTagExplorer/0.1 (local personal tool)"},
            timeout=12,
        )

    def search_tags(self, query: str) -> list[dict[str, Any]]:
        search = query.strip().lower().replace(" ", "_")
        if not search:
            return []
        try:
            response = self._client.get(
                f"{self.base_url}/autocomplete.json",
                params={"search[query]": search, "search[type]": "tag", "limit": 20},
            )
            response.raise_for_status()
            payload = response.json()
        except (httpx.HTTPError, ValueError):
            return []

        candidates: list[dict[str, Any]] = []
        for item in payload if isinstance(payload, list) else []:
            name = item.get("value") or item.get("label")
            if not isinstance(name, str) or "deprecated" in str(item.get("category", "")).lower():
                continue
            candidates.append(
                {
                    "name": name,
                    "category": item.get("category"),
                    "post_count": item.get("post_count", 0),
                    "source": "danbooru_direct",
                }
            )
        return candidates

    def verify_tags(self, names: list[str]) -> list[dict[str, Any]]:
        """Return the names that exist on Danbooru as active tags with posts."""
        unique = list(dict.fromkeys(name for name in names if name))
        if not unique:
            return []
        try:
            response = self._client.get(
                f"{self.base_url}/tags.json",
                params={"search[name_comma]": ",".join(unique), "limit": len(unique)},
            )
            response.raise_for_status()
            payload = response.json()
        except (httpx.HTTPError, ValueError):
            return []
        verified: list[dict[str, Any]] = []
        for item in payload if isinstance(payload, list) else []:
            if not isinstance(item, dict) or not isinstance(item.get("name"), str):
                continue
            if item.get("is_deprecated") is True or not item.get("post_count"):
                continue
            verified.append(
                {"name": item["name"], "category": item.get("category"), "post_count": item["post_count"]}
            )
        return verified

    def related_tags(self, tag_name: str, order: str = "cosine") -> list[dict[str, Any]]:
        try:
            response = self._client.get(
                f"{self.base_url}/related_tag.json",
                params={"search[query]": tag_name, "search[order]": order, "limit": 20},
            )
            response.raise_for_status()
            payload = response.json()
        except (httpx.HTTPError, ValueError):
            return []
        records = payload.get("related_tags", []) if isinstance(payload, dict) else payload
        related: list[dict[str, Any]] = []
        for record in records if isinstance(records, list) else []:
            if not isinstance(record, dict):
                continue
            tag = record.get("tag", record)
            if not isinstance(tag, dict):
                continue
            name = tag.get("name")
            if not isinstance(name, str) or name == tag_name or tag.get("is_deprecated") is True:
                continue
            related.append(
                {
                    "name": name,
                    "post_count": tag.get("post_count", 0),
                    "source": "danbooru_related",
                }
            )
            if len(related) == 20:
                break
        return related


class ConfiguredAiProvider:
    def __init__(
        self,
        settings: SqliteStore,
        credentials: WindowsCredentialStore,
        client: httpx.Client | None = None,
    ) -> None:
        self.settings = settings
        self.credentials = credentials
        self._client = client or httpx.Client(timeout=45)

    def infer_candidates(self, query: str) -> list[dict[str, Any]]:
        return self._request(query, "將此中文或英文概念轉成可能存在的 Danbooru 英文標籤")

    def infer_similar_tags(self, tag: str) -> list[dict[str, Any]]:
        return self._request(tag, "列出語意相近、可能存在的 Danbooru 英文標籤")

    def infer_scene_tags(self, text: str) -> list[dict[str, Any]]:
        return self._request(
            text,
            "將這段場景描述拆解成多個可能存在的 Danbooru 英文標籤，涵蓋人數、角色特徵、服裝、動作、表情、背景與構圖",
            limit=SCENE_TAG_LIMIT,
            names_only=True,
        )

    def localize_tags(self, tags: list[str]) -> list[dict[str, Any]]:
        clean = [tag.strip() for tag in tags if isinstance(tag, str) and tag.strip()][:5]
        if not clean:
            return []
        indexed_tags = "\n".join(f"[{index}] {tag}" for index, tag in enumerate(clean))
        prompt = (
            f"Translate all {len(clean)} Danbooru tags below into Traditional Chinese. "
            f"Return exactly {len(clean)} objects and only this JSON shape: "
            '{"translations":[{"index":0,"chinese_name":"short Traditional Chinese name",'
            '"description":"one Traditional Chinese sentence"}]}. '
            f"Keep index as an integer from 0 through {len(clean) - 1}. "
            "Do not output or rewrite the English tag.\n"
            f"Input:\n{indexed_tags}"
        )
        data = self._complete(prompt)
        items = data.get("translations", []) if isinstance(data, dict) else []
        localized: list[dict[str, Any]] = []
        seen_indices: set[int] = set()
        for item in items if isinstance(items, list) else []:
            if not isinstance(item, dict):
                continue
            index = item.get("index")
            chinese_name = item.get("chinese_name")
            if isinstance(index, bool) or not isinstance(index, int):
                continue
            if index < 0 or index >= len(clean) or index in seen_indices:
                continue
            if not isinstance(chinese_name, str) or not chinese_name.strip():
                continue
            seen_indices.add(index)
            localized.append(
                {
                    "name": clean[index],
                    "chinese_name": chinese_name.strip(),
                    "description": item.get("description", "") if isinstance(item.get("description"), str) else "",
                }
            )
        localized.sort(key=lambda item: clean.index(item["name"]))
        return localized

    def _request(self, value: str, task: str, limit: int = 10, names_only: bool = False) -> list[dict[str, Any]]:
        shape = (
            '{"tags":[{"name":"english_tag"}]}'
            if names_only
            else '{"tags":[{"name":"english_tag","chinese_name":"簡短中文","description":"一句中文說明"}]}'
        )
        prompt = (
            f"{task}。輸入：{value!r}。只回傳 JSON 物件，格式為 "
            f"{shape}。"
            f"最多 {limit} 筆；不要臆造說明以外的文字。"
        )
        data = self._complete(prompt)
        tags = data.get("tags", []) if isinstance(data, dict) else []
        return [
            {
                "name": item["name"],
                "chinese_name": item.get("chinese_name", ""),
                "description": item.get("description", ""),
                "source": "ai_inference",
            }
            for item in tags
            if isinstance(item, dict) and isinstance(item.get("name"), str)
        ]

    def _complete(self, prompt: str) -> dict[str, Any]:
        settings = self.settings.get()
        if settings["inference_provider"] == "strata":
            return self._strata(prompt, settings)
        return self._gemini(prompt, settings)

    def _strata(self, prompt: str, settings: dict[str, str]) -> dict[str, Any]:
        response = self._client.post(
            f"{settings['strata_endpoint'].rstrip('/')}/v1/chat/completions",
            json={
                "model": settings["strata_model"],
                "stream": False,
                "temperature": 0,
                "response_format": {"type": "json_object"},
                # Strata serves a reasoning model; thinking pushes a 5-tag batch past the client timeout.
                "chat_template_kwargs": {"enable_thinking": False},
                "messages": [{"role": "user", "content": prompt}],
            },
        )
        response.raise_for_status()
        return json.loads(response.json()["choices"][0]["message"]["content"])

    def _gemini(self, prompt: str, settings: dict[str, str]) -> dict[str, Any]:
        api_key = self.credentials.get_secret("gemini_api_key")
        if not api_key:
            raise RuntimeError("Gemini API key is not configured")
        response = self._client.post(
            f"https://generativelanguage.googleapis.com/v1beta/models/{settings['gemini_model']}:generateContent",
            headers={"x-goog-api-key": api_key},
            json={"contents": [{"parts": [{"text": prompt}]}], "generationConfig": {"responseMimeType": "application/json"}},
        )
        response.raise_for_status()
        text = response.json()["candidates"][0]["content"]["parts"][0]["text"]
        return json.loads(text)
