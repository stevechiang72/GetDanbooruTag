from fastapi.testclient import TestClient

from backend.app.errors import DanbooruUnavailable
from backend.app.main import MemoryCategoryStore, create_app
from tests.fakes import EmptyGateway, NoopAiProvider


class DownGateway(EmptyGateway):
    def verify_tags(self, names: list[str]):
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
