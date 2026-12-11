import sqlite3

import httpx
import pytest
from fastapi.testclient import TestClient

from backend.app.constants import DEFAULT_TAG_LIST_NAME
from backend.app.sqlite_store import SqliteStore
from backend.app.standalone import DATABASE_NAME, build_seed, create_standalone_app, prepare_database
from tests.test_tag_database import SimilarDownloader, make


def rows(path, table):
    with sqlite3.connect(path) as connection:
        return connection.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]


@pytest.fixture
def source(tmp_path):
    """A developer's database: a complete snapshot plus personal data that must not ship."""
    store, service = make(tmp_path, SimilarDownloader())
    assert service.sync()
    store.add_tag("long_hair")
    store.add_tag("lowres", "negative")
    store.set_weights({"long_hair": 1.2})
    store.set_mapping("長髮", "long_hair")
    store.save_preset("mine", {"prefix": "masterpiece"})
    store.update({"inference_provider": "openrouter", "openrouter_model": "some/model"})
    store.save_localizations([{"name": "long_hair", "chinese_name": "長髮", "description": "長頭髮"}], provider="openrouter", model="m")
    store.set_catalog_state({"translation_paused": "1"})
    store.record_translation_misses(["twintails"])
    store.record_recent("long_hair")
    store.set_favorite("long_hair", True)
    store.set_trigger("my_secret_lora, long hair", ["long_hair"])
    return store.database_path


def test_the_seed_keeps_the_tag_database_and_nothing_personal(source, tmp_path):
    before = source.read_bytes()
    seed = tmp_path / "seed" / DATABASE_NAME

    counts = build_seed(source, seed)

    assert source.read_bytes() == before  # opened read-only
    assert counts["tags"] == rows(source, "tag_catalog") > 0
    assert counts["localizations"] == 1
    for table in ("tag_catalog_group_members", "tag_catalog_implications", "tag_catalog_tokens"):
        assert rows(seed, table) == rows(source, table) > 0
    for table in (
        "tag_list_items",
        "local_mapping",
        "prompt_presets",
        "settings",
        "tag_translation_misses",
        "recent_tags",
        "favorite_tags",
        "tag_list_trigger_links",
    ):
        assert rows(seed, table) == 0, table
    with sqlite3.connect(seed) as connection:
        assert connection.execute("SELECT name, is_active, trigger_words FROM tag_lists").fetchall() == [
            (DEFAULT_TAG_LIST_NAME, 1, "")
        ]
        state = dict(connection.execute("SELECT key, value FROM tag_catalog_state").fetchall())
    assert set(state) == {"generation", "ready", "last_synced_at", "format"}
    assert SqliteStore(seed).get()["inference_provider"] == "strata"  # the default, not the developer's choice


def test_an_incomplete_database_cannot_become_a_seed(tmp_path):
    store, _ = make(tmp_path, SimilarDownloader())
    with pytest.raises(ValueError):
        build_seed(store.database_path, tmp_path / "seed.sqlite3")


def test_the_seed_is_copied_on_first_run_only(tmp_path):
    seed = tmp_path / "seed.sqlite3"
    seed.write_bytes(b"first")
    data = tmp_path / "data"
    data.mkdir()

    target = prepare_database(data, seed)
    seed.write_bytes(b"second")
    prepare_database(data, seed)

    assert target.read_bytes() == b"first"


def test_the_standalone_app_answers_without_any_network_or_ai(source, tmp_path, monkeypatch):
    def no_network(*args, **kwargs):
        raise AssertionError("the standalone edition must not use the network")

    # All outgoing requests in the app go through httpx; the test client has its own transport, so every
    # real request fails here. (Sockets stay: asyncio on Windows connects a socket pair internally.)
    monkeypatch.setattr(httpx.HTTPTransport, "handle_request", no_network)
    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", no_network)
    import backend.app.credentials as credentials

    monkeypatch.setattr(credentials.WindowsCredentialStore, "__init__", no_network)
    data = tmp_path / "data"
    data.mkdir()
    seed = tmp_path / "seed.sqlite3"
    build_seed(source, seed)
    # The app only accepts requests addressed to this machine.
    app = create_standalone_app(prepare_database(data, seed), tmp_path / "no-frontend")
    client = TestClient(app, base_url="http://127.0.0.1")

    status = client.get("/api/tag-database").json()
    assert status["standalone"] is True and status["ready"] is True and status["similar_ready"] is True

    found = client.post("/api/search", json={"query": "long hair"}).json()
    assert found["candidates"][0]["name"] == "long_hair"
    assert found["candidates"][0]["chinese_name"] == "長髮"
    assert found["localization_pending"] == []
    assert client.post("/api/search", json={"query": "完全不存在的詞"}).json()["candidates"] == []
    assert client.get("/api/suggest", params={"q": "twin"}).json()["available"] is True
    assert client.get("/api/tag-browser").json()["ready"] is True
    assert client.get("/api/tag-browser/pages/hair_styles").status_code == 200
    assert client.post("/api/similar-tags", json={"tag": "twintails"}).json()["candidates"]
    assert client.post("/api/related-tags", json={"tag": "twintails"}).status_code == 409

    localized = client.post("/api/localizations", json={"tags": ["long_hair", "twintails"]}).json()
    assert [item["name"] for item in localized["localizations"]] == ["long_hair"]
    assert localized["missing_tags"] == ["twintails"]

    assert client.post("/api/tag-list/items", json={"tag": "twintails"}).status_code == 200
    # Recent and Favorite Tags are kept in the edition's own database (ADR 0016), not in memory.
    client.put("/api/my-tags/favorites", json={"tag": "twintails", "favorite": True})
    reopened = TestClient(
        create_standalone_app(data / DATABASE_NAME, tmp_path / "no-frontend"), base_url="http://127.0.0.1"
    ).get("/api/my-tags").json()
    assert reopened["recent"] == ["twintails"] and reopened["favorites"] == ["twintails"]
    assert client.get("/api/tag-list/analysis").json()["tags"][0]["name"] == "twintails"
    assert "twintails" in client.get("/api/tag-list/export", params={"format": "prompt", "group": "true"}).json()["text"]
    assert client.get("/api/prompts").status_code == 200

    for method, path, body in [
        ("post", "/api/describe", {"text": "a girl"}),
        ("post", "/api/settings/test", None),
        ("put", "/api/credentials/openrouter", {"api_key": "sk-or-test"}),
        ("put", "/api/credentials/danbooru", {"api_key": "x"}),
        ("post", "/api/tag-database/sync", None),
        ("post", "/api/tag-database/translation", {"action": "resume"}),
    ]:
        response = client.request(method.upper(), path, json=body)
        assert response.status_code == 409, path
