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


def test_tag_list_deduplicates_preserves_order_and_exports_prompt():
    app = create_app(danbooru_gateway=EmptyGateway(), ai_provider=NoopAiProvider())
    client = TestClient(app)

    update = client.put(
        "/api/tag-list",
        json={"tags": ["blue_hair", "long_hair", "blue_hair"]},
    )

    assert update.status_code == 200
    assert update.json()["tags"] == ["blue_hair", "long_hair"]

    prompt = client.get("/api/tag-list/export", params={"format": "prompt"})

    assert prompt.status_code == 200
    assert prompt.json() == {"text": "blue_hair, long_hair"}


def _client_with_tags(tags: list[str]) -> TestClient:
    client = TestClient(create_app(danbooru_gateway=EmptyGateway(), ai_provider=NoopAiProvider()))
    client.put("/api/tag-list", json={"tags": tags})
    return client


def test_prompt_export_escapes_parentheses_by_default():
    client = _client_with_tags(["ganyu_(genshin_impact)", "blue_hair"])

    prompt = client.get("/api/tag-list/export", params={"format": "prompt"})

    assert prompt.json() == {"text": r"ganyu_\(genshin_impact\), blue_hair"}


def test_prompt_export_can_keep_parentheses_unescaped():
    client = _client_with_tags(["ganyu_(genshin_impact)"])

    prompt = client.get("/api/tag-list/export", params={"format": "prompt", "escape_parentheses": "false"})

    assert prompt.json() == {"text": "ganyu_(genshin_impact)"}


def test_prompt_export_can_replace_underscores_with_spaces():
    client = _client_with_tags(["ganyu_(genshin_impact)", "long_hair"])

    prompt = client.get("/api/tag-list/export", params={"format": "prompt", "spaces": "true"})

    assert prompt.json() == {"text": r"ganyu \(genshin impact\), long hair"}


def test_danbooru_export_ignores_prompt_options():
    client = _client_with_tags(["ganyu_(genshin_impact)", "long_hair"])

    danbooru = client.get("/api/tag-list/export", params={"format": "danbooru", "spaces": "true"})

    assert danbooru.json() == {"text": "ganyu_(genshin_impact) long_hair"}


class CategoryGateway(EmptyGateway):
    def __init__(self, categories: dict[str, object]):
        self.categories = categories
        self.verify_calls: list[list[str]] = []

    def verify_tags(self, names: list[str]):
        self.verify_calls.append(list(names))
        return [
            {"name": name, "category": self.categories[name], "post_count": 10}
            for name in names
            if name in self.categories
        ]


def _grouped_client(categories: dict[str, object], tags: list[str]) -> tuple[TestClient, CategoryGateway]:
    gateway = CategoryGateway(categories)
    client = TestClient(create_app(danbooru_gateway=gateway, ai_provider=NoopAiProvider()))
    client.put("/api/tag-list", json={"tags": tags})
    return client, gateway


def test_grouped_prompt_orders_by_count_character_copyright_artist_general_meta():
    client, _ = _grouped_client(
        {
            "blue_hair": 0,
            "ganyu_(genshin_impact)": 4,
            "genshin_impact": 3,
            "solo": 0,
            "1girl": 0,
            "someone": 1,
            "highres": 5,
            "long_hair": "general",
        },
        ["blue_hair", "highres", "someone", "genshin_impact", "long_hair", "ganyu_(genshin_impact)", "solo", "1girl"],
    )

    response = client.get(
        "/api/tag-list/export",
        params={"format": "prompt", "group": "true", "escape_parentheses": "false"},
    )

    assert response.json()["text"] == (
        "solo, 1girl, ganyu_(genshin_impact), genshin_impact, someone, blue_hair, long_hair, highres"
    )
    assert response.json()["unresolved"] == []


def test_prompt_export_keeps_list_order_and_skips_lookup_unless_grouped():
    client, gateway = _grouped_client({"ganyu": 4, "solo": 0}, ["ganyu", "solo"])

    response = client.get("/api/tag-list/export", params={"format": "prompt"})

    assert response.json() == {"text": "ganyu, solo"}
    assert gateway.verify_calls == []


def test_grouped_export_caches_categories_between_requests():
    client, gateway = _grouped_client({"ganyu": 4, "blue_hair": 0}, ["blue_hair", "ganyu"])
    params = {"format": "prompt", "group": "true"}

    first = client.get("/api/tag-list/export", params=params)
    second = client.get("/api/tag-list/export", params=params)

    assert first.json()["text"] == second.json()["text"] == "ganyu, blue_hair"
    assert len(gateway.verify_calls) == 1


def test_grouped_export_reports_unresolved_tags_and_retries_them_next_time():
    client, gateway = _grouped_client({"ganyu": 4}, ["mystery_tag", "ganyu"])
    params = {"format": "prompt", "group": "true"}

    first = client.get("/api/tag-list/export", params=params)
    second = client.get("/api/tag-list/export", params=params)

    assert first.json() == {"text": "ganyu, mystery_tag", "unresolved": ["mystery_tag"]}
    assert second.json()["unresolved"] == ["mystery_tag"]
    assert gateway.verify_calls == [["mystery_tag", "ganyu"], ["mystery_tag"]]


def test_prompt_export_wraps_tags_with_verbatim_prefix_and_suffix():
    client = _client_with_tags(["ganyu_(genshin_impact)", "long_hair"])

    response = client.get(
        "/api/tag-list/export",
        params={"format": "prompt", "spaces": "true", "prefix": "masterpiece, best_quality", "suffix": " (detailed:1.2) "},
    )

    assert response.json() == {
        "text": r"masterpiece, best_quality, ganyu \(genshin impact\), long hair, (detailed:1.2)"
    }


def test_prompt_export_with_only_a_prefix_has_no_dangling_separator():
    client = _client_with_tags([])

    response = client.get("/api/tag-list/export", params={"format": "prompt", "prefix": "masterpiece", "suffix": "  "})

    assert response.json() == {"text": "masterpiece"}


def test_danbooru_export_ignores_group_prefix_and_suffix():
    client, gateway = _grouped_client({"ganyu": 4, "solo": 0}, ["solo", "ganyu"])

    response = client.get(
        "/api/tag-list/export",
        params={"format": "danbooru", "group": "true", "prefix": "masterpiece", "suffix": "x"},
    )

    assert response.json() == {"text": "solo ganyu"}
    assert gateway.verify_calls == []
