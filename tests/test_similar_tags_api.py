from fastapi.testclient import TestClient

from backend.app.errors import SimilarTagsUnavailable
from backend.app.main import create_app
from tests.fakes import EmptyGateway, NoopAiProvider


class RecordingAi(NoopAiProvider):
    """Records every AI inference call; Similar Tags must never make one."""

    def __init__(self):
        self.calls: list[str] = []

    def infer_candidates(self, query: str):
        self.calls.append("infer_candidates")
        return []

    def infer_scene_tags(self, text: str):
        self.calls.append("infer_scene_tags")
        return []


class FakeService:
    def __init__(self, answer=None, unavailable=False):
        self.answer = answer or []
        self.unavailable = unavailable
        self.asked: list[str] = []

    def resolve_terms(self, terms):
        return {}

    def similar_tags(self, tag: str):
        self.asked.append(tag)
        if self.unavailable:
            raise SimilarTagsUnavailable()
        return self.answer

    def status(self):
        return {"available": True, "ready": True}


def build(service, ai=None):
    return TestClient(
        create_app(danbooru_gateway=EmptyGateway(), ai_provider=ai or RecordingAi(), tag_database_service=service)
    )


def test_similar_tags_come_from_the_local_database_and_never_ask_ai():
    ai = RecordingAi()
    service = FakeService(
        [{"name": "very_long_hair", "category": 0, "post_count": 5, "source": "local_similar", "similarity_reason": "名稱相近"}]
    )

    response = build(service, ai).post("/api/similar-tags", json={"tag": "long_hair"})

    assert response.status_code == 200
    candidate = response.json()["candidates"][0]
    assert candidate["name"] == "very_long_hair"
    assert candidate["source"] == "local_similar"
    assert candidate["similarity_reason"] == "名稱相近"
    assert candidate["group"] == "hair"
    assert service.asked == ["long_hair"]
    assert ai.calls == []


def test_similar_tags_wait_for_the_local_database_instead_of_falling_back_to_ai():
    ai = RecordingAi()
    response = build(FakeService(unavailable=True), ai).post("/api/similar-tags", json={"tag": "long_hair"})

    assert response.status_code == 409
    assert "本機 Tag 資料庫" in response.json()["detail"]
    assert ai.calls == []


def test_apps_without_a_tag_database_cannot_find_similar_tags():
    client = TestClient(create_app(danbooru_gateway=EmptyGateway(), ai_provider=NoopAiProvider()))

    assert client.post("/api/similar-tags", json={"tag": "long_hair"}).status_code == 409
