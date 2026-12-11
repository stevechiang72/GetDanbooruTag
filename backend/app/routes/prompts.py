"""Prompt Strings for external tools (ComfyUI node) and the saved Prompt Presets that shape them."""

from __future__ import annotations

from fastapi import FastAPI, HTTPException, Query

from ..constants import TAG_LIST_NAME_LIMIT
from ..exporter import ListExporter
from ..models import LoraPresetRequest, PresetsResponse, PromptOptions, PromptsResponse
from ..protocols import PresetStore, TagListStore


def register(app: FastAPI, *, tag_list_store: TagListStore, preset_store: PresetStore, exporter: ListExporter) -> None:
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
        positive_tags, positive_weights = exporter.collect_lists(list_ids, "positive")
        negative_tags, negative_weights = exporter.collect_lists(list_ids, "negative")
        positive_tags, positive_prefix = exporter.positive_parts(list_ids, positive_tags, options.prefix)
        positive = exporter.build_export(
            positive_tags,
            positive_weights,
            format="prompt",
            escape_parentheses=options.escape_parentheses,
            spaces=options.spaces,
            group=options.group,
            group_weight=options.group_weight,
            prefix=positive_prefix,
            suffix=options.suffix,
        )
        negative = exporter.build_export(
            negative_tags,
            negative_weights,
            format="prompt",
            escape_parentheses=options.escape_parentheses,
            spaces=options.spaces,
            group=options.group,
            group_weight=None,
            prefix=options.negative_prefix,
            suffix=options.negative_suffix,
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

    def lora_response() -> PresetsResponse:
        return PresetsResponse(
            presets=[{"name": name, "text": text} for name, text in preset_store.list_lora_presets().items()]
        )

    @app.get("/api/lora-presets", response_model=PresetsResponse)
    def get_lora_presets() -> PresetsResponse:
        return lora_response()

    @app.put("/api/lora-presets/{name}", response_model=PresetsResponse)
    def save_lora_preset(name: str, request: LoraPresetRequest) -> PresetsResponse:
        """Save (or replace) a named trigger text, e.g. a LoRA's activation words and <lora:...> tag (ADR 0021)."""
        preset_store.save_lora_preset(preset_name(name), request.text)
        return lora_response()

    @app.delete("/api/lora-presets/{name}", response_model=PresetsResponse)
    def delete_lora_preset(name: str) -> PresetsResponse:
        if name not in preset_store.list_lora_presets():
            raise HTTPException(status_code=404, detail="找不到這個 LoRA 預設。")
        preset_store.delete_lora_preset(name)
        return lora_response()

    @app.delete("/api/prompt-presets/{name}", response_model=PresetsResponse)
    def delete_prompt_preset(name: str) -> PresetsResponse:
        if name not in preset_store.list_presets():
            raise HTTPException(status_code=404, detail="找不到這個 Prompt 預設。")
        preset_store.delete_preset(name)
        return presets_response()
