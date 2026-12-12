"""Hand-written collaborators shared by the API tests; nothing here touches the network.

When a method is added to the TagGateway or AiProvider protocol, add it here once and give it a
harmless default. A test that needs different behavior subclasses these.
"""

from __future__ import annotations


class EmptyGateway:
    """Finds nothing and related nothing; every tag it is asked to verify exists as a general tag."""

    def search_tags(self, query: str):
        return []

    def verify_tags(self, names: list[str]):
        return [{"name": name, "category": "general", "post_count": 10} for name in names]

    def related_tags(self, tag: str, order: str):
        return []


class CountingGateway:
    """Verifies only the tags it knows (name -> (category, post_count)) and records each lookup."""

    def __init__(self, tags: dict[str, tuple[int, int]]):
        self.tags = tags
        self.verify_calls: list[list[str]] = []

    def search_tags(self, query: str):
        return []

    def verify_tags(self, names: list[str]):
        self.verify_calls.append(list(names))
        return [
            {"name": name, "category": self.tags[name][0], "post_count": self.tags[name][1]}
            for name in names
            if name in self.tags
        ]

    def related_tags(self, tag: str, order: str):
        return []


class NoopAiProvider:
    """An AI provider that never has anything to say."""

    def infer_candidates(self, query: str):
        return []

    def infer_scene_tags(self, text: str):
        return []

    def localize_tags(self, tags: list[str]):
        return []

    def check_connection(self):
        return None

    def forget_localization_misses(self, tags: list[str]):
        return None


class SavedExampleLists:
    """An ExampleListStore in memory: each tag's thumbnail URLs with when they were saved."""

    def __init__(self):
        self.rows: dict[str, tuple[list[str], float]] = {}

    def saved_example_urls(self, tag: str, newer_than: float):
        urls, saved_at = self.rows.get(tag, (None, 0.0))
        return urls if saved_at >= newer_than else None

    def save_example_urls(self, tag: str, urls: list[str], saved_at: float, older_than: float):
        self.rows = {key: row for key, row in self.rows.items() if row[1] >= older_than}
        self.rows[tag] = (list(urls), saved_at)
