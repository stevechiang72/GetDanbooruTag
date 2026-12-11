import threading

from fastapi.testclient import TestClient

from backend.app.main import create_app
from backend.app.runtime import SqliteStore
from tests.fakes import EmptyGateway, NoopAiProvider


def build_client(store=None) -> TestClient:
    return TestClient(
        create_app(
            danbooru_gateway=EmptyGateway(),
            ai_provider=NoopAiProvider(),
            tag_list_store=store,
        )
    )


def test_add_appends_a_tag_and_returns_the_whole_state():
    client = build_client()
    client.put("/api/tag-list", json={"tags": ["solo"]})
    client.put("/api/tag-list/weights", json={"weights": {"solo": 1.2}})

    response = client.post("/api/tag-list/items", json={"tag": "Blue Hair"})

    assert response.status_code == 200
    assert response.json() == {"tags": ["solo", "blue_hair"], "negative_tags": [], "weights": {"solo": 1.2}, "trigger": "", "trigger_links": {}}


def test_adding_a_tag_twice_keeps_one_copy():
    client = build_client()

    client.post("/api/tag-list/items", json={"tag": "solo"})
    response = client.post("/api/tag-list/items", json={"tag": "solo"})

    assert response.json()["tags"] == ["solo"]


def test_adding_to_the_other_section_moves_the_tag_and_keeps_its_weight():
    client = build_client()
    client.post("/api/tag-list/items", json={"tag": "lowres"})
    client.put("/api/tag-list/weights", json={"weights": {"lowres": 1.3}})

    response = client.post("/api/tag-list/items", json={"tag": "lowres", "section": "negative"})

    assert response.json() == {"tags": [], "negative_tags": ["lowres"], "weights": {"lowres": 1.3}, "trigger": "", "trigger_links": {}}


def test_add_rejects_an_empty_tag():
    assert build_client().post("/api/tag-list/items", json={"tag": "  "}).status_code == 422


def test_sqlite_adds_are_atomic_across_threads(tmp_path):
    store = SqliteStore(tmp_path / "app.sqlite3")
    names = [f"tag_{index}" for index in range(30)]

    threads = [threading.Thread(target=store.add_tag, args=(name,)) for name in names]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    assert sorted(store.get_tags()) == sorted(names)


def test_sqlite_add_moves_between_sections_without_losing_the_weight(tmp_path):
    store = SqliteStore(tmp_path / "app.sqlite3")
    store.add_tag("a")
    store.add_tag("b")
    store.set_weights({"a": 1.5})

    store.add_tag("a", "negative")
    store.add_tag("c")

    assert store.get_tags() == ["b", "c"]
    assert store.get_tags("negative") == ["a"]
    assert store.get_weights() == {"a": 1.5}
