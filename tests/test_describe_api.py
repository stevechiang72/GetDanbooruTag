import logging

import httpx
from fastapi.testclient import TestClient

from backend.app.main import create_app
from backend.app.runtime import ConfiguredAiProvider
from tests.test_prompt_weights_api import NoopAiProvider
from tests.test_tag_list_analysis_api import CountingGateway

KNOWN = {name: (0, 5000) for name in ["1girl", "blue_hair", "school_uniform", "classroom", "smile"]}


class SceneProvider(NoopAiProvider):
    def __init__(self, items=None, error: Exception | None = None):
        self.items = items or []
        self.error = error
        self.texts: list[str] = []

    def infer_scene_tags(self, text: str):
        self.texts.append(text)
        if self.error:
            raise self.error
        return self.items


def make_client(provider: SceneProvider, gateway: CountingGateway | None = None) -> TestClient:
    return TestClient(create_app(danbooru_gateway=gateway or CountingGateway(KNOWN), ai_provider=provider))


def test_describe_returns_only_verified_normalized_unique_tags():
    provider = SceneProvider(
        [
            {"name": "1girl", "chinese_name": "一名女孩", "description": "畫面中有一名女孩。", "source": "ai_inference"},
            {"name": "Blue Hair", "chinese_name": "藍髮", "description": "", "source": "ai_inference"},
            {"name": "blue_hair", "chinese_name": "重複", "description": "", "source": "ai_inference"},
            {"name": "made_up_tag", "chinese_name": "臆造", "description": "", "source": "ai_inference"},
        ]
    )
    client = make_client(provider)

    response = client.post("/api/describe", json={"text": "  教室裡微笑的藍髮女學生  "})

    assert response.status_code == 200
    body = response.json()
    assert [item["name"] for item in body["candidates"]] == ["1girl", "blue_hair"]
    assert body["candidates"][0]["chinese_name"] == "一名女孩"
    assert body["candidates"][1]["post_count"] == 5000
    assert provider.texts == ["教室裡微笑的藍髮女學生"]


def test_describe_does_not_use_search_or_local_mappings():
    gateway = CountingGateway(KNOWN)
    searched: list[str] = []
    gateway.search_tags = lambda query: searched.append(query) or []  # type: ignore[method-assign]
    client = make_client(SceneProvider([{"name": "smile"}]), gateway)

    client.post("/api/describe", json={"text": "微笑"})

    assert searched == []


def test_describe_validates_the_text():
    client = make_client(SceneProvider())

    assert client.post("/api/describe", json={"text": "   "}).status_code == 422
    assert client.post("/api/describe", json={"text": "x" * 501}).status_code == 422


def test_describe_provider_failure_is_a_502_that_logs_only_the_exception_type(caplog):
    client = make_client(SceneProvider(error=RuntimeError("secret upstream detail")))

    with caplog.at_level(logging.ERROR):
        response = client.post("/api/describe", json={"text": "教室"})

    assert response.status_code == 502
    assert "secret upstream detail" not in response.text
    assert "RuntimeError" in caplog.text
    assert "secret upstream detail" not in caplog.text


class StrataSettings:
    def get(self):
        return {
            "inference_provider": "strata",
            "strata_model": "m",
            "strata_endpoint": "http://127.0.0.1:8080",
            "gemini_model": "gemini-2.5-flash",
        }


class NoCredentials:
    def get_secret(self, name: str):
        return None


def test_configured_provider_asks_for_scene_tags_with_a_larger_limit():
    provider = ConfiguredAiProvider(StrataSettings(), NoCredentials())
    prompts: list[str] = []

    def fake_complete(prompt: str):
        prompts.append(prompt)
        return {"tags": [{"name": "1girl"}, {"nope": 1}]}

    provider._complete = fake_complete  # type: ignore[method-assign]

    result = provider.infer_scene_tags("a girl in a classroom")

    assert result == [{"name": "1girl", "chinese_name": "", "description": "", "source": "ai_inference"}]
    assert "a girl in a classroom" in prompts[0]
    assert "最多 30 筆" in prompts[0]
    # Names only: asking for 30 tags plus Chinese text overran Strata's output budget (finish_reason=length).
    # Chinese names are filled in afterwards by the lazy localization step.
    assert "chinese_name" not in prompts[0]
    assert httpx  # the provider module stays importable without network access
