"""Example pictures for a tag: a few small thumbnails from Danbooru, shown on hover (ADR 0022).

Only all-ages posts (rating:g) are used, the highest-scoring first (see SEARCHES for huge tags). The server fetches the thumbnails
itself and hands them to the page, so the page never loads anything from another site, and only
images from Danbooru's own CDN are fetched. Both the post lists and the image bytes are cached in
memory; a failure is never cached.
"""

from __future__ import annotations

import threading
import time
from collections.abc import Callable
from typing import Any
from urllib.parse import urlsplit

import httpx

from .cache import TtlCache
from .errors import DanbooruUnavailable

EXAMPLE_COUNT = 3
# Larger thumbnails look sharp in the popover; the smaller one is the fallback.
VARIANTS = ("360x360", "180x180")
IMAGE_HOST = "cdn.donmai.us"
IMAGE_TYPES = {"image/jpeg", "image/png", "image/webp"}
MAX_IMAGE_BYTES = 1_000_000
# Sorting all of a huge tag (1girl, long_hair) by score times out on Danbooru (500), so the
# search narrows step by step: best of all time, best of the past week, then simply the newest.
SEARCHES = ("rating:g order:score", "rating:g order:score age:<1w", "rating:g")


def searchable(tag: str) -> bool:
    """Whether a tag can be searched on its own: Danbooru reads a leading - or ~ and * as operators."""
    return bool(tag) and tag[0] not in "-~" and "*" not in tag and " " not in tag and len(tag) <= 200


def thumbnail_urls(posts: Any) -> list[str]:
    """The thumbnail URLs of usable posts, in the order Danbooru returned them."""
    urls: list[str] = []
    for post in posts if isinstance(posts, list) else []:
        if not isinstance(post, dict) or post.get("rating") != "g" or post.get("is_banned") or post.get("is_deleted"):
            continue
        variants = (post.get("media_asset") or {}).get("variants") or []
        by_type = {item.get("type"): item.get("url") for item in variants if isinstance(item, dict)}
        url = next((by_type[kind] for kind in VARIANTS if isinstance(by_type.get(kind), str)), None)
        if url and urlsplit(url).scheme == "https" and urlsplit(url).hostname == IMAGE_HOST:
            urls.append(url)
        if len(urls) == EXAMPLE_COUNT:
            break
    return urls


class TagExamples:
    base_url = "https://danbooru.donmai.us"

    def __init__(
        self,
        client: httpx.Client | None = None,
        *,
        ttl: float = 24 * 3600,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._client = client or httpx.Client(
            headers={"User-Agent": "DanbooruTagExplorer/0.1 (local personal tool)"}, timeout=12
        )
        self._lists = TtlCache(ttl, max_entries=1024, clock=clock)
        # About 20 KB each: a few hundred thumbnails stay well under 10 MB.
        self._images = TtlCache(ttl, max_entries=400, clock=clock)
        # A pointer sweeping across a row of huge tags must not tie up the shared thread pool or
        # flood Danbooru: at most two searches at a time, and one per tag.
        self._searching = threading.Semaphore(2)
        self._tag_locks: dict[str, threading.Lock] = {}
        self._locks_guard = threading.Lock()

    def urls(self, tag: str) -> list[str]:
        if not searchable(tag):
            return []
        hit, value = self._lists.get(tag)
        if hit:
            return list(value)
        with self._locks_guard:
            lock = self._tag_locks.setdefault(tag, threading.Lock())
        try:
            with lock:
                # Another request may have searched this tag while this one waited.
                hit, value = self._lists.get(tag)
                if hit:
                    return list(value)
                with self._searching:
                    urls = self._search(tag)
                self._lists.set(tag, urls)
                return list(urls)
        finally:
            with self._locks_guard:
                if not lock.locked():
                    self._tag_locks.pop(tag, None)

    def _search(self, tag: str) -> list[str]:
        failure = "HTTPStatusError"
        for search in SEARCHES:
            try:
                response = self._client.get(
                    f"{self.base_url}/posts.json",
                    params={"tags": f"{tag} {search}", "limit": 10, "only": "id,rating,is_banned,is_deleted,media_asset"},
                )
                if response.status_code == 500:
                    # Danbooru gave up on a query too heavy for it; try a lighter one.
                    continue
                response.raise_for_status()
                return thumbnail_urls(response.json())
            except httpx.TimeoutException as error:
                failure = type(error).__name__
                continue
            except (httpx.HTTPError, ValueError) as error:
                raise DanbooruUnavailable(type(error).__name__) from None
        raise DanbooruUnavailable(failure)

    def count(self, tag: str) -> int:
        return len(self.urls(tag))

    def image(self, tag: str, index: int) -> tuple[bytes, str]:
        """The index-th example of tag as (bytes, content type); IndexError when there is no such example."""
        urls = self.urls(tag)
        if not 0 <= index < len(urls):
            raise IndexError(index)
        url = urls[index]
        hit, value = self._images.get(url)
        if hit:
            return value
        try:
            response = self._client.get(url)
            response.raise_for_status()
        except httpx.HTTPError as error:
            raise DanbooruUnavailable(type(error).__name__) from None
        kind = response.headers.get("content-type", "").split(";")[0].strip().lower()
        if kind not in IMAGE_TYPES or len(response.content) > MAX_IMAGE_BYTES:
            raise DanbooruUnavailable("UnexpectedImage")
        value = (response.content, kind)
        self._images.set(url, value)
        return value
