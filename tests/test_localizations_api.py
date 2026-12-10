from fastapi.testclient import TestClient

from backend.app.main import MemoryLocalizationStore, create_app
from tests.fakes import EmptyGateway


class BatchLocalizer:
    def __init__(self):
        self.calls: list[list[str]] = []

    def infer_candidates(self, query: str):
        return []

    def infer_scene_tags(self, text: str):
        return []

    def forget_localization_misses(self, tags: list[str]):
        return None

    def localize_tags(self, tags: list[str]):
        self.calls.append(list(tags))
        return [
            {
                "name": tag,
                "chinese_name": f"中文 {tag}",
                "description": f"描述： {tag} 的中文說明。",
            }
            for tag in tags
        ]


def test_localizations_are_processed_in_batches_of_five_and_cached():
    ai = BatchLocalizer()
    store = MemoryLocalizationStore()
    client = TestClient(
        create_app(
            danbooru_gateway=EmptyGateway(),
            ai_provider=ai,
            localization_store=store,
        )
    )
    tags = [f"tag_{index}" for index in range(12)]

    first = client.post("/api/localizations", json={"tags": tags})
    second = client.post("/api/localizations", json={"tags": tags})

    assert first.status_code == 200
    assert first.json()["missing_tags"] == []
    assert first.json()["provider"] == "strata"
    assert first.json()["localization_warning"] is None
    assert [item["name"] for item in first.json()["localizations"]] == tags
    assert first.json()["localizations"][0]["description"] == "tag_0 的中文說明。"
    assert ai.calls == [tags[:5], tags[5:10], tags[10:]]

    assert second.status_code == 200
    assert all(item["localization_source"] == "cache" for item in second.json()["localizations"])
    assert ai.calls == [tags[:5], tags[5:10], tags[10:]]



def test_a_remote_provider_translates_a_whole_request_in_one_call():
    from backend.app.memory import MemorySettingsStore

    ai = BatchLocalizer()
    settings = MemorySettingsStore()
    settings.update({"inference_provider": "openrouter"})
    client = TestClient(create_app(danbooru_gateway=EmptyGateway(), ai_provider=ai, settings_store=settings))
    tags = [f"tag_{index}" for index in range(12)]

    response = client.post("/api/localizations", json={"tags": tags})

    assert response.json()["provider"] == "openrouter"
    assert ai.calls == [tags]


class MissingAndNoisyLocalizer(BatchLocalizer):
    def localize_tags(self, tags: list[str]):
        self.calls.append(list(tags))
        if len(tags) > 1:
            return [
                {"name": tags[0], "chinese_name": "第一個", "description": "說明：第一個。"},
                {"name": "rewritten_tag", "chinese_name": "錯誤", "description": "錯誤。"},
            ]
        return [{"name": tags[0], "chinese_name": "補譯", "description": "描述：補譯成功。"}]


def test_invalid_or_missing_batch_items_are_retried_one_at_a_time():
    ai = MissingAndNoisyLocalizer()
    client = TestClient(create_app(danbooru_gateway=EmptyGateway(), ai_provider=ai))

    response = client.post("/api/localizations", json={"tags": ["blue_pupils", "slit_pupils"]})

    assert response.status_code == 200
    assert [item["name"] for item in response.json()["localizations"]] == ["blue_pupils", "slit_pupils"]
    assert response.json()["missing_tags"] == []
    assert ai.calls == [["blue_pupils", "slit_pupils"], ["slit_pupils"]]


class FailingLocalizer(BatchLocalizer):
    def localize_tags(self, tags: list[str]):
        self.calls.append(list(tags))
        raise RuntimeError("Strata unavailable")


def test_localization_failure_is_non_blocking_and_never_switches_provider():
    ai = FailingLocalizer()
    client = TestClient(create_app(danbooru_gateway=EmptyGateway(), ai_provider=ai))

    response = client.post("/api/localizations", json={"tags": ["blue_pupils"]})

    assert response.status_code == 200
    assert response.json() == {
        "localizations": [],
        "missing_tags": ["blue_pupils"],
        "provider": "strata",
        "localization_warning": "中文資料暫時無法產生",
    }
    assert ai.calls == [["blue_pupils"]]


def test_provider_connection_failure_stops_later_batches():
    ai = FailingLocalizer()
    client = TestClient(create_app(danbooru_gateway=EmptyGateway(), ai_provider=ai))
    tags = [f"tag_{index}" for index in range(6)]

    response = client.post("/api/localizations", json={"tags": tags})

    assert response.status_code == 200
    assert response.json()["missing_tags"] == tags
    assert ai.calls == [tags[:5]]


def test_refresh_ignores_cache_and_replaces_the_localization():
    ai = BatchLocalizer()
    store = MemoryLocalizationStore()
    store.save_localizations(
        [{"name": "blue_pupils", "chinese_name": "舊翻譯", "description": "舊說明。"}],
        provider="strata",
        model="old-model",
    )
    client = TestClient(
        create_app(
            danbooru_gateway=EmptyGateway(),
            ai_provider=ai,
            localization_store=store,
        )
    )

    response = client.post(
        "/api/localizations",
        json={"tags": ["blue_pupils"], "refresh": True},
    )

    assert response.status_code == 200
    assert response.json()["localizations"][0]["chinese_name"] == "中文 blue_pupils"
    assert response.json()["localizations"][0]["localization_source"] == "ai_inference"
    assert ai.calls == [["blue_pupils"]]


def test_refresh_makes_the_provider_forget_recent_translation_failures():
    from backend.app.runtime import CachingAiProvider

    class Settings:
        def get(self):
            return {"inference_provider": "strata", "strata_model": "m"}

    class Stubborn(BatchLocalizer):
        answer = False

        def localize_tags(self, tags: list[str]):
            self.calls.append(list(tags))
            return super().localize_tags(tags) if self.answer else []

    inner = Stubborn()
    client = TestClient(create_app(danbooru_gateway=EmptyGateway(), ai_provider=CachingAiProvider(inner, Settings())))

    assert client.post("/api/localizations", json={"tags": ["odd"]}).json()["missing_tags"] == ["odd"]
    client.post("/api/localizations", json={"tags": ["odd"]})
    assert len(inner.calls) == 1  # a lone tag is already a single-tag request, so the cooldown holds after it

    inner.answer = True
    cooled = client.post("/api/localizations", json={"tags": ["odd"]}).json()
    refreshed = client.post("/api/localizations", json={"tags": ["odd"], "refresh": True}).json()

    assert cooled["missing_tags"] == ["odd"]
    assert refreshed["missing_tags"] == []
    assert refreshed["localizations"][0]["chinese_name"] == "中文 odd"
