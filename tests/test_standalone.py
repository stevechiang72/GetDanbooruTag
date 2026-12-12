import os
import sqlite3
import subprocess
import sys
import time
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from backend.app.constants import DEFAULT_TAG_LIST_NAME
from backend.app.sqlite_store import SqliteStore
from backend.app.standalone import (
    DATABASE_NAME,
    build_seed,
    create_standalone_app,
    data_release_notes,
    prepare_database,
    refresh_tag_database,
    seed_report,
)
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
    store.save_lora_preset("secret", "my_secret_lora")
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
        "lora_presets",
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


def test_the_seed_is_copied_on_first_run_and_the_same_seed_later_changes_nothing(source, tmp_path):
    seed = tmp_path / "seed" / DATABASE_NAME
    build_seed(source, seed)
    data = tmp_path / "data"
    data.mkdir()

    target = prepare_database(data, seed)
    SqliteStore(target).add_tag("smile")
    prepare_database(data, seed)

    assert SqliteStore(target).get_tags() == ["smile"]
    assert refresh_tag_database(target, seed) is False


def older_install(source, tmp_path):
    """A user's database from an older version: its own data on top of an older snapshot of the seed."""
    seed = tmp_path / "seed" / DATABASE_NAME
    build_seed(source, seed)
    data = tmp_path / "data"
    data.mkdir()
    target = prepare_database(data, seed)
    user = SqliteStore(target)
    user.add_tag("long_hair")
    user.set_weights({"long_hair": 1.3})
    user.set_trigger("sks, long hair", ["long_hair"])
    user.create_list("服裝")
    user.set_mapping("馬尾", "ponytail")
    user.save_preset("mine", {"prefix": "best quality"})
    user.record_recent("long_hair")
    user.set_favorite("twintails", True)
    with sqlite3.connect(target) as connection:
        connection.execute("UPDATE tag_catalog_state SET value = '500.0' WHERE key = 'last_synced_at'")
        connection.execute("DELETE FROM tag_catalog WHERE name = 'twintails'")  # the old snapshot lacked it
        connection.execute("UPDATE tag_localizations SET chinese_name = '舊名' WHERE tag = 'long_hair'")
        connection.execute("INSERT INTO tag_categories(tag, category) VALUES ('long_hair', 'stale')")
    return seed, data, target


def test_a_newer_seed_replaces_only_the_tag_data(source, tmp_path):
    seed, data, target = older_install(source, tmp_path)
    before = SqliteStore(target).export_backup()

    assert refresh_tag_database(target, seed) is True
    prepare_database(data, seed)  # and once is enough
    # Nothing is written beside the bundled seed, which sits in the program's folder.
    assert sorted(path.name for path in seed.parent.iterdir()) == [DATABASE_NAME]
    with sqlite3.connect(f"{seed.as_uri()}?mode=ro", uri=True) as connection:
        assert connection.execute("PRAGMA journal_mode").fetchone()[0] == "delete"

    store = SqliteStore(target)
    assert store.export_backup() == before  # lists, trigger words, mappings, presets, favorites, settings
    assert store.recent_tags() == ["long_hair"]
    assert rows(target, "tag_catalog") == rows(seed, "tag_catalog")
    assert store.lookup_catalog(["twintails"])
    assert store.get_localizations(["long_hair"])["long_hair"]["chinese_name"] == "長髮"
    assert rows(target, "tag_categories") == 0
    with sqlite3.connect(seed) as connection:
        seed_time = connection.execute("SELECT value FROM tag_catalog_state WHERE key = 'last_synced_at'").fetchone()
    assert store.get_catalog_state()["last_synced_at"] == seed_time[0]


def test_chinese_search_keys_are_worked_out_again_after_the_update(source, tmp_path):
    seed, data, target = older_install(source, tmp_path)
    with sqlite3.connect(seed) as connection:
        connection.execute("UPDATE tag_localizations SET chinese_key = ''")  # as a seed from before ADR 0019

    assert refresh_tag_database(target, seed) is True
    assert [item["name"] for item in SqliteStore(target).search_catalog("长发")][:1] == ["long_hair"]


def test_an_older_seed_never_replaces_newer_tag_data(source, tmp_path):
    seed, data, target = older_install(source, tmp_path)
    with sqlite3.connect(seed) as connection:
        connection.execute("UPDATE tag_catalog_state SET value = '100.0' WHERE key = 'last_synced_at'")

    assert refresh_tag_database(target, seed) is False
    assert not SqliteStore(target).lookup_catalog(["twintails"])


def test_a_failed_update_keeps_the_old_data_and_still_opens(source, tmp_path):
    seed, data, target = older_install(source, tmp_path)
    with sqlite3.connect(seed) as connection:
        connection.execute("DROP TABLE tag_catalog_implications")

    assert prepare_database(data, seed) == target
    store = SqliteStore(target)
    assert store.get_catalog_state()["last_synced_at"] == "500.0"
    assert not store.lookup_catalog(["twintails"])
    assert store.get_tags() == []  # the list made last is active; the data is all still there
    assert store.get_trigger_of(1) == ("sks, long hair", {"long_hair": False})  # it was picked before the trigger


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
    client = TestClient(app, base_url="http://127.0.0.1", client=("127.0.0.1", 50000))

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
        create_standalone_app(data / DATABASE_NAME, tmp_path / "no-frontend"),
        base_url="http://127.0.0.1",
        client=("127.0.0.1", 50000),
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


def synced(path, when):
    with sqlite3.connect(path) as connection:
        connection.execute("UPDATE tag_catalog_state SET value = ? WHERE key = 'last_synced_at'", (str(when),))


def test_the_seed_report_says_how_old_and_how_big_the_tag_data_is(source, tmp_path):
    seed = tmp_path / "seed" / DATABASE_NAME
    counts = build_seed(source, seed)
    synced_at = time.mktime((2026, 12, 10, 14, 0, 0, 0, 0, -1))
    synced(seed, synced_at)

    fresh = seed_report(seed, now=synced_at + 2 * 86400)
    assert fresh == {
        "date": "2026-12-10",
        "age_days": 2,
        "stale": False,
        "max_age_days": 7,
        "tags": counts["tags"],
        "localizations": counts["localizations"],
    }
    assert seed_report(seed, now=synced_at + 8 * 86400)["stale"]

    notes = data_release_notes({**fresh, "tags": 140535, "localizations": 25308})
    assert notes.startswith("## 內附的 Tag 資料庫（2026-12-10）")
    assert "140,535 個 Tag" in notes and "25,308 個中文名稱" in notes


def run_build_seed(source, target, *options):
    script = Path(__file__).resolve().parents[1] / "standalone" / "build_seed.py"
    return subprocess.run(
        [sys.executable, str(script), *options, str(source), str(target)],
        capture_output=True,
        text=True,
        encoding="utf-8",
        # LOCALAPPDATA is the tests' temporary folder (conftest), so the script never sees your database.
        env={**os.environ, "PYTHONIOENCODING": "utf-8"},
    )


def test_building_with_old_tag_data_stops_unless_asked_and_writes_the_notes(source, tmp_path):
    synced(source, time.time() - 10 * 86400)
    target = tmp_path / "build" / "seed" / DATABASE_NAME
    notes = tmp_path / "build" / "release-notes-data.md"

    stopped = run_build_seed(source, target)
    assert stopped.returncode != 0
    assert "10 天" in stopped.stderr and "--allow-old-data" in stopped.stderr
    assert not notes.exists()

    built = run_build_seed(source, target, "--allow-old-data")
    assert built.returncode == 0, built.stderr
    assert notes.read_text(encoding="utf-8").startswith("## 內附的 Tag 資料庫（")

    synced(source, time.time())
    notes.unlink()
    assert run_build_seed(source, target).returncode == 0
    assert notes.exists()
