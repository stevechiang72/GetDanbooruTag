import httpx
import pytest
from fastapi.testclient import TestClient

from backend.app.errors import DanbooruUnavailable
from backend.app.main import MemoryLocalizationStore, create_app
from backend.app.runtime import DanbooruGateway
from tests.fakes import EmptyGateway


class PupilsGateway:
    def search_tags(self, query: str):
        assert query == "pupils"
        return [
            {"name": "pupils", "category": "general", "post_count": 50_000, "source": "danbooru_direct"},
            {"name": "dilated_pupils", "category": "general", "post_count": 1_000, "source": "danbooru_direct"},
        ]

    def verify_tags(self, names: list[str]):
        return [{"name": name, "category": "general", "post_count": 10} for name in names]

    def related_tags(self, tag: str, order: str):
        return []


class RecordingAiProvider:
    def __init__(self):
        self.localization_calls: list[list[str]] = []

    def infer_candidates(self, query: str):
        return [{"name": "school_uniform", "source": "ai_inference", "chinese_name": "學生制服"}]

    def infer_scene_tags(self, text: str):
        return []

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
        provider="strata",
        model="qwen3.8-flash-next-coder-iq1_m",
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
        "group": "eyes",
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
            "category": "general",
            "post_count": 10,
            "localization_source": "ai_inference",
            "group": "clothing",
        }
    ]
    assert response.json()["localization_pending"] == []
    assert ai.localization_calls == []


class SelectiveGateway(EmptyGateway):
    def verify_tags(self, names: list[str]):
        return [{"name": name, "category": "general", "post_count": 7} for name in names if name != "made_up_tag"]


class InventingAiProvider(RecordingAiProvider):
    def infer_candidates(self, query: str):
        return [
            {"name": "School Uniform", "source": "ai_inference", "chinese_name": "學生制服"},
            {"name": "made_up_tag", "source": "ai_inference", "chinese_name": "憑空捏造"},
            {"name": "school_uniform", "source": "ai_inference", "chinese_name": "重複"},
        ]


def test_ai_inferred_candidates_are_limited_to_existing_danbooru_tags():
    client = TestClient(create_app(danbooru_gateway=SelectiveGateway(), ai_provider=InventingAiProvider()))

    response = client.post("/api/search", json={"query": "制服"})

    assert response.status_code == 200
    assert response.json()["candidates"] == [
        {
            "name": "school_uniform",
            "source": "ai_inference",
            "chinese_name": "學生制服",
            "category": "general",
            "post_count": 7,
            "localization_source": "ai_inference",
            "group": "clothing",
        }
    ]


def test_ai_inferred_candidates_are_dropped_when_danbooru_cannot_verify_them():
    class UnreachableGateway(EmptyGateway):
        def verify_tags(self, names: list[str]):
            return []

    client = TestClient(create_app(danbooru_gateway=UnreachableGateway(), ai_provider=InventingAiProvider()))

    response = client.post("/api/search", json={"query": "制服"})

    assert response.status_code == 200
    assert response.json()["candidates"] == []


def test_danbooru_gateway_uses_injected_client_for_autocomplete():
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(200, json=[{"value": "blue_eyes", "category": 0, "post_count": 5}])

    client = httpx.Client(transport=httpx.MockTransport(handler))

    result = DanbooruGateway(client=client).search_tags("Blue Eyes")

    assert result[0]["name"] == "blue_eyes"
    assert requests[0].url.params["search[query]"] == "blue_eyes"


def test_danbooru_gateway_reports_http_errors_instead_of_returning_no_candidates():
    client = httpx.Client(transport=httpx.MockTransport(lambda request: httpx.Response(500)))

    with pytest.raises(DanbooruUnavailable):
        DanbooruGateway(client=client, retry_delay=0).search_tags("blue eyes")


def test_danbooru_gateway_retries_once_when_rate_limited():
    statuses = iter([429, 200])
    calls: list[int] = []

    def handler(request: httpx.Request) -> httpx.Response:
        status = next(statuses)
        calls.append(status)
        return httpx.Response(status, json=[{"value": "blue_eyes", "category": 0, "post_count": 5}])

    client = httpx.Client(transport=httpx.MockTransport(handler))

    result = DanbooruGateway(client=client, retry_delay=0).search_tags("blue eyes")

    assert [item["name"] for item in result] == ["blue_eyes"]
    assert calls == [429, 200]


def test_danbooru_gateway_gives_up_after_one_retry_on_connection_errors():
    calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        raise httpx.ConnectError("refused")

    client = httpx.Client(transport=httpx.MockTransport(handler))

    with pytest.raises(DanbooruUnavailable) as error:
        DanbooruGateway(client=client, retry_delay=0).related_tags("blue_hair")

    assert calls == 2
    assert str(error.value) == "ConnectError"


def test_danbooru_gateway_verifies_names_in_one_request_and_skips_unusable_tags():
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(
            200,
            json=[
                {"name": "long_hair", "category": 0, "post_count": 900, "is_deprecated": False},
                {"name": "old_tag", "category": 0, "post_count": 5, "is_deprecated": True},
                {"name": "empty_tag", "category": 0, "post_count": 0, "is_deprecated": False},
            ],
        )

    client = httpx.Client(transport=httpx.MockTransport(handler))

    result = DanbooruGateway(client=client).verify_tags(["long_hair", "old_tag", "empty_tag", "long_hair"])

    assert result == [{"name": "long_hair", "category": 0, "post_count": 900}]
    assert len(requests) == 1
    assert requests[0].url.params["search[name_comma]"] == "long_hair,old_tag,empty_tag"


def test_danbooru_gateway_verification_reports_http_errors():
    client = httpx.Client(transport=httpx.MockTransport(lambda request: httpx.Response(503)))

    with pytest.raises(DanbooruUnavailable):
        DanbooruGateway(client=client, retry_delay=0).verify_tags(["long_hair"])


class DownGateway(EmptyGateway):
    def search_tags(self, query: str):
        raise DanbooruUnavailable("ConnectError")

    def verify_tags(self, names: list[str]):
        raise DanbooruUnavailable("ConnectError")

    def related_tags(self, tag: str, order: str):
        raise DanbooruUnavailable("ConnectError")


def test_search_reports_a_danbooru_outage_without_falling_back_to_ai():
    class CountingAi(RecordingAiProvider):
        inferred = 0

        def infer_candidates(self, query: str):
            type(self).inferred += 1
            return super().infer_candidates(query)

    client = TestClient(create_app(danbooru_gateway=DownGateway(), ai_provider=CountingAi()))

    response = client.post("/api/search", json={"query": "制服"})

    assert response.status_code == 502
    assert "Danbooru" in response.json()["detail"]
    assert CountingAi.inferred == 0


def test_related_tags_report_a_danbooru_outage():
    client = TestClient(create_app(danbooru_gateway=DownGateway(), ai_provider=RecordingAiProvider()))

    assert client.post("/api/related-tags", json={"tag": "blue_hair"}).status_code == 502


def test_danbooru_gateway_default_client_identifies_the_app():
    gateway = DanbooruGateway()

    assert gateway._client.headers["User-Agent"].startswith("DanbooruTagExplorer")
    assert gateway._client.timeout.read == 12
