from __future__ import annotations

import logging
import re
from pathlib import Path
from typing import Annotated, Any, Literal, Protocol

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, field_validator

from .png_prompt import extract_prompts, parse_prompt_tags, read_png_text_chunks
from .prompt_rules import find_conflicts
from .prompt_text import WEIGHT_MAX, WEIGHT_MIN, render_prompt


logger = logging.getLogger(__name__)

LOCALIZATION_REQUEST_LIMIT = 20
LOCALIZATION_BATCH_SIZE = 5
LOCALIZATION_WARNING = "中文資料暫時無法產生"
CATEGORY_LOOKUP_BATCH_SIZE = 100
IMAGE_IMPORT_LIMIT_BYTES = 25 * 1024 * 1024
SCENE_DESCRIPTION_LIMIT = 500
RARE_TAG_POST_COUNT = 100  # fewer posts than this and Danbooru-trained models rarely know the tag
PROMPT_AFFIX_LIMIT = 2000
TAG_LIST_NAME_LIMIT = 60
DEFAULT_TAG_LIST_NAME = "預設"

# Danbooru's numeric tag categories, as returned by /tags.json.
DANBOORU_CATEGORIES = {0: "general", 1: "artist", 3: "copyright", 4: "character", 5: "meta"}
# Order used by "group" exports; subject-count tags (1girl, solo, ...) always come first.
CATEGORY_GROUP_RANK = {"character": 1, "copyright": 2, "artist": 3, "general": 4, "meta": 5}
SUBJECT_COUNT_TAG = re.compile(r"^(?:\d+\+?(?:girl|boy|other)s?|solo|no_humans|multiple_(?:girls|boys|others))$")


class TagGateway(Protocol):
    def search_tags(self, query: str) -> list[dict[str, Any]]: ...

    def verify_tags(self, names: list[str]) -> list[dict[str, Any]]: ...

    def related_tags(self, tag: str, order: str) -> list[dict[str, Any]]: ...


class AiProvider(Protocol):
    def infer_candidates(self, query: str) -> list[dict[str, Any]]: ...

    def infer_similar_tags(self, tag: str) -> list[dict[str, Any]]: ...

    def infer_scene_tags(self, text: str) -> list[dict[str, Any]]: ...

    def localize_tags(self, tags: list[str]) -> list[dict[str, Any]]: ...


class TagListStore(Protocol):
    """Several named lists, exactly one of which is active.

    Each list has a positive and a negative section; a tag lives in only one of them. Weights are
    kept per tag. get_tags/replace_tags/get_weights/set_weights work on the active list.
    """

    def get_tags(self, section: str = "positive") -> list[str]: ...

    def replace_tags(self, tags: list[str], section: str = "positive") -> list[str]: ...

    def get_weights(self) -> dict[str, float]: ...

    def set_weights(self, weights: dict[str, float]) -> None: ...

    def list_lists(self) -> list[dict[str, Any]]: ...

    def get_active_id(self) -> int: ...

    def get_tags_of(self, list_id: int, section: str = "positive") -> list[str]: ...

    def get_weights_of(self, list_id: int) -> dict[str, float]: ...

    def create_list(self, name: str) -> int: ...

    def rename_list(self, list_id: int, name: str) -> None: ...

    def delete_list(self, list_id: int) -> None: ...

    def set_active(self, list_id: int) -> None: ...


class PresetStore(Protocol):
    def list_presets(self) -> dict[str, dict[str, Any]]: ...

    def save_preset(self, name: str, options: dict[str, Any]) -> None: ...

    def delete_preset(self, name: str) -> None: ...


class SettingsStore(Protocol):
    def get(self) -> dict[str, str]: ...

    def update(self, settings: dict[str, str]) -> dict[str, str]: ...


class CredentialStore(Protocol):
    def set(self, name: str, value: str) -> None: ...

    def is_configured(self, name: str) -> bool: ...


class MappingStore(Protocol):
    def get_mapping(self, query: str) -> str | None: ...

    def set_mapping(self, query: str, tag: str) -> None: ...


class LocalizationStore(Protocol):
    def get_localizations(self, tags: list[str]) -> dict[str, dict[str, str]]: ...

    def save_localizations(
        self,
        items: list[dict[str, str]],
        *,
        provider: str,
        model: str,
    ) -> None: ...


class CategoryStore(Protocol):
    def get_categories(self, tags: list[str]) -> dict[str, str]: ...

    def save_categories(self, categories: dict[str, str]) -> None: ...


class MemoryTagListStore:
    def __init__(self) -> None:
        self._lists: dict[int, dict[str, Any]] = {1: self._empty(DEFAULT_TAG_LIST_NAME)}
        self._active = 1
        self._next_id = 2

    @staticmethod
    def _empty(name: str) -> dict[str, Any]:
        return {"name": name, "positive": [], "negative": [], "weights": {}}

    def get_tags(self, section: str = "positive") -> list[str]:
        return self.get_tags_of(self._active, section)

    def replace_tags(self, tags: list[str], section: str = "positive") -> list[str]:
        item = self._lists[self._active]
        other = "negative" if section == "positive" else "positive"
        clean = list(dict.fromkeys(tags))
        item[section] = clean
        item[other] = [tag for tag in item[other] if tag not in clean]
        present = {*item["positive"], *item["negative"]}
        item["weights"] = {tag: weight for tag, weight in item["weights"].items() if tag in present}
        return clean.copy()

    def get_weights(self) -> dict[str, float]:
        return self.get_weights_of(self._active)

    def set_weights(self, weights: dict[str, float]) -> None:
        item = self._lists[self._active]
        present = {*item["positive"], *item["negative"]}
        item["weights"] = {tag: weight for tag, weight in weights.items() if tag in present and weight != 1.0}

    def list_lists(self) -> list[dict[str, Any]]:
        return [
            {"id": list_id, "name": item["name"], "count": len(item["positive"])}
            for list_id, item in self._lists.items()
        ]

    def get_active_id(self) -> int:
        return self._active

    def get_tags_of(self, list_id: int, section: str = "positive") -> list[str]:
        return self._lists[list_id][section].copy()

    def get_weights_of(self, list_id: int) -> dict[str, float]:
        return self._lists[list_id]["weights"].copy()

    def create_list(self, name: str) -> int:
        list_id = self._next_id
        self._next_id += 1
        self._lists[list_id] = self._empty(name)
        self._active = list_id
        return list_id

    def rename_list(self, list_id: int, name: str) -> None:
        self._lists[list_id]["name"] = name

    def delete_list(self, list_id: int) -> None:
        del self._lists[list_id]
        if self._active == list_id:
            self._active = min(self._lists)

    def set_active(self, list_id: int) -> None:
        self._active = list_id


class MemoryPresetStore:
    def __init__(self) -> None:
        self._presets: dict[str, dict[str, Any]] = {}

    def list_presets(self) -> dict[str, dict[str, Any]]:
        return {name: options.copy() for name, options in self._presets.items()}

    def save_preset(self, name: str, options: dict[str, Any]) -> None:
        self._presets[name] = options.copy()

    def delete_preset(self, name: str) -> None:
        self._presets.pop(name, None)


class MemorySettingsStore:
    def __init__(self) -> None:
        self._settings = {
            "inference_provider": "strata",
            "strata_model": "qwen3.8-flash-next-coder-iq1_m",
            "strata_endpoint": "http://127.0.0.1:8080",
            "gemini_model": "gemini-2.5-flash",
        }

    def get(self) -> dict[str, str]:
        return self._settings.copy()

    def update(self, settings: dict[str, str]) -> dict[str, str]:
        self._settings.update(settings)
        return self.get()


class MemoryCredentialStore:
    def __init__(self) -> None:
        self._credentials: dict[str, str] = {}

    def set(self, name: str, value: str) -> None:
        self._credentials[name] = value

    def is_configured(self, name: str) -> bool:
        return bool(self._credentials.get(name))


class MemoryMappingStore:
    def get_mapping(self, query: str) -> str | None:
        return None

    def set_mapping(self, query: str, tag: str) -> None:
        return None


class MemoryLocalizationStore:
    def __init__(self) -> None:
        self._items: dict[str, dict[str, str]] = {}

    def get_localizations(self, tags: list[str]) -> dict[str, dict[str, str]]:
        return {
            tag: self._items[tag].copy()
            for tag in tags
            if tag in self._items
        }

    def save_localizations(
        self,
        items: list[dict[str, str]],
        *,
        provider: str,
        model: str,
    ) -> None:
        for item in items:
            name = item.get("name")
            chinese_name = item.get("chinese_name")
            if not isinstance(name, str) or not isinstance(chinese_name, str):
                continue
            self._items[name] = {
                "chinese_name": chinese_name,
                "description": item.get("description", "") if isinstance(item.get("description"), str) else "",
                "provider": provider,
                "model": model,
            }


class MemoryCategoryStore:
    def __init__(self) -> None:
        self._items: dict[str, str] = {}

    def get_categories(self, tags: list[str]) -> dict[str, str]:
        return {tag: self._items[tag] for tag in tags if tag in self._items}

    def save_categories(self, categories: dict[str, str]) -> None:
        self._items.update(categories)


class SearchRequest(BaseModel):
    query: str = Field(min_length=1, max_length=200)


class SearchResponse(BaseModel):
    candidates: list[dict[str, Any]]
    localization_pending: list[str] = Field(default_factory=list)
    localization_warning: str | None = None


class LocalizationsRequest(BaseModel):
    tags: list[str] = Field(min_length=1, max_length=LOCALIZATION_REQUEST_LIMIT)
    refresh: bool = False


class LocalizationsResponse(BaseModel):
    localizations: list[dict[str, str]]
    missing_tags: list[str]
    provider: Literal["strata", "gemini"]
    localization_warning: str | None = None


class DescribeRequest(BaseModel):
    text: str = Field(min_length=1, max_length=SCENE_DESCRIPTION_LIMIT)

    @field_validator("text", mode="before")
    @classmethod
    def strip_text(cls, value: Any) -> Any:
        return value.strip() if isinstance(value, str) else value


class SimilarTagsRequest(BaseModel):
    tag: str = Field(min_length=1, max_length=200)


class MappingRequest(BaseModel):
    query: str = Field(min_length=1, max_length=200)
    tag: str = Field(min_length=1, max_length=200)


class RelatedTagsRequest(BaseModel):
    tag: str = Field(min_length=1, max_length=200)
    order: Literal["cosine", "frequency", "jaccard"] = "cosine"


class TagListRequest(BaseModel):
    tags: list[str]


class TagListResponse(BaseModel):
    tags: list[str]


class TagListNameRequest(BaseModel):
    name: str = Field(min_length=1, max_length=TAG_LIST_NAME_LIMIT)

    @field_validator("name", mode="before")
    @classmethod
    def strip_name(cls, value: Any) -> Any:
        return value.strip() if isinstance(value, str) else value


class TagListsResponse(BaseModel):
    lists: list[dict[str, Any]]
    active_id: int


class PromptOptions(BaseModel):
    """How a Tag list becomes a Prompt String; stored as a named preset."""

    escape_parentheses: bool = True
    spaces: bool = False
    group: bool = False
    group_weight: float | None = Field(default=None, ge=WEIGHT_MIN, le=WEIGHT_MAX)
    prefix: str = Field(default="", max_length=PROMPT_AFFIX_LIMIT)
    suffix: str = Field(default="", max_length=PROMPT_AFFIX_LIMIT)
    negative_prefix: str = Field(default="", max_length=PROMPT_AFFIX_LIMIT)
    negative_suffix: str = Field(default="", max_length=PROMPT_AFFIX_LIMIT)


class PresetsResponse(BaseModel):
    presets: list[dict[str, Any]]


class PromptsResponse(BaseModel):
    positive: str
    negative: str
    unresolved: list[str] | None = None


class AnalysisResponse(BaseModel):
    tags: list[dict[str, Any]]
    conflicts: list[dict[str, Any]]
    rare_threshold: int


class ImageImportResponse(BaseModel):
    source: Literal["comfyui", "a1111"]
    added: dict[str, list[str]]
    weights: dict[str, float]
    skipped: list[str]
    tags: list[str]
    negative_tags: list[str]


class WeightsRequest(BaseModel):
    weights: dict[str, Annotated[float, Field(ge=WEIGHT_MIN, le=WEIGHT_MAX)]]


class WeightsResponse(BaseModel):
    weights: dict[str, float]


class ExportResponse(BaseModel):
    text: str
    # Only present for grouped exports: tags whose Danbooru category could not be determined.
    unresolved: list[str] | None = None


class TagListImportRequest(BaseModel):
    text: str = Field(max_length=200_000)
    mode: Literal["merge", "replace"] = "merge"


class BackupResponse(BaseModel):
    data: dict[str, Any]


class SettingsRequest(BaseModel):
    inference_provider: Literal["gemini", "strata"]
    strata_model: str = Field(max_length=200)
    strata_endpoint: str = Field(default="http://127.0.0.1:8080", max_length=500)
    gemini_model: str = Field(default="gemini-2.5-flash", max_length=200)


class SettingsResponse(BaseModel):
    inference_provider: Literal["gemini", "strata"]
    strata_model: str
    strata_endpoint: str
    gemini_model: str
    danbooru_credentials_configured: bool
    gemini_credentials_configured: bool


class CredentialRequest(BaseModel):
    api_key: str = Field(min_length=1, max_length=500)


class CredentialStatusResponse(BaseModel):
    configured: bool


def _normalize_category(value: Any) -> str | None:
    if isinstance(value, int) and not isinstance(value, bool):
        return DANBOORU_CATEGORIES.get(value)
    if isinstance(value, str) and value.lower() in CATEGORY_GROUP_RANK:
        return value.lower()
    return None


def _has_chinese_name(candidate: dict[str, Any]) -> bool:
    name = candidate.get("chinese_name")
    return isinstance(name, str) and bool(name.strip())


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


def create_app(
    *,
    danbooru_gateway: TagGateway,
    ai_provider: AiProvider,
    tag_list_store: TagListStore | None = None,
    settings_store: SettingsStore | None = None,
    credential_store: CredentialStore | None = None,
    mapping_store: MappingStore | None = None,
    localization_store: LocalizationStore | None = None,
    category_store: CategoryStore | None = None,
    preset_store: PresetStore | None = None,
) -> FastAPI:
    app = FastAPI(title="Danbooru Tag Explorer")
    tag_list_store = tag_list_store or MemoryTagListStore()
    settings_store = settings_store or MemorySettingsStore()
    credential_store = credential_store or MemoryCredentialStore()
    mapping_store = mapping_store or MemoryMappingStore()
    localization_store = localization_store or MemoryLocalizationStore()
    category_store = category_store or MemoryCategoryStore()
    preset_store = preset_store or MemoryPresetStore()

    def settings_response() -> SettingsResponse:
        settings = settings_store.get()
        return SettingsResponse(
            inference_provider=settings["inference_provider"],
            strata_model=settings["strata_model"],
            strata_endpoint=settings.get("strata_endpoint", "http://127.0.0.1:8080"),
            gemini_model=settings.get("gemini_model", "gemini-2.5-flash"),
            danbooru_credentials_configured=credential_store.is_configured("danbooru_api_key"),
            gemini_credentials_configured=credential_store.is_configured("gemini_api_key"),
        )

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

    def selected_provider() -> tuple[Literal["strata", "gemini"], str]:
        settings = settings_store.get()
        provider: Literal["strata", "gemini"] = (
            "gemini" if settings.get("inference_provider") == "gemini" else "strata"
        )
        model = settings.get("gemini_model", "") if provider == "gemini" else settings.get("strata_model", "")
        return provider, model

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
            candidates = danbooru_gateway.search_tags(query)
        if not candidates:
            try:
                candidates = ai_provider.infer_candidates(query)
            except Exception as error:
                logger.error("Selected AI provider failed for search: %s", type(error).__name__)
                raise HTTPException(
                    status_code=502,
                    detail="無法連線至目前選擇的 AI 服務。請查看本機錯誤報告。",
                ) from error
            candidates = verify_inferred(candidates)
        enriched, pending = attach_cached_chinese(candidates)
        return SearchResponse(candidates=enriched, localization_pending=pending)

    @app.post("/api/describe", response_model=SearchResponse)
    def describe_scene(request: DescribeRequest) -> SearchResponse:
        """AI Inference for a whole scene description; only tags that exist on Danbooru are returned."""
        try:
            candidates = ai_provider.infer_scene_tags(request.text)
        except Exception as error:
            logger.error("Selected AI provider failed for scene description: %s", type(error).__name__)
            raise HTTPException(
                status_code=502,
                detail="無法連線至目前選擇的 AI 服務。請查看本機錯誤報告。",
            ) from error
        enriched, pending = attach_cached_chinese(verify_inferred(candidates))
        return SearchResponse(candidates=enriched, localization_pending=pending)

    @app.post("/api/similar-tags", response_model=SearchResponse)
    def similar_tags(request: SimilarTagsRequest) -> SearchResponse:
        try:
            candidates = ai_provider.infer_similar_tags(request.tag)
        except Exception as error:
            logger.error("Selected AI provider failed for similar tags: %s", type(error).__name__)
            raise HTTPException(
                status_code=502,
                detail="無法連線至目前選擇的 AI 服務。請查看本機錯誤報告。",
            ) from error
        enriched, pending = attach_cached_chinese(verify_inferred(candidates))
        return SearchResponse(candidates=enriched, localization_pending=pending)

    @app.post("/api/related-tags", response_model=SearchResponse)
    def related_tags(request: RelatedTagsRequest) -> SearchResponse:
        try:
            candidates = danbooru_gateway.related_tags(request.tag, request.order)
        except AttributeError:
            candidates = []
        enriched, pending = attach_cached_chinese(candidates)
        return SearchResponse(candidates=enriched, localization_pending=pending)

    @app.post("/api/localizations", response_model=LocalizationsResponse)
    def localize_tags(request: LocalizationsRequest) -> LocalizationsResponse:
        tags = list(dict.fromkeys(tag.strip() for tag in request.tags if tag.strip()))
        provider, model = selected_provider()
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

    @app.get("/api/tag-list", response_model=TagListResponse)
    def get_tag_list() -> TagListResponse:
        return TagListResponse(tags=tag_list_store.get_tags())

    @app.put("/api/tag-list", response_model=TagListResponse)
    def replace_tag_list(request: TagListRequest) -> TagListResponse:
        return TagListResponse(tags=tag_list_store.replace_tags(request.tags))

    @app.get("/api/tag-list/negative", response_model=TagListResponse)
    def get_negative_tag_list() -> TagListResponse:
        return TagListResponse(tags=tag_list_store.get_tags("negative"))

    @app.put("/api/tag-list/negative", response_model=TagListResponse)
    def replace_negative_tag_list(request: TagListRequest) -> TagListResponse:
        return TagListResponse(tags=tag_list_store.replace_tags(request.tags, "negative"))

    @app.get("/api/tag-list/weights", response_model=WeightsResponse)
    def get_weights() -> WeightsResponse:
        return WeightsResponse(weights=tag_list_store.get_weights())

    @app.put("/api/tag-list/weights", response_model=WeightsResponse)
    def replace_weights(request: WeightsRequest) -> WeightsResponse:
        """Replace every weight of the active list; tags not mentioned (or at 1.0) go back to unweighted."""
        tag_list_store.set_weights({tag: round(weight, 2) for tag, weight in request.weights.items()})
        return WeightsResponse(weights=tag_list_store.get_weights())

    def lookup_tags(names: list[str]) -> dict[str, dict[str, Any]]:
        """Ask Danbooru about the tags in batches; tags it does not return are missing, deprecated or empty.

        Categories are cached on the way through so grouped exports do not need another lookup.
        """
        found: dict[str, dict[str, Any]] = {}
        for start in range(0, len(names), CATEGORY_LOOKUP_BATCH_SIZE):
            fetched_categories: dict[str, str] = {}
            for item in danbooru_gateway.verify_tags(names[start : start + CATEGORY_LOOKUP_BATCH_SIZE]):
                name = item.get("name")
                if not isinstance(name, str):
                    continue
                category = _normalize_category(item.get("category"))
                found[name] = {"category": category, "post_count": item.get("post_count")}
                if category:
                    fetched_categories[name] = category
            if fetched_categories:
                category_store.save_categories(fetched_categories)
        return found

    def resolve_categories(tags: list[str]) -> dict[str, str]:
        """Cached Danbooru categories for the tags; tags Danbooru cannot confirm are left out."""
        known = category_store.get_categories(tags)
        missing = [tag for tag in tags if tag not in known]
        for name, info in lookup_tags(missing).items():
            if info["category"]:
                known[name] = info["category"]
        return known

    def merge_image_prompts(data: bytes) -> ImageImportResponse:
        try:
            chunks = read_png_text_chunks(data)
        except ValueError:
            raise HTTPException(status_code=422, detail="這不是有效的 PNG 圖片；目前只支援 PNG。") from None
        extracted = extract_prompts(chunks)
        if extracted is None:
            raise HTTPException(status_code=422, detail="這張圖片沒有可辨識的 ComfyUI 或 A1111 提示詞資料。")
        positive = parse_prompt_tags(extracted.positive)
        positive_names = {name for name, _ in positive}
        negative = [(name, weight) for name, weight in parse_prompt_tags(extracted.negative) if name not in positive_names]
        found = lookup_tags(list(dict.fromkeys(name for name, _ in [*positive, *negative])))
        skipped = [name for name, _ in [*positive, *negative] if name not in found]

        # Import only adds: a tag the list already has stays in the section the user put it in.
        present = {*tag_list_store.get_tags("positive"), *tag_list_store.get_tags("negative")}
        current_weights = tag_list_store.get_weights()
        added: dict[str, list[str]] = {}
        new_weights: dict[str, float] = {}
        for section, entries in (("positive", positive), ("negative", negative)):
            fresh = [(name, weight) for name, weight in entries if name in found and name not in present]
            added[section] = [name for name, _ in fresh]
            present.update(added[section])
            new_weights.update({name: weight for name, weight in fresh if weight is not None})
            if fresh:
                tag_list_store.replace_tags([*tag_list_store.get_tags(section), *added[section]], section)
        if new_weights:
            tag_list_store.set_weights({**new_weights, **current_weights})
        return ImageImportResponse(
            source=extracted.source,
            added=added,
            weights={name: weight for name, weight in new_weights.items() if name not in current_weights},
            skipped=skipped,
            tags=tag_list_store.get_tags("positive"),
            negative_tags=tag_list_store.get_tags("negative"),
        )

    @app.post("/api/tag-list/import-image", response_model=ImageImportResponse)
    async def import_image_prompts(request: Request) -> ImageImportResponse:
        """Merge the prompt embedded in an uploaded PNG (raw request body) into the active list."""
        data = await request.body()
        if len(data) > IMAGE_IMPORT_LIMIT_BYTES:
            raise HTTPException(status_code=413, detail="圖片太大，上限為 25 MB。")
        return await run_in_threadpool(merge_image_prompts, data)

    @app.get("/api/tag-list/analysis", response_model=AnalysisResponse)
    def analyze_tag_list() -> AnalysisResponse:
        """Post counts, existence and likely contradictions for the active list, as hints only."""
        positive = tag_list_store.get_tags("positive")
        entries = [(tag, "positive") for tag in positive] + [
            (tag, "negative") for tag in tag_list_store.get_tags("negative")
        ]
        found = lookup_tags([tag for tag, _ in entries])
        rows: list[dict[str, Any]] = []
        for tag, section in entries:
            info = found.get(tag)
            if info is None:
                status, category, post_count = "unknown", None, None
            else:
                category, post_count = info["category"], info["post_count"]
                rare = isinstance(post_count, int) and post_count < RARE_TAG_POST_COUNT
                status = "rare" if rare else "ok"
            rows.append(
                {"name": tag, "section": section, "category": category, "post_count": post_count, "status": status}
            )
        return AnalysisResponse(tags=rows, conflicts=find_conflicts(positive), rare_threshold=RARE_TAG_POST_COUNT)

    def build_export(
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
            categories = resolve_categories(tags)
            unresolved = [tag for tag in tags if tag not in categories]

            def rank(tag: str) -> int:
                if SUBJECT_COUNT_TAG.match(tag):
                    return 0
                return CATEGORY_GROUP_RANK[categories.get(tag, "general")]

            tags = sorted(tags, key=rank)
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

    def collect_lists(list_ids: list[int], section: str) -> tuple[list[str], dict[str, float]]:
        """Tags of the section merged in list order (duplicates dropped) with the first weight seen."""
        tags = list(dict.fromkeys(tag for list_id in list_ids for tag in tag_list_store.get_tags_of(list_id, section)))
        weights: dict[str, float] = {}
        for list_id in list_ids:
            for tag, weight in tag_list_store.get_weights_of(list_id).items():
                if tag in tags:
                    weights.setdefault(tag, weight)
        return tags, weights

    @app.get("/api/tag-list/export", response_model=ExportResponse, response_model_exclude_none=True)
    def export_tag_list(
        format: Literal["danbooru", "prompt"] = "danbooru",
        section: Literal["positive", "negative"] = "positive",
        escape_parentheses: bool = True,
        spaces: bool = False,
        group: bool = False,
        weights: bool = True,
        group_weight: float | None = Query(None, ge=WEIGHT_MIN, le=WEIGHT_MAX),
        prefix: str = Query("", max_length=PROMPT_AFFIX_LIMIT),
        suffix: str = Query("", max_length=PROMPT_AFFIX_LIMIT),
    ) -> ExportResponse:
        # Danbooru search strings are for the positive tags only.
        tags, tag_weights = collect_lists([tag_list_store.get_active_id()], "positive" if format == "danbooru" else section)
        return build_export(
            tags,
            tag_weights if weights else {},
            format=format,
            escape_parentheses=escape_parentheses,
            spaces=spaces,
            group=group,
            group_weight=group_weight,
            prefix=prefix,
            suffix=suffix,
        )

    def tag_lists_response() -> TagListsResponse:
        return TagListsResponse(lists=tag_list_store.list_lists(), active_id=tag_list_store.get_active_id())

    def require_list(list_id: int) -> None:
        if not any(item["id"] == list_id for item in tag_list_store.list_lists()):
            raise HTTPException(status_code=404, detail="找不到這組 Tag 清單。")

    def require_free_name(name: str, *, except_id: int | None = None) -> None:
        if any(item["name"] == name and item["id"] != except_id for item in tag_list_store.list_lists()):
            raise HTTPException(status_code=409, detail="已經有同名的 Tag 清單。")

    @app.get("/api/tag-lists", response_model=TagListsResponse)
    def get_tag_lists() -> TagListsResponse:
        return tag_lists_response()

    @app.post("/api/tag-lists", response_model=TagListsResponse)
    def create_tag_list(request: TagListNameRequest) -> TagListsResponse:
        require_free_name(request.name)
        tag_list_store.create_list(request.name)
        return tag_lists_response()

    @app.get("/api/tag-lists/export", response_model=ExportResponse, response_model_exclude_none=True)
    def export_merged_tag_lists(
        include: str = Query(min_length=1),
        format: Literal["danbooru", "prompt"] = "danbooru",
        section: Literal["positive", "negative"] = "positive",
        escape_parentheses: bool = True,
        spaces: bool = False,
        group: bool = False,
        weights: bool = True,
        group_weight: float | None = Query(None, ge=WEIGHT_MIN, le=WEIGHT_MAX),
        prefix: str = Query("", max_length=PROMPT_AFFIX_LIMIT),
        suffix: str = Query("", max_length=PROMPT_AFFIX_LIMIT),
    ) -> ExportResponse:
        try:
            list_ids = list(dict.fromkeys(int(part) for part in include.split(",")))
        except ValueError:
            raise HTTPException(status_code=422, detail="include 必須是以逗號分隔的清單編號。") from None
        for list_id in list_ids:
            require_list(list_id)
        tags, tag_weights = collect_lists(list_ids, "positive" if format == "danbooru" else section)
        return build_export(
            tags,
            tag_weights if weights else {},
            format=format,
            escape_parentheses=escape_parentheses,
            spaces=spaces,
            group=group,
            group_weight=group_weight,
            prefix=prefix,
            suffix=suffix,
        )

    @app.get("/api/prompts", response_model=PromptsResponse, response_model_exclude_none=True)
    def build_prompts(
        preset: str = "",
        lists: list[str] = Query(default=[], alias="list"),
    ) -> PromptsResponse:
        """Positive and negative Prompt Strings for the active list (or the named lists) using a saved preset."""
        saved = preset_store.list_presets()
        if preset and preset not in saved:
            raise HTTPException(status_code=404, detail="找不到這個 Prompt 預設。")
        options = PromptOptions(**saved[preset]) if preset else PromptOptions()
        by_name = {item["name"]: item["id"] for item in tag_list_store.list_lists()}
        for name in lists:
            if name not in by_name:
                raise HTTPException(status_code=404, detail="找不到這組 Tag 清單。")
        list_ids = [by_name[name] for name in dict.fromkeys(lists)] or [tag_list_store.get_active_id()]
        common = {
            "format": "prompt",
            "escape_parentheses": options.escape_parentheses,
            "spaces": options.spaces,
            "group": options.group,
        }
        positive_tags, positive_weights = collect_lists(list_ids, "positive")
        negative_tags, negative_weights = collect_lists(list_ids, "negative")
        positive = build_export(
            positive_tags,
            positive_weights,
            group_weight=options.group_weight,
            prefix=options.prefix,
            suffix=options.suffix,
            **common,
        )
        negative = build_export(
            negative_tags,
            negative_weights,
            group_weight=None,
            prefix=options.negative_prefix,
            suffix=options.negative_suffix,
            **common,
        )
        unresolved = None
        if options.group:
            unresolved = list(dict.fromkeys([*(positive.unresolved or []), *(negative.unresolved or [])]))
        return PromptsResponse(positive=positive.text, negative=negative.text, unresolved=unresolved)

    def preset_name(name: str) -> str:
        clean = name.strip()
        if not clean or len(clean) > TAG_LIST_NAME_LIMIT:
            raise HTTPException(status_code=422, detail="預設名稱長度需為 1 到 60 個字。")
        return clean

    def presets_response() -> PresetsResponse:
        return PresetsResponse(
            presets=[
                {"name": name, "options": PromptOptions(**options).model_dump()}
                for name, options in sorted(preset_store.list_presets().items())
            ]
        )

    @app.get("/api/prompt-presets", response_model=PresetsResponse)
    def get_prompt_presets() -> PresetsResponse:
        return presets_response()

    @app.put("/api/prompt-presets/{name}", response_model=PresetsResponse)
    def save_prompt_preset(name: str, options: PromptOptions) -> PresetsResponse:
        preset_store.save_preset(preset_name(name), options.model_dump())
        return presets_response()

    @app.delete("/api/prompt-presets/{name}", response_model=PresetsResponse)
    def delete_prompt_preset(name: str) -> PresetsResponse:
        if name not in preset_store.list_presets():
            raise HTTPException(status_code=404, detail="找不到這個 Prompt 預設。")
        preset_store.delete_preset(name)
        return presets_response()

    @app.put("/api/tag-lists/{list_id}", response_model=TagListsResponse)
    def rename_tag_list(list_id: int, request: TagListNameRequest) -> TagListsResponse:
        require_list(list_id)
        require_free_name(request.name, except_id=list_id)
        tag_list_store.rename_list(list_id, request.name)
        return tag_lists_response()

    @app.delete("/api/tag-lists/{list_id}", response_model=TagListsResponse)
    def delete_tag_list(list_id: int) -> TagListsResponse:
        require_list(list_id)
        if len(tag_list_store.list_lists()) == 1:
            raise HTTPException(status_code=400, detail="至少要保留一組 Tag 清單。")
        tag_list_store.delete_list(list_id)
        return tag_lists_response()

    @app.post("/api/tag-lists/{list_id}/activate", response_model=TagListsResponse)
    def activate_tag_list(list_id: int) -> TagListsResponse:
        require_list(list_id)
        tag_list_store.set_active(list_id)
        return tag_lists_response()

    @app.post("/api/tag-list/import", response_model=TagListResponse)
    def import_tag_list(request: TagListImportRequest) -> TagListResponse:
        incoming = [tag.strip().lower().replace(" ", "_") for tag in re.split(r"[\s,]+", request.text) if tag.strip()]
        tags = incoming if request.mode == "replace" else [*tag_list_store.get_tags(), *incoming]
        return TagListResponse(tags=tag_list_store.replace_tags(tags))

    @app.get("/api/backup", response_model=BackupResponse)
    def export_backup() -> BackupResponse:
        if not hasattr(settings_store, "export_backup"):
            raise HTTPException(status_code=501, detail="目前的資料庫不支援備份。")
        return BackupResponse(data=settings_store.export_backup())  # type: ignore[attr-defined]

    @app.get("/api/settings", response_model=SettingsResponse)
    def get_settings() -> SettingsResponse:
        return settings_response()

    @app.put("/api/settings", response_model=SettingsResponse)
    def update_settings(request: SettingsRequest) -> SettingsResponse:
        settings_store.update(request.model_dump())
        return settings_response()

    @app.put("/api/credentials/gemini", response_model=CredentialStatusResponse)
    def set_gemini_credential(request: CredentialRequest) -> CredentialStatusResponse:
        credential_store.set("gemini_api_key", request.api_key)
        return CredentialStatusResponse(configured=True)

    @app.put("/api/credentials/danbooru", response_model=CredentialStatusResponse)
    def set_danbooru_credential(request: CredentialRequest) -> CredentialStatusResponse:
        credential_store.set("danbooru_api_key", request.api_key)
        return CredentialStatusResponse(configured=True)

    return app


def create_default_app() -> FastAPI:
    from .runtime import ConfiguredAiProvider, DanbooruGateway, SqliteStore, WindowsCredentialStore

    store = SqliteStore()
    credentials = WindowsCredentialStore()
    app = create_app(
        danbooru_gateway=DanbooruGateway(),
        ai_provider=ConfiguredAiProvider(store, credentials),
        tag_list_store=store,
        settings_store=store,
        credential_store=credentials,
        mapping_store=store,
        localization_store=store,
        category_store=store,
        preset_store=store,
    )
    frontend_dir = Path(__file__).resolve().parents[2] / "frontend" / "dist"
    if frontend_dir.exists():
        app.mount("/assets", StaticFiles(directory=frontend_dir / "assets"), name="assets")

        @app.get("/", include_in_schema=False)
        def index() -> FileResponse:
            return FileResponse(frontend_dir / "index.html")
    else:
        @app.get("/", include_in_schema=False)
        def index() -> dict[str, str]:
            return {"message": "前端尚未建置。請先執行 npm run build。"}
    return app


app = create_default_app()
