from fastapi.testclient import TestClient

from backend.app.main import create_app
from tests.fakes import EmptyGateway, NoopAiProvider


def test_settings_expose_configuration_state_but_never_api_key_values():
    app = create_app(danbooru_gateway=EmptyGateway(), ai_provider=NoopAiProvider())
    client = TestClient(app)

    saved = client.put(
        "/api/settings",
        json={"inference_provider": "strata", "strata_model": "qwen3.8-flash-next-coder-iq1_m"},
    )
    configured = client.put("/api/credentials/gemini", json={"api_key": "secret-value"})
    settings = client.get("/api/settings")

    assert saved.status_code == 200
    assert configured.status_code == 200
    assert settings.status_code == 200
    assert settings.json() == {
        "inference_provider": "strata",
        "strata_model": "qwen3.8-flash-next-coder-iq1_m",
        "strata_endpoint": "http://127.0.0.1:8080",
        "gemini_model": "gemini-2.5-flash",
        "openrouter_model": "google/gemini-2.5-flash",
        "danbooru_credentials_configured": False,
        "gemini_credentials_configured": True,
        "openrouter_credentials_configured": False,
    }
    assert "secret-value" not in settings.text


def test_connection_test_reports_success_and_failure_without_leaking_details():
    class Failing(NoopAiProvider):
        def check_connection(self):
            raise RuntimeError("http://secret-host:1234 refused")

    ok = TestClient(create_app(danbooru_gateway=EmptyGateway(), ai_provider=NoopAiProvider()))
    bad = TestClient(create_app(danbooru_gateway=EmptyGateway(), ai_provider=Failing()))

    assert ok.post("/api/settings/test").json() == {"ok": True, "message": "已連線至 本機 Strata。"}
    failed = bad.post("/api/settings/test")
    assert failed.status_code == 200
    assert failed.json()["ok"] is False
    assert "secret-host" not in failed.text


def test_openrouter_can_be_selected_with_its_own_key_and_model():
    client = TestClient(create_app(danbooru_gateway=EmptyGateway(), ai_provider=NoopAiProvider()))

    saved = client.put(
        "/api/settings",
        json={
            "inference_provider": "openrouter",
            "strata_model": "local",
            "openrouter_model": "anthropic/claude-haiku-4.5:nitro",
        },
    )
    client.put("/api/credentials/openrouter", json={"api_key": "sk-or-secret"})
    settings = client.get("/api/settings").json()

    assert saved.status_code == 200
    assert settings["inference_provider"] == "openrouter"
    assert settings["openrouter_model"] == "anthropic/claude-haiku-4.5:nitro"
    assert settings["openrouter_credentials_configured"] is True
    assert "sk-or-secret" not in str(settings)
    assert client.post("/api/settings/test").json()["message"] == "已連線至 OpenRouter。"


def test_openrouter_model_names_cannot_smuggle_url_parts():
    client = TestClient(create_app(danbooru_gateway=EmptyGateway(), ai_provider=NoopAiProvider()))

    for model in ["../key", "google/gemini?x=1", "a b"]:
        response = client.put(
            "/api/settings", json={"inference_provider": "openrouter", "strata_model": "m", "openrouter_model": model}
        )
        assert response.status_code == 422, model
