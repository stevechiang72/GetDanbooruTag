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


def make_client() -> TestClient:
    return TestClient(create_app(danbooru_gateway=EmptyGateway(), ai_provider=NoopAiProvider()))


def names(client: TestClient) -> list[str]:
    return [item["name"] for item in client.get("/api/tag-lists").json()["lists"]]


def test_a_default_list_exists_and_is_active():
    client = make_client()

    body = client.get("/api/tag-lists").json()

    assert [item["name"] for item in body["lists"]] == ["預設"]
    assert body["lists"][0]["count"] == 0
    assert body["active_id"] == body["lists"][0]["id"]


def test_creating_a_list_activates_it_and_tag_list_endpoints_follow_the_active_list():
    client = make_client()
    first_id = client.get("/api/tag-lists").json()["active_id"]
    client.put("/api/tag-list", json={"tags": ["blue_hair", "long_hair"]})

    created = client.post("/api/tag-lists", json={"name": "  服裝  "})

    assert created.status_code == 200
    body = created.json()
    assert [item["name"] for item in body["lists"]] == ["預設", "服裝"]
    assert body["active_id"] == body["lists"][1]["id"]
    assert client.get("/api/tag-list").json() == {"tags": []}

    client.put("/api/tag-list", json={"tags": ["school_uniform"]})
    switched = client.post(f"/api/tag-lists/{first_id}/activate")

    assert switched.json()["active_id"] == first_id
    assert [item["count"] for item in switched.json()["lists"]] == [2, 1]
    assert client.get("/api/tag-list").json() == {"tags": ["blue_hair", "long_hair"]}


def test_list_names_are_trimmed_unique_and_non_blank():
    client = make_client()
    client.post("/api/tag-lists", json={"name": "角色 A"})

    assert client.post("/api/tag-lists", json={"name": "角色 A"}).status_code == 409
    assert client.post("/api/tag-lists", json={"name": "   "}).status_code == 422
    assert client.post("/api/tag-lists", json={"name": "x" * 61}).status_code == 422
    assert names(client) == ["預設", "角色 A"]


def test_rename_validates_target_and_name():
    client = make_client()
    created = client.post("/api/tag-lists", json={"name": "角色 A"}).json()
    list_id = created["active_id"]

    renamed = client.put(f"/api/tag-lists/{list_id}", json={"name": "角色 B"})

    assert [item["name"] for item in renamed.json()["lists"]] == ["預設", "角色 B"]
    assert client.put(f"/api/tag-lists/{list_id}", json={"name": "預設"}).status_code == 409
    assert client.put(f"/api/tag-lists/{list_id}", json={"name": "角色 B"}).status_code == 200
    assert client.put("/api/tag-lists/999", json={"name": "x"}).status_code == 404
    assert client.post("/api/tag-lists/999/activate").status_code == 404


def test_deleting_the_active_list_activates_another_and_the_last_list_cannot_be_deleted():
    client = make_client()
    first_id = client.get("/api/tag-lists").json()["active_id"]
    second_id = client.post("/api/tag-lists", json={"name": "服裝"}).json()["active_id"]
    client.put("/api/tag-list", json={"tags": ["school_uniform"]})

    deleted = client.delete(f"/api/tag-lists/{second_id}")

    assert deleted.status_code == 200
    assert deleted.json()["active_id"] == first_id
    assert names(client) == ["預設"]
    assert client.delete(f"/api/tag-lists/{first_id}").status_code == 400
    assert client.delete("/api/tag-lists/999").status_code == 404


def test_deleting_an_inactive_list_keeps_the_active_one():
    client = make_client()
    first_id = client.get("/api/tag-lists").json()["active_id"]
    client.post("/api/tag-lists", json={"name": "服裝"})
    client.post(f"/api/tag-lists/{first_id}/activate")

    body = client.delete(f"/api/tag-lists/{client.get('/api/tag-lists').json()['lists'][1]['id']}").json()

    assert body["active_id"] == first_id
    assert names(client) == ["預設"]


def test_export_can_merge_several_lists_in_the_requested_order_without_duplicates():
    client = make_client()
    first_id = client.get("/api/tag-lists").json()["active_id"]
    client.put("/api/tag-list", json={"tags": ["1girl", "blue_hair"]})
    second_id = client.post("/api/tag-lists", json={"name": "服裝"}).json()["active_id"]
    client.put("/api/tag-list", json={"tags": ["school_uniform", "blue_hair"]})

    merged = client.get(
        "/api/tag-lists/export",
        params={"format": "prompt", "include": f"{second_id},{first_id}"},
    )
    danbooru = client.get("/api/tag-lists/export", params={"include": f"{first_id},{second_id}"})

    assert merged.json() == {"text": "school_uniform, blue_hair, 1girl"}
    assert danbooru.json() == {"text": "1girl blue_hair school_uniform"}


def test_export_include_rejects_unknown_or_malformed_ids():
    client = make_client()

    assert client.get("/api/tag-lists/export", params={"include": "999"}).status_code == 404
    assert client.get("/api/tag-lists/export", params={"include": "abc"}).status_code == 422
    assert client.get("/api/tag-lists/export", params={"include": ""}).status_code == 422
