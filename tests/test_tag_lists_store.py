import sqlite3

from fastapi.testclient import TestClient

from backend.app.main import create_app
from backend.app.runtime import SqliteStore


def test_fresh_database_has_one_empty_active_default_list(tmp_path):
    store = SqliteStore(tmp_path / "app.sqlite3")

    lists = store.list_lists()

    assert [(item["name"], item["count"]) for item in lists] == [("預設", 0)]
    assert store.get_active_id() == lists[0]["id"]
    assert store.get_tags() == []


def test_legacy_single_tag_list_becomes_the_default_list_once(tmp_path):
    database = tmp_path / "app.sqlite3"
    with sqlite3.connect(database) as connection:
        connection.execute("CREATE TABLE tag_list (position INTEGER PRIMARY KEY, tag TEXT NOT NULL UNIQUE)")
        connection.executemany("INSERT INTO tag_list(position, tag) VALUES (?, ?)", [(0, "blue_hair"), (1, "1girl")])

    store = SqliteStore(database)
    assert store.get_tags() == ["blue_hair", "1girl"]
    assert [item["name"] for item in store.list_lists()] == ["預設"]

    store.replace_tags(["solo"])
    reopened = SqliteStore(database)

    assert reopened.get_tags() == ["solo"]
    assert len(reopened.list_lists()) == 1


def test_lists_keep_their_own_tags_and_the_active_choice_across_restarts(tmp_path):
    database = tmp_path / "app.sqlite3"
    store = SqliteStore(database)
    first_id = store.get_active_id()
    store.replace_tags(["blue_hair", "long_hair"])
    second_id = store.create_list("服裝")
    store.replace_tags(["school_uniform"])

    assert store.get_active_id() == second_id
    assert store.get_tags_of(first_id) == ["blue_hair", "long_hair"]

    store.set_active(first_id)
    store.rename_list(second_id, "制服")
    reopened = SqliteStore(database)

    assert reopened.get_active_id() == first_id
    assert reopened.get_tags() == ["blue_hair", "long_hair"]
    assert [(item["name"], item["count"]) for item in reopened.list_lists()] == [("預設", 2), ("制服", 1)]


def test_deleting_a_list_removes_its_tags_and_reactivates_another(tmp_path):
    database = tmp_path / "app.sqlite3"
    store = SqliteStore(database)
    first_id = store.get_active_id()
    second_id = store.create_list("服裝")
    store.replace_tags(["school_uniform"])

    store.delete_list(second_id)

    assert store.get_active_id() == first_id
    assert [item["id"] for item in store.list_lists()] == [first_id]
    with sqlite3.connect(database) as connection:
        assert connection.execute("SELECT COUNT(*) FROM tag_list_items WHERE list_id = ?", (second_id,)).fetchone() == (0,)
    assert store.create_list("新的") != second_id


def test_backup_includes_every_list_and_keeps_the_active_list_under_tag_list(tmp_path):
    store = SqliteStore(tmp_path / "app.sqlite3")
    store.replace_tags(["blue_hair"])
    store.create_list("服裝")
    store.replace_tags(["school_uniform"])

    backup = store.export_backup()

    assert backup["tag_list"] == ["school_uniform"]
    assert backup["tag_lists"] == [
        {"name": "預設", "tags": ["blue_hair"], "negative_tags": [], "weights": {}, "trigger_words": "", "trigger_links": {}, "active": False},
        {"name": "服裝", "tags": ["school_uniform"], "negative_tags": [], "weights": {}, "trigger_words": "", "trigger_links": {}, "active": True},
    ]


class _Gateway:
    def search_tags(self, query):
        return []

    def verify_tags(self, names):
        return []

    def related_tags(self, tag, order):
        return []


class _Ai:
    def infer_candidates(self, query):
        return []

    def infer_scene_tags(self, text: str):
        return []

    def localize_tags(self, tags):
        return []


def test_api_works_end_to_end_against_the_sqlite_store(tmp_path):
    store = SqliteStore(tmp_path / "app.sqlite3")
    client = TestClient(create_app(danbooru_gateway=_Gateway(), ai_provider=_Ai(), tag_list_store=store))
    first_id = client.get("/api/tag-lists").json()["active_id"]
    client.put("/api/tag-list", json={"tags": ["1girl", "blue_hair"]})
    second_id = client.post("/api/tag-lists", json={"name": "服裝"}).json()["active_id"]
    client.put("/api/tag-list", json={"tags": ["school_uniform", "blue_hair"]})

    merged = client.get("/api/tag-lists/export", params={"format": "prompt", "include": f"{first_id},{second_id}"})
    duplicate = client.post("/api/tag-lists", json={"name": "服裝"})
    deleted = client.delete(f"/api/tag-lists/{second_id}")

    assert merged.json() == {"text": "1girl, blue_hair, school_uniform"}
    assert duplicate.status_code == 409
    assert deleted.json()["active_id"] == first_id
    assert client.get("/api/tag-list").json() == {"tags": ["1girl", "blue_hair"]}


def test_duplicating_a_list_copies_everything_and_leaves_the_original_alone(tmp_path):
    store = SqliteStore(tmp_path / "app.sqlite3")
    original = store.get_active_id()
    for tag in ("long_hair", "smile", "blue_hair"):
        store.add_tag(tag)
    store.add_tag("lowres", "negative")
    store.set_weights({"smile": 1.2})
    store.set_trigger("sks, blue hair", ["blue_hair"])

    copy = store.duplicate_list(original, "角色 A 副本")

    assert store.get_active_id() == copy
    assert store.get_tags() == ["long_hair", "smile", "blue_hair"]
    assert store.get_tags_of(copy, "negative") == ["lowres"]
    assert store.get_weights() == {"smile": 1.2}
    assert store.get_trigger_of(copy) == ("sks, blue hair", {"blue_hair": False})
    store.remove_tag("smile")
    store.set_trigger("", [])
    assert store.get_tags_of(original) == ["long_hair", "smile", "blue_hair"]
    assert store.get_trigger_of(original) == ("sks, blue hair", {"blue_hair": False})
    store.delete_list(original)
    assert store.get_trigger_of(copy) == ("", {})
