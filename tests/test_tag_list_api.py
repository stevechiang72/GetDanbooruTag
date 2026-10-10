from fastapi.testclient import TestClient

from backend.app.main import create_app


class EmptyGateway:
    def search_tags(self, query: str):
        return []

    def verify_tags(self, names: list[str]):
        return [{"name": name, "category": "general", "post_count": 10} for name in names]

    def related_tags(self, tag: str, order: str):
        return []


class NoopAiProvider:
    def infer_candidates(self, query: str):
        return []

    def infer_similar_tags(self, tag: str):
        return []

    def localize_tags(self, tags: list[str]):
        return []


def test_tag_list_deduplicates_preserves_order_and_exports_prompt():
    app = create_app(danbooru_gateway=EmptyGateway(), ai_provider=NoopAiProvider())
    client = TestClient(app)

    update = client.put(
        "/api/tag-list",
        json={"tags": ["blue_hair", "long_hair", "blue_hair"]},
    )

    assert update.status_code == 200
    assert update.json()["tags"] == ["blue_hair", "long_hair"]

    prompt = client.get("/api/tag-list/export", params={"format": "prompt"})

    assert prompt.status_code == 200
    assert prompt.json() == {"text": "blue_hair, long_hair"}
