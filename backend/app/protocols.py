from __future__ import annotations

from typing import Any, Protocol


class TagGateway(Protocol):
    def search_tags(self, query: str) -> list[dict[str, Any]]: ...

    def verify_tags(self, names: list[str]) -> list[dict[str, Any]]: ...

    def related_tags(self, tag: str, order: str) -> list[dict[str, Any]]: ...


class AiProvider(Protocol):
    def infer_candidates(self, query: str) -> list[dict[str, Any]]: ...

    def infer_scene_tags(self, text: str) -> list[dict[str, Any]]: ...

    def localize_tags(self, tags: list[str]) -> list[dict[str, Any]]: ...

    def check_connection(self) -> None:
        """Raise if the selected provider cannot be reached with the current settings."""
        ...

    def forget_localization_misses(self, tags: list[str]) -> None:
        """Drop any memory of failed translations so the next request asks the provider again."""
        ...


class TagBrowser(Protocol):
    """Browsing Danbooru's tag group pages and search-as-you-type, from the local Tag Database (ADR 0014).

    Each method answers None while the snapshot is missing or too old to have what it needs.
    """

    def browse_page_sizes(self) -> dict[str, int] | None: ...

    def browse_page(self, page: str) -> list[dict[str, Any]] | None: ...

    def suggest(self, query: str) -> list[dict[str, Any]] | None: ...


class TagListStore(Protocol):
    """Several named lists, exactly one of which is active.

    Each list has a positive and a negative section; a tag lives in only one of them. Weights are
    kept per tag. get_tags/replace_tags/get_weights/set_weights work on the active list.
    """

    def get_tags(self, section: str = "positive") -> list[str]: ...

    def replace_tags(self, tags: list[str], section: str = "positive") -> list[str]: ...

    def add_tag(self, tag: str, section: str = "positive") -> None:
        """Append to the end of the section in one step; a tag in the other section moves over."""
        ...

    def remove_tag(self, tag: str) -> None:
        """Take a tag out of the active list (either section, with its weight) in one step."""
        ...

    def move_tag(self, tag: str, before: str | None) -> None:
        """Move a tag within its section to just before `before`, or to the section's end when None.

        Nothing changes when the tag is missing, or `before` is the tag itself or not in the same section.
        """
        ...

    def replace_active(
        self,
        tags: list[str],
        negative_tags: list[str],
        weights: dict[str, float],
        trigger: tuple[str, dict[str, bool]] | None = None,
    ) -> None:
        """Replace the whole active list (both sections and weights) in one step: clearing it, or undoing that.

        trigger, when given, also replaces the LoRA Trigger Words and their links (ADR 0018), so an
        undo puts the text and the tags it picked back together.
        """
        ...

    def get_trigger_of(self, list_id: int) -> tuple[str, dict[str, bool]]:
        """The list's trigger text and its links: tag -> whether the link added it (ADR 0018)."""
        ...

    def set_trigger(self, text: str, tags: list[str] | None) -> None:
        """Save the active list's trigger text; with tags, also relink them (trigger_words.plan_links) in one step."""
        ...

    def get_weights(self) -> dict[str, float]: ...

    def set_weights(self, weights: dict[str, float]) -> None: ...

    def list_lists(self) -> list[dict[str, Any]]: ...

    def get_active_id(self) -> int: ...

    def get_tags_of(self, list_id: int, section: str = "positive") -> list[str]: ...

    def get_weights_of(self, list_id: int) -> dict[str, float]: ...

    def create_list(self, name: str) -> int: ...

    def duplicate_list(self, list_id: int, name: str) -> int:
        """A new active list named name with a copy of list_id's tags, order, sections, weights and trigger words."""
        ...

    def rename_list(self, list_id: int, name: str) -> None: ...

    def delete_list(self, list_id: int) -> None: ...

    def set_active(self, list_id: int) -> None: ...


class PersonalTagStore(Protocol):
    """Recent Tags and Favorite Tags (ADR 0016): shared by every Tag list, newest first."""

    def recent_tags(self) -> list[str]: ...

    def record_recent(self, tag: str) -> None:
        """Put the tag at the front of Recent Tags, keeping only the newest RECENT_TAG_LIMIT."""
        ...

    def clear_recent(self) -> None: ...

    def favorite_tags(self) -> list[str]: ...

    def set_favorite(self, tag: str, favorite: bool) -> None:
        """Add the tag as the newest favorite, or take it out; doing it twice changes nothing."""
        ...


class ExampleImages(Protocol):
    """Example thumbnails of a tag from Danbooru (ADR 0022); raises DanbooruUnavailable when it cannot reach it."""

    def count(self, tag: str) -> int: ...

    def image(self, tag: str, index: int) -> tuple[bytes, str]:
        """(bytes, content type) of the index-th example; IndexError when there is none."""
        ...


class ExampleListStore(Protocol):
    """Which thumbnails a tag's examples are, kept across restarts (ADR 0022); never the pictures."""

    def saved_example_urls(self, tag: str, newer_than: float) -> list[str] | None:
        """The URLs saved for tag at or after newer_than (seconds since the epoch), or None."""
        ...

    def save_example_urls(self, tag: str, urls: list[str], saved_at: float, older_than: float) -> None:
        """Save tag's URLs, dropping every list saved before older_than."""
        ...


class PresetStore(Protocol):
    def list_presets(self) -> dict[str, dict[str, Any]]: ...

    def save_preset(self, name: str, options: dict[str, Any]) -> None: ...

    def delete_preset(self, name: str) -> None: ...

    def list_lora_presets(self) -> dict[str, str]:
        """LoRA presets: a name and the trigger text it puts into a list's trigger words (ADR 0021)."""
        ...

    def save_lora_preset(self, name: str, text: str) -> None: ...

    def delete_lora_preset(self, name: str) -> None: ...


class SettingsStore(Protocol):
    def get(self) -> dict[str, str]: ...

    def update(self, settings: dict[str, str]) -> dict[str, str]: ...


class LanDeviceStore(Protocol):
    """Devices paired for local network access (ADR 0024); only a hash of each device's token is kept."""

    def add_lan_device(self, name: str, token_hash: str, created_at: float) -> int: ...

    def has_lan_device(self, token_hash: str) -> bool: ...

    def touch_lan_device(self, token_hash: str, at: float) -> None: ...

    def list_lan_devices(self) -> list[dict[str, Any]]: ...

    def remove_lan_device(self, device_id: int) -> bool: ...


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


class BackupStore(Protocol):
    def export_backup(self) -> dict[str, Any]: ...

    def restore_backup(self, data: Any, *, apply: bool) -> dict[str, Any]: ...


class CategoryStore(Protocol):
    def get_categories(self, tags: list[str]) -> dict[str, str]: ...

    def save_categories(self, categories: dict[str, str]) -> None: ...
