"""Finding tags: search, scene description, similar and related tags, Chinese localization, local mappings."""

from __future__ import annotations

import logging
from collections.abc import Callable
from typing import Any

from fastapi import FastAPI, HTTPException, Query

from ..constants import (
    CATEGORY_LOOKUP_BATCH_SIZE,
    LOCALIZATION_BATCH_SIZE,
    LOCALIZATION_REQUEST_LIMIT,
    LOCALIZATION_WARNING,
    RECENT_TAG_LIMIT,
    TRANSLATION_BATCH_SIZES,
)
from ..http_helpers import ask_ai, danbooru_required, selected_provider
from ..lan import remote_request
from ..models import (
    DescribeRequest,
    FavoriteRequest,
    LocalizationsRequest,
    LocalizationsResponse,
    MappingRequest,
    MyTagsResponse,
    RelatedTagsRequest,
    SearchRequest,
    SearchResponse,
    SimilarTagsRequest,
    SuggestResponse,
    TagBrowserPageResponse,
    TagBrowserResponse,
    TagGroupsResponse,
)
from ..errors import DanbooruUnavailable, RelatedTagsOffline, SimilarTagsUnavailable
from ..localization import accepted_localizations
from ..protocols import (
    AiProvider,
    LocalizationStore,
    MappingStore,
    PersonalTagStore,
    SettingsStore,
    TagBrowser,
    TagGateway,
)
from ..tag_browser import PAGE_LABELS, SHELVES
from ..tag_groups import BROWSABLE_GROUPS, CATALOG, GROUPS, classify

logger = logging.getLogger(__name__)

NO_REMOTE_AI_DETAIL = "從區域網路連線的裝置不能使用 AI 功能，以免用掉電腦主人的額度；請用左側分類或搜尋找 Tag。"
NO_AI_DETAIL = "離線版沒有 AI 功能；請用左側分類或搜尋找 Tag。"


def _has_chinese_name(candidate: dict[str, Any]) -> bool:
    name = candidate.get("chinese_name")
    return isinstance(name, str) and bool(name.strip())


def _with_groups(candidates: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Mark each candidate with its Tag Group; a candidate without a category is classified by name."""
    return [{**candidate, "group": classify(str(candidate.get("name", "")), candidate.get("category"))} for candidate in candidates]


def register(
    app: FastAPI,
    *,
    danbooru_gateway: TagGateway,
    ai_provider: AiProvider,
    mapping_store: MappingStore,
    localization_store: LocalizationStore,
    settings_store: SettingsStore,
    similar_tags: Callable[[str], list[dict[str, Any]]] | None = None,
    tag_browser: TagBrowser | None = None,
    personal_tags: PersonalTagStore | None = None,
    allow_ai: bool = True,
) -> None:
    """allow_ai is False in the standalone edition (ADR 0015): no AI fallback, scene description or translation."""

    def ai_refusal() -> str | None:
        """Why the AI is not available for this request, or None when it is."""
        if not allow_ai:
            return NO_AI_DETAIL
        # Also off for a device on the local network, so it cannot spend the user's AI quota (ADR 0024).
        return NO_REMOTE_AI_DETAIL if remote_request.get() else None

    def ai_on() -> bool:
        return ai_refusal() is None

    def attach_cached_chinese(
        candidates: list[dict[str, Any]],
    ) -> tuple[list[dict[str, Any]], list[str]]:
        if not candidates:
            return [], []

        result = [dict(candidate) for candidate in candidates]

        for candidate in result:
            if _has_chinese_name(candidate) and not candidate.get("localization_source"):
                candidate["localization_source"] = "ai_inference"

        missing = [
            candidate["name"]
            for candidate in result
            if isinstance(candidate.get("name"), str) and not _has_chinese_name(candidate)
        ]
        if missing:
            cached = localization_store.get_localizations(missing)
            for candidate in result:
                name = candidate.get("name")
                if name in cached and not _has_chinese_name(candidate):
                    candidate["chinese_name"] = cached[name]["chinese_name"]
                    candidate["description"] = cached[name].get("description", "")
                    candidate["localization_source"] = "cache"

        if not ai_on():
            return result, []
        pending = list(dict.fromkeys(
            candidate["name"]
            for candidate in result
            if isinstance(candidate.get("name"), str) and not _has_chinese_name(candidate)
        ))[:LOCALIZATION_REQUEST_LIMIT]
        return result, pending

    def request_localization_batch(tags: list[str]) -> dict[str, dict[str, str]] | None:
        try:
            localized = ai_provider.localize_tags(tags)
        except Exception as error:
            logger.error("Selected AI provider failed for tag localization: %s", type(error).__name__)
            return None
        return accepted_localizations(tags, localized if isinstance(localized, list) else [])

    def verify_inferred(candidates: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """Keep only AI-inferred candidates that exist on Danbooru, with its canonical data."""
        normalized: list[tuple[str, dict[str, Any]]] = []
        for candidate in candidates:
            name = candidate.get("name")
            if isinstance(name, str) and name.strip():
                normalized.append((name.strip().lower().replace(" ", "_"), candidate))
        existing = {
            tag["name"]: tag for tag in danbooru_gateway.verify_tags([name for name, _ in normalized])
        }
        verified: list[dict[str, Any]] = []
        seen: set[str] = set()
        for name, candidate in normalized:
            tag = existing.get(name)
            if tag is None or name in seen:
                continue
            seen.add(name)
            verified.append({**candidate, "name": name, "category": tag["category"], "post_count": tag["post_count"]})
        return verified

    @app.post("/api/search", response_model=SearchResponse)
    def search(request: SearchRequest) -> SearchResponse:
        query = request.query.strip()
        mapped = mapping_store.get_mapping(query)
        if mapped:
            candidates = [{"name": mapped, "source": "local_mapping"}]
        else:
            with danbooru_required():
                candidates = danbooru_gateway.search_tags(query)
        if not candidates and ai_on():
            inferred = ask_ai(lambda: ai_provider.infer_candidates(query), "search")
            with danbooru_required():
                candidates = verify_inferred(inferred)
        enriched, pending = attach_cached_chinese(candidates)
        return SearchResponse(candidates=_with_groups(enriched), localization_pending=pending)

    @app.post("/api/describe", response_model=SearchResponse)
    def describe_scene(request: DescribeRequest) -> SearchResponse:
        """AI Inference for a whole scene description; only tags that exist on Danbooru are returned."""
        refusal = ai_refusal()
        if refusal:
            raise HTTPException(status_code=409, detail=refusal)
        inferred = ask_ai(lambda: ai_provider.infer_scene_tags(request.text), "scene description")
        with danbooru_required():
            verified = verify_inferred(inferred)
        enriched, pending = attach_cached_chinese(verified)
        return SearchResponse(candidates=_with_groups(enriched), localization_pending=pending)

    @app.post("/api/similar-tags", response_model=SearchResponse)
    def find_similar_tags(request: SimilarTagsRequest) -> SearchResponse:
        """Similar Tags from the local Tag Database (ADR 0013); never AI."""
        try:
            if similar_tags is None:
                raise SimilarTagsUnavailable()
            candidates = similar_tags(request.tag)
        except SimilarTagsUnavailable:
            raise HTTPException(
                status_code=409, detail="相似 Tag 要等本機 Tag 資料庫下載（或更新）完成後才能使用，請稍候。"
            ) from None
        enriched, pending = attach_cached_chinese(candidates)
        return SearchResponse(candidates=_with_groups(enriched), localization_pending=pending)

    @app.post("/api/related-tags", response_model=SearchResponse)
    def related_tags(request: RelatedTagsRequest) -> SearchResponse:
        try:
            with danbooru_required():
                candidates = danbooru_gateway.related_tags(request.tag, request.order)
        except RelatedTagsOffline:
            raise HTTPException(
                status_code=409, detail="已改用本機 Tag 資料庫（離線），相關 Tag 需要 Danbooru 的即時統計，暫不提供。"
            ) from None
        enriched, pending = attach_cached_chinese(candidates)
        return SearchResponse(candidates=_with_groups(enriched), localization_pending=pending)

    @app.get("/api/tag-browser", response_model=TagBrowserResponse)
    def browse_shelves() -> TagBrowserResponse:
        """Shelves of Danbooru tag group pages (ADR 0014); each also offers its curated 「常用」 tags."""
        sizes = tag_browser.browse_page_sizes() if tag_browser else None
        shelves = [
            {
                "key": shelf.key,
                "label": shelf.label,
                "group": shelf.group,
                "curated": [group for group in shelf.curated if group in CATALOG],
                "pages": [
                    {"id": page, "label": label, "count": sizes[page]}
                    for page, label in shelf.pages
                    if sizes and sizes.get(page)
                ],
            }
            for shelf in SHELVES
        ]
        return TagBrowserResponse(ready=sizes is not None, shelves=[shelf for shelf in shelves if shelf["curated"] or shelf["pages"]])

    @app.get("/api/tag-browser/pages/{page}", response_model=TagBrowserPageResponse)
    def browse_page(page: str) -> TagBrowserPageResponse:
        """One tag group page's sections of tags, with cached Chinese; never AI or Danbooru."""
        if page not in PAGE_LABELS:
            raise HTTPException(status_code=404, detail="沒有這個 Tag 群組。")
        sections = tag_browser.browse_page(page) if tag_browser else None
        if sections is None:
            raise HTTPException(
                status_code=409, detail="Tag 群組要等本機 Tag 資料庫下載（或更新）完成後才能瀏覽，請稍候。"
            )
        flat = [{**tag, "source": "tag_group"} for section in sections for tag in section["tags"]]
        enriched, pending = attach_cached_chinese(flat)
        by_name = {candidate["name"]: candidate for candidate in _with_groups(enriched)}
        return TagBrowserPageResponse(
            id=page,
            label=PAGE_LABELS[page],
            sections=[
                {"title": section["title"], "candidates": [by_name[tag["name"]] for tag in section["tags"]]}
                for section in sections
            ],
            localization_pending=pending,
        )

    @app.get("/api/suggest", response_model=SuggestResponse)
    def suggest(q: str = Query(min_length=1, max_length=100)) -> SuggestResponse:
        """Search-as-you-type from the local Tag Database only: no Danbooru request and never AI."""
        candidates = tag_browser.suggest(q.strip()) if tag_browser else None
        if candidates is None:
            return SuggestResponse(available=False, candidates=[])
        enriched, _ = attach_cached_chinese(candidates)
        return SuggestResponse(available=True, candidates=_with_groups(enriched))

    @app.get("/api/tag-groups", response_model=TagGroupsResponse)
    def tag_groups() -> TagGroupsResponse:
        """Every Tag Group in display and export order; browsable ones have curated tags to offer."""
        return TagGroupsResponse(
            groups=[{"key": key, "label": label, "browsable": key in CATALOG} for key, label in GROUPS]
        )

    @app.get("/api/tag-groups/{group}/tags", response_model=SearchResponse)
    def browse_tag_group(group: str) -> SearchResponse:
        """The curated tags of one group, as Tag Candidates: only those Danbooru confirms survive."""
        if group not in BROWSABLE_GROUPS:
            raise HTTPException(status_code=404, detail="沒有這個分類。")
        curated = CATALOG[group]
        with danbooru_required():
            existing = {tag["name"]: tag for tag in danbooru_gateway.verify_tags([name for name, _ in curated])}
        candidates = [
            {**existing[name], "source": "catalog"} for name, _ in curated if name in existing
        ]
        enriched, pending = attach_cached_chinese(candidates)
        # The built-in short name fills in for tags that have no cached Chinese yet.
        builtin = dict(curated)
        for candidate in enriched:
            if candidate["name"] in pending:
                candidate["chinese_name"] = builtin[candidate["name"]]
                candidate["localization_source"] = "catalog"
        pending = [name for name in pending if name not in builtin]
        return SearchResponse(
            candidates=[{**candidate, "group": group} for candidate in enriched], localization_pending=pending
        )

    def my_tags_state() -> MyTagsResponse:
        assert personal_tags is not None
        return MyTagsResponse(
            recent=personal_tags.recent_tags(), favorites=personal_tags.favorite_tags(), recent_limit=RECENT_TAG_LIMIT
        )

    @app.get("/api/my-tags", response_model=MyTagsResponse)
    def my_tags() -> MyTagsResponse:
        """Names of the Recent Tags and Favorite Tags (ADR 0016), for the left column and the tray's ★."""
        if personal_tags is None:
            raise HTTPException(status_code=404, detail="沒有最近用過與收藏。")
        return my_tags_state()

    @app.get("/api/my-tags/{kind}/tags", response_model=SearchResponse)
    def my_tags_candidates(kind: str) -> SearchResponse:
        """Recent or Favorite Tags as chips, newest first.

        A stored tag is never dropped here: one the Tag Database or Danbooru cannot confirm (or any tag while
        Danbooru is down) is still listed, classified by name, so the user can still pick or unfavorite it.
        """
        if personal_tags is None or kind not in ("recent", "favorites"):
            raise HTTPException(status_code=404, detail="沒有這個頁面。")
        names = personal_tags.recent_tags() if kind == "recent" else personal_tags.favorite_tags()
        found: dict[str, dict[str, Any]] = {}
        try:
            for start in range(0, len(names), CATEGORY_LOOKUP_BATCH_SIZE):
                for tag in danbooru_gateway.verify_tags(names[start : start + CATEGORY_LOOKUP_BATCH_SIZE]):
                    found[tag["name"]] = tag
        except DanbooruUnavailable as error:
            logger.error("Danbooru request failed: %s", type(error).__name__)
        candidates = [{**found.get(name, {}), "name": name, "source": kind} for name in names]
        enriched, pending = attach_cached_chinese(candidates)
        return SearchResponse(candidates=_with_groups(enriched), localization_pending=pending)

    @app.put("/api/my-tags/favorites", response_model=MyTagsResponse)
    def set_favorite(request: FavoriteRequest) -> MyTagsResponse:
        if personal_tags is None:
            raise HTTPException(status_code=404, detail="沒有收藏。")
        personal_tags.set_favorite(request.tag, request.favorite)
        return my_tags_state()

    @app.delete("/api/my-tags/recent", response_model=MyTagsResponse)
    def clear_recent() -> MyTagsResponse:
        if personal_tags is None:
            raise HTTPException(status_code=404, detail="沒有最近用過。")
        personal_tags.clear_recent()
        return my_tags_state()

    @app.post("/api/localizations", response_model=LocalizationsResponse)
    def localize_tags(request: LocalizationsRequest) -> LocalizationsResponse:
        tags = list(dict.fromkeys(tag.strip() for tag in request.tags if tag.strip()))
        provider, model = selected_provider(settings_store)
        if request.refresh:
            ai_provider.forget_localization_misses(tags)
        cached = {} if request.refresh else localization_store.get_localizations(tags)
        accepted: dict[str, dict[str, str]] = {}

        # The standalone edition only answers from the cache.
        missing = [tag for tag in tags if tag not in cached] if ai_on() else []
        provider_failed = False
        # A local model gets small batches; a remote one takes a whole request's tags in one call.
        batch_size = TRANSLATION_BATCH_SIZES.get(provider, LOCALIZATION_BATCH_SIZE)
        for start in range(0, len(missing), batch_size):
            batch = missing[start : start + batch_size]
            batch_result = request_localization_batch(batch)
            if batch_result is None:
                provider_failed = True
                break
            accepted.update(batch_result)
            for tag in batch:
                if tag not in batch_result:
                    retry_result = request_localization_batch([tag])
                    if retry_result is None:
                        provider_failed = True
                        break
                    accepted.update(retry_result)
            if provider_failed:
                break

        if accepted:
            localization_store.save_localizations(
                list(accepted.values()),
                provider=provider,
                model=model,
            )

        localizations: list[dict[str, str]] = []
        for tag in tags:
            if tag in accepted:
                localizations.append({**accepted[tag], "localization_source": "ai_inference"})
            elif tag in cached:
                localizations.append(
                    {
                        "name": tag,
                        "chinese_name": cached[tag]["chinese_name"],
                        "description": cached[tag].get("description", ""),
                        "localization_source": "cache",
                    }
                )

        completed = {item["name"] for item in localizations}
        missing_tags = [tag for tag in tags if tag not in completed]
        return LocalizationsResponse(
            localizations=localizations,
            missing_tags=missing_tags,
            provider=provider,
            localization_warning=LOCALIZATION_WARNING if missing_tags else None,
        )

    @app.put("/api/mappings")
    def save_mapping(request: MappingRequest) -> dict[str, bool]:
        mapping_store.set_mapping(request.query.strip(), request.tag.strip().lower().replace(" ", "_"))
        return {"saved": True}
