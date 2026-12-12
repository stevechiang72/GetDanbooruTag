"""In-memory stand-ins for the stores; used when create_app is not given a real one (tests, previews)."""

from __future__ import annotations

from typing import Any

from .constants import DEFAULT_OPENROUTER_MODEL, DEFAULT_TAG_LIST_NAME, RECENT_TAG_LIMIT
from .trigger_words import plan_links


class MemoryTagListStore:
    def __init__(self) -> None:
        self._lists: dict[int, dict[str, Any]] = {1: self._empty(DEFAULT_TAG_LIST_NAME)}
        self._active = 1
        self._next_id = 2

    @staticmethod
    def _empty(name: str) -> dict[str, Any]:
        return {"name": name, "positive": [], "negative": [], "weights": {}, "trigger": "", "links": {}}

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

    def add_tag(self, tag: str, section: str = "positive") -> None:
        item = self._lists[self._active]
        other = "negative" if section == "positive" else "positive"
        if tag in item[other]:
            item[other].remove(tag)
        if tag not in item[section]:
            item[section].append(tag)

    def remove_tag(self, tag: str) -> None:
        item = self._lists[self._active]
        for section in ("positive", "negative"):
            if tag in item[section]:
                item[section].remove(tag)
        item["weights"].pop(tag, None)

    def move_tag(self, tag: str, before: str | None) -> None:
        item = self._lists[self._active]
        section = next((name for name in ("positive", "negative") if tag in item[name]), None)
        if section is None or before == tag or (before is not None and before not in item[section]):
            return
        item[section].remove(tag)
        item[section].insert(item[section].index(before) if before is not None else len(item[section]), tag)

    def replace_active(
        self,
        tags: list[str],
        negative_tags: list[str],
        weights: dict[str, float],
        trigger: tuple[str, dict[str, bool]] | None = None,
    ) -> None:
        positive = list(dict.fromkeys(tags))
        negative = [tag for tag in dict.fromkeys(negative_tags) if tag not in positive]
        present = {*positive, *negative}
        item = self._lists[self._active]
        item["positive"], item["negative"] = positive, negative
        item["weights"] = {tag: weight for tag, weight in weights.items() if tag in present and weight != 1.0}
        if trigger is not None:
            item["trigger"], item["links"] = trigger[0], dict(trigger[1])

    def get_trigger_of(self, list_id: int) -> tuple[str, dict[str, bool]]:
        item = self._lists[list_id]
        return item["trigger"], dict(item["links"])

    def set_trigger(self, text: str, tags: list[str] | None) -> None:
        item = self._lists[self._active]
        item["trigger"] = text
        if tags is None:
            return
        item["links"], add, remove = plan_links(item["links"], item["positive"], item["negative"], tags)
        item["positive"] = [tag for tag in item["positive"] if tag not in remove] + add
        for tag in remove:
            item["weights"].pop(tag, None)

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

    def duplicate_list(self, list_id: int, name: str) -> int:
        source = self._lists[list_id]
        created = self.create_list(name)
        self._lists[created].update(
            positive=list(source["positive"]),
            negative=list(source["negative"]),
            weights=dict(source["weights"]),
            trigger=source["trigger"],
            links=dict(source["links"]),
        )
        return created

    def rename_list(self, list_id: int, name: str) -> None:
        self._lists[list_id]["name"] = name

    def delete_list(self, list_id: int) -> None:
        del self._lists[list_id]
        if self._active == list_id:
            self._active = min(self._lists)

    def set_active(self, list_id: int) -> None:
        self._active = list_id


class MemoryPersonalTagStore:
    def __init__(self) -> None:
        self._recent: list[str] = []
        self._favorites: list[str] = []

    def recent_tags(self) -> list[str]:
        return list(self._recent)

    def record_recent(self, tag: str) -> None:
        self._recent = [tag, *(item for item in self._recent if item != tag)][:RECENT_TAG_LIMIT]

    def clear_recent(self) -> None:
        self._recent = []

    def favorite_tags(self) -> list[str]:
        return list(self._favorites)

    def set_favorite(self, tag: str, favorite: bool) -> None:
        if favorite and tag not in self._favorites:
            self._favorites.insert(0, tag)
        elif not favorite and tag in self._favorites:
            self._favorites.remove(tag)


class MemoryPresetStore:
    def __init__(self) -> None:
        self._presets: dict[str, dict[str, Any]] = {}
        self._lora: dict[str, str] = {}

    def list_presets(self) -> dict[str, dict[str, Any]]:
        return {name: options.copy() for name, options in self._presets.items()}

    def save_preset(self, name: str, options: dict[str, Any]) -> None:
        self._presets[name] = options.copy()

    def delete_preset(self, name: str) -> None:
        self._presets.pop(name, None)

    def list_lora_presets(self) -> dict[str, str]:
        return dict(sorted(self._lora.items()))

    def save_lora_preset(self, name: str, text: str) -> None:
        self._lora[name] = text

    def delete_lora_preset(self, name: str) -> None:
        self._lora.pop(name, None)


class MemoryLanDeviceStore:
    def __init__(self) -> None:
        self._devices: dict[int, dict[str, Any]] = {}
        self._next = 1

    def add_lan_device(self, name: str, token_hash: str, created_at: float) -> int:
        device_id, self._next = self._next, self._next + 1
        self._devices[device_id] = {"id": device_id, "name": name, "token_hash": token_hash, "created_at": created_at, "last_seen": None}
        return device_id

    def has_lan_device(self, token_hash: str) -> bool:
        return any(device["token_hash"] == token_hash for device in self._devices.values())

    def touch_lan_device(self, token_hash: str, at: float) -> None:
        for device in self._devices.values():
            if device["token_hash"] == token_hash:
                device["last_seen"] = at

    def list_lan_devices(self) -> list[dict[str, Any]]:
        return [
            {key: device[key] for key in ("id", "name", "created_at", "last_seen")} for device in self._devices.values()
        ]

    def remove_lan_device(self, device_id: int) -> bool:
        return self._devices.pop(device_id, None) is not None


class MemorySettingsStore:
    def __init__(self) -> None:
        self._settings = {
            "inference_provider": "strata",
            "strata_model": "qwen3.8-flash-next-coder-iq1_m",
            "strata_endpoint": "http://127.0.0.1:8080",
            "gemini_model": "gemini-2.5-flash",
            "openrouter_model": DEFAULT_OPENROUTER_MODEL,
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
