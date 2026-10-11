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

    def infer_scene_tags(self, text: str):
        return []

    def infer_similar_tags(self, tag: str):
        return []

    def localize_tags(self, tags: list[str]):
        return []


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
        "danbooru_credentials_configured": False,
        "gemini_credentials_configured": True,
    }
    assert "secret-value" not in settings.text
