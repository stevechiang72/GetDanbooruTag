from fastapi.testclient import TestClient

from backend.app.main import create_app
from backend.app.memory import MemoryLocalizationStore, MemoryTagListStore
from backend.app.sqlite_store import SqliteStore
from backend.app.tag_browser import EXCLUDED_PAGES, SHELVES, section_order
from backend.app.tag_group_pages import section_heading
from tests.fakes import EmptyGateway, NoopAiProvider
from tests.test_tag_database import SimilarDownloader, make


def test_every_page_sits_on_one_shelf_and_none_is_also_excluded():
    pages = [page for shelf in SHELVES for page, _ in shelf.pages]

    assert len(pages) == len(set(pages))
    assert not set(pages) & EXCLUDED_PAGES
    assert all(label for shelf in SHELVES for _, label in shelf.pages)


def test_section_keys_keep_the_wiki_order_and_lose_their_link_markup():
    assert section_order("10:Elaborately-tied hair") == 10
    assert section_order("0:") == 0
    assert section_heading("1:Covering [[tag_group:body_parts|body parts]]") == "Covering body parts"


def test_the_browser_waits_for_a_snapshot_with_tag_group_pages(tmp_path):
    _, service = make(tmp_path, SimilarDownloader())

    assert service.browse_page_sizes() is None
    assert service.browse_page("hair_styles") is None
    assert service.suggest("long") is None


def test_a_page_comes_as_ordered_sections_of_popular_general_tags(tmp_path):
    _, service = make(tmp_path, SimilarDownloader())
    assert service.sync()

    sections = service.browse_page("hair_styles")

    assert [section["title"] for section in sections] == ["Length and volume", "Tied hair"]
    tied = [tag["name"] for tag in sections[1]["tags"]]
    assert tied[:2] == ["twintails", "ponytail"]  # most used first
    assert "low_twintails" in tied
    # The "Related tag groups" section is skipped, so hair_ornament is not offered here.
    assert all(tag["name"] != "hair_ornament" for section in sections for tag in section["tags"])
    assert service.browse_page_sizes()["hair_styles"] == sum(len(section["tags"]) for section in sections)
    assert service.browse_page_sizes()["attire"] == 0


def test_suggestions_come_from_the_snapshot(tmp_path):
    _, service = make(tmp_path, SimilarDownloader())
    assert service.sync()

    assert [tag["name"] for tag in service.suggest("twin")][:1] == ["twintails"]


class FakeBrowser:
    def __init__(self, ready=True):
        self.ready = ready
        self.suggested: list[str] = []

    def resolve_terms(self, terms):
        return {}

    def browse_page_sizes(self):
        return {"hair_styles": 3} if self.ready else None

    def browse_page(self, page):
        if not self.ready:
            return None
        return [
            {"title": "Tied hair", "tags": [{"name": "twintails", "category": 0, "post_count": 6000}]},
            {"title": "Length", "tags": [{"name": "long_hair", "category": 0, "post_count": 9000}]},
        ]

    def suggest(self, query):
        self.suggested.append(query)
        return [{"name": "twintails", "category": 0, "post_count": 6000, "source": "danbooru_direct"}] if self.ready else None

    def similar_tags(self, tag):
        return []

    def status(self):
        return {"available": True, "ready": self.ready}


class NoAi(NoopAiProvider):
    def infer_candidates(self, query: str):
        raise AssertionError("browsing and suggestions never ask AI")

    def localize_tags(self, tags: list[str]):
        raise AssertionError("browsing and suggestions never ask AI")


def build(browser, localization_store=None):
    return TestClient(
        create_app(
            danbooru_gateway=EmptyGateway(),
            ai_provider=NoAi(),
            tag_database_service=browser,
            localization_store=localization_store or MemoryLocalizationStore(),
        )
    )


def test_shelves_list_pages_once_the_database_has_them():
    data = build(FakeBrowser()).get("/api/tag-browser").json()

    assert data["ready"] is True
    hair = next(shelf for shelf in data["shelves"] if shelf["key"] == "hair")
    assert hair["curated"] == ["hair"]
    assert hair["pages"] == [{"id": "hair_styles", "label": "髮型", "count": 3}]


def test_without_the_database_shelves_offer_only_their_curated_tags():
    data = build(FakeBrowser(ready=False)).get("/api/tag-browser").json()

    assert data["ready"] is False
    assert data["shelves"] and all(shelf["pages"] == [] and shelf["curated"] for shelf in data["shelves"])


def test_a_page_has_cached_chinese_groups_and_a_pending_list():
    store = MemoryLocalizationStore()
    store.save_localizations([{"name": "twintails", "chinese_name": "雙馬尾", "description": ""}], provider="openrouter", model="m")

    response = build(FakeBrowser(), store).get("/api/tag-browser/pages/hair_styles")

    assert response.status_code == 200
    data = response.json()
    assert data["label"] == "髮型"
    assert [section["title"] for section in data["sections"]] == ["Tied hair", "Length"]
    first = data["sections"][0]["candidates"][0]
    assert (first["name"], first["chinese_name"], first["group"], first["source"]) == ("twintails", "雙馬尾", "hair", "tag_group")
    assert data["localization_pending"] == ["long_hair"]


def test_unknown_pages_are_404_and_a_missing_database_is_409():
    assert build(FakeBrowser()).get("/api/tag-browser/pages/video_game").status_code == 404
    assert build(FakeBrowser(ready=False)).get("/api/tag-browser/pages/hair_styles").status_code == 409


def test_suggestions_are_local_only():
    browser = FakeBrowser()
    data = build(browser).get("/api/suggest", params={"q": " twin "}).json()

    assert data["available"] is True
    assert data["candidates"][0]["name"] == "twintails"
    assert browser.suggested == ["twin"]
    assert build(FakeBrowser(ready=False)).get("/api/suggest", params={"q": "twin"}).json() == {
        "available": False,
        "candidates": [],
    }


def test_removing_a_tag_takes_it_out_of_either_section_with_its_weight():
    store = MemoryTagListStore()
    client = TestClient(create_app(danbooru_gateway=EmptyGateway(), ai_provider=NoAi(), tag_list_store=store))
    client.post("/api/tag-list/items", json={"tag": "long_hair"})
    client.post("/api/tag-list/items", json={"tag": "smile"})
    client.post("/api/tag-list/items", json={"tag": "lowres", "section": "negative"})
    client.put("/api/tag-list/weights", json={"weights": {"long_hair": 1.2}})

    first = client.post("/api/tag-list/items/remove", json={"tag": "long_hair"}).json()
    second = client.post("/api/tag-list/items/remove", json={"tag": "lowres"}).json()

    assert first == {"tags": ["smile"], "negative_tags": ["lowres"], "weights": {}, "trigger": "", "trigger_links": {}}
    assert second["negative_tags"] == []


def test_sqlite_remove_keeps_other_lists_untouched(tmp_path):
    store = SqliteStore(tmp_path / "db.sqlite3")
    store.add_tag("long_hair")
    first = store.get_active_id()
    store.create_list("other")  # becomes the active list
    store.add_tag("long_hair")
    store.set_weights({"long_hair": 1.3})

    store.remove_tag("long_hair")
    store.remove_tag("never_added")

    assert store.get_tags() == [] and store.get_weights() == {}
    assert store.get_tags_of(first) == ["long_hair"]


def test_clearing_the_list_and_undoing_it_each_take_one_request():
    store = MemoryTagListStore()
    client = TestClient(create_app(danbooru_gateway=EmptyGateway(), ai_provider=NoAi(), tag_list_store=store))
    client.post("/api/tag-list/items", json={"tag": "long_hair"})
    client.post("/api/tag-list/items", json={"tag": "smile"})
    client.post("/api/tag-list/items", json={"tag": "lowres", "section": "negative"})
    client.put("/api/tag-list/weights", json={"weights": {"long_hair": 1.2}})
    before = {"tags": ["long_hair", "smile"], "negative_tags": ["lowres"], "weights": {"long_hair": 1.2}, "trigger": "", "trigger_links": {}}

    cleared = client.put("/api/tag-list/state", json={"tags": [], "negative_tags": []}).json()
    restored = client.put("/api/tag-list/state", json=before).json()

    assert cleared == {"tags": [], "negative_tags": [], "weights": {}, "trigger": "", "trigger_links": {}}
    assert restored == before
    assert client.put("/api/tag-list/state", json={**before, "weights": {"smile": 9}}).status_code == 422


def test_sqlite_replace_active_keeps_order_weights_and_other_lists(tmp_path):
    store = SqliteStore(tmp_path / "db.sqlite3")
    store.add_tag("long_hair")
    first = store.get_active_id()
    store.create_list("other")  # becomes the active list
    store.add_tag("smile")

    store.replace_active(["b", "a", "b"], ["a", "lowres"], {"a": 1.3, "lowres": 0.8, "gone": 1.5})

    assert store.get_tags() == ["b", "a"]
    assert store.get_tags("negative") == ["lowres"]  # a tag in both sections stays positive
    assert store.get_weights() == {"a": 1.3, "lowres": 0.8}
    assert store.get_tags_of(first) == ["long_hair"]
    store.replace_active([], [], {})
    assert store.get_tags() == [] and store.get_tags("negative") == [] and store.get_weights() == {}


def test_moving_a_tag_reorders_only_its_own_section():
    store = MemoryTagListStore()
    client = TestClient(create_app(danbooru_gateway=EmptyGateway(), ai_provider=NoAi(), tag_list_store=store))
    for tag in ("long_hair", "smile", "blue_eyes"):
        client.post("/api/tag-list/items", json={"tag": tag})
    client.post("/api/tag-list/items", json={"tag": "lowres", "section": "negative"})
    client.put("/api/tag-list/weights", json={"weights": {"blue_eyes": 1.2}})

    to_front = client.post("/api/tag-list/items/move", json={"tag": "blue_eyes", "before": "long_hair"}).json()
    to_end = client.post("/api/tag-list/items/move", json={"tag": "long_hair"}).json()

    assert to_front == {"tags": ["blue_eyes", "long_hair", "smile"], "negative_tags": ["lowres"], "weights": {"blue_eyes": 1.2}, "trigger": "", "trigger_links": {}}
    assert to_end["tags"] == ["blue_eyes", "smile", "long_hair"]
    # An anchor in the other section, a missing tag or the tag itself changes nothing.
    for body in ({"tag": "smile", "before": "lowres"}, {"tag": "missing", "before": "smile"}, {"tag": "smile", "before": "smile"}):
        assert client.post("/api/tag-list/items/move", json=body).json()["tags"] == ["blue_eyes", "smile", "long_hair"]


def test_sqlite_move_keeps_sections_weights_and_other_lists(tmp_path):
    store = SqliteStore(tmp_path / "db.sqlite3")
    store.add_tag("long_hair")
    first = store.get_active_id()
    store.create_list("other")
    for tag in ("a", "b", "c"):
        store.add_tag(tag)
    store.add_tag("bad", "negative")
    store.add_tag("worse", "negative")
    store.set_weights({"c": 1.3, "worse": 0.8})

    store.move_tag("c", "a")
    store.move_tag("worse", "bad")
    store.move_tag("a", None)
    store.move_tag("b", "bad")  # other section: ignored

    assert store.get_tags() == ["c", "b", "a"]
    assert store.get_tags("negative") == ["worse", "bad"]
    assert store.get_weights() == {"c": 1.3, "worse": 0.8}
    assert store.get_tags_of(first) == ["long_hair"]
    store.add_tag("d")
    assert store.get_tags() == ["c", "b", "a", "d"]
