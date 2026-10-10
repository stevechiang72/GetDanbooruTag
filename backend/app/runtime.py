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
                CREATE TABLE IF NOT EXISTS tag_list (position INTEGER PRIMARY KEY, tag TEXT NOT NULL UNIQUE);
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

    def get(self) -> dict[str, str]:
        defaults = {
            "inference_provider": "ollama",
            "ollama_model": "translategemma:4b",
            "ollama_endpoint": "http://127.0.0.1:11434",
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

    def get_tags(self) -> list[str]:
        with self._connect() as connection:
            rows = connection.execute("SELECT tag FROM tag_list ORDER BY position").fetchall()
        return [row["tag"] for row in rows]

    def replace_tags(self, tags: list[str]) -> list[str]:
        clean = list(dict.fromkeys(tag.strip() for tag in tags if tag.strip()))
        with self._connect() as connection:
            connection.execute("DELETE FROM tag_list")
            connection.executemany("INSERT INTO tag_list(position, tag) VALUES (?, ?)", enumerate(clean))
        return clean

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

    def export_backup(self) -> dict[str, Any]:
        with self._connect() as connection:
            mappings = connection.execute("SELECT chinese_query, tag FROM local_mapping ORDER BY chinese_query").fetchall()
        return {"version": 1, "settings": self.get(), "tag_list": self.get_tags(), "local_mappings": [dict(row) for row in mappings]}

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

    def _request(self, value: str, task: str) -> list[dict[str, Any]]:
        prompt = (
            f"{task}。輸入：{value!r}。只回傳 JSON 物件，格式為 "
            '{"tags":[{"name":"english_tag","chinese_name":"簡短中文","description":"一句中文說明"}]}。'
            "最多 10 筆；不要臆造說明以外的文字。"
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
        if settings["inference_provider"] == "ollama":
            return self._ollama(prompt, settings)
        return self._gemini(prompt, settings)

    def _ollama(self, prompt: str, settings: dict[str, str]) -> dict[str, Any]:
        response = self._client.post(
            f"{settings['ollama_endpoint'].rstrip('/')}/api/chat",
            json={"model": settings["ollama_model"], "stream": False, "format": "json", "messages": [{"role": "user", "content": prompt}]},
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
