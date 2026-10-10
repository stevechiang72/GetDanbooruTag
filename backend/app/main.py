from __future__ import annotations

import logging
import re
from pathlib import Path
from typing import Any, Literal, Protocol

from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field


logger = logging.getLogger(__name__)

LOCALIZATION_REQUEST_LIMIT = 20
LOCALIZATION_BATCH_SIZE = 5
LOCALIZATION_WARNING = "中文資料暫時無法產生"
CATEGORY_LOOKUP_BATCH_SIZE = 100
PROMPT_AFFIX_LIMIT = 2000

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

    def localize_tags(self, tags: list[str]) -> list[dict[str, Any]]: ...


class TagListStore(Protocol):
    def get_tags(self) -> list[str]: ...

    def replace_tags(self, tags: list[str]) -> list[str]: ...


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
        self._tags: list[str] = []

    def get_tags(self) -> list[str]:
        return self._tags.copy()

    def replace_tags(self, tags: list[str]) -> list[str]:
        self._tags = list(dict.fromkeys(tags))
        return self.get_tags()


class MemorySettingsStore:
    def __init__(self) -> None:
        self._settings = {
            "inference_provider": "ollama",
            "ollama_model": "translategemma:4b",
            "ollama_endpoint": "http://127.0.0.1:11434",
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
    provider: Literal["ollama", "gemini"]
    localization_warning: str | None = None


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
    inference_provider: Literal["gemini", "ollama"]
    ollama_model: str = Field(max_length=200)
    ollama_endpoint: str = Field(default="http://127.0.0.1:11434", max_length=500)
    gemini_model: str = Field(default="gemini-2.5-flash", max_length=200)


class SettingsResponse(BaseModel):
    inference_provider: Literal["gemini", "ollama"]
    ollama_model: str
    ollama_endpoint: str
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
) -> FastAPI:
    app = FastAPI(title="Danbooru Tag Explorer")
    tag_list_store = tag_list_store or MemoryTagListStore()
    settings_store = settings_store or MemorySettingsStore()
    credential_store = credential_store or MemoryCredentialStore()
    mapping_store = mapping_store or MemoryMappingStore()
    localization_store = localization_store or MemoryLocalizationStore()
    category_store = category_store or MemoryCategoryStore()

    def settings_response() -> SettingsResponse:
        settings = settings_store.get()
        return SettingsResponse(
            inference_provider=settings["inference_provider"],
            ollama_model=settings["ollama_model"],
            ollama_endpoint=settings.get("ollama_endpoint", "http://127.0.0.1:11434"),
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

    def selected_provider() -> tuple[Literal["ollama", "gemini"], str]:
        settings = settings_store.get()
        provider: Literal["ollama", "gemini"] = (
            "gemini" if settings.get("inference_provider") == "gemini" else "ollama"
        )
        model = settings.get("gemini_model", "") if provider == "gemini" else settings.get("ollama_model", "")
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

    def resolve_categories(tags: list[str]) -> dict[str, str]:
        """Cached Danbooru categories for the tags; tags Danbooru cannot confirm are left out."""
        known = category_store.get_categories(tags)
        missing = [tag for tag in tags if tag not in known]
        for start in range(0, len(missing), CATEGORY_LOOKUP_BATCH_SIZE):
            fetched: dict[str, str] = {}
            for item in danbooru_gateway.verify_tags(missing[start : start + CATEGORY_LOOKUP_BATCH_SIZE]):
                category = _normalize_category(item.get("category"))
                if category and isinstance(item.get("name"), str):
                    fetched[item["name"]] = category
            if fetched:
                category_store.save_categories(fetched)
                known.update(fetched)
        return known

    @app.get("/api/tag-list/export", response_model=ExportResponse, response_model_exclude_none=True)
    def export_tag_list(
        format: Literal["danbooru", "prompt"] = "danbooru",
        escape_parentheses: bool = True,
        spaces: bool = False,
        group: bool = False,
        prefix: str = Query("", max_length=PROMPT_AFFIX_LIMIT),
        suffix: str = Query("", max_length=PROMPT_AFFIX_LIMIT),
    ) -> ExportResponse:
        tags = tag_list_store.get_tags()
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
        if spaces:
            tags = [tag.replace("_", " ") for tag in tags]
        if escape_parentheses:
            tags = [tag.replace("(", r"\(").replace(")", r"\)") for tag in tags]
        parts = [prefix.strip(), *tags, suffix.strip()]
        return ExportResponse(text=", ".join(part for part in parts if part), unresolved=unresolved)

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
