from fastapi.testclient import TestClient

from backend.app.errors import DanbooruUnavailable
from backend.app.exporter import ListExporter
from backend.app.main import MemoryCategoryStore, MemoryTagListStore, create_app
from tests.fakes import EmptyGateway, NoopAiProvider


class DownGateway(EmptyGateway):
    def __init__(self):
        self.verify_calls = 0

    def verify_tags(self, names: list[str]):
        self.verify_calls += 1
        raise DanbooruUnavailable("ConnectError")


def build_client(category_store=None) -> TestClient:
    return TestClient(
        create_app(danbooru_gateway=DownGateway(), ai_provider=NoopAiProvider(), category_store=category_store)
    )


def test_analysis_reports_a_danbooru_outage():
    client = build_client()
    client.put("/api/tag-list", json={"tags": ["long_hair"]})

    assert client.get("/api/tag-list/analysis").status_code == 502


def test_grouped_export_still_works_offline_and_marks_tags_unresolved():
    client = build_client()
    client.put("/api/tag-list", json={"tags": ["long_hair", "1girl"]})

    response = client.get("/api/tag-list/export", params={"format": "prompt", "group": "true"})

    assert response.status_code == 200
    assert response.json()["text"] == "1girl, long_hair"
    assert response.json()["unresolved"] == ["long_hair", "1girl"]


def test_grouped_export_uses_cached_categories_when_danbooru_is_down():
    categories = MemoryCategoryStore()
    categories.save_categories({"hatsune_miku": "character"})
    client = build_client(categories)
    client.put("/api/tag-list", json={"tags": ["long_hair", "hatsune_miku"]})

    response = client.get("/api/tag-list/export", params={"format": "prompt", "group": "true"})

    assert response.json()["text"] == "hatsune_miku, long_hair"
    assert response.json()["unresolved"] == ["long_hair"]


def test_prompts_endpoint_keeps_working_offline_for_the_comfyui_node():
    client = build_client()
    client.put("/api/tag-list", json={"tags": ["long_hair"]})
    client.put("/api/prompt-presets/grouped", json={"group": True})

    response = client.get("/api/prompts", params={"preset": "grouped"})

    assert response.status_code == 200
    assert response.json()["positive"] == "long_hair"


def test_prompts_endpoint_asks_danbooru_once_during_an_outage_instead_of_on_every_run():
    gateway = DownGateway()
    client = TestClient(create_app(danbooru_gateway=gateway, ai_provider=NoopAiProvider()))
    client.put("/api/tag-list", json={"tags": ["long_hair"]})
    client.put("/api/tag-list/negative", json={"tags": ["lowres"]})
    client.put("/api/prompt-presets/grouped", json={"group": True})

    first = client.get("/api/prompts", params={"preset": "grouped"})
    second = client.get("/api/prompts", params={"preset": "grouped"})

    assert first.json() == second.json() == {"positive": "long_hair", "negative": "lowres", "unresolved": ["long_hair", "lowres"]}
    assert gateway.verify_calls == 1


class FlakyGateway(EmptyGateway):
    def __init__(self):
        self.down = True
        self.verify_calls = 0

    def verify_tags(self, names: list[str]):
        self.verify_calls += 1
        if self.down:
            raise DanbooruUnavailable("ConnectError")
        return [{"name": name, "category": 4, "post_count": 10} for name in names]


def test_category_lookups_resume_once_the_outage_pause_is_over():
    gateway = FlakyGateway()
    now = [100.0]
    exporter = ListExporter(
        gateway, MemoryCategoryStore(), MemoryTagListStore(), outage_pause=60, clock=lambda: now[0]
    )

    assert exporter.resolve_categories(["ganyu"]) == {}
    gateway.down = False
    now[0] += 59
    assert exporter.resolve_categories(["ganyu"]) == {}
    assert gateway.verify_calls == 1

    now[0] += 2
    assert exporter.resolve_categories(["ganyu"]) == {"ganyu": "character"}
    assert gateway.verify_calls == 2

