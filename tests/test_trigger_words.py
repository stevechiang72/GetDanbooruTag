"""LoRA Trigger Words of a Tag list (ADR 0018)."""

import sqlite3

from fastapi.testclient import TestClient

from backend.app.errors import DanbooruUnavailable
from backend.app.main import create_app
from backend.app.memory import MemoryPersonalTagStore
from backend.app.sqlite_store import SqliteStore
from backend.app.trigger_words import plan_links, render_triggers, resolve, split_terms, term_key
from tests.fakes import EmptyGateway, NoopAiProvider


class KnownGateway(EmptyGateway):
    """Only these tags exist; everything else (made-up trigger words, aliases) does not."""

    def __init__(self, *known: str):
        self.known = set(known)

    def verify_tags(self, names: list[str]):
        return [{"name": name, "category": 0, "post_count": 100} for name in names if name in self.known]


class DownGateway(EmptyGateway):
    def verify_tags(self, names: list[str]):
        raise DanbooruUnavailable("down")


def build(gateway=None, **stores) -> TestClient:
    return TestClient(
        create_app(
            danbooru_gateway=gateway or KnownGateway("blue_hair", "smile", "twintails", "school_uniform"),
            ai_provider=NoopAiProvider(),
            **stores,
        )
    )


def state(client: TestClient) -> dict:
    return client.get("/api/tag-list/state").json()


# --- parsing and matching ---------------------------------------------------------------------


def test_terms_are_split_on_commas_and_lines_and_lora_syntax_is_never_matched():
    assert split_terms("sks, blue hair\n<lora:abc:0.8>，雙馬尾 ,, ") == ["sks", "blue hair", "<lora:abc:0.8>", "雙馬尾"]
    assert term_key("<lora:abc:0.8>") is None
    assert term_key("(blue hair:1.2)") == "blue hair"
    assert term_key("[smile]") == "smile"
    assert term_key(r"ganyu \(genshin impact\)") == "ganyu (genshin impact)"


def test_only_exact_matches_link_and_a_prefix_links_nothing():
    calls: list[list[str]] = []

    def verify(names):
        calls.append(names)
        return [{"name": name} for name in names if name in {"twintails", "blue_hair", "smile"}]

    linked, unmatched = resolve(
        "twin, sks, Blue Hair, 雙馬尾, (smile:1.1), <lora:x:1>",
        verify=verify,
        mapping=lambda term: None,
        catalog=lambda terms: {"雙馬尾": "twintails"},
    )

    assert linked == ["blue_hair", "twintails", "smile"]
    assert unmatched == ["twin", "sks"]
    assert len(calls) == 1  # one lookup for the whole text


def test_the_users_own_mapping_wins():
    linked, _ = resolve(
        "藍髮", verify=lambda names: [{"name": n} for n in names], mapping={"藍髮": "blue_hair"}.get, catalog=None
    )
    assert linked == ["blue_hair"]


def test_catalog_resolves_exact_aliases_other_and_chinese_names_but_never_prefixes(tmp_path):
    store = SqliteStore(tmp_path / "db.sqlite3")
    store.save_catalog_tags(
        [
            {"name": "twintails", "category": 0, "post_count": 900},
            {"name": "blue_hair", "category": 0, "post_count": 800},
        ],
        1,
    )
    store.save_catalog_aliases([("twin_tails", "twintails")], 1)
    store.save_catalog_other_names([("blue_hair", ["Aoi Kami"])], 1)
    store.save_localizations([{"name": "twintails", "chinese_name": "雙馬尾"}], provider="strata", model="m")

    found = store.resolve_catalog_terms(["twin tails", "aoi kami", "雙馬尾", "twin", "雙馬"])

    assert found == {"twin tails": "twintails", "aoi kami": "blue_hair", "雙馬尾": "twintails"}


def test_plan_links_compares_with_the_previous_links_not_with_the_list():
    links, add, remove = plan_links({}, ["smile"], ["lowres"], ["smile", "blue_hair", "lowres"])
    assert links == {"smile": False, "blue_hair": True}  # picked already / picked by the link; negative left alone
    assert add == ["blue_hair"] and remove == []

    # The user took blue_hair out by hand: an unrelated edit must not bring it back.
    links, add, remove = plan_links(links, ["smile"], [], ["smile", "blue_hair", "twintails"])
    assert add == ["twintails"] and remove == []

    # Terms removed: only a tag the link added goes, and only if it is still there.
    links, add, remove = plan_links(links, ["smile", "twintails"], [], [])
    assert links == {} and add == [] and remove == ["twintails"]


def test_several_lists_put_each_trigger_term_once():
    assert render_triggers(["sks, <lora:a:1>", "", "sks,blue hair"]) == "sks, <lora:a:1>, blue hair"


# --- the active list --------------------------------------------------------------------------


def test_saving_trigger_words_picks_the_tags_in_them_without_counting_as_recent():
    personal = MemoryPersonalTagStore()
    client = build(personal_tag_store=personal)
    client.post("/api/tag-list/items", json={"tag": "smile"})

    response = client.put("/api/tag-list/trigger", json={"text": " sks, blue hair, smile, <lora:abc:0.8> "})

    assert response.status_code == 200
    body = response.json()
    assert body["trigger"] == "sks, blue hair, smile, <lora:abc:0.8>"
    assert body["tags"] == ["smile", "blue_hair"]
    assert body["trigger_links"] == {"blue_hair": True, "smile": False}
    assert body["unmatched"] == ["sks"]
    assert body["linking_failed"] is False
    assert personal.recent_tags() == ["smile"]
    assert state(client)["trigger"] == "sks, blue hair, smile, <lora:abc:0.8>"


def test_removing_a_term_unpicks_only_the_tag_it_picked():
    client = build()
    client.post("/api/tag-list/items", json={"tag": "smile"})
    client.put("/api/tag-list/trigger", json={"text": "sks, blue hair, smile"})

    body = client.put("/api/tag-list/trigger", json={"text": "sks"}).json()

    assert body["tags"] == ["smile"]
    assert body["trigger_links"] == {}


def test_removing_a_linked_tag_takes_its_term_out_of_the_text_and_the_prompt():
    client = build()
    client.put("/api/tag-list/trigger", json={"text": "sks, blue hair, <lora:abc:0.8>"})

    body = client.post("/api/tag-list/items/remove", json={"tag": "blue_hair"}).json()

    assert body["tags"] == []
    assert body["trigger"] == "sks, <lora:abc:0.8>"
    assert body["trigger_links"] == {}
    assert client.get("/api/tag-list/export", params={"format": "prompt"}).json()["text"] == "sks, <lora:abc:0.8>"


def test_removing_a_tag_that_is_not_linked_leaves_the_trigger_text_alone():
    client = build()
    client.put("/api/tag-list/trigger", json={"text": "sks, blue hair"})
    client.post("/api/tag-list/items", json={"tag": "smile"})

    body = client.post("/api/tag-list/items/remove", json={"tag": "smile"}).json()

    assert body["trigger"] == "sks, blue hair"
    assert body["trigger_links"] == {"blue_hair": True}


def test_a_term_that_is_gone_does_not_come_back_with_the_next_edit():
    client = build()
    client.put("/api/tag-list/trigger", json={"text": "blue hair"})
    client.post("/api/tag-list/items/remove", json={"tag": "blue_hair"})

    body = client.put("/api/tag-list/trigger", json={"text": "sks"}).json()

    assert body["tags"] == []
    assert body["trigger"] == "sks"


def test_undo_puts_the_text_and_the_tags_back_together_and_other_list_changes_keep_the_text():
    client = build()
    before = state(client)
    client.put("/api/tag-list/trigger", json={"text": "sks, blue hair"})
    after = state(client)

    undone = client.put("/api/tag-list/state", json=before).json()
    assert (undone["tags"], undone["trigger"], undone["trigger_links"]) == ([], "", {})
    redone = client.put("/api/tag-list/state", json=after).json()
    assert (redone["tags"], redone["trigger"], redone["trigger_links"]) == (["blue_hair"], "sks, blue hair", {"blue_hair": True})

    # Clearing from an older client sends no trigger fields: the trigger words stay.
    cleared = client.put("/api/tag-list/state", json={"tags": [], "negative_tags": []}).json()
    assert cleared["trigger"] == "sks, blue hair"


def test_when_the_lookup_fails_the_text_is_saved_and_the_links_are_kept():
    client = build(DownGateway())
    response = client.put("/api/tag-list/trigger", json={"text": "sks, blue hair"})

    assert response.status_code == 200
    assert response.json()["linking_failed"] is True
    assert state(client)["trigger"] == "sks, blue hair"


def test_a_mapping_links_a_chinese_trigger_word(tmp_path):
    mappings = SqliteStore(tmp_path / "db.sqlite3")
    mappings.set_mapping("藍髮", "blue_hair")
    client = build(mapping_store=mappings)

    assert client.put("/api/tag-list/trigger", json={"text": "藍髮"}).json()["tags"] == ["blue_hair"]


def test_the_curated_chinese_of_a_tag_links_without_the_tag_database():
    body = build().put("/api/tag-list/trigger", json={"text": "藍髮, 雙馬尾"}).json()
    assert body["tags"] == ["blue_hair", "twintails"]


def test_trigger_text_has_a_length_limit():
    assert build().put("/api/tag-list/trigger", json={"text": "a" * 2001}).status_code == 422


# --- prompts ----------------------------------------------------------------------------------


def test_the_prompt_starts_with_the_trigger_words_and_does_not_repeat_linked_tags():
    client = build()
    client.post("/api/tag-list/items", json={"tag": "smile"})
    client.post("/api/tag-list/items", json={"tag": "school_uniform", "section": "negative"})
    client.put("/api/tag-list/trigger", json={"text": "sks, blue hair, <lora:abc:0.8>"})

    params = {"format": "prompt", "prefix": "masterpiece"}
    positive = client.get("/api/tag-list/export", params=params).json()["text"]
    negative = client.get("/api/tag-list/export", params={**params, "section": "negative"}).json()["text"]
    danbooru = client.get("/api/tag-list/export").json()["text"]

    assert positive == "sks, blue hair, <lora:abc:0.8>, masterpiece, smile"
    assert negative == "masterpiece, school_uniform"
    assert danbooru == "smile blue_hair"  # Danbooru search strings have no trigger words


def test_grouped_prompts_keep_the_trigger_words_first():
    client = build()
    client.post("/api/tag-list/items", json={"tag": "smile"})
    client.put("/api/tag-list/trigger", json={"text": "sks"})

    text = client.get("/api/tag-list/export", params={"format": "prompt", "group": True}).json()["text"]

    assert text == "sks, smile"


def test_merged_lists_and_the_comfyui_prompts_carry_the_trigger_words():
    client = build()
    first = client.get("/api/tag-lists").json()["active_id"]
    client.put("/api/tag-list/trigger", json={"text": "sks, blue hair"})
    second = client.post("/api/tag-lists", json={"name": "B"}).json()["active_id"]
    client.post("/api/tag-list/items", json={"tag": "blue_hair"})
    client.post("/api/tag-list/items", json={"tag": "smile"})
    client.put("/api/tag-list/trigger", json={"text": "sks"})

    merged = client.get(
        "/api/tag-lists/export", params={"format": "prompt", "include": f"{first},{second}"}
    ).json()["text"]
    assert merged == "sks, blue hair, smile"

    prompts = client.get("/api/prompts").json()
    assert prompts["positive"] == "sks, blue_hair, smile"  # list B alone: its own trigger; blue_hair is not linked there


# --- SQLite ----------------------------------------------------------------------------------


def test_sqlite_keeps_trigger_words_per_list_and_deleting_a_list_drops_its_links(tmp_path):
    store = SqliteStore(tmp_path / "db.sqlite3")
    first = store.get_active_id()
    store.add_tag("smile")
    store.set_trigger("sks, smile", ["smile", "blue_hair"])
    second = store.create_list("B")
    store.set_trigger("other", [])

    assert store.get_tags_of(first) == ["smile", "blue_hair"]
    assert store.get_trigger_of(first) == ("sks, smile", {"smile": False, "blue_hair": True})
    assert store.get_trigger_of(second) == ("other", {})

    store.set_active(first)
    store.set_trigger("sks", [])
    assert store.get_tags_of(first) == ["smile"]

    store.set_trigger("blue hair", ["blue_hair"])
    store.delete_list(first)
    with sqlite3.connect(tmp_path / "db.sqlite3") as connection:
        assert connection.execute("SELECT COUNT(*) FROM tag_list_trigger_links").fetchone()[0] == 0


def test_the_trigger_migration_can_run_twice(tmp_path):
    store = SqliteStore(tmp_path / "db.sqlite3")
    store.set_trigger("sks", None)
    with sqlite3.connect(tmp_path / "db.sqlite3") as connection:
        SqliteStore._migration_6_trigger_words(connection)
    assert SqliteStore(tmp_path / "db.sqlite3").get_trigger_of(store.get_active_id()) == ("sks", {})


def test_backups_carry_trigger_words_and_old_backups_conflict_with_a_list_that_has_them(tmp_path):
    source = SqliteStore(tmp_path / "a.sqlite3")
    source.add_tag("smile")
    source.set_trigger("sks, smile", ["smile"])
    backup = source.export_backup()

    fresh = SqliteStore(tmp_path / "b.sqlite3")
    fresh.restore_backup(backup, apply=True)
    assert fresh.get_trigger_of(fresh.get_active_id()) == ("sks, smile", {"smile": False})
    assert fresh.restore_backup(backup, apply=False)["unchanged"] >= 1

    old = {**backup, "tag_lists": [{k: v for k, v in item.items() if not k.startswith("trigger")} for item in backup["tag_lists"]]}
    summary = fresh.restore_backup(old, apply=False)
    assert summary["conflicts"]["tag_lists"] == [backup["tag_lists"][0]["name"]]
