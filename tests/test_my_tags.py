"""Recent Tags and Favorite Tags (ADR 0016)."""

from fastapi.testclient import TestClient

from backend.app.constants import RECENT_TAG_LIMIT
from backend.app.errors import DanbooruUnavailable
from backend.app.main import create_app
from backend.app.memory import MemoryLocalizationStore, MemoryPersonalTagStore
from backend.app.sqlite_store import SqliteStore
from tests.fakes import EmptyGateway, NoopAiProvider


class KnownOnlyGateway(EmptyGateway):
    """Confirms only the tags it is given, with their Danbooru category numbers."""

    def __init__(self, known: dict[str, int]):
        self.known = known

    def verify_tags(self, names: list[str]):
        return [{"name": name, "category": self.known[name], "post_count": 500} for name in names if name in self.known]


class DownGateway(EmptyGateway):
    def verify_tags(self, names: list[str]):
        raise DanbooruUnavailable("down")


def build(gateway=None, **stores) -> TestClient:
    return TestClient(create_app(danbooru_gateway=gateway or EmptyGateway(), ai_provider=NoopAiProvider(), **stores))


def test_picking_a_tag_puts_it_first_in_recent_tags_once():
    client = build()
    for tag in ["1girl", "smile", "1girl"]:
        client.post("/api/tag-list/items", json={"tag": tag})
    client.post("/api/tag-list/items", json={"tag": "lowres", "section": "negative"})

    state = client.get("/api/my-tags").json()

    assert state["recent"] == ["lowres", "1girl", "smile"]
    assert state["favorites"] == []
    assert state["recent_limit"] == RECENT_TAG_LIMIT


def test_only_picking_counts_as_using_a_tag():
    client = build()
    state = client.put("/api/tag-list/state", json={"tags": ["1girl"], "negative_tags": ["lowres"], "weights": {}})
    imported = client.post("/api/tag-list/import", json={"text": "smile, blue_hair", "mode": "merge"})
    removed = client.post("/api/tag-list/items/remove", json={"tag": "1girl"})

    assert state.status_code == imported.status_code == removed.status_code == 200
    assert removed.json()["tags"] == ["smile", "blue_hair"]
    assert client.get("/api/my-tags").json()["recent"] == []


def test_recent_tags_keep_only_the_newest():
    store = MemoryPersonalTagStore()
    for index in range(RECENT_TAG_LIMIT + 5):
        store.record_recent(f"tag_{index}")

    recent = store.recent_tags()

    assert len(recent) == RECENT_TAG_LIMIT
    assert recent[0] == f"tag_{RECENT_TAG_LIMIT + 4}"
    assert "tag_0" not in recent


def test_favorites_toggle_newest_first_and_clearing_recent_keeps_them():
    client = build()
    client.post("/api/tag-list/items", json={"tag": "smile"})
    client.put("/api/my-tags/favorites", json={"tag": "Blue Hair", "favorite": True})
    client.put("/api/my-tags/favorites", json={"tag": "smile", "favorite": True})
    client.put("/api/my-tags/favorites", json={"tag": "smile", "favorite": True})

    assert client.get("/api/my-tags").json()["favorites"] == ["smile", "blue_hair"]

    state = client.put("/api/my-tags/favorites", json={"tag": "blue_hair", "favorite": False}).json()
    assert state["favorites"] == ["smile"]
    cleared = client.delete("/api/my-tags/recent").json()
    assert cleared["recent"] == [] and cleared["favorites"] == ["smile"]


def test_the_pages_list_every_stored_tag_with_its_group_and_cached_chinese():
    localizations = MemoryLocalizationStore()
    localizations.save_localizations(
        [{"name": "long_hair", "chinese_name": "長髮", "description": ""}], provider="gemini", model="m"
    )
    personal = MemoryPersonalTagStore()
    for tag in ["hatsune_miku", "long_hair", "gone_tag"]:
        personal.set_favorite(tag, True)
    client = build(
        KnownOnlyGateway({"long_hair": 0, "hatsune_miku": 4}),
        localization_store=localizations,
        personal_tag_store=personal,
    )

    page = client.get("/api/my-tags/favorites/tags").json()

    by_name = {item["name"]: item for item in page["candidates"]}
    assert [item["name"] for item in page["candidates"]] == ["gone_tag", "long_hair", "hatsune_miku"]
    assert by_name["long_hair"]["group"] == "hair" and by_name["long_hair"]["chinese_name"] == "長髮"
    assert by_name["hatsune_miku"]["group"] == "character"
    # A favorite the database no longer confirms is still shown (classified by name), never silently dropped.
    assert by_name["gone_tag"]["group"] == "other"
    assert "gone_tag" in page["localization_pending"]
    assert client.get("/api/my-tags/elsewhere/tags").status_code == 404


def test_the_pages_still_answer_while_danbooru_is_down():
    personal = MemoryPersonalTagStore()
    personal.record_recent("long_hair")
    client = build(DownGateway(), personal_tag_store=personal)

    response = client.get("/api/my-tags/recent/tags")

    assert response.status_code == 200
    assert [(item["name"], item["group"]) for item in response.json()["candidates"]] == [("long_hair", "hair")]


def test_sqlite_keeps_recent_and_favorite_tags_in_order(tmp_path):
    store = SqliteStore(tmp_path / "app.sqlite3")
    for index in range(RECENT_TAG_LIMIT + 2):
        store.record_recent(f"tag_{index}")
    store.record_recent("tag_5")
    store.set_favorite("smile", True)
    store.set_favorite("1girl", True)
    store.set_favorite("smile", True)

    reopened = SqliteStore(tmp_path / "app.sqlite3")

    recent = reopened.recent_tags()
    assert len(recent) == RECENT_TAG_LIMIT and recent[:2] == ["tag_5", f"tag_{RECENT_TAG_LIMIT + 1}"]
    assert "tag_0" not in recent
    assert reopened.favorite_tags() == ["1girl", "smile"]
    reopened.set_favorite("1girl", False)
    reopened.clear_recent()
    assert reopened.favorite_tags() == ["smile"] and reopened.recent_tags() == []


def test_favorites_are_backed_up_and_restored_behind_the_current_ones(tmp_path):
    source = SqliteStore(tmp_path / "source.sqlite3")
    source.set_favorite("smile", True)
    source.set_favorite("1girl", True)
    source.record_recent("smile")
    exported = source.export_backup()
    assert exported["favorite_tags"] == ["1girl", "smile"]
    assert "recent_tags" not in exported

    target = SqliteStore(tmp_path / "target.sqlite3")
    target.set_favorite("smile", True)
    target.set_favorite("blue_hair", True)
    summary = target.restore_backup(exported, apply=True)

    assert summary["added"]["favorite_tags"] == ["1girl"]
    assert summary["unchanged"] >= 1
    assert target.favorite_tags() == ["blue_hair", "smile", "1girl"]
    assert target.recent_tags() == []


def test_a_backup_from_before_favorites_still_restores(tmp_path):
    store = SqliteStore(tmp_path / "app.sqlite3")
    old = store.export_backup()
    del old["favorite_tags"]

    summary = store.restore_backup(old, apply=True)

    assert summary["added"]["favorite_tags"] == []
