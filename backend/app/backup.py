"""Merge planning for Personal Data Backup restores (see CONTEXT.md).

Restoring only ever adds: anything the user already has stays as it is, and a name that exists with
different content is reported as a conflict instead of being overwritten. A Tag list that exists but is
empty counts as free to fill, so restoring onto a fresh install brings back the default list too. Settings and secrets are never
restored. This module is pure so the rules can be tested without a database.
"""

from __future__ import annotations

from typing import Any

from .constants import PROMPT_AFFIX_LIMIT
from .prompt_text import WEIGHT_MAX, WEIGHT_MIN

BACKUP_VERSION = 1
NAME_LIMIT = 200
LIST_NAME_LIMIT = 60


def _strings(value: Any, label: str) -> list[str]:
    if not isinstance(value, list) or not all(isinstance(item, str) for item in value):
        raise ValueError(f"備份檔的「{label}」格式不正確。")
    return list(dict.fromkeys(item.strip() for item in value if item.strip()))


def _records(value: Any, label: str) -> list[dict[str, Any]]:
    if value is None:
        return []
    if not isinstance(value, list) or not all(isinstance(item, dict) for item in value):
        raise ValueError(f"備份檔的「{label}」格式不正確。")
    return value


def normalize(data: Any) -> dict[str, Any]:
    """Validate a backup document and return only the parts that can be restored."""
    if not isinstance(data, dict) or data.get("version") != BACKUP_VERSION:
        raise ValueError("這不是支援的備份檔（版本不符）。")

    mappings: dict[str, str] = {}
    for item in _records(data.get("local_mappings"), "本機對應"):
        query, tag = item.get("chinese_query"), item.get("tag")
        if not isinstance(query, str) or not isinstance(tag, str) or not query.strip() or not tag.strip():
            raise ValueError("備份檔的「本機對應」格式不正確。")
        if len(query) > NAME_LIMIT or len(tag) > NAME_LIMIT:
            raise ValueError("備份檔的「本機對應」格式不正確。")
        mappings.setdefault(query.strip(), tag.strip())

    lists: dict[str, dict[str, Any]] = {}
    for item in _records(data.get("tag_lists"), "Tag 清單"):
        name = item.get("name")
        if not isinstance(name, str) or not name.strip() or len(name.strip()) > LIST_NAME_LIMIT:
            raise ValueError("備份檔的「Tag 清單」名稱不正確。")
        positive = _strings(item.get("tags", []), "Tag 清單")
        negative = [tag for tag in _strings(item.get("negative_tags", []), "負面 Tag") if tag not in positive]
        raw_weights = item.get("weights", {})
        if not isinstance(raw_weights, dict):
            raise ValueError("備份檔的「Tag 權重」格式不正確。")
        weights: dict[str, float] = {}
        for tag, weight in raw_weights.items():
            valid = isinstance(weight, (int, float)) and not isinstance(weight, bool)
            if not valid or not WEIGHT_MIN <= weight <= WEIGHT_MAX:
                raise ValueError("備份檔的「Tag 權重」超出範圍。")
            if tag in positive or tag in negative:
                weights[tag] = round(float(weight), 2)
        # LoRA Trigger Words (ADR 0018); backups made before them have none.
        trigger = item.get("trigger_words", "")
        links = item.get("trigger_links", {})
        if not isinstance(trigger, str) or len(trigger) > PROMPT_AFFIX_LIMIT:
            raise ValueError("備份檔的「觸發詞」格式不正確。")
        if not isinstance(links, dict) or not all(
            isinstance(tag, str) and 0 < len(tag) <= NAME_LIMIT and isinstance(added, bool) for tag, added in links.items()
        ):
            raise ValueError("備份檔的「觸發詞」格式不正確。")
        lists.setdefault(
            name.strip(),
            {
                "tags": positive,
                "negative_tags": negative,
                "weights": weights,
                "trigger_words": trigger.strip(),
                "trigger_links": links,
            },
        )

    presets: dict[str, dict[str, Any]] = {}
    for item in _records(data.get("prompt_presets"), "Prompt 預設"):
        name, options = item.get("name"), item.get("options")
        if not isinstance(name, str) or not name.strip() or len(name.strip()) > LIST_NAME_LIMIT:
            raise ValueError("備份檔的「Prompt 預設」名稱不正確。")
        if not isinstance(options, dict):
            raise ValueError("備份檔的「Prompt 預設」格式不正確。")
        presets.setdefault(name.strip(), options)

    # LoRA presets (ADR 0021); backups made before them have none.
    lora_presets: dict[str, str] = {}
    for item in _records(data.get("lora_presets"), "LoRA 預設"):
        name, text = item.get("name"), item.get("text")
        if not isinstance(name, str) or not name.strip() or len(name.strip()) > LIST_NAME_LIMIT:
            raise ValueError("備份檔的「LoRA 預設」名稱不正確。")
        if not isinstance(text, str) or not text.strip() or len(text) > PROMPT_AFFIX_LIMIT:
            raise ValueError("備份檔的「LoRA 預設」格式不正確。")
        lora_presets.setdefault(name.strip(), text.strip())

    # Favorite Tags (ADR 0016); backups made before them have none. Recent Tags are history and never backed up.
    favorites = _strings(data.get("favorite_tags", []), "收藏")
    if any(len(tag) > NAME_LIMIT for tag in favorites):
        raise ValueError("備份檔的「收藏」格式不正確。")

    return {
        "mappings": mappings,
        "tag_lists": lists,
        "prompt_presets": presets,
        "lora_presets": lora_presets,
        "favorite_tags": favorites,
    }


def _is_empty_list(content: dict[str, Any]) -> bool:
    return not content["tags"] and not content["negative_tags"] and not content["trigger_words"]


def plan_restore(current: dict[str, Any], data: Any) -> dict[str, Any]:
    """Compare the backup with the current export_backup() output.

    Returns {"additions": ..., "summary": ...}: additions is what to write, summary is what to show.
    """
    incoming = normalize(data)
    existing = normalize(current)

    kinds = ("mappings", "tag_lists", "prompt_presets", "lora_presets")
    additions: dict[str, Any] = {kind: {} for kind in kinds}
    conflicts: dict[str, list[str]] = {kind: [] for kind in kinds}
    unchanged = 0
    # Favorites are a set: one the user already has is unchanged, any other is added; they never conflict.
    additions["favorite_tags"] = [tag for tag in incoming["favorite_tags"] if tag not in existing["favorite_tags"]]
    unchanged += len(incoming["favorite_tags"]) - len(additions["favorite_tags"])
    for kind in kinds:
        for key, value in incoming[kind].items():
            if key not in existing[kind]:
                additions[kind][key] = value
            elif kind == "tag_lists" and _is_empty_list(existing[kind][key]):
                # A new install always has an empty default list; filling it overwrites nothing.
                additions[kind][key] = value
            elif existing[kind][key] == value:
                unchanged += 1
            else:
                conflicts[kind].append(key)

    summary = {
        "added": {
            "mappings": list(additions["mappings"]),
            "tag_lists": list(additions["tag_lists"]),
            "prompt_presets": list(additions["prompt_presets"]),
            "lora_presets": list(additions["lora_presets"]),
            "favorite_tags": additions["favorite_tags"],
        },
        "conflicts": conflicts,
        "unchanged": unchanged,
    }
    return {"additions": additions, "summary": summary}
