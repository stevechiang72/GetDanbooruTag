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

    def infer_similar_tags(self, tag: str):
        return []

    def infer_scene_tags(self, text: str):
        return []

    def localize_tags(self, tags: list[str]):
        return []


def make_client() -> TestClient:
    return TestClient(create_app(danbooru_gateway=EmptyGateway(), ai_provider=NoopAiProvider()))


def put_positive(client: TestClient, tags: list[str]) -> None:
    assert client.put("/api/tag-list", json={"tags": tags}).status_code == 200


def put_negative(client: TestClient, tags: list[str]) -> None:
    assert client.put("/api/tag-list/negative", json={"tags": tags}).status_code == 200


def put_weights(client: TestClient, weights: dict[str, float]):
    return client.put("/api/tag-list/weights", json={"weights": weights})


def export(client: TestClient, **params):
    return client.get("/api/tag-list/export", params={"format": "prompt", **params})


def test_negative_list_is_separate_and_survives_positive_edits():
    client = make_client()
    put_negative(client, ["lowres", "bad_anatomy"])

    put_positive(client, ["1girl"])

    assert client.get("/api/tag-list").json() == {"tags": ["1girl"]}
    assert client.get("/api/tag-list/negative").json() == {"tags": ["lowres", "bad_anatomy"]}


def test_a_tag_lives_in_one_section_only_and_the_latest_write_wins():
    client = make_client()
    put_positive(client, ["a", "b"])

    put_negative(client, ["b", "c"])

    assert client.get("/api/tag-list").json() == {"tags": ["a"]}
    assert client.get("/api/tag-list/negative").json() == {"tags": ["b", "c"]}

    put_positive(client, ["a", "c"])

    assert client.get("/api/tag-list/negative").json() == {"tags": ["b"]}


def test_weights_are_validated_rounded_and_limited_to_listed_tags():
    client = make_client()
    put_positive(client, ["blue_hair", "1girl"])
    put_negative(client, ["lowres"])

    saved = put_weights(client, {"blue_hair": 1.2000000000000002, "ghost": 1.5, "1girl": 1.0, "lowres": 1.4})

    assert saved.json() == {"weights": {"blue_hair": 1.2, "lowres": 1.4}}
    assert client.get("/api/tag-list/weights").json() == {"weights": {"blue_hair": 1.2, "lowres": 1.4}}
    assert put_weights(client, {"blue_hair": 3}).status_code == 422
    assert put_weights(client, {"blue_hair": 0.05}).status_code == 422
    assert client.get("/api/tag-list/weights").json() == {"weights": {"blue_hair": 1.2, "lowres": 1.4}}


def test_weights_survive_list_edits_for_remaining_tags_only():
    client = make_client()
    put_positive(client, ["blue_hair", "solo"])
    put_weights(client, {"blue_hair": 1.3})

    put_positive(client, ["solo", "blue_hair", "1girl"])
    assert client.get("/api/tag-list/weights").json() == {"weights": {"blue_hair": 1.3}}

    put_positive(client, ["solo"])
    put_positive(client, ["solo", "blue_hair"])
    assert client.get("/api/tag-list/weights").json() == {"weights": {}}


def test_prompt_export_wraps_weighted_tags_after_escaping():
    client = make_client()
    put_positive(client, ["ganyu_(genshin_impact)", "blue_hair", "solo"])
    put_weights(client, {"ganyu_(genshin_impact)": 1.2, "blue_hair": 0.9})

    assert export(client).json() == {"text": r"(ganyu_\(genshin_impact\):1.2), (blue_hair:0.9), solo"}
    assert export(client, spaces="true").json() == {"text": r"(ganyu \(genshin impact\):1.2), (blue hair:0.9), solo"}
    assert export(client, weights="false").json() == {"text": r"ganyu_\(genshin_impact\), blue_hair, solo"}
    danbooru = client.get("/api/tag-list/export", params={"format": "danbooru"})
    assert danbooru.json() == {"text": "ganyu_(genshin_impact) blue_hair solo"}


def test_group_weight_wraps_the_tags_but_not_the_prefix_or_suffix():
    client = make_client()
    put_positive(client, ["a", "b"])
    put_weights(client, {"a": 1.5})

    assert export(client, group_weight="1.1", prefix="masterpiece", suffix="x").json() == {
        "text": "masterpiece, ((a:1.5), b:1.1), x"
    }
    assert export(client, group_weight="1").json() == {"text": "(a:1.5), b"}
    assert export(client, group_weight="5").status_code == 422
    put_positive(client, [])
    assert export(client, group_weight="1.1", prefix="masterpiece").json() == {"text": "masterpiece"}


def test_negative_section_exports_separately_and_never_leaks_into_danbooru_format():
    client = make_client()
    put_positive(client, ["1girl"])
    put_negative(client, ["lowres", "bad_anatomy"])
    put_weights(client, {"lowres": 1.4})

    assert export(client, section="negative").json() == {"text": "(lowres:1.4), bad_anatomy"}
    danbooru = client.get("/api/tag-list/export", params={"format": "danbooru", "section": "negative"})
    assert danbooru.json() == {"text": "1girl"}


def test_merged_export_uses_the_requested_section_and_the_first_weight():
    client = make_client()
    first_id = client.get("/api/tag-lists").json()["active_id"]
    put_negative(client, ["lowres"])
    put_weights(client, {"lowres": 1.4})
    second_id = client.post("/api/tag-lists", json={"name": "B"}).json()["active_id"]
    put_negative(client, ["lowres", "worst_quality"])
    put_weights(client, {"lowres": 1.1})

    merged = client.get(
        "/api/tag-lists/export",
        params={"format": "prompt", "section": "negative", "include": f"{first_id},{second_id}"},
    )

    assert merged.json() == {"text": "(lowres:1.4), worst_quality"}
