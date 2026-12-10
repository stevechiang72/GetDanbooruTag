import httpx
from fastapi.testclient import TestClient

from backend.app.main import MemoryLocalizationStore, create_app
from backend.app.runtime import DanbooruGateway


class RelatedGateway:
    def search_tags(self, query: str):
        return []

    def verify_tags(self, names: list[str]):
        return [{"name": name, "category": "general", "post_count": 10} for name in names]

    def related_tags(self, tag: str, order: str):
        assert tag == "pupils"
        assert order == "cosine"
        return [
            {"name": "eyes", "post_count": 100, "source": "danbooru_related"},
            {"name": "heterochromia", "post_count": 50, "source": "danbooru_related"},
        ]


class NoopAi:
    def infer_candidates(self, query: str):
        return []

    def infer_scene_tags(self, text: str):
        return []

    def infer_similar_tags(self, tag: str):
        return []

    def localize_tags(self, tags: list[str]):
        raise AssertionError("Related Tags must render before localization completes")


def test_related_tags_use_cached_chinese_and_return_the_rest_as_pending():
    store = MemoryLocalizationStore()
    store.save_localizations(
        [{"name": "eyes", "chinese_name": "眼睛", "description": "角色的眼睛。"}],
        provider="strata",
        model="qwen3.8-flash-next-coder-iq1_m",
    )
    client = TestClient(
        create_app(
            danbooru_gateway=RelatedGateway(),
            ai_provider=NoopAi(),
            localization_store=store,
        )
    )

    response = client.post("/api/related-tags", json={"tag": "pupils", "order": "cosine"})

    assert response.status_code == 200
    assert response.json()["candidates"][0]["chinese_name"] == "眼睛"
    assert response.json()["candidates"][0]["localization_source"] == "cache"
    assert response.json()["localization_pending"] == ["heterochromia"]


def test_danbooru_related_response_uses_nested_tag_records():
    payload = {
        "query": "blue_hair",
        "related_tags": [
            {"tag": {"name": "blue_hair", "post_count": 1000, "is_deprecated": False}},
            {"tag": {"name": "long_hair", "category": 0, "post_count": 800, "is_deprecated": False}},
            {"tag": {"name": "old_tag", "post_count": 10, "is_deprecated": True}},
        ],
    }
    client = httpx.Client(transport=httpx.MockTransport(lambda request: httpx.Response(200, json=payload)))

    result = DanbooruGateway(client=client).related_tags("blue_hair", "cosine")

    assert result == [{"name": "long_hair", "category": 0, "post_count": 800, "source": "danbooru_related"}]
