"""Example pictures for a tag: a few small thumbnails from Danbooru, shown on hover (ADR 0022).

Only all-ages posts (rating:g) are used, the highest-scoring first (see searches_for for big tags). The server fetches the thumbnails
itself and hands them to the page, so the page never loads anything from another site, and only
images from Danbooru's own CDN are fetched. Both the post lists and the image bytes are cached in
memory, and the lists are also saved for a week so a restart needs no new search; a failure is never
cached. As soon as a list is known its thumbnails are fetched together, before the page asks for them.
"""

from __future__ import annotations

import logging
import threading
import time
from collections.abc import Callable
from functools import partial
from concurrent.futures import Future, ThreadPoolExecutor
from typing import Any
from urllib.parse import urlsplit

import httpx

from .cache import TtlCache
from .errors import DanbooruUnavailable
from .protocols import ExampleListStore

logger = logging.getLogger(__name__)

EXAMPLE_COUNT = 3
# Larger thumbnails look sharp in the popover; the smaller one is the fallback.
VARIANTS = ("360x360", "180x180")
IMAGE_HOST = "cdn.donmai.us"
IMAGE_TYPES = {"image/jpeg", "image/png", "image/webp"}
MAX_IMAGE_BYTES = 1_000_000
ALL_TIME = "rating:g order:score"
PAST_MONTH = "rating:g order:score age:<1month"
PAST_WEEK = "rating:g order:score age:<1w"
NEWEST = "rating:g"
# Saved lists: posts are rarely removed, and an old list only costs a missing picture.
SAVED_FOR = 7 * 24 * 3600
# Sorting a big tag by score is slow on Danbooru: measured 2026-12, about 0.5 s under 50,000 posts,
# 1.5-2.5 s above it, and a 500 after about 4 s from about 1,000,000 posts (smile, 1girl). Limiting
# the sort to recent posts keeps it near 0.5-1 s, so a tag's size (from the local Tag Database)
# picks where to start. Each search after the first is lighter, for when Danbooru still gives up.
MID_TAG_POSTS = 50_000
HUGE_TAG_POSTS = 1_000_000


def searches_for(post_count: int | None) -> tuple[str, ...]:
    """The searches to try, in order; an unknown size (no snapshot yet, artists) starts from the best of all time."""
    if post_count is not None and post_count >= HUGE_TAG_POSTS:
        return (PAST_WEEK, NEWEST)
    if post_count is not None and post_count >= MID_TAG_POSTS:
        return (PAST_MONTH, NEWEST)
    return (ALL_TIME, PAST_WEEK, NEWEST)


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
        post_count: Callable[[str], int | None] = lambda tag: None,
        saved: ExampleListStore | None = None,
        wall_clock: Callable[[], float] = time.time,
        run_later: Callable[[Callable[[], None]], object] | None = None,
    ) -> None:
        self._post_count_of = post_count
        self._saved = saved
        self._wall_clock = wall_clock
        self._run_later = run_later or ThreadPoolExecutor(3, thread_name_prefix="tag-examples").submit
        self._loading: dict[str, Future[tuple[bytes, str]]] = {}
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
                urls, complete = self._load(tag)
                # A list cut short by a Danbooru error is used this once, never kept: a failure is not cached.
                if complete:
                    self._lists.set(tag, urls)
                for url in urls:
                    self._run_later(partial(self._prefetch, url))
                return list(urls)
        finally:
            with self._locks_guard:
                if not lock.locked():
                    self._tag_locks.pop(tag, None)

    def _load(self, tag: str) -> tuple[list[str], bool]:
        """The tag's thumbnail URLs, and whether the search finished (only then are they worth keeping)."""
        now = self._wall_clock()
        if self._saved is not None:
            try:
                saved = self._saved.saved_example_urls(tag, now - SAVED_FOR)
            except Exception as error:
                # A busy database only means searching again.
                logger.warning("Reading saved example lists failed: %s", type(error).__name__)
                saved = None
            if saved is not None:
                return saved, True
        with self._searching:
            urls, complete = self._search(tag)
        if self._saved is not None and complete:
            try:
                self._saved.save_example_urls(tag, urls, now, now - SAVED_FOR)
            except Exception as error:
                logger.warning("Saving example lists failed: %s", type(error).__name__)
        return urls, complete

    def _post_count(self, tag: str) -> int | None:
        try:
            return self._post_count_of(tag)
        except Exception:
            # The size only picks the first search; without it the slower full chain still works.
            return None

    def _search(self, tag: str) -> tuple[list[str], bool]:
        """The best URLs found, and False when a Danbooru error cut the searches short after some were found."""
        failure = "HTTPStatusError"
        most_found: list[str] | None = None
        for search in searches_for(self._post_count(tag)):
            try:
                response = self._client.get(
                    f"{self.base_url}/posts.json",
                    params={"tags": f"{tag} {search}", "limit": 10, "only": "id,rating,is_banned,is_deleted,media_asset"},
                )
                if response.status_code == 500:
                    # Danbooru gave up on a query too heavy for it; try a lighter one.
                    continue
                response.raise_for_status()
                urls = thumbnail_urls(response.json())
            except httpx.TimeoutException as error:
                failure = type(error).__name__
                continue
            except (httpx.HTTPError, ValueError) as error:
                if most_found is not None:
                    return most_found, False
                raise DanbooruUnavailable(type(error).__name__) from None
            if most_found is None or len(urls) > len(most_found):
                most_found = urls
            # A tag quiet lately may have too few recent posts: then the newest ones fill in.
            if len(urls) == EXAMPLE_COUNT or "age:" not in search:
                return most_found, True
        if most_found is not None:
            # The lighter searches that would have filled in all failed.
            return most_found, False
        raise DanbooruUnavailable(failure)

    def count(self, tag: str) -> int:
        return len(self.urls(tag))

    def image(self, tag: str, index: int) -> tuple[bytes, str]:
        """The index-th example of tag as (bytes, content type); IndexError when there is no such example."""
        urls = self.urls(tag)
        if not 0 <= index < len(urls):
            raise IndexError(index)
        return self._picture(urls[index])

    def _prefetch(self, url: str) -> None:
        try:
            self._picture(url)
        except DanbooruUnavailable:
            pass  # the page's own request tries again and reports it

    def _picture(self, url: str) -> tuple[bytes, str]:
        """The thumbnail at url, downloaded once even when the prefetch and the page ask at the same time."""
        hit, value = self._images.get(url)
        if hit:
            return value
        with self._locks_guard:
            # Checked again here: a download may have finished since the look above.
            hit, value = self._images.get(url)
            if hit:
                return value
            loading = self._loading.get(url)
            if loading is None:
                future: Future[tuple[bytes, str]] = Future()
                self._loading[url] = future
        if loading is not None:
            return loading.result()
        try:
            value = self._download(url)
        except BaseException as error:
            with self._locks_guard:
                self._loading.pop(url, None)
            # Whoever waits on this download gets the same error, never a wait without end.
            future.set_exception(error)
            raise
        # Cached before the download stops counting as running, so nobody starts it again in between.
        self._images.set(url, value)
        with self._locks_guard:
            self._loading.pop(url, None)
        future.set_result(value)
        return value

    def _download(self, url: str) -> tuple[bytes, str]:
        try:
            response = self._client.get(url)
            response.raise_for_status()
        except httpx.HTTPError as error:
            raise DanbooruUnavailable(type(error).__name__) from None
        kind = response.headers.get("content-type", "").split(";")[0].strip().lower()
        if kind not in IMAGE_TYPES or len(response.content) > MAX_IMAGE_BYTES:
            raise DanbooruUnavailable("UnexpectedImage")
        return (response.content, kind)
