import httpx
from fastapi.testclient import TestClient

from backend.app.main import MemoryLocalizationStore, create_app
from backend.app.runtime import DanbooruGateway


class PupilsGateway:
    def search_tags(self, query: str):
        assert query == "pupils"
        return [
            {"name": "pupils", "category": "general", "post_count": 50_000, "source": "danbooru_direct"},
            {"name": "dilated_pupils", "category": "general", "post_count": 1_000, "source": "danbooru_direct"},
        ]

    def related_tags(self, tag: str, order: str):
        return []


class EmptyGateway:
    def search_tags(self, query: str):
        return []

    def related_tags(self, tag: str, order: str):
        return []


class RecordingAiProvider:
    def __init__(self):
        self.localization_calls: list[list[str]] = []

    def infer_candidates(self, query: str):
        return [{"name": "school_uniform", "source": "ai_inference", "chinese_name": "學生制服"}]

    def infer_similar_tags(self, tag: str):
        return []

    def localize_tags(self, tags: list[str]):
        self.localization_calls.append(list(tags))
        return []


def test_direct_results_return_immediately_with_pending_localizations():
    ai = RecordingAiProvider()
    client = TestClient(create_app(danbooru_gateway=PupilsGateway(), ai_provider=ai))

    response = client.post("/api/search", json={"query": "pupils"})

    assert response.status_code == 200
    assert [item["name"] for item in response.json()["candidates"]] == ["pupils", "dilated_pupils"]
    assert response.json()["localization_pending"] == ["pupils", "dilated_pupils"]
    assert response.json()["localization_warning"] is None
    assert ai.localization_calls == []


def test_search_attaches_cached_chinese_without_marking_it_pending():
    store = MemoryLocalizationStore()
    store.save_localizations(
        [{"name": "pupils", "chinese_name": "瞳孔", "description": "眼睛中央的開口。"}],
        provider="ollama",
        model="translategemma:4b",
    )
    ai = RecordingAiProvider()
    client = TestClient(
        create_app(
            danbooru_gateway=PupilsGateway(),
            ai_provider=ai,
            localization_store=store,
        )
    )

    response = client.post("/api/search", json={"query": "pupils"})

    assert response.status_code == 200
    assert response.json()["candidates"][0] == {
        "name": "pupils",
        "category": "general",
        "post_count": 50_000,
        "source": "danbooru_direct",
        "chinese_name": "瞳孔",
        "description": "眼睛中央的開口。",
        "localization_source": "cache",
    }
    assert response.json()["localization_pending"] == ["dilated_pupils"]
    assert ai.localization_calls == []


def test_existing_chinese_from_ai_inference_is_not_requested_again():
    ai = RecordingAiProvider()
    client = TestClient(create_app(danbooru_gateway=EmptyGateway(), ai_provider=ai))

    response = client.post("/api/search", json={"query": "制服"})

    assert response.status_code == 200
    assert response.json()["candidates"] == [
        {
            "name": "school_uniform",
            "source": "ai_inference",
            "chinese_name": "學生制服",
            "localization_source": "ai_inference",
        }
    ]
    assert response.json()["localization_pending"] == []
    assert ai.localization_calls == []


def test_danbooru_gateway_uses_injected_client_for_autocomplete():
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(200, json=[{"value": "blue_eyes", "category": 0, "post_count": 5}])

    client = httpx.Client(transport=httpx.MockTransport(handler))

    result = DanbooruGateway(client=client).search_tags("Blue Eyes")

    assert result[0]["name"] == "blue_eyes"
    assert requests[0].url.params["search[query]"] == "blue_eyes"


def test_danbooru_gateway_returns_no_candidates_on_http_error():
    client = httpx.Client(transport=httpx.MockTransport(lambda request: httpx.Response(500)))

    assert DanbooruGateway(client=client).search_tags("blue eyes") == []


def test_danbooru_gateway_default_client_identifies_the_app():
    gateway = DanbooruGateway()

    assert gateway._client.headers["User-Agent"].startswith("DanbooruTagExplorer")
    assert gateway._client.timeout.read == 12
