"""Turning Tag lists into strings: Danbooru lookups, category ordering and Prompt String rendering."""

from __future__ import annotations

import logging
import time
from collections.abc import Callable
from typing import Any

from .constants import CATEGORY_LOOKUP_BATCH_SIZE, CATEGORY_LOOKUP_OUTAGE_PAUSE
from .errors import DanbooruUnavailable
from .models import ExportParams, ExportResponse
from .prompt_text import render_prompt
from .trigger_words import render_triggers
from .protocols import CategoryStore, TagGateway, TagListStore
from .tag_groups import GROUP_ORDER, classify, normalize_category

logger = logging.getLogger(__name__)


class ListExporter:
    """Looks tags up on Danbooru (caching their categories) and renders lists as export text."""

    def __init__(
        self,
        danbooru_gateway: TagGateway,
        category_store: CategoryStore,
        tag_list_store: TagListStore,
        *,
        outage_pause: float = CATEGORY_LOOKUP_OUTAGE_PAUSE,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.danbooru_gateway = danbooru_gateway
        self.category_store = category_store
        self.tag_list_store = tag_list_store
        self._outage_pause = outage_pause
        self._clock = clock
        # Until this time resolve_categories does not ask Danbooru (ADR 0009); only the degraded path reads it.
        self._lookups_paused_until = 0.0

    def lookup_tags(self, names: list[str]) -> dict[str, dict[str, Any]]:
        """Ask Danbooru about the tags in batches; tags it does not return are missing, deprecated or empty.

        Categories are cached on the way through so grouped exports do not need another lookup.
        """
        found: dict[str, dict[str, Any]] = {}
        for start in range(0, len(names), CATEGORY_LOOKUP_BATCH_SIZE):
            fetched_categories: dict[str, str] = {}
            for item in self.danbooru_gateway.verify_tags(names[start : start + CATEGORY_LOOKUP_BATCH_SIZE]):
                name = item.get("name")
                if not isinstance(name, str):
                    continue
                category = normalize_category(item.get("category"))
                found[name] = {"category": category, "post_count": item.get("post_count")}
                if category:
                    fetched_categories[name] = category
            if fetched_categories:
                self.category_store.save_categories(fetched_categories)
        return found

    def resolve_categories(self, tags: list[str]) -> dict[str, str]:
        """Cached Danbooru categories for the tags; tags Danbooru cannot confirm are left out."""
        known = self.category_store.get_categories(tags)
        missing = [tag for tag in tags if tag not in known]
        if not missing or self._clock() < self._lookups_paused_until:
            return known
        try:
            looked_up = self.lookup_tags(missing)
        except DanbooruUnavailable as error:
            # Copying a prompt must keep working offline; uncategorized tags are treated as general tags.
            # The ComfyUI node asks on every run, so stop paying the timeout and retry on each one for a while.
            logger.error("Danbooru category lookup failed: %s", error)
            self._lookups_paused_until = self._clock() + self._outage_pause
            return known
        for name, info in looked_up.items():
            if info["category"]:
                known[name] = info["category"]
        return known


    def build_export(
        self,
        tags: list[str],
        weights: dict[str, float],
        *,
        format: str,
        escape_parentheses: bool,
        spaces: bool,
        group: bool,
        group_weight: float | None,
        prefix: str,
        suffix: str,
    ) -> ExportResponse:
        if format == "danbooru":
            return ExportResponse(text=" ".join(tags))
        unresolved: list[str] | None = None
        if group:
            categories = self.resolve_categories(tags)
            unresolved = [tag for tag in tags if tag not in categories]

            # Stable sort: tags of the same Tag Group keep their list order. Tags Danbooru cannot
            # confirm are classified by name, as general tags.
            tags = sorted(tags, key=lambda tag: GROUP_ORDER[classify(tag, categories.get(tag))])
        text = render_prompt(
            tags,
            weights,
            escape_parentheses=escape_parentheses,
            spaces=spaces,
            group_weight=group_weight,
            prefix=prefix,
            suffix=suffix,
        )
        return ExportResponse(text=text, unresolved=unresolved)

    def collect_lists(self, list_ids: list[int], section: str) -> tuple[list[str], dict[str, float]]:
        """Tags of the section merged in list order (duplicates dropped) with the first weight seen."""
        tags = list(dict.fromkeys(tag for list_id in list_ids for tag in self.tag_list_store.get_tags_of(list_id, section)))
        weights: dict[str, float] = {}
        for list_id in list_ids:
            for tag, weight in self.tag_list_store.get_weights_of(list_id).items():
                if tag in tags:
                    weights.setdefault(tag, weight)
        return tags, weights

    def collect_triggers(self, list_ids: list[int]) -> tuple[str, set[str]]:
        """The lists' LoRA Trigger Words as one prompt part (each term once) and every tag they link (ADR 0018)."""
        texts: list[str] = []
        linked: set[str] = set()
        for list_id in list_ids:
            text, links = self.tag_list_store.get_trigger_of(list_id)
            texts.append(text)
            linked.update(links)
        return render_triggers(texts), linked

    def positive_parts(self, list_ids: list[int], tags: list[str], prefix: str) -> tuple[list[str], str]:
        """Trigger words go first, verbatim, ahead of the prefix; a tag they link is not repeated after them."""
        trigger, linked = self.collect_triggers(list_ids)
        if not trigger:
            return tags, prefix
        return [tag for tag in tags if tag not in linked], ", ".join(part for part in (trigger, prefix.strip()) if part)

    def export_lists(self, list_ids: list[int], params: ExportParams) -> ExportResponse:
        """Merge the lists in order and render them the way the query options ask for."""
        # Danbooru search strings are for the positive tags only.
        tags, tag_weights = self.collect_lists(list_ids, "positive" if params.format == "danbooru" else params.section)
        prefix = params.prefix
        if params.format == "prompt" and params.section == "positive":
            tags, prefix = self.positive_parts(list_ids, tags, prefix)
        return self.build_export(
            tags,
            tag_weights if params.weights else {},
            format=params.format,
            escape_parentheses=params.escape_parentheses,
            spaces=params.spaces,
            group=params.group,
            group_weight=params.group_weight,
            prefix=prefix,
            suffix=params.suffix,
        )
