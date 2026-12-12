"""The active Tag list: tags, negative tags, weights, import, analysis and export."""

from __future__ import annotations

import re
import logging
from collections.abc import Callable
from typing import Annotated, Any

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.concurrency import run_in_threadpool

from ..constants import IMAGE_IMPORT_LIMIT_BYTES, RARE_TAG_POST_COUNT
from ..errors import DanbooruUnavailable
from ..exporter import ListExporter
from ..http_helpers import danbooru_required
from ..models import (
    ActiveListResponse,
    ActiveListRequest,
    AddTagRequest,
    MoveTagRequest,
    RemoveTagRequest,
    AnalysisResponse,
    ExportParams,
    ExportResponse,
    ImageImportResponse,
    TagListImportRequest,
    TagListRequest,
    TagListResponse,
    TriggerRequest,
    TriggerResponse,
    WeightsRequest,
    WeightsResponse,
)
from ..png_prompt import extract_prompts, parse_prompt_tags, read_png_text_chunks
from ..prompt_rules import find_conflicts
from ..protocols import LocalizationStore, MappingStore, PersonalTagStore, TagGateway, TagListStore
from ..tag_groups import CATALOG, classify
from ..trigger_words import resolve, tag_name, term_key, without_tag
from ..zh_fold import fold

logger = logging.getLogger(__name__)

# The curated short names stand in for tags without a cached Chinese name.
_CURATED_NAMES = {name: chinese for tags in CATALOG.values() for name, chinese in tags}
# The other way round, for LoRA Trigger Words typed in the curated Chinese of a tag with no cached name (ADR 0018).
_CURATED_TAGS: dict[str, str] = {}
for _name, _chinese in _CURATED_NAMES.items():
    _CURATED_TAGS.setdefault(fold(_chinese), _name)


def register(
    app: FastAPI,
    *,
    tag_list_store: TagListStore,
    exporter: ListExporter,
    localization_store: LocalizationStore | None = None,
    personal_tags: PersonalTagStore | None = None,
    danbooru_gateway: TagGateway | None = None,
    mapping_store: MappingStore | None = None,
    resolve_terms: Callable[[list[str]], dict[str, str]] | None = None,
) -> None:
    def catalog_terms(terms: list[str]) -> dict[str, str]:
        """Exact names from the Tag Database (what the chips show first), else the curated Chinese."""
        found = {term: _CURATED_TAGS[fold(term.strip())] for term in terms if fold(term.strip()) in _CURATED_TAGS}
        if resolve_terms is not None:
            found.update(resolve_terms(terms))
        return found

    def resolve_links(text: str) -> tuple[list[str], list[str]]:
        if danbooru_gateway is None:
            raise DanbooruUnavailable("no tag gateway")
        return resolve(
            text,
            verify=danbooru_gateway.verify_tags,
            mapping=mapping_store.get_mapping if mapping_store else lambda _term: None,
            catalog=catalog_terms,
        )

    def forget_trigger_of(tag: str) -> None:
        """A linked tag taken out of the list takes its trigger term with it (ADR 0018), or it would still be in the Prompt."""
        text, links = tag_list_store.get_trigger_of(tag_list_store.get_active_id())
        if tag not in links:
            return

        def tags_of(term: str) -> list[str]:
            try:
                return resolve_links(term)[0]
            except DanbooruUnavailable:
                # Lookup down: the term spelled like the tag is still recognised.
                key = term_key(term)
                return [tag_name(key)] if key else []

        remaining = without_tag(text, tag, tags_of)
        if remaining != text:
            tag_list_store.set_trigger(remaining, [name for name in links if name != tag])

    def active_state() -> ActiveListResponse:
        trigger, links = tag_list_store.get_trigger_of(tag_list_store.get_active_id())
        return ActiveListResponse(
            tags=tag_list_store.get_tags("positive"),
            negative_tags=tag_list_store.get_tags("negative"),
            weights=tag_list_store.get_weights(),
            trigger=trigger,
            trigger_links=links,
        )

    @app.get("/api/tag-list/state", response_model=ActiveListResponse)
    def get_active_list() -> ActiveListResponse:
        """Both sections, the weights and the LoRA Trigger Words of the active list."""
        return active_state()

    @app.put("/api/tag-list/trigger", response_model=TriggerResponse)
    def set_trigger_words(request: TriggerRequest) -> TriggerResponse:
        """Save the LoRA Trigger Words and link the terms that are tags (ADR 0018); exact matches only."""
        text = request.text.strip()
        unmatched: list[str] = []
        tags: list[str] | None
        try:
            tags, unmatched = resolve_links(text)
        except DanbooruUnavailable as error:
            # Keep the text and the links it already has; matching is retried on the next save.
            logger.error("Trigger word lookup failed: %s", type(error).__name__)
            tags = None
        # Linking is not picking: it never counts as a recent tag (ADR 0016).
        tag_list_store.set_trigger(text, tags)
        return TriggerResponse(**active_state().model_dump(), unmatched=unmatched, linking_failed=tags is None)

    @app.get("/api/tag-list", response_model=TagListResponse)
    def get_tag_list() -> TagListResponse:
        return TagListResponse(tags=tag_list_store.get_tags())

    @app.put("/api/tag-list", response_model=TagListResponse)
    def replace_tag_list(request: TagListRequest) -> TagListResponse:
        return TagListResponse(tags=tag_list_store.replace_tags(request.tags))

    @app.post("/api/tag-list/items", response_model=ActiveListResponse)
    def add_tag_to_list(request: AddTagRequest) -> ActiveListResponse:
        """Append one tag to a section of the active list and return the whole list's state."""
        tag_list_store.add_tag(request.tag, request.section)
        # Only a tag the user picked counts as used: not clearing, undo, imports or restores (ADR 0016).
        if personal_tags is not None:
            personal_tags.record_recent(request.tag)
        return active_state()

    @app.post("/api/tag-list/items/remove", response_model=ActiveListResponse)
    def remove_tag_from_list(request: RemoveTagRequest) -> ActiveListResponse:
        """Take one tag out of the active list in one step, so quick toggling never loses another change."""
        was_picked = request.tag in tag_list_store.get_tags("positive")
        tag_list_store.remove_tag(request.tag)
        if was_picked:
            forget_trigger_of(request.tag)
        return active_state()

    @app.post("/api/tag-list/items/move", response_model=ActiveListResponse)
    def move_tag_in_list(request: MoveTagRequest) -> ActiveListResponse:
        """Reorder one tag within its section (drag and drop in the tray); earlier tags count more in a prompt."""
        tag_list_store.move_tag(request.tag, request.before)
        return active_state()

    @app.put("/api/tag-list/state", response_model=ActiveListResponse)
    def replace_active_list(request: ActiveListRequest) -> ActiveListResponse:
        """Replace the whole active list at once: 「清空」 sends it empty, 「復原」 sends it back."""
        trigger = None
        if request.trigger is not None:
            trigger = (request.trigger.strip(), request.trigger_links or {})
        tag_list_store.replace_active(request.tags, request.negative_tags, request.weights, trigger)
        return active_state()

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
        with danbooru_required():
            found = exporter.lookup_tags(list(dict.fromkeys(name for name, _ in [*positive, *negative])))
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
        # Only image/png is accepted: a cross-site form post cannot send that type without a preflight.
        if request.headers.get("content-type", "").split(";")[0].strip().lower() != "image/png":
            raise HTTPException(status_code=415, detail="請以 PNG 圖片上傳。")
        declared = request.headers.get("content-length", "")
        if declared.isdigit() and int(declared) > IMAGE_IMPORT_LIMIT_BYTES:
            raise HTTPException(status_code=413, detail="圖片太大，上限為 25 MB。")
        received = bytearray()
        async for chunk in request.stream():
            received.extend(chunk)
            if len(received) > IMAGE_IMPORT_LIMIT_BYTES:
                raise HTTPException(status_code=413, detail="圖片太大，上限為 25 MB。")
        return await run_in_threadpool(merge_image_prompts, bytes(received))

    @app.get("/api/tag-list/analysis", response_model=AnalysisResponse)
    def analyze_tag_list() -> AnalysisResponse:
        """Post counts, existence and likely contradictions for the active list, as hints only."""
        positive = tag_list_store.get_tags("positive")
        entries = [(tag, "positive") for tag in positive] + [
            (tag, "negative") for tag in tag_list_store.get_tags("negative")
        ]
        with danbooru_required():
            found = exporter.lookup_tags([tag for tag, _ in entries])
        cached = localization_store.get_localizations([tag for tag, _ in entries]) if localization_store else {}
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
                {
                    "name": tag,
                    "section": section,
                    "category": category,
                    "group": classify(tag, category),
                    "post_count": post_count,
                    "status": status,
                    "chinese_name": cached.get(tag, {}).get("chinese_name") or _CURATED_NAMES.get(tag),
                }
            )
        return AnalysisResponse(tags=rows, conflicts=find_conflicts(positive), rare_threshold=RARE_TAG_POST_COUNT)

    @app.get("/api/tag-list/export", response_model=ExportResponse, response_model_exclude_none=True)
    def export_tag_list(params: Annotated[ExportParams, Depends()]) -> ExportResponse:
        return exporter.export_lists([tag_list_store.get_active_id()], params)

    @app.post("/api/tag-list/import", response_model=TagListResponse)
    def import_tag_list(request: TagListImportRequest) -> TagListResponse:
        incoming = [tag.strip().lower().replace(" ", "_") for tag in re.split(r"[\s,]+", request.text) if tag.strip()]
        tags = incoming if request.mode == "replace" else [*tag_list_store.get_tags(), *incoming]
        return TagListResponse(tags=tag_list_store.replace_tags(tags))
