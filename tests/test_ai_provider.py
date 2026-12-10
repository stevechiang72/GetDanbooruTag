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
    assert sent["frequency_penalty"] > 0
    assert sent["chat_template_kwargs"] == {"enable_thinking": False}


def test_strata_retries_without_json_object_when_the_server_rejects_it_and_unwraps_code_fences():
    sent: list[dict] = []

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        sent.append(body)
        if "response_format" in body:
            return httpx.Response(400, json={"error": "'response_format.type' must be 'json_schema' or 'text'"})
        fenced = '```json\n{"tags": [{"name": "blue_eyes"}]}\n```'
        return httpx.Response(200, json={"choices": [{"message": {"content": fenced}}]})

    client = httpx.Client(transport=httpx.MockTransport(handler))
    provider = ConfiguredAiProvider(StrataSettings(), NoCredentials(), client=client)

    assert [item["name"] for item in provider.infer_candidates("藍色眼睛")] == ["blue_eyes"]
    assert ["response_format" in body for body in sent] == [True, False]

    provider.infer_candidates("藍色眼睛")
    assert ["response_format" in body for body in sent] == [True, False, False]


def test_an_unrelated_bad_request_keeps_asking_for_json_object():
    sent: list[dict] = []

    def handler(request: httpx.Request) -> httpx.Response:
        sent.append(json.loads(request.content))
        return httpx.Response(400, json={"error": "model 'missing' not found"})

    client = httpx.Client(transport=httpx.MockTransport(handler))
    provider = ConfiguredAiProvider(StrataSettings(), NoCredentials(), client=client)

    for _ in range(2):
        with pytest.raises(httpx.HTTPStatusError):
            provider.infer_candidates("藍色眼睛")
    assert ["response_format" in body for body in sent] == [True, True]


def test_a_real_server_error_is_not_retried_or_swallowed():
    client = httpx.Client(transport=httpx.MockTransport(lambda request: httpx.Response(500)))
    provider = ConfiguredAiProvider(StrataSettings(), NoCredentials(), client=client)

    with pytest.raises(httpx.HTTPStatusError):
        provider.infer_candidates("藍色眼睛")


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


class OpenRouterSettings(StrataSettings):
    def get(self):
        return {**super().get(), "inference_provider": "openrouter", "openrouter_model": "google/gemini-2.5-flash"}


class OpenRouterCredentials:
    def get_secret(self, name: str):
        return "sk-or-secret" if name == "openrouter_api_key" else None


def test_openrouter_sends_the_key_as_a_bearer_header_and_skips_strata_options():
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        body = {"choices": [{"message": {"content": '{"tags": [{"name": "blue_eyes"}]}'}}]}
        return httpx.Response(200, json=body)

    client = httpx.Client(transport=httpx.MockTransport(handler))
    provider = ConfiguredAiProvider(OpenRouterSettings(), OpenRouterCredentials(), client=client)

    assert [item["name"] for item in provider.infer_candidates("藍色眼睛")] == ["blue_eyes"]
    assert str(requests[0].url) == "https://openrouter.ai/api/v1/chat/completions"
    assert requests[0].headers["authorization"] == "Bearer sk-or-secret"
    assert "sk-or-secret" not in str(requests[0].url)
    sent = json.loads(requests[0].content)
    assert sent["model"] == "google/gemini-2.5-flash"
    assert sent["response_format"] == {"type": "json_object"}
    assert "chat_template_kwargs" not in sent and "frequency_penalty" not in sent
    assert sent["reasoning"] == {"effort": "low"}


def test_openrouter_without_a_key_fails_without_calling_out():
    client = httpx.Client(transport=httpx.MockTransport(lambda request: pytest.fail("no request expected")))
    provider = ConfiguredAiProvider(OpenRouterSettings(), NoCredentials(), client=client)

    with pytest.raises(RuntimeError):
        provider.infer_candidates("藍色眼睛")


def test_openrouter_connection_check_verifies_the_key_and_the_model():
    seen: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request.url.path)
        if request.url.path == "/api/v1/key":
            assert request.headers["authorization"] == "Bearer sk-or-secret"
            return httpx.Response(200, json={"data": {}})
        return httpx.Response(404, json={})

    client = httpx.Client(transport=httpx.MockTransport(handler))
    provider = ConfiguredAiProvider(OpenRouterSettings(), OpenRouterCredentials(), client=client)

    with pytest.raises(httpx.HTTPStatusError):
        provider.check_connection()
    assert seen == ["/api/v1/key", "/api/v1/models/google/gemini-2.5-flash/endpoints"]


def test_a_model_that_rejects_the_reasoning_setting_is_asked_again_without_it():
    sent: list[dict] = []

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        sent.append(body)
        if "reasoning" in body:
            return httpx.Response(400, json={"error": {"message": "Reasoning is not supported by this model"}})
        return httpx.Response(200, json={"choices": [{"message": {"content": '{"tags": [{"name": "blue_eyes"}]}'}}]})

    client = httpx.Client(transport=httpx.MockTransport(handler))
    provider = ConfiguredAiProvider(OpenRouterSettings(), OpenRouterCredentials(), client=client)

    assert [item["name"] for item in provider.infer_candidates("藍色眼睛")] == ["blue_eyes"]
    provider.infer_candidates("藍色眼睛")

    assert ["reasoning" in body for body in sent] == [True, False, False]
    assert all(body["response_format"] == {"type": "json_object"} for body in sent)
