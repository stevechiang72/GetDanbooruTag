from fastapi.testclient import TestClient

from backend.app.main import create_app


class EmptyGateway:
    def search_tags(self, query: str):
        return []

    def verify_tags(self, names: list[str]):
        return [{"name": name, "category": "general", "post_count": 10} for name in names]

    def related_tags(self, tag: str, order: str):
        return []


class RecordingAiProvider:
    def __init__(self):
        self.calls: list[str] = []
        self.localize_calls: list[list[str]] = []

    def infer_candidates(self, query: str):
        return []

    def infer_scene_tags(self, text: str):
        return []

    def infer_similar_tags(self, tag: str):
        self.calls.append(tag)
        return [
            {
                "name": "long_hair",
                "chinese_name": "長髮",
                "description": "較長的頭髮",
                "source": "ai_inference",
            }
        ]

    def localize_tags(self, tags: list[str]):
        self.localize_calls.append(list(tags))
        return []


class FailingAiProvider(RecordingAiProvider):
    def infer_scene_tags(self, text: str):
        return []

    def infer_similar_tags(self, tag: str):
        raise RuntimeError("Strata connection failed")


def test_similar_tags_are_generated_only_by_explicit_request():
    ai = RecordingAiProvider()
    client = TestClient(create_app(danbooru_gateway=EmptyGateway(), ai_provider=ai))

    response = client.post("/api/similar-tags", json={"tag": "blue_hair"})

    assert response.status_code == 200
    body = response.json()
    assert body["candidates"] == [
        {
            "name": "long_hair",
            "chinese_name": "長髮",
            "description": "較長的頭髮",
            "source": "ai_inference",
            "category": "general",
            "post_count": 10,
            "localization_source": "ai_inference",
        }
    ]
    assert ai.calls == ["blue_hair"]
    assert ai.localize_calls == []


def test_similar_tags_failure_is_reported_without_provider_fallback():
    client = TestClient(create_app(danbooru_gateway=EmptyGateway(), ai_provider=FailingAiProvider()))

    response = client.post("/api/similar-tags", json={"tag": "blue_hair"})

    assert response.status_code == 502
    assert response.json()["detail"] == "無法連線至目前選擇的 AI 服務。請查看本機錯誤報告。"
