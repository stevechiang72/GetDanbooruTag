"""Finding tags: search, scene description, similar and related tags, Chinese localization, local mappings."""

from __future__ import annotations

import logging
import re
from typing import Any

from fastapi import FastAPI, HTTPException

from ..constants import LOCALIZATION_BATCH_SIZE, LOCALIZATION_REQUEST_LIMIT, LOCALIZATION_WARNING
from ..http_helpers import ask_ai, danbooru_required, selected_provider
from ..models import (
    DescribeRequest,
    LocalizationsRequest,
    LocalizationsResponse,
    MappingRequest,
    RelatedTagsRequest,
    SearchRequest,
    SearchResponse,
    SimilarTagsRequest,
    TagGroupsResponse,
)
from ..protocols import AiProvider, LocalizationStore, MappingStore, SettingsStore, TagGateway
from ..tag_groups import BROWSABLE_GROUPS, CATALOG, GROUPS, classify

logger = logging.getLogger(__name__)


def _has_chinese_name(candidate: dict[str, Any]) -> bool:
    name = candidate.get("chinese_name")
    return isinstance(name, str) and bool(name.strip())


def _with_groups(candidates: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Mark each candidate with its Tag Group; a candidate without a category is classified by name."""
    return [{**candidate, "group": classify(str(candidate.get("name", "")), candidate.get("category"))} for candidate in candidates]


def _accepted_localizations(
    requested_tags: list[str],
    localized: list[dict[str, Any]],
) -> dict[str, dict[str, str]]:
    """Keep only translations that exactly match a requested tag once."""
    allowed = set(requested_tags)
    accepted: dict[str, dict[str, str]] = {}
    for item in localized:
        if not isinstance(item, dict):
            continue
        name = item.get("name")
        chinese_name = item.get("chinese_name")
        if not isinstance(name, str) or name not in allowed:
            continue
        if name in accepted:
            continue
        if not isinstance(chinese_name, str) or not chinese_name.strip():
            continue
        description = item.get("description")
        clean_description = description.strip() if isinstance(description, str) else ""
        clean_description = re.sub(r"^(?:描述|說明)\s*[:：]\s*", "", clean_description)
        accepted[name] = {
            "name": name,
            "chinese_name": chinese_name.strip(),
            "description": clean_description,
        }
    return accepted



def register(
    app: FastAPI,
    *,
    danbooru_gateway: TagGateway,
    ai_provider: AiProvider,
    mapping_store: MappingStore,
    localization_store: LocalizationStore,
    settings_store: SettingsStore,
) -> None:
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
        return _accepted_localizations(tags, localized if isinstance(localized, list) else [])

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
        if not candidates:
            inferred = ask_ai(lambda: ai_provider.infer_candidates(query), "search")
            with danbooru_required():
                candidates = verify_inferred(inferred)
        enriched, pending = attach_cached_chinese(candidates)
        return SearchResponse(candidates=_with_groups(enriched), localization_pending=pending)

    @app.post("/api/describe", response_model=SearchResponse)
    def describe_scene(request: DescribeRequest) -> SearchResponse:
        """AI Inference for a whole scene description; only tags that exist on Danbooru are returned."""
        inferred = ask_ai(lambda: ai_provider.infer_scene_tags(request.text), "scene description")
        with danbooru_required():
            verified = verify_inferred(inferred)
        enriched, pending = attach_cached_chinese(verified)
        return SearchResponse(candidates=_with_groups(enriched), localization_pending=pending)

    @app.post("/api/similar-tags", response_model=SearchResponse)
    def similar_tags(request: SimilarTagsRequest) -> SearchResponse:
        inferred = ask_ai(lambda: ai_provider.infer_similar_tags(request.tag), "similar tags")
        with danbooru_required():
            verified = verify_inferred(inferred)
        enriched, pending = attach_cached_chinese(verified)
        return SearchResponse(candidates=_with_groups(enriched), localization_pending=pending)

    @app.post("/api/related-tags", response_model=SearchResponse)
    def related_tags(request: RelatedTagsRequest) -> SearchResponse:
        with danbooru_required():
            candidates = danbooru_gateway.related_tags(request.tag, request.order)
        enriched, pending = attach_cached_chinese(candidates)
        return SearchResponse(candidates=_with_groups(enriched), localization_pending=pending)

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

    @app.post("/api/localizations", response_model=LocalizationsResponse)
    def localize_tags(request: LocalizationsRequest) -> LocalizationsResponse:
        tags = list(dict.fromkeys(tag.strip() for tag in request.tags if tag.strip()))
        provider, model = selected_provider(settings_store)
        if request.refresh:
            ai_provider.forget_localization_misses(tags)
        cached = {} if request.refresh else localization_store.get_localizations(tags)
        accepted: dict[str, dict[str, str]] = {}

        missing = [tag for tag in tags if tag not in cached]
        provider_failed = False
        for start in range(0, len(missing), LOCALIZATION_BATCH_SIZE):
            batch = missing[start : start + LOCALIZATION_BATCH_SIZE]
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
