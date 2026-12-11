import sqlite3

from backend.app.localization import accepted_localizations
from backend.app.sqlite_store import SqliteStore, convert_localizations_to_traditional
from backend.app.traditional import to_traditional
from backend.app.zh_fold import fold


def test_simplified_text_becomes_traditional_by_phrase():
    assert to_traditional("蓝色头发") == "藍色頭髮"
    assert to_traditional("发光的头发") == "發光的頭髮"
    # Once a text is Simplified, ambiguous characters follow the phrase: 干燥 -> 乾燥, 皇后 stays.
    assert to_traditional("干燥的头发和皇后") == "乾燥的頭髮和皇后"
    assert to_traditional("十字发饰（初音未来）") == "十字髮飾（初音未來）"


def test_text_that_may_already_be_traditional_is_left_alone():
    # s2tw over Traditional text would damage it: 液面 -> 液麵, 這傢伙 -> 這傢夥, 台詞 -> 臺詞.
    for text in ("液面上的花", "看來得殺了這傢伙", "救命(台詞)", "拐杖", "皇后", "藍色頭髮", "", "smile"):
        assert to_traditional(text) == text


def test_japanese_and_korean_names_are_left_alone():
    for text in ("長髪男子の头", "히시 아마존 头发", "ヒシアマゾン"):
        assert to_traditional(text) == text


def test_accepted_translations_are_stored_in_traditional():
    accepted = accepted_localizations(
        ["blue_hair"], [{"name": "blue_hair", "chinese_name": "蓝色头发", "description": "描述：头发是蓝色的。"}]
    )
    assert accepted["blue_hair"] == {"name": "blue_hair", "chinese_name": "藍色頭髮", "description": "頭髮是藍色的。"}


def test_the_migration_converts_names_saved_before_it_and_their_keys(tmp_path):
    path = tmp_path / "db.sqlite3"
    store = SqliteStore(path)
    store.save_localizations(
        [
            {"name": "blue_hair", "chinese_name": "蓝色头发", "description": "头发是蓝色的。"},
            {"name": "surface", "chinese_name": "液面", "description": "液面。"},
        ],
        provider="openrouter",
        model="m",
    )
    with sqlite3.connect(path) as connection:
        # As saved by an older version, before translations were converted.
        connection.execute("UPDATE tag_localizations SET chinese_name='蓝色头发', description='头发是蓝色的。' WHERE tag='blue_hair'")
        connection.execute("PRAGMA user_version = 8")

    SqliteStore(path)

    with sqlite3.connect(path) as connection:
        rows = dict(
            (tag, (name, key, description))
            for tag, name, key, description in connection.execute(
                "SELECT tag, chinese_name, chinese_key, description FROM tag_localizations"
            )
        )
        assert rows["blue_hair"] == ("藍色頭髮", fold("藍色頭髮"), "頭髮是藍色的。")
        assert rows["surface"][0] == "液面"
        assert convert_localizations_to_traditional(connection) == 0
