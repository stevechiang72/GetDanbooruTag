from fastapi.testclient import TestClient

from backend.app.errors import DanbooruUnavailable
from backend.app.main import MemoryLocalizationStore, create_app
from tests.fakes import CountingGateway, EmptyGateway, NoopAiProvider


class SearchGateway(EmptyGateway):
    def search_tags(self, query: str):
        return [
            {"name": "hatsune_miku", "category": 4, "post_count": 100, "source": "danbooru_direct"},
            {"name": "twintails", "category": 0, "post_count": 100, "source": "danbooru_direct"},
        ]


class OnlySomeExist(EmptyGateway):
    def verify_tags(self, names: list[str]):
        return [{"name": name, "category": 0, "post_count": 10} for name in names if name != "braid"]


class DownGateway(EmptyGateway):
    def verify_tags(self, names: list[str]):
        raise DanbooruUnavailable("ConnectError")


def test_grouped_export_orders_general_tags_by_tag_group_and_keeps_list_order_within_one():
    gateway = CountingGateway(
        {
            "outdoors": (0, 10),
            "smile": (0, 10),
            "long_hair": (0, 10),
            "school_uniform": (0, 10),
            "blue_hair": (0, 10),
            "1girl": (0, 10),
            "hatsune_miku": (4, 10),
            "highres": (5, 10),
            "mystery_tag": (0, 10),
        }
    )
    client = TestClient(create_app(danbooru_gateway=gateway, ai_provider=NoopAiProvider()))
    client.put(
        "/api/tag-list",
        json={
            "tags": [
                "highres", "outdoors", "mystery_tag", "smile", "long_hair", "school_uniform", "blue_hair",
                "hatsune_miku", "1girl",
            ]
        },
    )

    response = client.get("/api/tag-list/export", params={"format": "prompt", "group": "true"})

    assert response.json()["text"] == (
        "1girl, hatsune_miku, long_hair, blue_hair, smile, school_uniform, outdoors, mystery_tag, highres"
    )


def test_analysis_rows_carry_their_tag_group():
    gateway = CountingGateway({"long_hair": (0, 500), "hatsune_miku": (4, 500)})
    client = TestClient(create_app(danbooru_gateway=gateway, ai_provider=NoopAiProvider()))
    client.put("/api/tag-list", json={"tags": ["long_hair", "hatsune_miku", "nonexistent_thing"]})

    rows = client.get("/api/tag-list/analysis").json()["tags"]

    assert [(row["name"], row["group"]) for row in rows] == [
        ("long_hair", "hair"),
        ("hatsune_miku", "character"),
        ("nonexistent_thing", "other"),
    ]


def test_search_candidates_carry_their_tag_group():
    client = TestClient(create_app(danbooru_gateway=SearchGateway(), ai_provider=NoopAiProvider()))

    candidates = client.post("/api/search", json={"query": "miku"}).json()["candidates"]

    assert [(item["name"], item["group"]) for item in candidates] == [
        ("hatsune_miku", "character"),
        ("twintails", "hair"),
    ]


def test_tag_groups_are_listed_in_export_order_with_their_labels():
    client = TestClient(create_app(danbooru_gateway=EmptyGateway(), ai_provider=NoopAiProvider()))

    groups = client.get("/api/tag-groups").json()["groups"]

    assert groups[0] == {"key": "subject", "label": "人數", "browsable": True}
    assert {"key": "character", "label": "角色", "browsable": False} in groups
    assert groups[-1]["key"] == "style"


def test_browsing_a_group_returns_its_curated_tags_that_danbooru_confirms_with_builtin_chinese():
    store = MemoryLocalizationStore()
    store.save_localizations([{"name": "ponytail", "chinese_name": "我的馬尾", "description": ""}], provider="strata", model="m")
    client = TestClient(
        create_app(danbooru_gateway=OnlySomeExist(), ai_provider=NoopAiProvider(), localization_store=store)
    )

    data = client.get("/api/tag-groups/hair/tags").json()
    by_name = {item["name"]: item for item in data["candidates"]}

    assert "braid" not in by_name
    assert by_name["long_hair"]["chinese_name"] == "長髮"
    assert by_name["long_hair"]["localization_source"] == "catalog"
    assert by_name["long_hair"]["source"] == "catalog"
    assert by_name["long_hair"]["group"] == "hair"
    assert by_name["ponytail"]["chinese_name"] == "我的馬尾"
    assert data["localization_pending"] == []


def test_browsing_an_unknown_or_non_browsable_group_is_not_found():
    client = TestClient(create_app(danbooru_gateway=EmptyGateway(), ai_provider=NoopAiProvider()))

    assert client.get("/api/tag-groups/character/tags").status_code == 404
    assert client.get("/api/tag-groups/nope/tags").status_code == 404


def test_browsing_while_danbooru_is_down_is_an_error_not_an_empty_group():
    client = TestClient(create_app(danbooru_gateway=DownGateway(), ai_provider=NoopAiProvider()))

    assert client.get("/api/tag-groups/hair/tags").status_code == 502
