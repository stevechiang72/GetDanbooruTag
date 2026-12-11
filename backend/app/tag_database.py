"""The local Tag Database (ADR 0011): download Danbooru's tags once, translate them in the background, search offline.

- LocalTagGateway answers the TagGateway protocol from the snapshot; SwitchingGateway uses it once the
  first complete sync has finished and the online gateway before that.
- TagDatabaseService runs one background worker that updates the snapshot (on request, on first start and
  when it is older than TAG_DATABASE_MAX_AGE) and then translates untranslated general tags in batches.
- AiGate makes the background job yield to interactive AI requests, because a local model runs one
  inference at a time.
"""

from __future__ import annotations

import logging
import threading
import time
from collections.abc import Callable, Iterator
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from datetime import datetime, timezone
from typing import Any, Protocol

from .constants import (
    TAG_DATABASE_GENERAL_CATEGORIES,
    TAG_DATABASE_GENERAL_MIN_POSTS,
    TAG_DATABASE_MAX_AGE,
    TAG_DATABASE_NAMED_CATEGORIES,
    TAG_DATABASE_NAMED_MIN_POSTS,
    TRANSLATION_BATCH_SIZES,
    TRANSLATION_CATEGORY,
    TRANSLATION_CONCURRENCY,
    TRANSLATION_MAX_ATTEMPTS,
    TRANSLATION_MIN_POSTS,
)
from .errors import RelatedTagsOffline, SimilarTagsUnavailable
from .localization import accepted_localizations
from .tag_browser import BROWSE_CATEGORIES, BROWSE_MIN_POSTS, PAGE_LABELS, page_title, section_order
from .tag_group_pages import section_heading

logger = logging.getLogger(__name__)

TRANSLATION_FAILURE_LIMIT = 3
TRANSLATION_RETRY_DELAY = 30.0
WORKER_CHECK_INTERVAL = 3600.0
# What a complete sync stores. A snapshot written by an older version is updated on the next start, and
# features that need the newer data (Similar Tags) wait for that update.
CATALOG_FORMAT = "2"


class CatalogStore(Protocol):
    def get_catalog_state(self) -> dict[str, str]: ...
    def set_catalog_state(self, values: dict[str, str | None]) -> None: ...
    def save_catalog_tags(self, tags: list[dict[str, Any]], generation: int) -> int: ...
    def save_catalog_aliases(self, aliases: list[tuple[str, str]], generation: int) -> int: ...
    def save_catalog_other_names(self, names: list[tuple[str, list[str]]], generation: int) -> int: ...
    def save_catalog_implications(self, implications: list[tuple[str, str]], generation: int) -> int: ...
    def save_catalog_group_pages(self, pages: list[tuple[str, str]], generation: int) -> int: ...
    def prune_catalog(self, generation: int) -> None: ...
    def similar_catalog_tags(self, tag: str, limit: int = 20) -> list[dict[str, Any]] | None: ...
    def catalog_group_page_sizes(self, categories: tuple[int, ...], min_posts: int) -> dict[str, int]: ...
    def catalog_group_page(self, page: str, categories: tuple[int, ...], min_posts: int) -> list[dict[str, Any]]: ...
    def catalog_counts(self) -> dict[str, int]: ...
    def lookup_catalog(self, names: list[str]) -> list[dict[str, Any]]: ...
    def resolve_catalog_terms(self, terms: list[str]) -> dict[str, str]: ...
    def search_catalog(self, query: str, limit: int = 20) -> list[dict[str, Any]]: ...
    def untranslated_tags(self, *, category: int, min_posts: int, limit: int, max_attempts: int) -> list[str]: ...
    def translation_progress(self, *, category: int, min_posts: int, max_attempts: int) -> dict[str, int]: ...
    def record_translation_misses(self, tags: list[str]) -> None: ...
    def save_localizations(self, items: list[dict[str, str]], *, provider: str, model: str) -> None: ...
    def get(self) -> dict[str, str]: ...


class Downloader(Protocol):
    def tag_pages(self, categories: str, min_posts: int) -> Iterator[list[dict[str, Any]]]: ...
    def alias_pages(self, categories: str) -> Iterator[list[tuple[str, str]]]: ...
    def other_name_pages(self, categories: str, min_posts: int) -> Iterator[list[tuple[str, list[str]]]]: ...
    def implication_pages(self, categories: str) -> Iterator[list[tuple[str, str]]]: ...
    def tag_group_pages(self) -> Iterator[list[tuple[str, str]]]: ...


class LocalTagGateway:
    """TagGateway backed by the snapshot; tags outside it (artists, rare characters) do not exist here."""

    def __init__(self, store: CatalogStore) -> None:
        self._store = store

    def search_tags(self, query: str) -> list[dict[str, Any]]:
        return self._store.search_catalog(query)

    def verify_tags(self, names: list[str]) -> list[dict[str, Any]]:
        return self._store.lookup_catalog(names)

    def related_tags(self, tag: str, order: str = "cosine") -> list[dict[str, Any]]:
        raise RelatedTagsOffline()


class SwitchingGateway:
    """Online until the Tag Database is ready, then offline only."""

    def __init__(self, local: Any, online: Any, is_ready: Callable[[], bool]) -> None:
        self._local = local
        self._online = online
        self._is_ready = is_ready

    def _target(self) -> Any:
        return self._local if self._is_ready() else self._online

    def search_tags(self, query: str) -> list[dict[str, Any]]:
        return self._target().search_tags(query)

    def verify_tags(self, names: list[str]) -> list[dict[str, Any]]:
        return self._target().verify_tags(names)

    def related_tags(self, tag: str, order: str = "cosine") -> list[dict[str, Any]]:
        return self._target().related_tags(tag, order)


class AiGate:
    """Interactive AI calls run together; the background job runs alone and only when none is active or waiting."""

    def __init__(self) -> None:
        self._condition = threading.Condition()
        self._interactive = 0
        self._waiting = 0
        self._background = False

    @contextmanager
    def interactive(self) -> Iterator[None]:
        with self._condition:
            self._waiting += 1
            while self._background:
                self._condition.wait()
            self._waiting -= 1
            self._interactive += 1
        try:
            yield
        finally:
            with self._condition:
                self._interactive -= 1
                self._condition.notify_all()

    @contextmanager
    def background(self) -> Iterator[None]:
        with self._condition:
            while self._background or self._interactive or self._waiting:
                self._condition.wait()
            self._background = True
        try:
            yield
        finally:
            with self._condition:
                self._background = False
                self._condition.notify_all()


class GatedAiProvider:
    """The AiProvider the routes use: every call goes through AiGate.interactive()."""

    def __init__(self, inner: Any, gate: AiGate) -> None:
        self._inner = inner
        self._gate = gate

    def _call(self, method: str, *args: Any) -> Any:
        with self._gate.interactive():
            return getattr(self._inner, method)(*args)

    def infer_candidates(self, query: str) -> list[dict[str, Any]]:
        return self._call("infer_candidates", query)

    def infer_scene_tags(self, text: str) -> list[dict[str, Any]]:
        return self._call("infer_scene_tags", text)

    def localize_tags(self, tags: list[str]) -> list[dict[str, Any]]:
        return self._call("localize_tags", tags)

    def check_connection(self) -> None:
        self._call("check_connection")

    def forget_localization_misses(self, tags: list[str]) -> None:
        self._inner.forget_localization_misses(tags)


def _iso(timestamp: float | None) -> str | None:
    return datetime.fromtimestamp(timestamp, tz=timezone.utc).isoformat() if timestamp else None


SYNC_STAGES = [
    ("general_tags", "一般與 meta Tag"),
    ("named_tags", "角色與作品 Tag"),
    ("aliases", "Tag 別名"),
    ("other_names", "其他語言名稱"),
    ("implications", "Tag 上下層關係"),
    ("tag_groups", "Danbooru Tag 群組"),
]


class TagDatabaseService:
    def __init__(
        self,
        store: CatalogStore,
        downloader: Downloader,
        ai_provider: Any,
        gate: AiGate,
        *,
        clock: Callable[[], float] = time.time,
        max_age: float = TAG_DATABASE_MAX_AGE,
        retry_delay: float = TRANSLATION_RETRY_DELAY,
    ) -> None:
        self._store = store
        self._downloader = downloader
        self._ai = ai_provider
        self._gate = gate
        self._clock = clock
        self._max_age = max_age
        self._retry_delay = retry_delay
        self._lock = threading.Lock()
        self._wake = threading.Event()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._sync_requested = False
        state = store.get_catalog_state()
        self._ready = state.get("ready") == "1"
        self._sync: dict[str, Any] = {"state": "idle", "stage": None, "saved": 0, "error": None}
        self._translation: dict[str, Any] = {
            "state": "paused" if state.get("translation_paused") == "1" else "idle",
            "error": None,
        }

    # --- public ------------------------------------------------------------------------------

    def is_ready(self) -> bool:
        return self._ready

    def status(self) -> dict[str, Any]:
        state = self._store.get_catalog_state()
        last = state.get("last_synced_at")
        progress = self._store.translation_progress(
            category=TRANSLATION_CATEGORY, min_posts=TRANSLATION_MIN_POSTS, max_attempts=TRANSLATION_MAX_ATTEMPTS
        )
        with self._lock:
            return {
                "available": True,
                "ready": self._ready,
                "similar_ready": self._ready and state.get("format") == CATALOG_FORMAT,
                "last_synced_at": _iso(float(last)) if last else None,
                "counts": self._store.catalog_counts(),
                "sync": dict(self._sync),
                "translation": {**self._translation, **progress},
            }

    def resolve_terms(self, terms: list[str]) -> dict[str, str]:
        """Exact aliases, other names and Chinese names for LoRA Trigger Words (ADR 0018)."""
        return self._store.resolve_catalog_terms(terms)

    def similar_tags(self, tag: str) -> list[dict[str, Any]]:
        """Similar Tags from the snapshot (ADR 0013); never AI. An unknown tag has none."""
        state = self._store.get_catalog_state()
        if not self._ready or state.get("format") != CATALOG_FORMAT:
            raise SimilarTagsUnavailable()
        return self._store.similar_catalog_tags(tag) or []

    def _browsable(self) -> bool:
        """The snapshot is complete and has the tag group pages (CATALOG_FORMAT 2 and later)."""
        return self._ready and self._store.get_catalog_state().get("format") == CATALOG_FORMAT

    def browse_page_sizes(self) -> dict[str, int] | None:
        """Browsable tags per shelved page id (ADR 0014); None until the snapshot has the pages."""
        if not self._browsable():
            return None
        sizes = self._store.catalog_group_page_sizes(BROWSE_CATEGORIES, BROWSE_MIN_POSTS)
        return {page: sizes.get(page_title(page), 0) for page in PAGE_LABELS}

    def browse_page(self, page: str) -> list[dict[str, Any]] | None:
        """One shelved page as sections of tags, in the wiki page's order; None until the snapshot has it."""
        if not self._browsable():
            return None
        sections: dict[str, list[dict[str, Any]]] = {}
        for row in self._store.catalog_group_page(page_title(page), BROWSE_CATEGORIES, BROWSE_MIN_POSTS):
            sections.setdefault(row["section"], []).append(
                {"name": row["name"], "category": row["category"], "post_count": row["post_count"]}
            )
        return [
            {"title": section_heading(section), "tags": tags}
            for section, tags in sorted(sections.items(), key=lambda item: section_order(item[0]))
        ]

    def suggest(self, query: str) -> list[dict[str, Any]] | None:
        """Search-as-you-type from the snapshot alone, never Danbooru or AI; None until it is ready."""
        if not self._ready:
            return None
        return self._store.search_catalog(query, limit=24)

    def request_sync(self) -> None:
        with self._lock:
            self._sync_requested = True
        self._wake.set()

    def pause_translation(self) -> None:
        self._store.set_catalog_state({"translation_paused": "1"})
        with self._lock:
            self._translation = {"state": "paused", "error": None}

    def resume_translation(self) -> None:
        self._store.set_catalog_state({"translation_paused": None})
        with self._lock:
            self._translation = {"state": "idle", "error": None}
        self._wake.set()

    def start(self) -> None:
        """Run the worker in a daemon thread; only create_default_app calls this, so tests stay offline."""
        if self._thread is None:
            self._thread = threading.Thread(target=self._run, name="tag-database", daemon=True)
            self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        self._wake.set()

    # --- worker ------------------------------------------------------------------------------

    def _run(self) -> None:
        while not self._stop.is_set():
            self.run_once()
            self._wake.wait(WORKER_CHECK_INTERVAL)
            self._wake.clear()

    def run_once(self) -> None:
        """One pass: update the snapshot if needed, then translate until done, paused or interrupted."""
        if self._needs_sync():
            self.sync()
        while not self._stop.is_set() and not self._sync_requested and self.translate_batch():
            pass

    def _needs_sync(self) -> bool:
        with self._lock:
            if self._sync_requested:
                return True
        state = self._store.get_catalog_state()
        last = state.get("last_synced_at")
        outdated = state.get("format") != CATALOG_FORMAT
        return not self._ready or not last or outdated or self._clock() - float(last) > self._max_age

    def sync(self) -> bool:
        """Download a fresh snapshot. Old rows are pruned only after every stage succeeded."""
        with self._lock:
            self._sync_requested = False
            self._sync = {"state": "running", "stage": None, "saved": 0, "error": None}
        generation = int(self._store.get_catalog_state().get("generation", "0")) + 1
        stages: dict[str, Callable[[], Iterator[list[Any]]]] = {
            "general_tags": lambda: self._downloader.tag_pages(
                TAG_DATABASE_GENERAL_CATEGORIES, TAG_DATABASE_GENERAL_MIN_POSTS
            ),
            "named_tags": lambda: self._downloader.tag_pages(TAG_DATABASE_NAMED_CATEGORIES, TAG_DATABASE_NAMED_MIN_POSTS),
            "aliases": lambda: self._chain(
                self._downloader.alias_pages(TAG_DATABASE_GENERAL_CATEGORIES),
                self._downloader.alias_pages(TAG_DATABASE_NAMED_CATEGORIES),
            ),
            "other_names": lambda: self._chain(
                self._downloader.other_name_pages(TAG_DATABASE_GENERAL_CATEGORIES, TAG_DATABASE_GENERAL_MIN_POSTS),
                self._downloader.other_name_pages(TAG_DATABASE_NAMED_CATEGORIES, TAG_DATABASE_NAMED_MIN_POSTS),
            ),
            "implications": lambda: self._chain(
                self._downloader.implication_pages(TAG_DATABASE_GENERAL_CATEGORIES),
                self._downloader.implication_pages(TAG_DATABASE_NAMED_CATEGORIES),
            ),
            # After the aliases stage: group pages often link to an alias, which is resolved on insert.
            "tag_groups": lambda: self._downloader.tag_group_pages(),
        }
        savers: dict[str, Callable[[list[Any], int], int]] = {
            "general_tags": self._store.save_catalog_tags,
            "named_tags": self._store.save_catalog_tags,
            "aliases": self._store.save_catalog_aliases,
            "other_names": self._store.save_catalog_other_names,
            "implications": self._store.save_catalog_implications,
            "tag_groups": self._store.save_catalog_group_pages,
        }
        try:
            for stage, label in SYNC_STAGES:
                with self._lock:
                    self._sync.update(stage=label, saved=0)
                for page in stages[stage]():
                    if self._stop.is_set():
                        raise InterruptedError
                    saved = savers[stage](page, generation)
                    with self._lock:
                        self._sync["saved"] += saved
            self._store.prune_catalog(generation)
            self._store.set_catalog_state(
                {
                    "generation": str(generation),
                    "ready": "1",
                    "last_synced_at": str(self._clock()),
                    "format": CATALOG_FORMAT,
                }
            )
        except InterruptedError:
            with self._lock:
                self._sync = {"state": "idle", "stage": None, "saved": 0, "error": None}
            return False
        except Exception as error:
            # The previous snapshot stays in use; the error is reported in the status, not as a 502.
            logger.error("Tag Database sync failed: %s", type(error).__name__)
            with self._lock:
                self._sync = {
                    "state": "failed",
                    "stage": self._sync.get("stage"),
                    "saved": self._sync.get("saved", 0),
                    "error": "下載中斷：暫時無法連線至 Danbooru，已保留原本的資料。",
                }
            return False
        with self._lock:
            self._ready = True
            self._sync = {"state": "idle", "stage": None, "saved": 0, "error": None}
        return True

    @staticmethod
    def _chain(*iterators: Iterator[list[Any]]) -> Iterator[list[Any]]:
        for iterator in iterators:
            yield from iterator

    def translate_batch(self) -> bool:
        """Translate one round; False when there is nothing (left) to do, the job is paused or it gave up.

        A round is up to TRANSLATION_CONCURRENCY batches sent at once (one for a local model). Batches that
        fail are retried together, outside the AI gate, and the job pauses when one fails three times.
        """
        with self._lock:
            if self._translation["state"] in ("paused", "failed") or not self._ready:
                return False
        settings = self._store.get()
        provider = settings.get("inference_provider", "strata")
        model = settings.get(f"{provider}_model", "")
        batch_size = TRANSLATION_BATCH_SIZES.get(provider, 5)
        tags = self._store.untranslated_tags(
            category=TRANSLATION_CATEGORY,
            min_posts=TRANSLATION_MIN_POSTS,
            limit=batch_size * TRANSLATION_CONCURRENCY.get(provider, 1),
            max_attempts=TRANSLATION_MAX_ATTEMPTS,
        )
        if not tags:
            with self._lock:
                self._translation = {"state": "idle", "error": None}
            return False
        with self._lock:
            # A pause that arrived since the check above wins; this batch still finishes.
            if self._translation["state"] == "idle":
                self._translation = {"state": "running", "error": None}
        pending = [tags[start : start + batch_size] for start in range(0, len(tags), batch_size)]
        for attempt in range(1, TRANSLATION_FAILURE_LIMIT + 1):
            with self._gate.background():
                results = self._send_batches(pending)
            failed: list[list[str]] = []
            for batch, localized in zip(pending, results):
                if localized is None:
                    failed.append(batch)
                    continue
                accepted = accepted_localizations(batch, localized if isinstance(localized, list) else [])
                if accepted:
                    self._store.save_localizations(list(accepted.values()), provider=provider, model=model)
                missed = [tag for tag in batch if tag not in accepted]
                if missed:
                    self._store.record_translation_misses(missed)
            pending = failed
            if not pending:
                return True
            if attempt == TRANSLATION_FAILURE_LIMIT:
                break
            if self._stop.wait(self._retry_delay):
                return False
        # Never fall back to the other provider (ADR 0001); wait for the user to resume.
        with self._lock:
            self._translation = {
                "state": "failed",
                "error": "目前選擇的 AI 服務無法使用，背景翻譯已暫停；確認設定後按「繼續翻譯」。",
            }
        return False

    def _send_batches(self, batches: list[list[str]]) -> list[Any]:
        """Ask the provider for every batch at once; a failed batch's result is None."""

        def send(batch: list[str]) -> Any:
            try:
                return self._ai.localize_tags(batch)
            except Exception as error:
                logger.error("Background translation failed: %s", type(error).__name__)
                return None

        if len(batches) == 1:
            return [send(batches[0])]
        with ThreadPoolExecutor(max_workers=len(batches), thread_name_prefix="tag-translation") as pool:
            return list(pool.map(send, batches))
