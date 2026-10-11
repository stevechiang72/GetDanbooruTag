from fastapi.testclient import TestClient

from backend.app.main import create_app
from tests.test_prompt_weights_api import NoopAiProvider


class CountingGateway:
    def __init__(self, tags: dict[str, tuple[int, int]]):
        self.tags = tags  # name -> (category, post_count)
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


def make_client(tags: dict[str, tuple[int, int]]) -> tuple[TestClient, CountingGateway]:
    gateway = CountingGateway(tags)
    return TestClient(create_app(danbooru_gateway=gateway, ai_provider=NoopAiProvider())), gateway


def test_analysis_reports_post_counts_and_flags_unknown_and_rare_tags():
    client, _ = make_client({"1girl": (0, 8_000_000), "blue_hair": (0, 1_200_000), "obscure_tag": (0, 42)})
    client.put("/api/tag-list", json={"tags": ["1girl", "obscure_tag", "made_up_tag"]})
    client.put("/api/tag-list/negative", json={"tags": ["blue_hair"]})

    body = client.get("/api/tag-list/analysis").json()

    assert body["tags"] == [
        {"name": "1girl", "section": "positive", "category": "general", "post_count": 8_000_000, "status": "ok"},
        {"name": "obscure_tag", "section": "positive", "category": "general", "post_count": 42, "status": "rare"},
        {"name": "made_up_tag", "section": "positive", "category": None, "post_count": None, "status": "unknown"},
        {"name": "blue_hair", "section": "negative", "category": "general", "post_count": 1_200_000, "status": "ok"},
    ]
    assert body["conflicts"] == []
    assert body["rare_threshold"] == 100


def test_analysis_finds_conflicts_in_the_positive_section_only():
    client, _ = make_client({})
    client.put("/api/tag-list", json={"tags": ["1girl", "2girls", "solo"]})
    client.put("/api/tag-list/negative", json={"tags": ["long_hair", "short_hair"]})

    conflicts = client.get("/api/tag-list/analysis").json()["conflicts"]

    assert [set(item["tags"]) for item in conflicts] == [{"1girl", "2girls"}, {"solo", "1girl", "2girls"}]


def test_analysis_of_an_empty_list_does_not_call_danbooru():
    client, gateway = make_client({})

    body = client.get("/api/tag-list/analysis").json()

    assert body == {"tags": [], "conflicts": [], "rare_threshold": 100}
    assert gateway.verify_calls == []


def test_analysis_warms_the_category_cache_used_by_grouped_export():
    client, gateway = make_client({"ganyu": (4, 5000), "solo": (0, 7_000_000)})
    client.put("/api/tag-list", json={"tags": ["solo", "ganyu"]})

    client.get("/api/tag-list/analysis")
    exported = client.get("/api/tag-list/export", params={"format": "prompt", "group": "true"})

    assert exported.json() == {"text": "solo, ganyu", "unresolved": []}
    assert len(gateway.verify_calls) == 1


def test_analysis_looks_tags_up_in_batches():
    names = {f"tag_{index}": (0, 500) for index in range(230)}
    client, gateway = make_client(names)
    client.put("/api/tag-list", json={"tags": list(names)})

    body = client.get("/api/tag-list/analysis").json()

    assert [len(call) for call in gateway.verify_calls] == [100, 100, 30]
    assert len(body["tags"]) == 230
