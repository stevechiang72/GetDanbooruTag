"""Danbooru HTTP access and its short-lived cache (ADR 0009)."""

from __future__ import annotations

import time
from collections.abc import Callable, Iterator
from typing import Any

import httpx

from .cache import TtlCache
from .errors import DanbooruUnavailable


class DanbooruGateway:
    base_url = "https://danbooru.donmai.us"
    # Worth one more try: rate limiting and short outages usually clear within a moment.
    retryable_statuses = frozenset({429, 502, 503, 504})

    def __init__(self, client: httpx.Client | None = None, retry_delay: float = 0.5) -> None:
        self._client = client or httpx.Client(
            headers={"User-Agent": "DanbooruTagExplorer/0.1 (local personal tool)"},
            timeout=12,
        )
        self._retry_delay = retry_delay

    def _get_json(self, path: str, params: dict[str, Any]) -> Any:
        """GET a Danbooru JSON endpoint, retrying once; raise DanbooruUnavailable if it still fails."""
        for attempt in range(2):
            try:
                response = self._client.get(f"{self.base_url}{path}", params=params)
                if attempt == 0 and response.status_code in self.retryable_statuses:
                    time.sleep(self._retry_delay)
                    continue
                response.raise_for_status()
                return response.json()
            except httpx.TransportError as error:
                if attempt == 0:
                    time.sleep(self._retry_delay)
                    continue
                raise DanbooruUnavailable(type(error).__name__) from None
            except (httpx.HTTPError, ValueError) as error:
                raise DanbooruUnavailable(type(error).__name__) from None
        raise DanbooruUnavailable("HTTPStatusError")

    def search_tags(self, query: str) -> list[dict[str, Any]]:
        search = query.strip().lower().replace(" ", "_")
        if not search:
            return []
        payload = self._get_json(
            "/autocomplete.json", {"search[query]": search, "search[type]": "tag", "limit": 20}
        )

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
        payload = self._get_json("/tags.json", {"search[name_comma]": ",".join(unique), "limit": len(unique)})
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
        payload = self._get_json(
            "/related_tag.json", {"search[query]": tag_name, "search[order]": order, "limit": 20}
        )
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
                    "category": tag.get("category"),
                    "post_count": tag.get("post_count", 0),
                    "source": "danbooru_related",
                }
            )
            if len(related) == 20:
                break
        return related


class CachingGateway:
    """Remember Danbooru answers briefly so repeated searches and list analysis do not hit the network.

    Failures are never cached. verify_tags is cached per tag, and a tag Danbooru did not return
    (missing, deprecated or empty) is remembered for a shorter time since it may be created later.
    """

    def __init__(
        self,
        inner: Any,
        *,
        ttl: float = 600,
        missing_ttl: float = 120,
        clock: Callable[[], float] = time.monotonic,
        stats_store: Any = None,
        stats_max_age: float = 24 * 3600,
        wall_clock: Callable[[], float] = time.time,
    ) -> None:
        self._inner = inner
        self._missing_ttl = missing_ttl
        # Optional persistent layer for tags that exist: post counts survive restarts for a day.
        self._stats_store = stats_store
        self._stats_max_age = stats_max_age
        self._wall_clock = wall_clock
        self._cache = TtlCache(ttl, clock=clock)

    def search_tags(self, query: str) -> list[dict[str, Any]]:
        key = ("search", query.strip().lower().replace(" ", "_"))
        hit, value = self._cache.get(key)
        if not hit:
            value = self._inner.search_tags(query)
            self._cache.set(key, value)
        return [dict(item) for item in value]

    def related_tags(self, tag: str, order: str = "cosine") -> list[dict[str, Any]]:
        key = ("related", tag, order)
        hit, value = self._cache.get(key)
        if not hit:
            value = self._inner.related_tags(tag, order)
            self._cache.set(key, value)
        return [dict(item) for item in value]

    def verify_tags(self, names: list[str]) -> list[dict[str, Any]]:
        unique = list(dict.fromkeys(name for name in names if name))
        results: dict[str, dict[str, Any] | None] = {}
        uncached: list[str] = []
        for name in unique:
            hit, value = self._cache.get(("tag", name))
            if hit:
                results[name] = value
            else:
                uncached.append(name)
        if uncached and self._stats_store is not None:
            stored = self._stats_store.get_tag_stats(uncached, newer_than=self._wall_clock() - self._stats_max_age)
            for name, tag in stored.items():
                results[name] = tag
                self._cache.set(("tag", name), tag)
            uncached = [name for name in uncached if name not in stored]
        if uncached:
            found = {item["name"]: item for item in self._inner.verify_tags(uncached)}
            if self._stats_store is not None and found:
                self._stats_store.save_tag_stats(list(found.values()), checked_at=self._wall_clock())
            for name in uncached:
                tag = found.get(name)
                results[name] = tag
                self._cache.set(("tag", name), tag, None if tag else self._missing_ttl)
            # Danbooru may answer with a canonical name that differs from the requested one.
            for name, tag in found.items():
                results.setdefault(name, tag)
        ordered = [*unique, *(name for name in results if name not in unique)]
        return [dict(tag) for tag in (results[name] for name in ordered) if tag is not None]


class DanbooruDownloader:
    """Pages through Danbooru's full listings for the local Tag Database (ADR 0011).

    Uses cursor paging (page=b<id>, newest first) so it is not limited to Danbooru's page cap, waits
    between requests to stay polite, and backs off on rate limiting. Each page is yielded as soon as it
    arrives so the caller can store it and report progress.
    """

    base_url = DanbooruGateway.base_url
    page_size = 1000

    def __init__(
        self,
        client: httpx.Client | None = None,
        *,
        pause: float = 0.5,
        sleep: Callable[[float], None] = time.sleep,
        max_attempts: int = 5,
    ) -> None:
        self._client = client or httpx.Client(
            headers={"User-Agent": "DanbooruTagExplorer/0.1 (local personal tool)"},
            timeout=60,
        )
        self._pause = pause
        self._sleep = sleep
        self._max_attempts = max_attempts

    def _get(self, path: str, params: dict[str, Any]) -> list[dict[str, Any]]:
        for attempt in range(self._max_attempts):
            try:
                response = self._client.get(f"{self.base_url}{path}", params=params)
            except httpx.TransportError as error:
                if attempt + 1 == self._max_attempts:
                    raise DanbooruUnavailable(type(error).__name__) from None
                self._sleep(2 ** attempt)
                continue
            if response.status_code in DanbooruGateway.retryable_statuses and attempt + 1 < self._max_attempts:
                self._sleep(5 * 2 ** attempt)
                continue
            try:
                response.raise_for_status()
                payload = response.json()
            except (httpx.HTTPError, ValueError) as error:
                raise DanbooruUnavailable(type(error).__name__) from None
            return [item for item in payload if isinstance(item, dict)] if isinstance(payload, list) else []
        raise DanbooruUnavailable("HTTPStatusError")

    def _pages(self, path: str, params: dict[str, str]) -> Iterator[list[dict[str, Any]]]:
        cursor: int | None = None
        while True:
            page = self._get(path, {**params, "limit": str(self.page_size), "page": f"b{cursor}" if cursor else "b999999999"})
            ids = [item["id"] for item in page if isinstance(item.get("id"), int)]
            if not ids:
                return
            yield page
            if len(page) < self.page_size:
                return
            cursor = min(ids)
            self._sleep(self._pause)

    def tag_pages(self, categories: str, min_posts: int) -> Iterator[list[dict[str, Any]]]:
        """Active tags of the given categories (e.g. "0,5") with at least min_posts posts."""
        params = {
            "search[category]": categories,
            "search[post_count]": f">={min_posts}",
            "search[is_deprecated]": "false",
            "only": "id,name,category,post_count",
        }
        for page in self._pages("/tags.json", params):
            yield [
                {"name": item["name"], "category": item["category"], "post_count": item["post_count"]}
                for item in page
                if isinstance(item.get("name"), str)
                and isinstance(item.get("category"), int)
                and isinstance(item.get("post_count"), int)
            ]

    def alias_pages(self, categories: str) -> Iterator[list[tuple[str, str]]]:
        """Active aliases whose target tag is in the given categories, as (antecedent, consequent)."""
        params = {
            "search[status]": "active",
            "search[consequent_tag][category]": categories,
            "only": "id,antecedent_name,consequent_name",
        }
        for page in self._pages("/tag_aliases.json", params):
            yield [
                (item["antecedent_name"], item["consequent_name"])
                for item in page
                if isinstance(item.get("antecedent_name"), str) and isinstance(item.get("consequent_name"), str)
            ]

    def other_name_pages(self, categories: str, min_posts: int) -> Iterator[list[tuple[str, list[str]]]]:
        """Other names (often Chinese and Japanese) from the wiki pages of tags in the given categories."""
        params = {
            "search[is_deleted]": "false",
            "search[other_names_present]": "true",
            "search[tag][category]": categories,
            "search[tag][post_count]": f">={min_posts}",
            "only": "id,title,other_names",
        }
        for page in self._pages("/wiki_pages.json", params):
            yield [
                (item["title"], [name for name in item["other_names"] if isinstance(name, str)])
                for item in page
                if isinstance(item.get("title"), str) and isinstance(item.get("other_names"), list)
            ]

    def implication_pages(self, categories: str) -> Iterator[list[tuple[str, str]]]:
        """Active implications (antecedent implies consequent) whose consequent is in the given categories."""
        params = {
            "search[status]": "active",
            "search[consequent_tag][category]": categories,
            "only": "id,antecedent_name,consequent_name",
        }
        for page in self._pages("/tag_implications.json", params):
            yield [
                (item["antecedent_name"], item["consequent_name"])
                for item in page
                if isinstance(item.get("antecedent_name"), str) and isinstance(item.get("consequent_name"), str)
            ]

    def tag_group_pages(self) -> Iterator[list[tuple[str, str]]]:
        """Danbooru's hand-made tag group wiki pages (tag_group:...), as (title, DText body)."""
        params = {"search[title_like]": "tag_group:*", "search[is_deleted]": "false", "only": "id,title,body"}
        for page in self._pages("/wiki_pages.json", params):
            yield [
                (item["title"], item["body"])
                for item in page
                if isinstance(item.get("title"), str) and isinstance(item.get("body"), str)
            ]
