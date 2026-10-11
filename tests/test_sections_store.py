import sqlite3

from backend.app.runtime import SqliteStore


def test_item_columns_are_added_to_a_database_created_before_sections_existed(tmp_path):
    database = tmp_path / "app.sqlite3"
    with sqlite3.connect(database) as connection:
        connection.executescript(
            """
            CREATE TABLE tag_lists (id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL UNIQUE, is_active INTEGER NOT NULL DEFAULT 0);
            CREATE TABLE tag_list_items (
                list_id INTEGER NOT NULL, position INTEGER NOT NULL, tag TEXT NOT NULL,
                PRIMARY KEY (list_id, position), UNIQUE (list_id, tag)
            );
            INSERT INTO tag_lists(name, is_active) VALUES ('預設', 1);
            INSERT INTO tag_list_items VALUES (1, 0, 'blue_hair'), (1, 1, 'solo');
            """
        )

    store = SqliteStore(database)

    assert store.get_tags() == ["blue_hair", "solo"]
    assert store.get_tags("negative") == []
    store.replace_tags(["lowres", "bad_anatomy"], "negative")
    assert SqliteStore(database).get_tags() == ["blue_hair", "solo"]


def test_sections_keep_one_ordering_and_the_other_section_is_untouched_by_edits(tmp_path):
    store = SqliteStore(tmp_path / "app.sqlite3")
    store.replace_tags(["a", "b", "c"])
    store.replace_tags(["x", "y"], "negative")

    store.replace_tags(["c", "a"])
    store.replace_tags(["y", "z", "x"], "negative")

    assert store.get_tags() == ["c", "a"]
    assert store.get_tags("negative") == ["y", "z", "x"]
    assert store.list_lists()[0]["count"] == 2


def test_moving_a_tag_between_sections_and_weights_follow_the_rules(tmp_path):
    store = SqliteStore(tmp_path / "app.sqlite3")
    store.replace_tags(["a", "b"])
    store.set_weights({"a": 1.3, "b": 0.8, "ghost": 1.5})

    assert store.get_weights() == {"a": 1.3, "b": 0.8}

    store.replace_tags(["b"], "negative")
    assert store.get_tags() == ["a"]
    assert store.get_tags("negative") == ["b"]
    assert store.get_weights_of(store.get_active_id()) == {"a": 1.3, "b": 0.8}

    store.replace_tags([])
    assert store.get_weights() == {"b": 0.8}


def test_presets_persist_and_are_part_of_the_backup(tmp_path):
    database = tmp_path / "app.sqlite3"
    store = SqliteStore(database)

    store.save_preset("ComfyUI", {"prefix": "masterpiece", "spaces": True})
    store.save_preset("ComfyUI", {"prefix": "best quality"})
    store.save_preset("Other", {"suffix": "x"})
    store.replace_tags(["a"])
    store.replace_tags(["lowres"], "negative")
    store.set_weights({"a": 1.2})
    store.delete_preset("Other")

    reopened = SqliteStore(database)
    backup = reopened.export_backup()

    assert reopened.list_presets() == {"ComfyUI": {"prefix": "best quality"}}
    assert backup["prompt_presets"] == [{"name": "ComfyUI", "options": {"prefix": "best quality"}}]
    assert backup["tag_lists"][0]["negative_tags"] == ["lowres"]
    assert backup["tag_lists"][0]["weights"] == {"a": 1.2}
    assert backup["tag_list"] == ["a"]
