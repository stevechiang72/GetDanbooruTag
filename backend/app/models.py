"""Request and response bodies of the HTTP API."""

from __future__ import annotations

from typing import Annotated, Any, Literal

from fastapi import Query
from pydantic import BaseModel, Field, field_validator

from .constants import (
    DEFAULT_OPENROUTER_MODEL,
    ProviderName,
    LOCALIZATION_REQUEST_LIMIT,
    PROMPT_AFFIX_LIMIT,
    SCENE_DESCRIPTION_LIMIT,
    TAG_LIST_NAME_LIMIT,
)
from .prompt_text import WEIGHT_MAX, WEIGHT_MIN


class SearchRequest(BaseModel):
    query: str = Field(min_length=1, max_length=200)


class SearchResponse(BaseModel):
    candidates: list[dict[str, Any]]
    localization_pending: list[str] = Field(default_factory=list)
    localization_warning: str | None = None


class TagGroupsResponse(BaseModel):
    groups: list[dict[str, Any]]


class TagBrowserResponse(BaseModel):
    """Shelves of tag group pages; ready is False (and pages empty) until the Tag Database has them."""

    ready: bool
    shelves: list[dict[str, Any]]


class TagBrowserPageResponse(BaseModel):
    id: str
    label: str
    sections: list[dict[str, Any]]
    localization_pending: list[str] = Field(default_factory=list)


class SuggestResponse(BaseModel):
    """available is False while the local Tag Database is not ready: then only a full search works."""

    available: bool
    candidates: list[dict[str, Any]]


class LocalizationsRequest(BaseModel):
    tags: list[str] = Field(min_length=1, max_length=LOCALIZATION_REQUEST_LIMIT)
    refresh: bool = False


class LocalizationsResponse(BaseModel):
    localizations: list[dict[str, str]]
    missing_tags: list[str]
    provider: ProviderName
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


class AddTagRequest(BaseModel):
    tag: str = Field(min_length=1, max_length=200)
    section: Literal["positive", "negative"] = "positive"

    @field_validator("tag", mode="before")
    @classmethod
    def normalize_tag(cls, value: Any) -> Any:
        return value.strip().lower().replace(" ", "_") if isinstance(value, str) else value


class FavoriteRequest(BaseModel):
    tag: str = Field(min_length=1, max_length=200)
    favorite: bool

    @field_validator("tag", mode="before")
    @classmethod
    def normalize_tag(cls, value: Any) -> Any:
        return value.strip().lower().replace(" ", "_") if isinstance(value, str) else value


class MyTagsResponse(BaseModel):
    """Recent Tags and Favorite Tags (ADR 0016), newest first; recent_limit is how many Recent Tags are kept."""

    recent: list[str]
    favorites: list[str]
    recent_limit: int


class RemoveTagRequest(BaseModel):
    tag: str = Field(min_length=1, max_length=200)


class MoveTagRequest(BaseModel):
    tag: str = Field(min_length=1, max_length=200)
    # The tag it should now sit in front of (same section); None moves it to the end of its section.
    before: str | None = Field(default=None, min_length=1, max_length=200)


class ActiveListRequest(BaseModel):
    tags: list[Annotated[str, Field(min_length=1, max_length=200)]] = Field(max_length=2000)
    negative_tags: list[Annotated[str, Field(min_length=1, max_length=200)]] = Field(max_length=2000)
    weights: dict[str, Annotated[float, Field(ge=WEIGHT_MIN, le=WEIGHT_MAX)]] = {}
    # Sent together by undo/redo so the LoRA Trigger Words come back with the tags they picked (ADR 0018);
    # left out, the list's trigger words stay as they are.
    trigger: str | None = Field(default=None, max_length=PROMPT_AFFIX_LIMIT)
    trigger_links: dict[Annotated[str, Field(min_length=1, max_length=200)], bool] | None = None


class ActiveListResponse(BaseModel):
    tags: list[str]
    negative_tags: list[str]
    weights: dict[str, float]
    trigger: str = ""
    # Linked tag -> whether the trigger words picked it (True) or found it already picked (False).
    trigger_links: dict[str, bool] = {}


class TriggerRequest(BaseModel):
    text: str = Field(max_length=PROMPT_AFFIX_LIMIT)


class TriggerResponse(ActiveListResponse):
    # Terms that matched no tag; they still go into the prompt as typed.
    unmatched: list[str] = []
    # The tag lookup failed (Danbooru unreachable before the Tag Database is ready): the text was saved, links kept.
    linking_failed: bool = False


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


class LoraPresetRequest(BaseModel):
    text: str = Field(min_length=1, max_length=PROMPT_AFFIX_LIMIT)

    @field_validator("text", mode="before")
    @classmethod
    def strip_text(cls, value: Any) -> Any:
        return value.strip() if isinstance(value, str) else value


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


class RestoreRequest(BaseModel):
    data: dict[str, Any]
    # Restoring is previewed first (apply=False); nothing is written until the user confirms.
    apply: bool = False


class RestoreResponse(BaseModel):
    applied: bool
    added: dict[str, list[str]]
    conflicts: dict[str, list[str]]
    unchanged: int


class SettingsRequest(BaseModel):
    inference_provider: ProviderName
    strata_model: str = Field(max_length=200)
    strata_endpoint: str = Field(default="http://127.0.0.1:8080", max_length=500, pattern=r"^https?://[^\s/?#]+[^\s]*$")
    # The model name becomes part of the Gemini URL path, so only plain identifier characters are allowed.
    gemini_model: str = Field(default="gemini-2.5-flash", max_length=100, pattern=r"^[A-Za-z0-9][A-Za-z0-9._-]*$")
    # OpenRouter model ids look like author/model or author/model:variant; they go in the JSON body and,
    # for the connection test, in the URL path, so the same plain characters plus / and : are allowed.
    openrouter_model: str = Field(
        default=DEFAULT_OPENROUTER_MODEL, max_length=200, pattern=r"^[A-Za-z0-9][A-Za-z0-9._/:-]*$"
    )


class SettingsResponse(BaseModel):
    inference_provider: ProviderName
    strata_model: str
    strata_endpoint: str
    gemini_model: str
    openrouter_model: str
    danbooru_credentials_configured: bool
    gemini_credentials_configured: bool
    openrouter_credentials_configured: bool


class ConnectionTestResponse(BaseModel):
    ok: bool
    message: str


class CredentialRequest(BaseModel):
    api_key: str = Field(min_length=1, max_length=500)


class CredentialStatusResponse(BaseModel):
    configured: bool


class ExportParams:
    """Query options shared by every export endpoint (used as a FastAPI dependency)."""

    def __init__(
        self,
        format: Literal["danbooru", "prompt"] = "danbooru",
        section: Literal["positive", "negative"] = "positive",
        escape_parentheses: bool = True,
        spaces: bool = False,
        group: bool = False,
        weights: bool = True,
        group_weight: float | None = Query(None, ge=WEIGHT_MIN, le=WEIGHT_MAX),
        prefix: str = Query("", max_length=PROMPT_AFFIX_LIMIT),
        suffix: str = Query("", max_length=PROMPT_AFFIX_LIMIT),
    ) -> None:
        self.format = format
        self.section = section
        self.escape_parentheses = escape_parentheses
        self.spaces = spaces
        self.group = group
        self.weights = weights
        self.group_weight = group_weight
        self.prefix = prefix
        self.suffix = suffix
