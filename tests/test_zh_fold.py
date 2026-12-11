"""Traditional and Simplified Chinese compare as one (ADR 0019)."""

import sqlite3

from fastapi.testclient import TestClient

from backend.app.main import create_app
from backend.app.sqlite_store import SqliteStore
from backend.app.zh_fold import fold
from tests.fakes import CountingGateway, NoopAiProvider


def test_fold_meets_traditional_and_simplified_in_the_middle_but_leaves_japanese_forms():
    assert fold("藍色頭髮") == fold("蓝色头发") == "蓝色头发"
    assert fold("雙辮") == fold("双辫")
    assert fold("smile 笑") == "smile 笑"
    # Japanese compounds in other names (「長髪男子」 is 1boy) must not turn up for 「長髮」.
    assert fold("長髪") != fold("長髮")


def test_fold_is_stable():
    text = "藍色頭髮 雙馬尾 黒髪 後ろ 長髮 襪子 領帶 眼鏡"
    assert fold(fold(text)) == fold(text)


def catalog(tmp_path) -> SqliteStore:
    store = SqliteStore(tmp_path / "db.sqlite3")
    store.save_catalog_tags(
        [
            {"name": "blue_hair", "category": 0, "post_count": 900},
            {"name": "twin_braids", "category": 0, "post_count": 800},
            {"name": "black_hair", "category": 0, "post_count": 700},
        ],
        1,
    )
    store.save_catalog_other_names([("blue_hair", ["蓝色头发"]), ("black_hair", ["黑发"])], 1)
    store.save_localizations([{"name": "twin_braids", "chinese_name": "双辫"}], provider="strata", model="m")
    return store


def test_search_finds_simplified_names_from_traditional_input_and_back(tmp_path):
    store = catalog(tmp_path)

    def names(query: str) -> list[str]:
        return [item["name"] for item in store.search_catalog(query)]

    assert names("藍色頭髮") == ["blue_hair"]  # exact other name
    assert names("雙辮") == ["twin_braids"]  # exact Chinese name
    assert names("頭髮") == ["blue_hair"]  # part of a name
    assert names("黑髮") == ["black_hair"]  # the Japanese other name 黒髪
    assert store.resolve_catalog_terms(["雙辮", "藍色頭髮"]) == {"雙辮": "twin_braids", "藍色頭髮": "blue_hair"}


def test_trigger_words_match_curated_chinese_in_either_script():
    gateway = CountingGateway({"blue_hair": (0, 900), "twintails": (0, 800)})
    client = TestClient(create_app(danbooru_gateway=gateway, ai_provider=NoopAiProvider()))
    assert client.put("/api/tag-list/trigger", json={"text": "蓝发, 双马尾"}).json()["tags"] == ["blue_hair", "twintails"]


def test_the_migration_folds_names_saved_before_it(tmp_path):
    path = tmp_path / "db.sqlite3"
    store = catalog(tmp_path)
    with sqlite3.connect(path) as connection:
        connection.execute("UPDATE tag_localizations SET chinese_key = ''")
        connection.execute("UPDATE tag_catalog_other_names SET name_key = ''")
        connection.execute("PRAGMA user_version = 6")
    reopened = SqliteStore(path)
    assert reopened.resolve_catalog_terms(["雙辮", "藍色頭髮"]) == {"雙辮": "twin_braids", "藍色頭髮": "blue_hair"}
    assert store.database_path == reopened.database_path
