import json

import httpx
import pytest

from backend.app.runtime import ConfiguredAiProvider


class StrataSettings:
    def get(self):
        return {
            "inference_provider": "strata",
            "strata_model": "qwen3.8-flash-next-coder-iq1_m",
            "strata_endpoint": "http://127.0.0.1:8080",
            "gemini_model": "gemini-2.5-flash",
        }


class NoCredentials:
    def get_secret(self, name: str):
        return None


def test_localizer_restores_original_english_tags_from_numeric_indices():
    provider = ConfiguredAiProvider(StrataSettings(), NoCredentials())
    provider._complete = lambda prompt: {  # type: ignore[method-assign]
        "translations": [
            {"index": 0, "chinese_name": "藍色瞳孔", "description": "藍色的瞳孔。"},
            {"index": 1, "chinese_name": "細縫狀瞳孔", "description": "細長形狀的瞳孔。"},
            {"index": 0, "chinese_name": "重複", "description": "不應採用。"},
            {"index": 99, "chinese_name": "越界", "description": "不應採用。"},
        ]
    }

    result = provider.localize_tags(["blue_pupils", "slit_pupils"])

    assert result == [
        {"name": "blue_pupils", "chinese_name": "藍色瞳孔", "description": "藍色的瞳孔。"},
        {"name": "slit_pupils", "chinese_name": "細縫狀瞳孔", "description": "細長形狀的瞳孔。"},
    ]


class GeminiSettings(StrataSettings):
    def get(self):
        return {**super().get(), "inference_provider": "gemini"}


class GeminiCredentials:
    def get_secret(self, name: str):
        return "secret-key"


def test_gemini_api_key_is_sent_in_header_not_url():
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        body = {"candidates": [{"content": {"parts": [{"text": '{"tags": [{"name": "blue_eyes"}]}'}]}}]}
        return httpx.Response(200, json=body)

    client = httpx.Client(transport=httpx.MockTransport(handler))
    provider = ConfiguredAiProvider(GeminiSettings(), GeminiCredentials(), client=client)

    result = provider.infer_candidates("藍色眼睛")

    assert [item["name"] for item in result] == ["blue_eyes"]
    assert "secret-key" not in str(requests[0].url)
    assert requests[0].headers["x-goog-api-key"] == "secret-key"


def test_strata_uses_openai_compatible_chat_completions():
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        body = {"choices": [{"message": {"content": '{"tags": [{"name": "blue_eyes"}]}'}}]}
        return httpx.Response(200, json=body)

    client = httpx.Client(transport=httpx.MockTransport(handler))
    provider = ConfiguredAiProvider(StrataSettings(), NoCredentials(), client=client)

    result = provider.infer_candidates("藍色眼睛")

    assert [item["name"] for item in result] == ["blue_eyes"]
    assert str(requests[0].url) == "http://127.0.0.1:8080/v1/chat/completions"
    sent = json.loads(requests[0].content)
    assert sent["model"] == "qwen3.8-flash-next-coder-iq1_m"
    assert sent["response_format"] == {"type": "json_object"}
    assert sent["chat_template_kwargs"] == {"enable_thinking": False}


def test_connection_check_uses_the_selected_provider_and_raises_on_failure():
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200 if request.url.path == "/v1/models" else 500, json={})

    client = httpx.Client(transport=httpx.MockTransport(handler))
    provider = ConfiguredAiProvider(StrataSettings(), NoCredentials(), client=client)

    provider.check_connection()
    assert seen[0].url.path == "/v1/models"

    broken = ConfiguredAiProvider(
        StrataSettings(), NoCredentials(), client=httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(500)))
    )
    with pytest.raises(httpx.HTTPStatusError):
        broken.check_connection()
